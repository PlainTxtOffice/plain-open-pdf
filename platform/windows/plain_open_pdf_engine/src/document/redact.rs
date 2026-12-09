//! Redaction: removing what a page shows inside rectangles, as applying
//! redaction annotations does (ISO 32000-2 section 12.5.6.23).

use super::image;
use super::page_text::{
    Fonts, IDENTITY, Matrix, ShownGlyph, TextObject, TextState, multiply, page_resources,
    text_operation,
};
use super::reader::{Reader, entry};
use super::{DocumentError, Rectangle};
use crate::writer::write_object;
use crate::{Dictionary, ObjectReference, Operation, PdfObject, parse_content};
use std::collections::BTreeSet;

/// Deepest nesting of form XObjects that is rewritten.
const MAX_FORM_DEPTH: usize = 8;
/// The most forms inside other forms that one redaction rewrites. A form
/// that draws itself many times would otherwise be rewritten that many
/// times to the power of the depth; past this count, nested forms are kept
/// as they are. Forms the page itself draws are always rewritten.
const MAX_REWRITTEN_FORMS: usize = 5_000;

/// What a redaction removed from a page.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Redaction {
    /// Glyphs removed, visible or not.
    pub glyphs: usize,
    /// Images removed, or stored again with their pixels inside the areas
    /// made white.
    pub images: usize,
    /// Paths removed, and form XObjects removed or rewritten.
    pub graphics: usize,
    /// Images partly inside an area that were left as they were: inline
    /// images, and images whose data this engine cannot decode.
    pub kept_images: usize,
    /// Images and form XObjects taken off the page that stay in the file
    /// as they were, because another page, pattern, or annotation still
    /// draws them, or because the document could not be read well enough
    /// to tell.
    pub still_used: usize,
    /// Annotations taken off the page because their rectangles reach into
    /// an area, with the popups that belong to them.
    pub annotations: usize,
    /// Form XObjects left as they were, unread, because they are nested
    /// too deeply or the page draws too many of them. What they show
    /// inside an area is covered by the fill but stays in the file.
    pub kept_forms: usize,
}

/// A rectangle in page space as left, bottom, right, and top.
type Bounds = [f64; 4];

/// The graphics state that redaction follows; `q` saves it.
#[derive(Clone)]
struct Graphics {
    ctm: Matrix,
    text: TextState,
    line_width: f64,
    /// The fill color as red, green, and blue, which image masks paint in.
    fill: [f64; 3],
}

/// A content stream written again, with what its resources must gain and
/// may lose.
#[derive(Default)]
struct Rewritten {
    content: Vec<u8>,
    /// New XObjects, by the names the content now uses for them.
    added: Vec<(Vec<u8>, ObjectReference)>,
    /// XObject names the content still draws.
    used: BTreeSet<Vec<u8>>,
    /// XObject names whose drawing was left out or replaced.
    touched: BTreeSet<Vec<u8>>,
    /// Whether the content draws a form that uses these resources too,
    /// whose names are then all kept.
    shared: bool,
    /// Property list names that marked content still uses.
    properties_used: BTreeSet<Vec<u8>>,
    /// Property list names whose text was taken out of the content.
    properties_touched: BTreeSet<Vec<u8>>,
}

/// The entries of a marked-content property list that repeat what the
/// content shows as text: its replacement text, its description, and the
/// expansion of an abbreviation.
const TEXT_PROPERTIES: [&[u8]; 3] = [b"ActualText", b"Alt", b"E"];

/// Where a marked-content section began in the content written so far.
struct Mark {
    /// Where its `BDC` operator starts and how long it is; `None` for
    /// `BMC`, which has no properties.
    operator: Option<(usize, usize)>,
    /// The section's tag, its operator's first operand.
    tag: Option<PdfObject>,
    /// The property list's resource name, if it has one.
    name: Option<Vec<u8>>,
    /// The property list, if it holds text.
    properties: Option<Dictionary>,
    /// What had been removed when the section began.
    before: Redaction,
}

impl Rewritten {
    /// The names the resources should lose: those whose objects the
    /// content no longer draws, so that saving leaves them out of the file.
    fn unused(&self) -> Vec<Vec<u8>> {
        if self.shared {
            return Vec::new();
        }
        self.touched.difference(&self.used).cloned().collect()
    }

    /// The property list names the resources should lose.
    fn unused_properties(&self) -> Vec<Vec<u8>> {
        if self.shared {
            return Vec::new();
        }
        self.properties_touched
            .difference(&self.properties_used)
            .cloned()
            .collect()
    }
}

struct Redactor<'a> {
    reader: &'a mut Reader,
    areas: Vec<Bounds>,
    result: Redaction,
    /// The object numbers of the images and forms left out or replaced.
    released: BTreeSet<u32>,
    /// How many nested forms have been entered to be rewritten.
    forms: usize,
}

