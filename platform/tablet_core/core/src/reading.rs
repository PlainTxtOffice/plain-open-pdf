//! What a reader needs from an open document besides its pages' images:
//! bookmarks, links, the words on a page, and where a search finds text.
//!
//! Every position is given as the apps draw it: in points from the top left
//! corner of the page as it is displayed, after its rotation. The apps never
//! see the page's own coordinate space.
//!
//! The `_lines` functions give the same results as text, one item a line
//! with tabs between its fields, which is what crosses to Swift and Kotlin.
//! A tab or line break inside a title, address, or word becomes a space.

use plain_open_pdf_engine::{Document, LinkTarget, Page, Rectangle, View};

use crate::documents::{CoreError, DocumentId, with_document};

/// A rectangle on the displayed page, in points from its top left corner.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ViewRect {
    /// Distance of the left edge from the page's left edge.
    pub left: f64,
    /// Distance of the top edge from the page's top edge.
    pub top: f64,
    /// Distance of the right edge from the page's left edge.
    pub right: f64,
    /// Distance of the bottom edge from the page's top edge.
    pub bottom: f64,
}

impl ViewRect {
    pub(crate) fn of(page: &Page, rectangle: &Rectangle) -> Self {
        let (x1, y1) = page.to_view(rectangle.left, rectangle.bottom);
        let (x2, y2) = page.to_view(rectangle.right, rectangle.top);
        Self {
            left: x1.min(x2),
            top: y1.min(y2),
            right: x1.max(x2),
            bottom: y1.max(y2),
        }
    }

    fn fields(&self) -> String {
        format!(
            "{:.2}\t{:.2}\t{:.2}\t{:.2}",
            self.left, self.top, self.right, self.bottom
        )
    }
}

/// One entry of the document's outline.
#[derive(Debug, Clone, PartialEq)]
pub struct Bookmark {
    /// How deep the entry is nested: 1 for the top level.
    pub level: usize,
    /// The entry's title.
    pub title: String,
    /// The page it leads to, from 0, when it leads to one.
    pub page: Option<usize>,
    /// How far down that page to scroll, in points, when the entry says.
    pub top: Option<f64>,
}

/// Where a link leads.
#[derive(Debug, Clone, PartialEq)]
pub enum LinkKind {
    /// A page of this document, from 0, and how far down it, in points,
    /// when the link says.
    Page {
        /// The page, from 0.
        page: usize,
        /// Distance from the page's top edge, in points.
        top: Option<f64>,
    },
    /// An address: a web page, an email address, or anything else written
    /// as a URI. The app decides which kinds it opens.
    Uri(String),
    /// Something a tablet app does not open: another file or a program.
    /// The text names it, to show the user.
    Other(String),
}

/// A link on a page.
#[derive(Debug, Clone, PartialEq)]
pub struct PageLink {
    /// The area that follows the link when tapped.
    pub area: ViewRect,
    /// Where it leads.
    pub kind: LinkKind,
}

/// A word on a page.
#[derive(Debug, Clone, PartialEq)]
pub struct PageWord {
    /// The word's text.
    pub text: String,
    /// The box around the word.
    pub area: ViewRect,
    /// The number of the block of lines the word is in, from 0.
    pub block: usize,
    /// The number of the word's line within its block, from 0.
    pub line: usize,
}

/// How far down the displayed page a destination's view puts the window's
/// top edge, when it names a height.
fn view_top(page: &Page, view: Option<View>) -> Option<f64> {
    let top = match view? {
        View::Xyz { top, .. } | View::FitH { top } | View::FitBH { top } => top?,
        View::FitR(rectangle) => rectangle.top,
        _ => return None,
    };
    // Only an unrotated page maps a height in its own space straight to a
    // distance down the page as displayed.
    if page.rotation != 0 {
        return None;
    }
    let (_, height) = page.view_size();
    let down = page.to_view(page.crop_box.left, top).1;
    down.is_finite().then(|| down.clamp(0.0, height))
}

fn page_of(opened: &Document, page: usize) -> Result<Page, CoreError> {
    opened
        .pages()
        .get(page)
        .copied()
        .ok_or(CoreError::PageOutOfRange)
}

