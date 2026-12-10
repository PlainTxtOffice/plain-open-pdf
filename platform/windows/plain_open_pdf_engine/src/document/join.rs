//! Joining a document's pages into one tall page, for reading on screen
//! without page breaks.
//!
//! Nothing on a page is rewritten or drawn again as an image. Each page's
//! content becomes a form XObject with the page's own resources, and the
//! tall page draws those forms one under the other (ISO 32000-2 section
//! 8.10). Text therefore stays text, and can still be selected and searched.

use super::links::{Link, LinkTarget};
use super::{DocumentError, OutlineItem, Page, Rectangle, View, prune, reader};
use crate::{Dictionary, ObjectReference, PdfObject};
use std::collections::BTreeSet;

/// The longest side many readers accept for a page, in points: 200 inches,
/// the implementation limit of ISO 32000-2 Annex C at the default user unit.
pub const MAX_PAGE_SIDE: f64 = 14_400.0;

/// How [`Document::join_pages`](super::Document::join_pages) lays pages out.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct JoinOptions {
    /// Leave out the blank space above and below what each page shows, and
    /// leave out pages that show nothing. Without it every page keeps its
    /// full height, margins included.
    pub trim_blank_space: bool,
    /// The space, in points, put between trimmed pages and above the first
    /// and below the last. It is not used without `trim_blank_space`.
    pub gap: f64,
}

impl Default for JoinOptions {
    fn default() -> Self {
        Self {
            trim_blank_space: false,
            gap: 12.0,
        }
    }
}

/// What [`Document::join_pages`](super::Document::join_pages) did.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct JoinReport {
    /// How many pages the document has now. It is more than one only when
    /// one page would have been taller than [`MAX_PAGE_SIDE`].
    pub pages: usize,
    /// How many of the original pages were placed.
    pub joined: usize,
    /// How many original pages were left out because they show nothing.
    pub blank_left_out: usize,
}

/// One original page and the part of it that is kept.
struct Slice {
    /// Index of the original page.
    index: usize,
    /// The page's geometry.
    page: Page,
    /// Width of the page as displayed.
    width: f64,
    /// First and last kept row, in points down from the displayed top.
    rows: (f64, f64),
}

impl Slice {
    fn height(&self) -> f64 {
        self.rows.1 - self.rows.0
    }
}

/// Where a slice lies on a tall page.
struct Placement {
    /// Index of the original page.
    index: usize,
    /// Index of the tall page.
    tall: usize,
    /// Maps the original page's space to the tall page's.
    matrix: [f64; 6],
    /// The kept part, in the tall page's space.
    area: Rectangle,
}

impl Placement {
    fn point(&self, x: f64, y: f64) -> (f64, f64) {
        let [a, b, c, d, e, f] = self.matrix;
        (a * x + c * y + e, b * x + d * y + f)
    }

    /// The smallest upright rectangle around a rectangle of the original
    /// page, in the tall page's space.
    fn rectangle(&self, rectangle: &Rectangle) -> Rectangle {
        let first = self.point(rectangle.left, rectangle.bottom);
        let second = self.point(rectangle.right, rectangle.top);
        Rectangle {
            left: first.0.min(second.0),
            bottom: first.1.min(second.1),
            right: first.0.max(second.0),
            top: first.1.max(second.1),
        }
    }
}

/// A number as content streams write it: no exponent, no trailing zeros.
fn number(value: f64) -> String {
    let text = format!("{value:.4}");
    let text = text.trim_end_matches('0').trim_end_matches('.');
    if text.is_empty() || text == "-0" {
        "0".to_owned()
    } else {
        text.to_owned()
    }
}