/// Redact the page with the given reference, whose decoded content is
/// `content`: write its content again without what lies inside the areas,
/// then paint each area with `fill`, if given. With `annotations`, the
/// annotations that reach into an area are taken off the page too.
///
/// Also returns the object numbers of the images and forms the page no
/// longer draws, for [`Usage::release`] to take out of the file.
pub(super) fn redact(
    reader: &mut Reader,
    page: ObjectReference,
    content: &[u8],
    areas: &[Rectangle],
    fill: Option<[f64; 3]>,
    annotations: bool,
) -> Result<(Redaction, BTreeSet<u32>), DocumentError> {
    let areas: Vec<Bounds> = areas
        .iter()
        .map(|area| {
            let (left, right) = (area.left.min(area.right), area.left.max(area.right));
            let (bottom, top) = (area.bottom.min(area.top), area.bottom.max(area.top));
            [left, bottom, right, top]
        })
        .filter(|area| area.iter().all(|value| value.is_finite()))
        .filter(|[left, bottom, right, top]| right > left && top > bottom)
        .collect();
    let PdfObject::Dictionary(mut entries) = reader.resolve(&PdfObject::Reference(page))? else {
        return Err(DocumentError::Structure("a page is not a dictionary"));
    };
    let resources = page_resources(reader, page)?;
    let mut redactor = Redactor {
        reader,
        areas: areas.clone(),
        result: Redaction::default(),
        released: BTreeSet::new(),
        forms: 0,
    };
    let rewritten = redactor.rewrite(&resources, content, IDENTITY, 0)?;
    let mut result = redactor.result;
    let released = redactor.released;

    // The page's own content is enclosed in `q` and `Q`, so that the areas
    // are painted in default user space whatever it leaves behind.
    let mut data = b"q\n".to_vec();
    data.extend(&rewritten.content);
    data.extend(b"Q\n");
    if let Some(color) = fill {
        let color = color.map(|value| PdfObject::Real(value.clamp(0.0, 1.0)));
        for [left, bottom, right, top] in &areas {
            write(&operation("q", Vec::new()), &mut data);
            write(&operation("rg", color.to_vec()), &mut data);
            let shape = [*left, *bottom, right - left, top - bottom].map(PdfObject::Real);
            write(&operation("re", shape.to_vec()), &mut data);
            write(&operation("f", Vec::new()), &mut data);
            write(&operation("Q", Vec::new()), &mut data);
        }
    }
    let unused = rewritten.unused();
    let properties = rewritten.unused_properties();
    if !rewritten.added.is_empty() || !unused.is_empty() || !properties.is_empty() {
        let resources = with_objects(reader, &resources, rewritten.added, &unused, &properties)?;
        entries.insert(b"Resources".to_vec(), PdfObject::Dictionary(resources));
    }
    let stream = add_stream(reader, Dictionary::new(), &data);
    entries.insert(b"Contents".to_vec(), PdfObject::Reference(stream));
    if annotations {
        result.annotations = remove_annotations(reader, &mut entries, &areas);
    }
    if result != Redaction::default() {
        // A thumbnail is a picture of the page as it was, and an
        // application's private data may hold a copy of its content.
        entries.remove(b"Thumb".as_slice());
        entries.remove(b"PieceInfo".as_slice());
    }
    reader.set_object(page.number, PdfObject::Dictionary(entries), None);
    Ok((result, released))
}

/// The most structure elements read when taking a page's text out of the
/// structure tree.
const MAX_STRUCTURE_ELEMENTS: usize = 1_000_000;
/// How deep the structure tree is followed.
const MAX_STRUCTURE_DEPTH: usize = 64;

/// Take out of the document's structure tree the text it gives for the
/// content of a page: the replacement text, description, and expansion of
/// each structure element that belongs to the page.
///
/// A tagged PDF describes its content a second time, for screen readers,
/// and that description would still say what a redaction removed. The
/// tree does not say where on the page an element lies, so every element
/// of the page loses its text, not only those under the areas.
pub(super) fn scrub_structure(reader: &mut Reader, trailer: &Dictionary, page: ObjectReference) {
    let Some(catalog) = entry(trailer, "Root") else {
        return;
    };
    let Ok(PdfObject::Dictionary(catalog)) = reader.resolve(catalog) else {
        return;
    };
    let Some(root) = entry(&catalog, "StructTreeRoot").cloned() else {
        return;
    };
    let mut seen: BTreeSet<u32> = BTreeSet::new();
    let mut pending: Vec<(PdfObject, Option<u32>, usize)> = vec![(root, None, 0)];
    let mut read = 0;
    while let Some((node, inherited, depth)) = pending.pop() {
        read += 1;
        if read > MAX_STRUCTURE_ELEMENTS {
            return;
        }
        let number = match &node {
            PdfObject::Reference(reference) => {
                if !seen.insert(reference.number) {
                    continue;
                }
                Some(reference.number)
            }
            _ => None,
        };
        let Ok(PdfObject::Dictionary(mut element)) = reader.resolve(&node) else {
            continue;
        };
        let own = match entry(&element, "Pg") {
            Some(PdfObject::Reference(own)) => Some(own.number),
            _ => inherited,
        };
        let kids = match reader.resolve_entry(&element, "K") {
            Ok(PdfObject::Array(kids)) => kids,
            Ok(PdfObject::Null) | Err(_) => Vec::new(),
            Ok(_) => entry(&element, "K").cloned().into_iter().collect(),
        };
        // Content may also be named with a page of its own.
        let names_page = kids.iter().any(|kid| {
            matches!(kid, PdfObject::Dictionary(kid)
                if matches!(entry(kid, "Pg"), Some(PdfObject::Reference(own)) if own.number == page.number))
        });
        if own == Some(page.number) || names_page {
            let mut changed = false;
            for key in TEXT_PROPERTIES {
                changed |= element.remove(key).is_some();
            }
            if let (true, Some(number)) = (changed, number) {
                reader.set_object(number, PdfObject::Dictionary(element), None);
            }
        }
        if depth < MAX_STRUCTURE_DEPTH {
            for kid in kids {
                if matches!(kid, PdfObject::Reference(_) | PdfObject::Dictionary(_)) {
                    pending.push((kid, own, depth + 1));
                }
            }
        }
    }
}

/// How far up a form field's ancestors its value is looked for.
const MAX_FIELD_DEPTH: usize = 32;