/// The document's outline, in reading order. Empty when it has none.
///
/// # Errors
///
/// [`CoreError::UnknownDocument`] when no document has this number and
/// [`CoreError::PageFailed`] when the outline cannot be read.
pub fn outline(id: DocumentId) -> Result<Vec<Bookmark>, CoreError> {
    with_document(id, |opened| {
        let items = opened.outline().map_err(|_| CoreError::PageFailed)?;
        Ok(items
            .into_iter()
            .map(|item| {
                let target = item.page.and_then(|page| opened.pages().get(page));
                Bookmark {
                    level: item.level,
                    title: item.title,
                    page: target.map(|_| item.page.unwrap_or_default()),
                    top: target.and_then(|page| view_top(page, item.view)),
                }
            })
            .collect())
    })
}

/// The links on a page.
///
/// # Errors
///
/// [`CoreError::PageOutOfRange`] for a page the document does not have and
/// [`CoreError::PageFailed`] when the page cannot be read.
pub fn links(id: DocumentId, page: usize) -> Result<Vec<PageLink>, CoreError> {
    with_document(id, |opened| {
        let on = page_of(opened, page)?;
        let found = opened.links(page).map_err(|_| CoreError::PageFailed)?;
        let mut links = Vec::with_capacity(found.len());
        for link in found {
            let to_page = |opened: &Document, target: usize, view: Option<View>| {
                opened
                    .pages()
                    .get(target)
                    .map(|target_page| LinkKind::Page {
                        page: target,
                        top: view_top(target_page, view),
                    })
            };
            let kind = match link.target {
                LinkTarget::Page(target) => to_page(opened, target, link.view),
                LinkTarget::Uri(address) => Some(LinkKind::Uri(address)),
                LinkTarget::Named(name) => opened
                    .named_destination(name.as_bytes())
                    .ok()
                    .flatten()
                    .and_then(|(target, view)| to_page(opened, target, view)),
                LinkTarget::RemoteDocument { file, .. } | LinkTarget::Launch(file) => {
                    Some(LinkKind::Other(file))
                }
            };
            if let Some(kind) = kind {
                links.push(PageLink {
                    area: ViewRect::of(&on, &link.rectangle),
                    kind,
                });
            }
        }
        Ok(links)
    })
}

/// The words the page's own text has, in the order the engine reads them,
/// without any read from its image.
///
/// # Errors
///
/// [`CoreError::PageOutOfRange`] for a page the document does not have and
/// [`CoreError::PageFailed`] when the page cannot be read.
pub fn own_page_words(id: DocumentId, page: usize) -> Result<Vec<PageWord>, CoreError> {
    with_document(id, |opened| {
        let on = page_of(opened, page)?;
        let words = opened.page_words(page).map_err(|_| CoreError::PageFailed)?;
        Ok(words
            .into_iter()
            .map(|word| PageWord {
                area: ViewRect::of(&on, &word.bounds),
                text: word.text,
                block: word.block,
                line: word.line,
            })
            .collect())
    })
}

/// The words on a page: its own, then those read from its image by OCR, in
/// blocks numbered after its own.
///
/// # Errors
///
/// As [`own_page_words`].
pub fn page_words(id: DocumentId, page: usize) -> Result<Vec<PageWord>, CoreError> {
    let mut words = own_page_words(id, page)?;
    let after = words.iter().map(|word| word.block + 1).max().unwrap_or(0);
    words.extend(
        crate::ocr::recognized(id, page)
            .into_iter()
            .map(|word| PageWord {
                block: word.block + after,
                ..word
            }),
    );
    Ok(words)
}

/// Find `needle` on a page, ignoring case. Each place found is a list of
/// rectangles, one for each line it touches. An empty needle finds nothing.
///
/// # Errors
///
/// [`CoreError::PageOutOfRange`] for a page the document does not have and
/// [`CoreError::PageFailed`] when the page cannot be read.
pub fn search_page(
    id: DocumentId,
    page: usize,
    needle: &str,
) -> Result<Vec<Vec<ViewRect>>, CoreError> {
    with_document(id, |opened| {
        let on = page_of(opened, page)?;
        if needle.is_empty() {
            return Ok(Vec::new());
        }
        let places = opened
            .search_page(page, needle)
            .map_err(|_| CoreError::PageFailed)?;
        Ok(places
            .iter()
            .map(|lines| lines.iter().map(|line| ViewRect::of(&on, line)).collect())
            .collect())
    })
    .map(|mut places: Vec<Vec<ViewRect>>| {
        // Then the places in the text read from the page's image.
        places.extend(crate::ocr::search(
            &crate::ocr::recognized(id, page),
            needle,
        ));
        places
    })
}