/// The matrix that puts an original page on a tall page with the top left
/// of its displayed form at (`left`, `top`), turned as the page's rotation
/// displays it.
fn placement_matrix(page: &Page, left: f64, top: f64) -> [f64; 6] {
    // The mapping is affine, so three points give it.
    let at = |x: f64, y: f64| {
        let (across, down) = page.to_view(x, y);
        (left + across, top - down)
    };
    let origin = at(0.0, 0.0);
    let along = at(1.0, 0.0);
    let up = at(0.0, 1.0);
    [
        along.0 - origin.0,
        along.1 - origin.1,
        up.0 - origin.0,
        up.1 - origin.1,
        origin.0,
        origin.1,
    ]
}

impl super::Document {
    /// Join the pages into one tall page, in order from top to bottom, each
    /// as it is displayed: cropped to its crop box and turned by its
    /// rotation. Narrower pages are centred.
    ///
    /// A document too long for one page of [`MAX_PAGE_SIDE`] becomes
    /// several tall pages. Links and outline items lead to the matching
    /// place on the tall page, and other annotations move with their page.
    /// Named destinations, article threads, and the structure tree of a
    /// tagged document are removed, since they describe the document page
    /// by page.
    ///
    /// # Errors
    ///
    /// Returns [`DocumentError::Structure`] when the document has no pages
    /// or its page tree is not made of indirect objects, and a
    /// [`DocumentError`] when a page cannot be read.
    pub fn join_pages(&mut self, options: JoinOptions) -> Result<JoinReport, DocumentError> {
        if self.pages.is_empty() {
            return Err(DocumentError::Structure(
                "a document needs at least one page",
            ));
        }
        let gap = if options.trim_blank_space && options.gap.is_finite() {
            options.gap.max(0.0)
        } else {
            0.0
        };
        // What leads somewhere, read before the pages change.
        let outline = self.outline()?;
        let mut links: Vec<Vec<Link>> = Vec::new();
        for index in 0..self.pages.len() {
            links.push(self.links(index)?);
        }
        // One node listing every page, each holding what it inherited.
        let (root, kids) = self.page_list()?;
        let originals: Vec<Page> = self.pages.clone();

        let mut slices = Vec::new();
        for (index, page) in originals.iter().enumerate() {
            let (width, height) = page.view_size();
            let rows = if options.trim_blank_space {
                self.shown_rows(index, height)
            } else {
                Some((0.0, height))
            };
            if let Some(rows) = rows {
                slices.push(Slice {
                    index,
                    page: *page,
                    width,
                    rows,
                });
            }
        }
        // A document of blank pages keeps them all, untrimmed.
        if slices.is_empty() {
            for (index, page) in originals.iter().enumerate() {
                let (width, height) = page.view_size();
                slices.push(Slice {
                    index,
                    page: *page,
                    width,
                    rows: (0.0, height),
                });
            }
        }
        let blank_left_out = originals.len() - slices.len();

        // Fill tall pages from the top, starting another when one is full.
        let mut groups: Vec<Vec<&Slice>> = vec![Vec::new()];
        let mut filled = gap;
        for slice in &slices {
            let needed = slice.height() + gap;
            let group = groups.last_mut().expect("there is always a group");
            if !group.is_empty() && filled + needed > MAX_PAGE_SIDE {
                groups.push(vec![slice]);
                filled = gap + needed;
            } else {
                group.push(slice);
                filled += needed;
            }
        }

        let mut placements: Vec<Placement> = Vec::new();
        let mut tall_pages: Vec<PdfObject> = Vec::new();
        for (tall, group) in groups.iter().enumerate() {
            let width = group.iter().map(|slice| slice.width).fold(1.0, f64::max);
            let height: f64 = gap + group.iter().map(|slice| slice.height() + gap).sum::<f64>();
            let height = height.max(1.0);
            let tall_reference = self.add_object(PdfObject::Null);

            let mut content = String::new();
            let mut forms = Dictionary::new();
            let mut annotations = Vec::new();
            let mut below = gap;
            for slice in group {
                let left = (width - slice.width) / 2.0;
                let top = height - below;
                let area = Rectangle {
                    left,
                    bottom: top - slice.height(),
                    right: left + slice.width,
                    top,
                };
                // The displayed top of the whole page lies `rows.0` above
                // the kept part's top.
                let matrix = placement_matrix(&slice.page, left, top + slice.rows.0);
                let placement = Placement {
                    index: slice.index,
                    tall,
                    matrix,
                    area,
                };
                let name = format!("P{}", slice.index);
                let form = self.page_form(kids.get(slice.index), &slice.page)?;
                forms.insert(name.clone().into_bytes(), PdfObject::Reference(form));
                let clip = [area.left, area.bottom, area.width(), area.height()].map(number);
                let matrix_text = matrix.map(number).join(" ");
                content.push_str(&format!(
                    "q {} re W n {matrix_text} cm /{name} Do Q\n",
                    clip.join(" ")
                ));
                annotations.extend(self.moved_annotations(
                    kids.get(slice.index),
                    &placement,
                    tall_reference,
                )?);
                placements.push(placement);
                below += slice.height() + gap;
            }

            let stream = self.add_object(PdfObject::Null);
            self.set_stream_data(stream, Dictionary::new(), content.as_bytes());
            let mut resources = Dictionary::new();
            resources.insert(b"XObject".to_vec(), PdfObject::Dictionary(forms));
            let mut page = Dictionary::new();
            page.insert(b"Type".to_vec(), PdfObject::Name(b"Page".to_vec()));
            page.insert(b"Parent".to_vec(), PdfObject::Reference(root));
            let corners = [0.0, 0.0, width, height].map(PdfObject::Real);
            page.insert(b"MediaBox".to_vec(), PdfObject::Array(corners.to_vec()));
            page.insert(b"Resources".to_vec(), PdfObject::Dictionary(resources));
            page.insert(b"Contents".to_vec(), PdfObject::Reference(stream));
            if !annotations.is_empty() {
                page.insert(b"Annots".to_vec(), PdfObject::Array(annotations));
            }
            self.reader
                .set_object(tall_reference.number, PdfObject::Dictionary(page), None);
            tall_pages.push(PdfObject::Reference(tall_reference));
        }

        let removed: BTreeSet<u32> = originals
            .iter()
            .filter_map(|page| Some(page.reference?.number))
            .collect();
        self.set_page_list(root, tall_pages);
        self.refresh_pages();
        let kept: Vec<ObjectReference> = self
            .pages
            .iter()
            .filter_map(|page| page.reference)
            .collect();
        prune::prune(&mut self.reader, &self.trailer, &kept, &removed)?;

        // Outline items and links lead to the same place as before.
        let items: Vec<OutlineItem> = outline
            .iter()
            .map(|item| {
                let moved = item
                    .page
                    .and_then(|page| Self::moved_view(&placements, &originals, page, item.view));
                OutlineItem {
                    level: item.level,
                    title: item.title.clone(),
                    page: moved.map(|(page, _)| page),
                    view: moved.map(|(_, view)| view),
                }
            })
            .collect();
        if !items.is_empty() {
            self.set_outline(&items)?;
        }
        for placement in &placements {
            for link in &links[placement.index] {
                let (target, view) = match &link.target {
                    LinkTarget::Page(page) => {
                        match Self::moved_view(&placements, &originals, *page, link.view) {
                            Some((page, view)) => (LinkTarget::Page(page), Some(view)),
                            None => continue,
                        }
                    }
                    other => (other.clone(), link.view),
                };
                let rectangle = placement.rectangle(&link.rectangle);
                self.add_link(placement.tall, rectangle, &target, view)?;
            }
        }
        Ok(JoinReport {
            pages: self.pages.len(),
            joined: slices.len(),
            blank_left_out,
        })
    }