/// Take off a page each annotation whose rectangle reaches into an area,
/// and each popup of one, and return how many went.
///
/// An annotation is drawn over the page's content, so painting an area
/// does not hide it, and its text, appearance, and form field value say
/// what lies there. Other objects may still refer to it, such as the form
/// field list or a reply, so the annotation is emptied where it is stored
/// as well: a form field keeps its name and type and loses its value, and
/// any other annotation becomes null.
fn remove_annotations(reader: &mut Reader, page: &mut Dictionary, areas: &[Bounds]) -> usize {
    let Ok(PdfObject::Array(annotations)) = reader.resolve_entry(page, "Annots") else {
        return 0;
    };
    let dictionaries: Vec<Option<Dictionary>> = annotations
        .iter()
        .map(|annotation| match reader.resolve(annotation) {
            Ok(PdfObject::Dictionary(dictionary)) => Some(dictionary),
            _ => None,
        })
        .collect();
    let subtype = |dictionary: &Dictionary| {
        entry(dictionary, "Subtype")
            .and_then(PdfObject::as_name)
            .map(<[u8]>::to_vec)
    };
    let mut gone = vec![false; annotations.len()];
    let mut numbers: BTreeSet<u32> = BTreeSet::new();
    for (index, dictionary) in dictionaries.iter().enumerate() {
        let Some(dictionary) = dictionary else {
            continue;
        };
        // A popup shows its parent's text and goes with its parent.
        if subtype(dictionary).as_deref() == Some(b"Popup") {
            continue;
        }
        let Ok(PdfObject::Array(rectangle)) = reader.resolve_entry(dictionary, "Rect") else {
            continue;
        };
        let rectangle: Vec<f64> = rectangle.iter().filter_map(PdfObject::as_number).collect();
        let [a, b, c, d] = rectangle[..] else {
            continue;
        };
        let (left, bottom, right, top) = (a.min(c), b.min(d), a.max(c), b.max(d));
        let reaches = areas
            .iter()
            .any(|area| left < area[2] && right > area[0] && bottom < area[3] && top > area[1]);
        if reaches {
            gone[index] = true;
            if let PdfObject::Reference(reference) = &annotations[index] {
                numbers.insert(reference.number);
            }
        }
    }
    for (index, dictionary) in dictionaries.iter().enumerate() {
        if let Some(dictionary) = dictionary
            && subtype(dictionary).as_deref() == Some(b"Popup")
            && let Some(PdfObject::Reference(parent)) = entry(dictionary, "Parent")
            && numbers.contains(&parent.number)
        {
            gone[index] = true;
        }
    }
    let removed = gone.iter().filter(|&&gone| gone).count();
    if removed == 0 {
        return 0;
    }
    let mut kept = Vec::new();
    for (index, annotation) in annotations.into_iter().enumerate() {
        if !gone[index] {
            kept.push(annotation);
            continue;
        }
        let (PdfObject::Reference(reference), Some(dictionary)) =
            (&annotation, &dictionaries[index])
        else {
            continue;
        };
        let is_field = subtype(dictionary).as_deref() == Some(b"Widget")
            || entry(dictionary, "FT").is_some()
            || entry(dictionary, "T").is_some();
        if !is_field {
            reader.set_object(reference.number, PdfObject::Null, None);
            continue;
        }
        let mut field = Dictionary::new();
        for key in ["T", "FT", "Ff", "Parent", "Kids"] {
            if let Some(value) = entry(dictionary, key) {
                field.insert(key.as_bytes().to_vec(), value.clone());
            }
        }
        reader.set_object(reference.number, PdfObject::Dictionary(field), None);
        // A field's value may be kept by an ancestor that its widgets
        // share.
        let mut parent = entry(dictionary, "Parent").cloned();
        for _ in 0..MAX_FIELD_DEPTH {
            let Some(PdfObject::Reference(reference)) = parent else {
                break;
            };
            let Ok(PdfObject::Dictionary(mut node)) =
                reader.resolve(&PdfObject::Reference(reference))
            else {
                break;
            };
            parent = entry(&node, "Parent").cloned();
            let mut changed = false;
            for key in ["V", "DV", "RV"] {
                changed |= node.remove(key.as_bytes()).is_some();
            }
            if changed {
                reader.set_object(reference.number, PdfObject::Dictionary(node), None);
            }
        }
    }
    if kept.is_empty() {
        page.remove(b"Annots".as_slice());
    } else {
        page.insert(b"Annots".to_vec(), PdfObject::Array(kept));
    }
    removed
}

/// The most forms without resources of their own that a search for what a
/// document draws goes into.
const MAX_SHARED_FORMS: usize = 10_000;

/// Which XObjects a document still draws, found by reading the content of
/// its pages and of the forms, tiling patterns, and annotation appearances
/// they use.
///
/// Resources are often shared: a page's resource dictionary, or the one
/// its page tree node gives every page, can name an image that only one
/// page draws. Taking the name out of a redacted page's own copy then
/// leaves the image reachable through the shared dictionary, and saving
/// would keep it. So the object itself is emptied once nothing draws it.
pub(super) struct Usage {
    /// The object numbers of the XObjects drawn.
    drawn: BTreeSet<u32>,
    /// The streams with resources of their own already read.
    seen: BTreeSet<u32>,
    shared_forms: usize,
    /// Whether everything could be read; when not, nothing is known to be
    /// unused.
    complete: bool,
}

impl Usage {
    pub(super) fn new() -> Self {
        Self {
            drawn: BTreeSet::new(),
            seen: BTreeSet::new(),
            shared_forms: 0,
            complete: true,
        }
    }

    /// Note that some page could not be read.
    pub(super) fn unreadable(&mut self) {
        self.complete = false;
    }

    /// Read what a page with the given content draws.
    pub(super) fn page(&mut self, reader: &mut Reader, page: ObjectReference, content: &[u8]) {
        let Ok(resources) = page_resources(reader, page) else {
            self.complete = false;
            return;
        };
        self.content(reader, &resources, content, 0);
        let Ok(PdfObject::Dictionary(page)) = reader.resolve(&PdfObject::Reference(page)) else {
            self.complete = false;
            return;
        };
        let Ok(annotations) = reader.resolve_entry(&page, "Annots") else {
            self.complete = false;
            return;
        };
        let PdfObject::Array(annotations) = annotations else {
            return;
        };
        for annotation in &annotations {
            let Ok(annotation) = reader.resolve(annotation) else {
                self.complete = false;
                continue;
            };
            let Some(annotation) = annotation.as_dictionary() else {
                continue;
            };
            let Ok(PdfObject::Dictionary(appearances)) = reader.resolve_entry(annotation, "AP")
            else {
                continue;
            };
            // Each appearance is a stream, or a dictionary of streams by
            // state.
            for appearance in appearances.values() {
                let mut streams = Vec::new();
                match appearance {
                    PdfObject::Reference(_) => streams.push(appearance.clone()),
                    PdfObject::Dictionary(states) => streams.extend(states.values().cloned()),
                    _ => {}
                }
                if let PdfObject::Reference(reference) = appearance
                    && let Ok(PdfObject::Dictionary(states)) = reader.resolve(appearance)
                    && reader.stream(reference.number).ok().flatten().is_none()
                {
                    streams = states.values().cloned().collect();
                }
                for stream in streams {
                    if let PdfObject::Reference(stream) = stream {
                        self.stream(reader, stream.number, &Dictionary::new(), 0);
                    }
                }
            }
        }
    }

    /// Read a form, pattern, or appearance stream, whose names are looked
    /// up in its own resources, or in `inherited` when it has none.
    fn stream(&mut self, reader: &mut Reader, number: u32, inherited: &Dictionary, depth: usize) {
        let reference = PdfObject::Reference(ObjectReference {
            number,
            generation: 0,
        });
        let Ok(PdfObject::Dictionary(dictionary)) = reader.resolve(&reference) else {
            self.complete = false;
            return;
        };
        let resources = match reader.resolve_entry(&dictionary, "Resources") {
            Ok(PdfObject::Dictionary(own)) => {
                if !self.seen.insert(number) {
                    return;
                }
                own
            }
            Ok(_) => {
                // What such a stream draws depends on who draws it, so it
                // is read each time, up to a limit.
                self.shared_forms += 1;
                if self.shared_forms > MAX_SHARED_FORMS {
                    self.complete = false;
                    return;
                }
                inherited.clone()
            }
            Err(_) => {
                self.complete = false;
                return;
            }
        };
        if depth >= MAX_FORM_DEPTH {
            self.complete = false;
            return;
        }
        match reader.stream(number) {
            Ok(Some(content)) => self.content(reader, &resources, &content, depth + 1),
            Ok(None) => {}
            Err(_) => self.complete = false,
        }
    }