/// Text that is safe as one field of a line: no tabs or line breaks.
pub(crate) fn field(text: &str) -> String {
    text.chars()
        .map(|character| match character {
            '\t' | '\n' | '\r' => ' ',
            other => other,
        })
        .collect()
}

/// A number, or `-` when there is none.
fn optional<T: ToString>(value: Option<T>) -> String {
    value.map_or_else(|| "-".to_owned(), |value| value.to_string())
}

/// [`outline`] as text: level, page or `-`, top or `-`, title.
///
/// # Errors
///
/// As [`outline`].
pub fn outline_lines(id: DocumentId) -> Result<String, CoreError> {
    Ok(outline(id)?
        .iter()
        .map(|bookmark| {
            format!(
                "{}\t{}\t{}\t{}\n",
                bookmark.level,
                optional(bookmark.page),
                optional(bookmark.top.map(|top| format!("{top:.2}"))),
                field(&bookmark.title)
            )
        })
        .collect())
}

/// [`links`] as text: left, top, right, bottom, kind, page or `-`, top or
/// `-`, address. The kind is `page`, `uri`, or `other`.
///
/// # Errors
///
/// As [`links`].
pub fn links_lines(id: DocumentId, page: usize) -> Result<String, CoreError> {
    Ok(links(id, page)?
        .iter()
        .map(|link| {
            let (kind, to, top, address) = match &link.kind {
                LinkKind::Page { page, top } => ("page", Some(*page), *top, ""),
                LinkKind::Uri(address) => ("uri", None, None, address.as_str()),
                LinkKind::Other(name) => ("other", None, None, name.as_str()),
            };
            format!(
                "{}\t{kind}\t{}\t{}\t{}\n",
                link.area.fields(),
                optional(to),
                optional(top.map(|top| format!("{top:.2}"))),
                field(address)
            )
        })
        .collect())
}

/// [`page_words`] as text: left, top, right, bottom, block, line, word.
///
/// # Errors
///
/// As [`page_words`].
pub fn page_words_lines(id: DocumentId, page: usize) -> Result<String, CoreError> {
    Ok(page_words(id, page)?
        .iter()
        .map(|word| {
            format!(
                "{}\t{}\t{}\t{}\n",
                word.area.fields(),
                word.block,
                word.line,
                field(&word.text)
            )
        })
        .collect())
}

/// [`search_page`] as text: the place's number on the page, from 0, then
/// left, top, right, bottom. A place over several lines has several lines.
///
/// # Errors
///
/// As [`search_page`].
pub fn search_page_lines(id: DocumentId, page: usize, needle: &str) -> Result<String, CoreError> {
    Ok(search_page(id, page, needle)?
        .iter()
        .enumerate()
        .flat_map(|(place, lines)| {
            lines
                .iter()
                .map(move |line| format!("{place}\t{}\n", line.fields()))
        })
        .collect())
}

#[cfg(test)]
mod tests {
    use plain_open_pdf_engine::{OutlineItem, StandardFont};

    use super::*;
    use crate::documents::{close, open};

    /// Two US Letter pages; the first says "Plain Open PDF" 92 points down.
    fn sample() -> Document {
        let mut document = Document::new();
        for index in 0..2 {
            document.insert_blank_page(index, 612.0, 792.0).unwrap();
        }
        document
            .insert_text(
                0,
                (72.0, 700.0),
                "Plain Open PDF",
                StandardFont::Helvetica,
                24.0,
                [0.0, 0.0, 0.0],
            )
            .unwrap();
        document
    }

    fn opened(mut document: Document) -> DocumentId {
        open(document.save().unwrap(), "").unwrap()
    }