    /// The rows of a displayed page that show something, in points down
    /// from its top, or nothing for a page that is blank. A page that
    /// cannot be drawn keeps its full height.
    ///
    /// Both what the page draws and where its text lies count. Text in a
    /// font that is not embedded draws nothing when no fallback font is
    /// set, and must not make its page look blank.
    fn shown_rows(&mut self, index: usize, height: f64) -> Option<(f64, f64)> {
        // One pixel a point is fine enough to find where the blank space ends.
        let Ok(image) = self.render_page(index, 1.0) else {
            return Some((0.0, height));
        };
        let (width, rows) = (image.width(), image.height());
        if width == 0 || rows == 0 {
            return Some((0.0, height));
        }
        let data = image.data();
        let shows = |row: usize| {
            data[row * width * 4..(row + 1) * width * 4]
                .as_chunks::<4>()
                .0
                .iter()
                .any(|pixel| pixel[0] < 250 || pixel[1] < 250 || pixel[2] < 250)
        };
        let scale = height / rows as f64;
        let mut shown = (0..rows).find(|&row| shows(row)).map(|first| {
            let last = (first..rows).rev().find(|&row| shows(row)).unwrap_or(first);
            (first as f64 * scale, (last + 1) as f64 * scale)
        });

        // Each glyph, from above its top to below its descender.
        if let (Some(page), Ok(glyphs)) = (self.pages.get(index).copied(), self.page_glyphs(index))
        {
            for glyph in glyphs.iter().filter(|glyph| !glyph.text.trim().is_empty()) {
                for (x, y) in [(glyph.x, glyph.y), (glyph.end_x, glyph.end_y)] {
                    let (_, down) = page.to_view(x, y);
                    let (top, bottom) = (down - glyph.size, down + glyph.size * 0.3);
                    shown = Some(match shown {
                        None => (top, bottom),
                        Some((first, last)) => (first.min(top), last.max(bottom)),
                    });
                }
            }
        }
        // A point of room keeps what touches the edge whole.
        let (top, bottom) = shown?;
        let top = (top - 1.0).clamp(0.0, height);
        let bottom = (bottom + 1.0).clamp(top, height);
        (bottom > top).then_some((top, bottom))
    }