    /// Read what content draws with the given resources.
    fn content(
        &mut self,
        reader: &mut Reader,
        resources: &Dictionary,
        content: &[u8],
        depth: usize,
    ) {
        // Tiling patterns draw with content of their own, and are taken as
        // used whenever the resources name them.
        match reader.resolve_entry(resources, "Pattern") {
            Ok(PdfObject::Dictionary(patterns)) => {
                for pattern in patterns.values() {
                    if let PdfObject::Reference(pattern) = pattern
                        && matches!(reader.stream(pattern.number), Ok(Some(_)))
                    {
                        self.stream(reader, pattern.number, resources, depth);
                    }
                }
            }
            Ok(_) => {}
            Err(_) => self.complete = false,
        }
        // A Type 3 font draws its glyphs with content too; whatever its
        // resources name is taken as drawn.
        match reader.resolve_entry(resources, "Font") {
            Ok(PdfObject::Dictionary(fonts)) => {
                for font in fonts.values() {
                    let Ok(PdfObject::Dictionary(font)) = reader.resolve(font) else {
                        continue;
                    };
                    if entry(&font, "Subtype").and_then(PdfObject::as_name) != Some(b"Type3") {
                        continue;
                    }
                    let own = match reader.resolve_entry(&font, "Resources") {
                        Ok(PdfObject::Dictionary(own)) => own,
                        _ => resources.clone(),
                    };
                    if let Ok(PdfObject::Dictionary(objects)) =
                        reader.resolve_entry(&own, "XObject")
                    {
                        for object in objects.values() {
                            if let PdfObject::Reference(object) = object {
                                self.drawn.insert(object.number);
                            }
                        }
                    }
                }
            }
            Ok(_) => {}
            Err(_) => self.complete = false,
        }
        let objects = match reader.resolve_entry(resources, "XObject") {
            Ok(PdfObject::Dictionary(objects)) => objects,
            Ok(_) => Dictionary::new(),
            Err(_) => {
                self.complete = false;
                return;
            }
        };
        let Ok(operations) = parse_content(content) else {
            self.complete = false;
            return;
        };
        for operation in &operations {
            if operation.operator != b"Do" {
                continue;
            }
            let Some(name) = operation.operands.first().and_then(PdfObject::as_name) else {
                continue;
            };
            let Some(PdfObject::Reference(reference)) = objects.get(name) else {
                continue;
            };
            self.drawn.insert(reference.number);
            let Ok(PdfObject::Dictionary(dictionary)) =
                reader.resolve(&PdfObject::Reference(*reference))
            else {
                self.complete = false;
                continue;
            };
            if entry(&dictionary, "Subtype").and_then(PdfObject::as_name) == Some(b"Form") {
                self.stream(reader, reference.number, resources, depth);
            }
        }
    }

    /// Empty each released object that nothing draws any more, so that no
    /// resource dictionary that still names it keeps its data in the file.
    /// Returns how many are still used and stay as they were.
    pub(super) fn release(&self, reader: &mut Reader, released: &BTreeSet<u32>) -> usize {
        let mut still_used = 0;
        for &number in released {
            if !self.complete || self.drawn.contains(&number) {
                still_used += 1;
                continue;
            }
            let reference = PdfObject::Reference(ObjectReference {
                number,
                generation: 0,
            });
            let subtype = match reader.resolve(&reference) {
                Ok(PdfObject::Dictionary(dictionary)) => entry(&dictionary, "Subtype")
                    .and_then(PdfObject::as_name)
                    .map(<[u8]>::to_vec),
                _ => None,
            };
            let name = |text: &str| PdfObject::Name(text.as_bytes().to_vec());
            let mut dictionary = Dictionary::new();
            dictionary.insert(b"Type".to_vec(), name("XObject"));
            dictionary.insert(b"Filter".to_vec(), name("FlateDecode"));
            let data: &[u8] = if subtype.as_deref() == Some(b"Form") {
                // A form that draws nothing.
                dictionary.insert(b"Subtype".to_vec(), name("Form"));
                let corners = vec![PdfObject::Integer(0); 4];
                dictionary.insert(b"BBox".to_vec(), PdfObject::Array(corners));
                b""
            } else {
                // One white pixel.
                dictionary.insert(b"Subtype".to_vec(), name("Image"));
                dictionary.insert(b"Width".to_vec(), PdfObject::Integer(1));
                dictionary.insert(b"Height".to_vec(), PdfObject::Integer(1));
                dictionary.insert(b"ColorSpace".to_vec(), name("DeviceGray"));
                dictionary.insert(b"BitsPerComponent".to_vec(), PdfObject::Integer(8));
                &[255]
            };
            let data = crate::filter::deflate_zlib(data);
            reader.set_object(number, PdfObject::Dictionary(dictionary), Some(data));
        }
        still_used
    }
}