    #[test]
    fn finds_text_without_regard_to_case() {
        let id = opened(sample());

        let places = search_page(id, 0, "open pdf").unwrap();

        assert_eq!(places.len(), 1);
        let area = places[0][0];
        assert!(area.left > 72.0 && area.right < 300.0, "{area:?}");
        assert!(area.top > 60.0 && area.bottom < 110.0, "{area:?}");
        assert!(search_page(id, 1, "open").unwrap().is_empty());
        assert!(search_page(id, 0, "").unwrap().is_empty());
        assert_eq!(search_page(id, 2, "open"), Err(CoreError::PageOutOfRange));
        let lines = search_page_lines(id, 0, "PLAIN").unwrap();
        assert_eq!(lines.lines().count(), 1);
        assert!(lines.starts_with("0\t72."), "{lines}");
        close(id);
    }

    #[test]
    fn lists_the_words_of_a_page_from_its_top_left() {
        let id = opened(sample());

        let words = page_words(id, 0).unwrap();

        let texts: Vec<&str> = words.iter().map(|word| word.text.as_str()).collect();
        assert_eq!(texts, ["Plain", "Open", "PDF"]);
        assert!(words[0].area.left < words[1].area.left);
        assert!(words[0].area.top > 60.0 && words[0].area.bottom < 110.0);
        assert_eq!(page_words_lines(id, 0).unwrap().lines().count(), 3);
        assert!(page_words(id, 1).unwrap().is_empty());
        close(id);
    }

    #[test]
    fn reads_bookmarks_and_where_they_lead() {
        let mut document = sample();
        document
            .set_outline(&[
                OutlineItem {
                    level: 1,
                    title: "Start\there".to_owned(),
                    page: Some(0),
                    view: Some(View::Xyz {
                        left: None,
                        top: Some(692.0),
                        zoom: None,
                    }),
                },
                OutlineItem {
                    level: 2,
                    title: "Second Page".to_owned(),
                    page: Some(1),
                    view: None,
                },
            ])
            .unwrap();
        let id = opened(document);

        let bookmarks = outline(id).unwrap();

        assert_eq!(bookmarks.len(), 2);
        assert_eq!(bookmarks[0].page, Some(0));
        assert_eq!(bookmarks[0].top, Some(100.0));
        assert_eq!((bookmarks[1].level, bookmarks[1].page), (2, Some(1)));
        // Saved without a view, the entry leads to the top of its page.
        assert_eq!(bookmarks[1].top.unwrap_or(0.0), 0.0);
        let lines = outline_lines(id).unwrap();
        assert!(
            lines.starts_with("1\t0\t100.00\tStart here\n2\t1\t"),
            "{lines}"
        );
        assert!(lines.ends_with("\tSecond Page\n"), "{lines}");
        close(id);
    }

    #[test]
    fn reads_links_to_pages_and_addresses() {
        let mut document = sample();
        let area = Rectangle {
            left: 72.0,
            bottom: 600.0,
            right: 172.0,
            top: 620.0,
        };
        document
            .add_link(0, area, &LinkTarget::Page(1), None)
            .unwrap();
        document
            .add_link(
                0,
                area,
                &LinkTarget::Uri("https://plaintxtoffice.com/".to_owned()),
                None,
            )
            .unwrap();
        let id = opened(document);

        let found = links(id, 0).unwrap();

        assert_eq!(found.len(), 2);
        assert_eq!(
            found[0].area,
            ViewRect {
                left: 72.0,
                top: 172.0,
                right: 172.0,
                bottom: 192.0
            }
        );
        // Saved without a view, the link leads to the top of its page.
        assert!(
            matches!(found[0].kind, LinkKind::Page { page: 1, top } if top.unwrap_or(0.0) == 0.0),
            "{:?}",
            found[0].kind
        );
        assert_eq!(
            found[1].kind,
            LinkKind::Uri("https://plaintxtoffice.com/".to_owned())
        );
        let lines = links_lines(id, 0).unwrap();
        assert!(
            lines.starts_with("72.00\t172.00\t172.00\t192.00\tpage\t1\t"),
            "{lines}"
        );
        assert!(
            lines.ends_with("\turi\t-\t-\thttps://plaintxtoffice.com/\n"),
            "{lines}"
        );
        assert!(links(id, 1).unwrap().is_empty());
        close(id);
    }
}