    /// A form XObject that draws what a page draws, inside its crop box.
    fn page_form(
        &mut self,
        page: Option<&PdfObject>,
        geometry: &Page,
    ) -> Result<ObjectReference, DocumentError> {
        let entries = match page {
            Some(page) => match self.reader.resolve(page)? {
                PdfObject::Dictionary(entries) => entries,
                _ => Dictionary::new(),
            },
            None => Dictionary::new(),
        };
        // The page's content streams, decoded and joined in order.
        let mut content = Vec::new();
        let streams: Vec<PdfObject> = match reader::entry(&entries, "Contents") {
            None => Vec::new(),
            Some(contents) => match self.reader.resolve(contents)? {
                PdfObject::Array(streams) => streams,
                _ => vec![contents.clone()],
            },
        };
        for stream in streams {
            if let PdfObject::Reference(stream) = stream
                && let Some(data) = self.reader.stream(stream.number)?
            {
                content.extend(data);
                content.push(b'\n');
            }
        }
        let mut form = Dictionary::new();
        form.insert(b"Type".to_vec(), PdfObject::Name(b"XObject".to_vec()));
        form.insert(b"Subtype".to_vec(), PdfObject::Name(b"Form".to_vec()));
        let area = geometry.crop_box;
        let corners = [area.left, area.bottom, area.right, area.top].map(PdfObject::Real);
        form.insert(b"BBox".to_vec(), PdfObject::Array(corners.to_vec()));
        let resources = reader::entry(&entries, "Resources")
            .cloned()
            .unwrap_or_else(|| PdfObject::Dictionary(Dictionary::new()));
        form.insert(b"Resources".to_vec(), resources);
        if let Some(group) = reader::entry(&entries, "Group") {
            form.insert(b"Group".to_vec(), group.clone());
        }
        let reference = self.add_object(PdfObject::Null);
        self.set_stream_data(reference, form, &content);
        Ok(reference)
    }