impl Redactor<'_> {
    /// Write one content stream again without what lies inside the areas.
    /// `start` maps the stream's user space to page space.
    fn rewrite(
        &mut self,
        resources: &Dictionary,
        content: &[u8],
        start: Matrix,
        depth: usize,
    ) -> Result<Rewritten, DocumentError> {
        let operations = parse_content(content).map_err(DocumentError::Syntax)?;
        let mut fonts = Fonts::new(self.reader, resources, false, None)?;
        let objects = match self.reader.resolve_entry(resources, "XObject")? {
            PdfObject::Dictionary(objects) => objects,
            _ => Dictionary::new(),
        };
        let mut rewritten = Rewritten::default();
        let mut state = Graphics {
            ctm: start,
            text: TextState::new(),
            line_width: 1.0,
            fill: [0.0; 3],
        };
        let mut saved: Vec<Graphics> = Vec::new();
        let mut object = TextObject::new();
        // A path is held until the operator that paints it, which decides
        // whether it stays. It is held as subpaths, each with its bounds.
        let mut path: Vec<(Vec<&Operation>, Option<Bounds>)> = Vec::new();
        let mut path_bounds: Option<Bounds> = None;
        let mut clip: Option<&Operation> = None;
        let property_lists = match self.reader.resolve_entry(resources, "Properties")? {
            PdfObject::Dictionary(lists) => lists,
            _ => Dictionary::new(),
        };
        let mut marks: Vec<Mark> = Vec::new();

        for operation in &operations {
            let operator = operation.operator.as_slice();
            let operands = &operation.operands;
            let numbers: Vec<f64> = operands.iter().filter_map(PdfObject::as_number).collect();
            match operator {
                b"m" | b"l" | b"c" | b"v" | b"y" | b"re" | b"h" => {
                    let points: Vec<(f64, f64)> = match (operator, numbers.as_slice()) {
                        (b"re", &[x, y, width, height]) => vec![
                            (x, y),
                            (x + width, y),
                            (x, y + height),
                            (x + width, y + height),
                        ],
                        (b"re", _) => Vec::new(),
                        _ => numbers
                            .as_chunks::<2>()
                            .0
                            .iter()
                            .map(|&[x, y]| (x, y))
                            .collect(),
                    };
                    // `m` and `re` begin a subpath; anything else adds to
                    // the last one.
                    if matches!(operator, b"m" | b"re") || path.is_empty() {
                        path.push((Vec::new(), None));
                    }
                    let grow = |bounds: Option<Bounds>, x: f64, y: f64| {
                        Some(match bounds {
                            None => [x, y, x, y],
                            Some([left, bottom, right, top]) => {
                                [left.min(x), bottom.min(y), right.max(x), top.max(y)]
                            }
                        })
                    };
                    let last = path.len() - 1;
                    for (x, y) in points {
                        let (x, y) = apply(&state.ctm, x, y);
                        path_bounds = grow(path_bounds, x, y);
                        path[last].1 = grow(path[last].1, x, y);
                    }
                    path[last].0.push(operation);
                    continue;
                }
                b"W" | b"W*" => {
                    clip = Some(operation);
                    continue;
                }
                b"S" | b"s" | b"f" | b"F" | b"f*" | b"B" | b"B*" | b"b" | b"b*" | b"n" => {
                    let stroked = matches!(operator, b"S" | b"s" | b"B" | b"B*" | b"b" | b"b*");
                    let grow = if stroked {
                        state.line_width.abs() / 2.0 * scale(&state.ctm)
                    } else {
                        0.0
                    };
                    let covered = operator != b"n"
                        && path_bounds.is_some_and(|[left, bottom, right, top]| {
                            self.covers([left - grow, bottom - grow, right + grow, top + grow])
                        });
                    // A subpath wholly inside an area goes even when the
                    // rest of its path stays, as the outlines of letters
                    // drawn as one path do. What it paints, or leaves
                    // unpainted as a hole, lies inside the area. A path
                    // that clips keeps all of its subpaths.
                    let inside: Vec<bool> = path
                        .iter()
                        .map(|(_, bounds)| {
                            operator != b"n"
                                && clip.is_none()
                                && bounds.is_some_and(|[left, bottom, right, top]| {
                                    self.covers([
                                        left - grow,
                                        bottom - grow,
                                        right + grow,
                                        top + grow,
                                    ])
                                })
                        })
                        .collect();
                    let covered =
                        covered || (!inside.is_empty() && inside.iter().all(|&gone| gone));
                    let out = &mut rewritten.content;
                    let subpaths = path.iter().map(|(operations, _)| operations);
                    if covered {
                        // A path that also clips keeps its clip.
                        self.result.graphics += 1;
                        if let Some(clip) = clip {
                            subpaths
                                .flatten()
                                .for_each(|operation| write(operation, out));
                            write(clip, out);
                            write(&self::operation("n", Vec::new()), out);
                        }
                    } else {
                        if inside.contains(&true) {
                            self.result.graphics += 1;
                        }
                        subpaths
                            .zip(&inside)
                            .filter(|(_, gone)| !**gone)
                            .flat_map(|(operations, _)| operations)
                            .for_each(|operation| write(operation, out));
                        clip.iter().for_each(|operation| write(operation, out));
                        write(operation, out);
                    }
                    path.clear();
                    path_bounds = None;
                    clip = None;
                    continue;
                }
                _ => {}
            }
            // Any other operator ends a path that was never painted, which
            // stays as it was.
            let unpainted = path.drain(..).flat_map(|(operations, _)| operations);
            for operation in unpainted.chain(clip.take()) {
                write(operation, &mut rewritten.content);
            }
            path_bounds = None;

            // Each glyph a text operator shows: its code's length, its
            // width, and whether its middle lies inside an area.
            let mut shown: Vec<(usize, f64, bool)> = Vec::new();
            let (ctm, areas) = (state.ctm, &self.areas);
            let mut emit = |glyph: ShownGlyph<'_>| {
                let width = glyph.font.width(glyph.code);
                // The middle of the box text extraction gives a glyph.
                let (x, y) = apply(&glyph.start, width / 2.0, 0.3);
                let (x, y) = apply(&ctm, x, y);
                let inside = areas.iter().any(|area| contains(area, x, y));
                shown.push((glyph.code.len(), width, inside));
            };
            let text = &mut state.text;
            if text_operation(
                self.reader,
                &mut fonts,
                text,
                &mut object,
                operation,
                &mut emit,
            ) {
                let removed = shown.iter().filter(|glyph| glyph.2).count();
                match shown_again(operation, &shown, &state.text) {
                    Some(again) if removed > 0 => {
                        rewritten.content.extend(again);
                        self.result.glyphs += removed;
                    }
                    _ => write(operation, &mut rewritten.content),
                }
                continue;
            }

            match operator {
                b"q" => saved.push(state.clone()),
                b"Q" => match saved.pop() {
                    Some(previous) => state = previous,
                    // A `Q` without its `q` would undo the page's enclosing
                    // `q`; it is left out.
                    None => continue,
                },
                b"cm" => {
                    if let Ok(matrix) = <Matrix>::try_from(numbers.as_slice()) {
                        state.ctm = multiply(&matrix, &state.ctm);
                    }
                }
                b"w" => state.line_width = numbers.first().copied().unwrap_or(1.0),
                b"g" | b"rg" | b"k" | b"sc" | b"scn" if numbers.len() == operands.len() => {
                    let level = |value: f64| value.clamp(0.0, 1.0);
                    state.fill = match numbers[..] {
                        [gray] => [level(gray); 3],
                        [red, green, blue] => [red, green, blue].map(level),
                        [cyan, magenta, yellow, black] => [cyan, magenta, yellow]
                            .map(|ink| (1.0 - level(ink)) * (1.0 - level(black))),
                        _ => state.fill,
                    };
                }
                b"cs" => state.fill = [0.0; 3],
                b"Do" => {
                    if let Some(name) = operands.first().and_then(PdfObject::as_name) {
                        self.draw(name, &objects, resources, &state, depth, &mut rewritten)?;
                        continue;
                    }
                }
                b"BMC" => marks.push(Mark {
                    operator: None,
                    tag: None,
                    name: None,
                    properties: None,
                    before: self.result,
                }),
                b"BDC" => {
                    // The properties are a dictionary, or the name of one
                    // in the resources.
                    let (name, properties) = match operands.get(1) {
                        Some(PdfObject::Dictionary(properties)) => (None, Some(properties.clone())),
                        Some(PdfObject::Name(name)) => {
                            let list = property_lists.get(name.as_slice());
                            let list = list.map(|list| self.reader.resolve(list)).transpose()?;
                            let properties = match list {
                                Some(PdfObject::Dictionary(properties)) => Some(properties),
                                _ => None,
                            };
                            (Some(name.clone()), properties)
                        }
                        _ => (None, None),
                    };
                    let holds_text = |properties: &Dictionary| {
                        TEXT_PROPERTIES
                            .iter()
                            .any(|key| properties.contains_key(*key))
                    };
                    let start = rewritten.content.len();
                    write(operation, &mut rewritten.content);
                    marks.push(Mark {
                        operator: Some((start, rewritten.content.len() - start)),
                        tag: operands.first().cloned(),
                        name,
                        properties: properties.filter(holds_text),
                        before: self.result,
                    });
                    continue;
                }
                b"EMC" => {
                    if let Some(mark) = marks.pop() {
                        self.unmark(mark, &mut rewritten);
                    }
                }
                b"BI" => {
                    let bounds = transform(&state.ctm, [0.0, 0.0, 1.0, 1.0]);
                    if self.covers(bounds) {
                        self.result.images += 1;
                        continue;
                    }
                    if self.overlaps(bounds) {
                        self.result.kept_images += 1;
                    }
                }
                _ => {}
            }
            write(operation, &mut rewritten.content);
        }
        let unpainted = path.drain(..).flat_map(|(operations, _)| operations);
        for operation in unpainted.chain(clip) {
            write(operation, &mut rewritten.content);
        }
        // A section the stream never ends is treated as ending with it.
        while let Some(mark) = marks.pop() {
            self.unmark(mark, &mut rewritten);
        }
        // Close what the stream left open.
        for _ in &saved {
            write(&self::operation("Q", Vec::new()), &mut rewritten.content);
        }
        Ok(rewritten)
    }

    /// End a marked-content section: when something inside it was removed,
    /// write its `BDC` operator again without the text its property list
    /// gives for the content, which would repeat what was removed.
    fn unmark(&self, mark: Mark, rewritten: &mut Rewritten) {
        let Some((start, length)) = mark.operator else {
            return;
        };
        let (Some(mut properties), true) = (mark.properties, self.result != mark.before) else {
            if let Some(name) = mark.name {
                rewritten.properties_used.insert(name);
            }
            return;
        };
        for key in TEXT_PROPERTIES {
            properties.remove(key);
        }
        if let Some(name) = mark.name {
            rewritten.properties_touched.insert(name);
        }
        let tag = mark
            .tag
            .unwrap_or_else(|| PdfObject::Name(b"Span".to_vec()));
        let mut again = Vec::new();
        let operands = vec![tag, PdfObject::Dictionary(properties)];
        write(&operation("BDC", operands), &mut again);
        rewritten.content.splice(start..start + length, again);
    }

    /// Write a `Do` operator for the XObject `name` again: an image or form
    /// inside an area is left out, and one partly inside is replaced by a
    /// redacted copy.
    fn draw(
        &mut self,
        name: &[u8],
        objects: &Dictionary,
        resources: &Dictionary,
        state: &Graphics,
        depth: usize,
        rewritten: &mut Rewritten,
    ) -> Result<(), DocumentError> {
        let keep = |rewritten: &mut Rewritten| {
            let original = operation("Do", vec![PdfObject::Name(name.to_vec())]);
            write(&original, &mut rewritten.content);
            rewritten.used.insert(name.to_vec());
        };
        let Some(PdfObject::Reference(reference)) = objects.get(name) else {
            keep(rewritten);
            return Ok(());
        };
        let PdfObject::Dictionary(dictionary) =
            self.reader.resolve(&PdfObject::Reference(*reference))?
        else {
            keep(rewritten);
            return Ok(());
        };
        let subtype = entry(&dictionary, "Subtype").and_then(PdfObject::as_name);
        if subtype == Some(b"Form") && entry(&dictionary, "Resources").is_none() {
            rewritten.shared = true;
        }
        let replacement = match subtype {
            Some(b"Image") => {
                let bounds = transform(&state.ctm, [0.0, 0.0, 1.0, 1.0]);
                if self.covers(bounds) {
                    self.result.images += 1;
                    rewritten.touched.insert(name.to_vec());
                    self.released.insert(reference.number);
                    return Ok(());
                }
                if !self.overlaps(bounds) {
                    None
                } else {
                    let blanked = self.blank(reference.number, resources, state)?;
                    match blanked {
                        Some(_) => self.result.images += 1,
                        None => self.result.kept_images += 1,
                    }
                    blanked
                }
            }
            Some(b"Form")
                if depth < MAX_FORM_DEPTH && (depth == 0 || self.forms < MAX_REWRITTEN_FORMS) =>
            {
                self.forms += usize::from(depth > 0);
                let mut matrix = IDENTITY;
                if let PdfObject::Array(values) =
                    self.reader.resolve_entry(&dictionary, "Matrix")?
                    && let Ok(values) = <Matrix>::try_from(
                        values
                            .iter()
                            .filter_map(PdfObject::as_number)
                            .collect::<Vec<_>>()
                            .as_slice(),
                    )
                {
                    matrix = values;
                }
                let ctm = multiply(&matrix, &state.ctm);
                let bounds = match self.reader.resolve_entry(&dictionary, "BBox")? {
                    PdfObject::Array(values) => {
                        let values: Vec<f64> =
                            values.iter().filter_map(PdfObject::as_number).collect();
                        match values[..] {
                            [a, b, c, d] => {
                                Some(transform(&ctm, [a.min(c), b.min(d), a.max(c), b.max(d)]))
                            }
                            _ => None,
                        }
                    }
                    _ => None,
                };
                if bounds.is_some_and(|bounds| self.covers(bounds)) {
                    self.result.graphics += 1;
                    rewritten.touched.insert(name.to_vec());
                    self.released.insert(reference.number);
                    return Ok(());
                }
                if bounds.is_some_and(|bounds| !self.overlaps(bounds)) {
                    None
                } else {
                    self.form(*reference, &dictionary, resources, ctm, depth)?
                }
            }
            Some(b"Form") => {
                self.result.kept_forms += 1;
                None
            }
            _ => None,
        };
        match replacement {
            Some(replacement) => {
                let fresh = fresh_name(objects, &rewritten.added);
                let call = operation("Do", vec![PdfObject::Name(fresh.clone())]);
                write(&call, &mut rewritten.content);
                rewritten.touched.insert(name.to_vec());
                self.released.insert(reference.number);
                rewritten.used.insert(fresh.clone());
                rewritten.added.push((fresh, replacement));
            }
            None => keep(rewritten),
        }
        Ok(())
    }

    /// A redacted copy of a form XObject that `ctm` places on the page, or
    /// `None` when redaction removes nothing from it.
    fn form(
        &mut self,
        reference: ObjectReference,
        dictionary: &Dictionary,
        resources: &Dictionary,
        ctm: Matrix,
        depth: usize,
    ) -> Result<Option<ObjectReference>, DocumentError> {
        let Some(content) = self.reader.stream(reference.number)? else {
            return Ok(None);
        };
        // A form without resources of its own uses those of its parent.
        let own = match self.reader.resolve_entry(dictionary, "Resources")? {
            PdfObject::Dictionary(own) => own,
            _ => resources.clone(),
        };
        let before = self.result;
        let rewritten = self.rewrite(&own, &content, ctm, depth + 1)?;
        if self.result == before {
            return Ok(None);
        }
        self.result.graphics += 1;
        let mut copy = dictionary.clone();
        for key in ["Length", "Filter", "DecodeParms", "DL"] {
            copy.remove(key.as_bytes());
        }
        let unused = rewritten.unused();
        let properties = rewritten.unused_properties();
        let own = with_objects(self.reader, &own, rewritten.added, &unused, &properties)?;
        copy.insert(b"Resources".to_vec(), PdfObject::Dictionary(own));
        Ok(Some(add_stream(self.reader, copy, &rewritten.content)))
    }

    /// A copy of an image whose pixels inside the areas are white, stored
    /// as 8-bit RGB with a soft mask for any transparency. `None` when the
    /// image cannot be decoded.
    fn blank(
        &mut self,
        number: u32,
        resources: &Dictionary,
        state: &Graphics,
    ) -> Result<Option<ObjectReference>, DocumentError> {
        let Some(mut picture) = image::load(self.reader, number, resources, state.fill, 0, None)?
        else {
            return Ok(None);
        };
        let (width, height) = (picture.width, picture.height);
        // Image space is the unit square, with the first row at its top.
        for (index, pixel) in picture.rgba.as_chunks_mut::<4>().0.iter_mut().enumerate() {
            let (row, column) = (index / width, index % width);
            let across = (column as f64 + 0.5) / width as f64;
            let up = 1.0 - (row as f64 + 0.5) / height as f64;
            let (x, y) = apply(&state.ctm, across, up);
            if self.areas.iter().any(|area| contains(area, x, y)) {
                *pixel = [255; 4];
            }
        }
        let pixels = picture.rgba.as_chunks::<4>().0;
        let color: Vec<u8> = pixels
            .iter()
            .flat_map(|pixel| [pixel[0], pixel[1], pixel[2]])
            .collect();
        let alpha: Vec<u8> = pixels.iter().map(|pixel| pixel[3]).collect();
        let image = |space: &str| {
            let mut dictionary = Dictionary::new();
            let name = |text: &str| PdfObject::Name(text.as_bytes().to_vec());
            let size = |value: usize| PdfObject::Integer(i64::try_from(value).unwrap_or(0));
            dictionary.insert(b"Type".to_vec(), name("XObject"));
            dictionary.insert(b"Subtype".to_vec(), name("Image"));
            dictionary.insert(b"Width".to_vec(), size(width));
            dictionary.insert(b"Height".to_vec(), size(height));
            dictionary.insert(b"ColorSpace".to_vec(), name(space));
            dictionary.insert(b"BitsPerComponent".to_vec(), PdfObject::Integer(8));
            dictionary
        };
        let mut dictionary = image("DeviceRGB");
        if alpha.iter().any(|&value| value != 255) {
            let mask = add_stream(self.reader, image("DeviceGray"), &alpha);
            dictionary.insert(b"SMask".to_vec(), PdfObject::Reference(mask));
        }
        Ok(Some(add_stream(self.reader, dictionary, &color)))
    }

    /// Whether one area holds all of a rectangle.
    fn covers(&self, [left, bottom, right, top]: Bounds) -> bool {
        self.areas
            .iter()
            .any(|area| area[0] <= left && right <= area[2] && area[1] <= bottom && top <= area[3])
    }

    /// Whether a rectangle and an area share some of their insides.
    fn overlaps(&self, [left, bottom, right, top]: Bounds) -> bool {
        self.areas
            .iter()
            .any(|area| left < area[2] && right > area[0] && bottom < area[3] && top > area[1])
    }
}