    /// A page's annotations other than links, moved to their place on the
    /// tall page. Links are added again afterwards, with where they lead.
    fn moved_annotations(
        &mut self,
        page: Option<&PdfObject>,
        placement: &Placement,
        tall: ObjectReference,
    ) -> Result<Vec<PdfObject>, DocumentError> {
        let Some(page) = page else {
            return Ok(Vec::new());
        };
        let PdfObject::Dictionary(page) = self.reader.resolve(page)? else {
            return Ok(Vec::new());
        };
        let PdfObject::Array(annotations) = self.reader.resolve_entry(&page, "Annots")? else {
            return Ok(Vec::new());
        };
        let mut moved = Vec::new();
        for annotation in annotations {
            let PdfObject::Dictionary(mut entries) = self.reader.resolve(&annotation)? else {
                continue;
            };
            if reader::entry(&entries, "Subtype").and_then(PdfObject::as_name) == Some(b"Link") {
                continue;
            }
            let numbers = |value: PdfObject| -> Vec<f64> {
                let values = value.as_array().unwrap_or_default();
                values.iter().filter_map(PdfObject::as_number).collect()
            };
            let rectangle = numbers(self.reader.resolve_entry(&entries, "Rect")?);
            if let [x0, y0, x1, y1] = rectangle[..] {
                let around = placement.rectangle(&Rectangle {
                    left: x0.min(x1),
                    bottom: y0.min(y1),
                    right: x0.max(x1),
                    top: y0.max(y1),
                });
                let corners =
                    [around.left, around.bottom, around.right, around.top].map(PdfObject::Real);
                entries.insert(b"Rect".to_vec(), PdfObject::Array(corners.to_vec()));
            }
            let points = numbers(self.reader.resolve_entry(&entries, "QuadPoints")?);
            if !points.is_empty() && points.len() % 2 == 0 {
                let turned: Vec<PdfObject> = points
                    .as_chunks::<2>()
                    .0
                    .iter()
                    .flat_map(|point| {
                        let (x, y) = placement.point(point[0], point[1]);
                        [PdfObject::Real(x), PdfObject::Real(y)]
                    })
                    .collect();
                entries.insert(b"QuadPoints".to_vec(), PdfObject::Array(turned));
            }
            if entries.contains_key(b"P".as_slice()) {
                entries.insert(b"P".to_vec(), PdfObject::Reference(tall));
            }
            let entries = PdfObject::Dictionary(entries);
            match annotation {
                PdfObject::Reference(reference) => {
                    self.reader.set_object(reference.number, entries, None);
                    moved.push(annotation);
                }
                _ => moved.push(entries),
            }
        }
        Ok(moved)
    }

    /// Where a destination on an original page lies now: the tall page and
    /// a view that puts the same point at the top of the window. A view
    /// that fitted the page would fit the whole tall page, so every view
    /// becomes a point. A page that was left out leads to the page placed
    /// after it, or to the last one.
    fn moved_view(
        placements: &[Placement],
        originals: &[Page],
        page: usize,
        view: Option<View>,
    ) -> Option<(usize, View)> {
        let original = originals.get(page)?;
        let exact = placements.iter().find(|placement| placement.index == page);
        let Some(placement) = exact else {
            let next = placements
                .iter()
                .find(|placement| placement.index > page)
                .or(placements.last())?;
            let top = Some(next.area.top);
            return Some((
                next.tall,
                View::Xyz {
                    left: None,
                    top,
                    zoom: None,
                },
            ));
        };
        let (left, top) = view.map_or((None, None), |view| view.point());
        let zoom = match view {
            Some(View::Xyz { zoom, .. }) => zoom,
            _ => None,
        };
        // The point named, or the top left of the page as displayed.
        let (shown_left, shown_top) = original.from_view(0.0, 0.0);
        let (x, y) = placement.point(left.unwrap_or(shown_left), top.unwrap_or(shown_top));
        let top = y.clamp(placement.area.bottom, placement.area.top);
        Some((
            placement.tall,
            View::Xyz {
                left: left.map(|_| x),
                top: Some(top),
                zoom,
            },
        ))
    }
}