/// Write a text-showing operator again as `TJ` without the glyphs that
/// `shown` marks, each replaced by a position adjustment of its advance so
/// that the glyphs after it stay where they were. Returns `None` when the
/// operator's strings do not match the glyphs shown.
fn shown_again(
    operation: &Operation,
    shown: &[(usize, f64, bool)],
    text: &TextState,
) -> Option<Vec<u8>> {
    let operands = &operation.operands;
    let parts = match operands.last()? {
        PdfObject::String(bytes) => vec![PdfObject::String(bytes.clone())],
        PdfObject::Array(parts) => parts.clone(),
        _ => return None,
    };
    let mut glyphs = shown.iter();
    let mut array: Vec<PdfObject> = Vec::new();
    let mut run: Vec<u8> = Vec::new();
    // Adjustments in a row are added together.
    let adjust = |array: &mut Vec<PdfObject>, run: &mut Vec<u8>, value: f64| {
        if !run.is_empty() {
            array.push(PdfObject::String(std::mem::take(run)));
        }
        match array.last_mut() {
            Some(last @ (PdfObject::Real(_) | PdfObject::Integer(_))) => {
                *last = PdfObject::Real(last.as_number().unwrap_or(0.0) + value);
            }
            _ => array.push(PdfObject::Real(value)),
        }
    };
    for part in &parts {
        let PdfObject::String(bytes) = part else {
            if let Some(value) = part.as_number() {
                adjust(&mut array, &mut run, value);
            }
            continue;
        };
        let mut rest = bytes.as_slice();
        while !rest.is_empty() {
            let &(length, width, inside) = glyphs.next()?;
            let (code, tail) = rest.split_at(length.clamp(1, rest.len()));
            rest = tail;
            if !inside {
                run.extend(code);
                continue;
            }
            let mut advance = width * text.size + text.character_spacing;
            if code == b" " {
                advance += text.word_spacing;
            }
            // An adjustment moves by a thousandth of the font size.
            if text.size != 0.0 {
                adjust(&mut array, &mut run, -advance * 1000.0 / text.size);
            }
        }
    }
    if glyphs.next().is_some() {
        return None;
    }
    if !run.is_empty() {
        array.push(PdfObject::String(run));
    }
    let mut out = Vec::new();
    match operation.operator.as_slice() {
        b"'" => write(&self::operation("T*", Vec::new()), &mut out),
        // The double quote sets the word and character spacing first.
        [0x22] => {
            let [word, character] = [operands.first()?, operands.get(1)?];
            write(&self::operation("Tw", vec![word.clone()]), &mut out);
            write(&self::operation("Tc", vec![character.clone()]), &mut out);
            write(&self::operation("T*", Vec::new()), &mut out);
        }
        _ => {}
    }
    write(
        &self::operation("TJ", vec![PdfObject::Array(array)]),
        &mut out,
    );
    Some(out)
}

pub(super) fn operation(operator: &str, operands: Vec<PdfObject>) -> Operation {
    Operation {
        operator: operator.as_bytes().to_vec(),
        operands,
    }
}

/// Write an operation in content stream syntax, on a line of its own.
pub(super) fn write(operation: &Operation, out: &mut Vec<u8>) {
    if operation.operator == b"BI" {
        // The parser gives an inline image's data as its last operand.
        let (data, entries) = match operation.operands.split_last() {
            Some((PdfObject::String(data), entries)) => (data.as_slice(), entries),
            _ => (&[][..], operation.operands.as_slice()),
        };
        out.extend(b"BI");
        for entry in entries {
            out.push(b' ');
            write_object(entry, out);
        }
        out.extend(b" ID ");
        out.extend(data);
        out.extend(b"\nEI\n");
        return;
    }
    for operand in &operation.operands {
        write_object(operand, out);
        out.push(b' ');
    }
    out.extend(&operation.operator);
    out.push(b'\n');
}

/// Where a matrix takes a point.
fn apply(matrix: &Matrix, x: f64, y: f64) -> (f64, f64) {
    (
        x * matrix[0] + y * matrix[2] + matrix[4],
        x * matrix[1] + y * matrix[3] + matrix[5],
    )
}

/// The bounds of a rectangle that a matrix has moved.
fn transform(matrix: &Matrix, [left, bottom, right, top]: Bounds) -> Bounds {
    let corners = [(left, bottom), (right, bottom), (left, top), (right, top)];
    let corners = corners.map(|(x, y)| apply(matrix, x, y));
    let across = corners.map(|corner| corner.0);
    let up = corners.map(|corner| corner.1);
    [
        across.into_iter().fold(f64::INFINITY, f64::min),
        up.into_iter().fold(f64::INFINITY, f64::min),
        across.into_iter().fold(f64::NEG_INFINITY, f64::max),
        up.into_iter().fold(f64::NEG_INFINITY, f64::max),
    ]
}

/// The most a matrix stretches a length in any of its two directions.
fn scale(matrix: &Matrix) -> f64 {
    matrix[0].hypot(matrix[1]).max(matrix[2].hypot(matrix[3]))
}

fn contains(area: &Bounds, x: f64, y: f64) -> bool {
    (area[0]..=area[2]).contains(&x) && (area[1]..=area[3]).contains(&y)
}

/// A resource name for a new XObject that neither the resources nor the
/// names added so far use.
fn fresh_name(objects: &Dictionary, added: &[(Vec<u8>, ObjectReference)]) -> Vec<u8> {
    (1..)
        .map(|number: usize| format!("Redacted{number}").into_bytes())
        .find(|name| {
            !objects.contains_key(name.as_slice()) && added.iter().all(|(used, _)| used != name)
        })
        .unwrap_or_default()
}

/// A copy of resources whose XObject dictionary also has the names added
/// and no longer has the names unused, and whose property lists no longer
/// have the names in `properties`.
fn with_objects(
    reader: &mut Reader,
    resources: &Dictionary,
    added: Vec<(Vec<u8>, ObjectReference)>,
    unused: &[Vec<u8>],
    properties: &[Vec<u8>],
) -> Result<Dictionary, DocumentError> {
    let mut resources = resources.clone();
    if !properties.is_empty()
        && let PdfObject::Dictionary(mut lists) = reader.resolve_entry(&resources, "Properties")?
    {
        for name in properties {
            lists.remove(name.as_slice());
        }
        resources.insert(b"Properties".to_vec(), PdfObject::Dictionary(lists));
    }
    let mut objects = match reader.resolve_entry(&resources, "XObject")? {
        PdfObject::Dictionary(objects) => objects,
        _ => Dictionary::new(),
    };
    for name in unused {
        objects.remove(name.as_slice());
    }
    for (name, reference) in added {
        objects.insert(name, PdfObject::Reference(reference));
    }
    resources.insert(b"XObject".to_vec(), PdfObject::Dictionary(objects));
    Ok(resources)
}

/// Add a stream of plain data, compressed with `FlateDecode`, under a new
/// object number.
pub(super) fn add_stream(
    reader: &mut Reader,
    mut dictionary: Dictionary,
    data: &[u8],
) -> ObjectReference {
    let filter = PdfObject::Name(b"FlateDecode".to_vec());
    dictionary.insert(b"Filter".to_vec(), filter);
    let highest = reader.object_numbers().last().copied().unwrap_or(0);
    let reference = ObjectReference {
        number: highest.saturating_add(1),
        generation: 0,
    };
    let data = crate::filter::deflate_zlib(data);
    reader.set_object(
        reference.number,
        PdfObject::Dictionary(dictionary),
        Some(data),
    );
    reference
}
