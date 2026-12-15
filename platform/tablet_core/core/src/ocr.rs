//! Text read from page images: for scanned pages, which have pictures of
//! text and no text of their own.
//!
//! What is read from a page is kept with the open document, so that search
//! and selection find it, and written to the apps' cache folder under the
//! file's fingerprint and the OCR model's name, so that opening the same
//! file again brings it back without reading the pages again. A file whose
//! bytes change is another file; saving through the core carries the text
//! over to the saved file.

use std::collections::{BTreeMap, HashMap};
use std::path::{Path, PathBuf};
use std::sync::Mutex;

use plain_ocr_engine::Recognizer;

use crate::documents::{CoreError, DocumentId, fingerprint_of, read_page_image};
use crate::reading::{PageWord, ViewRect, field, own_page_words};

/// The first line of a cache file. Change the number when the lines change.
const CACHE_HEADER: &str = "plain-open-pdf-ocr 1";

/// The words read from each page of a document, by page.
type Pages = BTreeMap<usize, Vec<PageWord>>;

static CACHE_FOLDER: Mutex<Option<PathBuf>> = Mutex::new(None);
static RECOGNIZED: Mutex<Option<HashMap<DocumentId, Pages>>> = Mutex::new(None);

/// Tell the core where to keep what it reads from page images. The apps
/// give their cache folder, which the system may empty. Without one, what
/// is read lasts only while the document is open.
pub fn set_cache_folder(folder: &Path) {
    if let Ok(mut kept) = CACHE_FOLDER.lock() {
        *kept = Some(folder.to_path_buf());
    }
}

/// Read a page's image with the OCR model and keep its words for search and
/// selection. Returns how many words were read. Reading a page again
/// replaces what was read before.
///
/// # Errors
///
/// [`CoreError::PageOutOfRange`] for a page the document does not have and
/// [`CoreError::PageFailed`] when the page cannot be drawn or read.
pub fn recognize_words(id: DocumentId, page: usize) -> Result<usize, CoreError> {
    let (read, scale) = read_page_image(id, page)?;
    let mut words = Vec::new();
    for line in &read.lines {
        for word in &line.words {
            // The image is the page as it is displayed, so pixels turn
            // into the page's points by the scale alone.
            words.push(PageWord {
                text: word.text.clone(),
                area: ViewRect {
                    left: word.bounds.left as f64 / scale,
                    top: word.bounds.top as f64 / scale,
                    right: word.bounds.right as f64 / scale,
                    bottom: word.bounds.bottom as f64 / scale,
                },
                block: line.block,
                line: words_line(&read.lines, line),
            });
        }
    }
    let count = words.len();
    if let Ok(mut recognized) = RECOGNIZED.lock() {
        recognized
            .get_or_insert_with(HashMap::new)
            .entry(id)
            .or_default()
            .insert(page, words);
    }
    store(id);
    Ok(count)
}

/// The number of a line among all the lines read from a page, which keeps
/// two lines of one block apart.
fn words_line(lines: &[plain_ocr_engine::Line], line: &plain_ocr_engine::Line) -> usize {
    lines
        .iter()
        .position(|other| std::ptr::eq(other, line))
        .unwrap_or(0)
}

/// Whether reading the page's image would add anything: it has no text of
/// its own and has not been read yet.
///
/// # Errors
///
/// [`CoreError::PageOutOfRange`] for a page the document does not have and
/// [`CoreError::PageFailed`] when the page cannot be read.
pub fn needs_recognition(id: DocumentId, page: usize) -> Result<bool, CoreError> {
    let own = own_page_words(id, page)?;
    Ok(own.is_empty() && !was_read(id, page))
}

fn was_read(id: DocumentId, page: usize) -> bool {
    RECOGNIZED
        .lock()
        .ok()
        .and_then(|recognized| {
            recognized
                .as_ref()
                .and_then(|documents| documents.get(&id))
                .map(|pages| pages.contains_key(&page))
        })
        .unwrap_or(false)
}

/// The words read from a page's image; empty when it was not read.
pub(crate) fn recognized(id: DocumentId, page: usize) -> Vec<PageWord> {
    RECOGNIZED
        .lock()
        .ok()
        .and_then(|recognized| {
            recognized
                .as_ref()
                .and_then(|documents| documents.get(&id))
                .and_then(|pages| pages.get(&page).cloned())
        })
        .unwrap_or_default()
}

/// Forget what was read from a document's pages, when it is closed. The
/// cache file stays.
pub(crate) fn forget(id: DocumentId) {
    if let Ok(mut recognized) = RECOGNIZED.lock()
        && let Some(documents) = recognized.as_mut()
    {
        documents.remove(&id);
    }
}

/// Find `needle` in words read from a page, ignoring case. Each place found
/// is one rectangle for each line it touches, from the first to the last
/// word it lies in: the words' boxes are known, not the letters'.
pub(crate) fn search(words: &[PageWord], needle: &str) -> Vec<Vec<ViewRect>> {
    let needle = needle.to_lowercase();
    if needle.is_empty() {
        return Vec::new();
    }
    let mut places = Vec::new();
    let mut start = 0;
    while start < words.len() {
        let key = (words[start].block, words[start].line);
        let end = words[start..]
            .iter()
            .position(|word| (word.block, word.line) != key)
            .map_or(words.len(), |length| start + length);
        let line = &words[start..end];
        // The line's text in lower case, and which word each byte is in.
        let mut text = String::new();
        let mut owner = Vec::new();
        for (index, word) in line.iter().enumerate() {
            if index > 0 {
                text.push(' ');
                owner.push(index);
            }
            let lower = word.text.to_lowercase();
            owner.extend(std::iter::repeat_n(index, lower.len()));
            text.push_str(&lower);
        }
        let mut from = 0;
        while let Some(found) = text[from..].find(&needle) {
            let first = from + found;
            let last = first + needle.len() - 1;
            let covered = &line[owner[first]..=owner[last]];
            places.push(vec![ViewRect {
                left: covered
                    .iter()
                    .map(|word| word.area.left)
                    .fold(f64::MAX, f64::min),
                top: covered
                    .iter()
                    .map(|word| word.area.top)
                    .fold(f64::MAX, f64::min),
                right: covered
                    .iter()
                    .map(|word| word.area.right)
                    .fold(f64::MIN, f64::max),
                bottom: covered
                    .iter()
                    .map(|word| word.area.bottom)
                    .fold(f64::MIN, f64::max),
            }]);
            from = first + text[first..].chars().next().map_or(1, char::len_utf8);
        }
        start = end;
    }
    places
}

/// The cache file for a file with this fingerprint, when the apps gave a
/// cache folder and the OCR model loads.
fn cache_file(fingerprint: u64) -> Option<PathBuf> {
    let folder = CACHE_FOLDER.lock().ok()?.clone()?;
    let model = Recognizer::embedded().ok()?.model_id().to_owned();
    Some(folder.join(format!("{fingerprint:016x}-{model}.ocr")))
}

/// Write what was read from a document's pages to its cache file. Failing
/// to write only means the pages are read again another time.
pub(crate) fn store(id: DocumentId) {
    let Some(file) = fingerprint_of(id).and_then(cache_file) else {
        return;
    };
    let pages = RECOGNIZED.lock().ok().and_then(|recognized| {
        recognized
            .as_ref()
            .and_then(|documents| documents.get(&id).cloned())
    });
    let Some(pages) = pages.filter(|pages| !pages.is_empty()) else {
        return;
    };
    if let Some(folder) = file.parent() {
        let _ = std::fs::create_dir_all(folder);
    }
    let _ = std::fs::write(file, to_text(&pages));
}

/// Bring back what was read from this file's pages before, if anything.
pub(crate) fn load(id: DocumentId) {
    let Some(file) = fingerprint_of(id).and_then(cache_file) else {
        return;
    };
    let Ok(text) = std::fs::read_to_string(file) else {
        return;
    };
    let Some(pages) = from_text(&text) else {
        return;
    };
    if let Ok(mut recognized) = RECOGNIZED.lock() {
        recognized
            .get_or_insert_with(HashMap::new)
            .insert(id, pages);
    }
}

/// The cache file's text: the header, then for each page a `page` line with
/// its number and its words, one a line, as left, top, right, bottom,
/// block, line, and text, with tabs between them.
fn to_text(pages: &Pages) -> String {
    let mut text = format!("{CACHE_HEADER}\n");
    for (page, words) in pages {
        text.push_str(&format!("page\t{page}\n"));
        for word in words {
            text.push_str(&format!(
                "{:.2}\t{:.2}\t{:.2}\t{:.2}\t{}\t{}\t{}\n",
                word.area.left,
                word.area.top,
                word.area.right,
                word.area.bottom,
                word.block,
                word.line,
                field(&word.text)
            ));
        }
    }
    text
}

/// What a cache file's text holds, or nothing when it is not one this
/// version wrote: a damaged cache is read as no cache.
fn from_text(text: &str) -> Option<Pages> {
    let mut lines = text.lines();
    if lines.next()? != CACHE_HEADER {
        return None;
    }
    let mut pages = Pages::new();
    let mut current = None;
    for line in lines {
        let fields: Vec<&str> = line.splitn(7, '\t').collect();
        if fields.len() == 2 && fields[0] == "page" {
            let page: usize = fields[1].parse().ok()?;
            pages.entry(page).or_default();
            current = Some(page);
        } else if fields.len() == 7 {
            let number = |index: usize| fields[index].parse::<f64>().ok();
            let word = PageWord {
                area: ViewRect {
                    left: number(0)?,
                    top: number(1)?,
                    right: number(2)?,
                    bottom: number(3)?,
                },
                block: fields[4].parse().ok()?,
                line: fields[5].parse().ok()?,
                text: fields[6].to_owned(),
            };
            pages.get_mut(&current?)?.push(word);
        } else {
            return None;
        }
    }
    Some(pages)
}

#[cfg(test)]
mod tests {
    use plain_open_pdf_engine::{Document, StandardFont};

    use super::*;
    use crate::documents::{close, open, open_file};
    use crate::notes::{save_to_file, set_notes};
    use crate::reading::{page_words, search_page};

    fn word(text: &str, left: f64, top: f64, line: usize) -> PageWord {
        PageWord {
            text: text.to_owned(),
            area: ViewRect {
                left,
                top,
                right: left + 40.0,
                bottom: top + 12.0,
            },
            block: 0,
            line,
        }
    }

    /// One US Letter page that says "Plain Open PDF" and a blank one.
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

    #[test]
    fn finds_text_within_and_across_the_words_of_a_line() {
        let words = [
            word("Total", 72.0, 100.0, 0),
            word("Sales", 120.0, 100.0, 0),
            word("total", 72.0, 120.0, 1),
        ];

        let whole = search(&words, "TOTAL");
        assert_eq!(whole.len(), 2);
        assert_eq!(whole[0][0].left, 72.0);
        assert_eq!(whole[0][0].right, 112.0);
        assert_eq!(whole[1][0].top, 120.0);

        // Across two words, the place runs from the first to the last.
        let across = search(&words, "al sa");
        assert_eq!(across.len(), 1);
        assert_eq!((across[0][0].left, across[0][0].right), (72.0, 160.0));

        // Not across lines.
        assert!(search(&words, "sales total").is_empty());
        assert!(search(&words, "").is_empty());
        assert!(search(&[], "total").is_empty());
    }

    #[test]
    fn the_cache_text_reads_back_what_was_written() {
        let mut pages = Pages::new();
        pages.insert(
            0,
            vec![
                word("Plain", 72.0, 75.5, 0),
                word("Open PDF", 120.0, 75.5, 0),
            ],
        );
        pages.insert(4, Vec::new());

        assert_eq!(from_text(&to_text(&pages)), Some(pages));
        assert_eq!(from_text("something else\n"), None);
        assert_eq!(from_text(&format!("{CACHE_HEADER}\nrubbish\n")), None);
        assert_eq!(from_text(&format!("{CACHE_HEADER}\n")), Some(Pages::new()));
    }

    #[test]
    fn reading_a_page_makes_its_words_selectable_and_searchable() {
        let id = open(sample().save().unwrap(), "").unwrap();
        let own = page_words(id, 0).unwrap();
        assert_eq!(own.len(), 3);

        assert_eq!(recognize_words(id, 0).unwrap(), 3);

        let words = page_words(id, 0).unwrap();
        assert_eq!(words.len(), 6);
        let read: Vec<&str> = words[3..].iter().map(|word| word.text.as_str()).collect();
        assert_eq!(read, ["Plain", "Open", "PDF"]);
        // What was read lies where the page's own words lie, within a few points.
        // The page's own boxes use Helvetica's widths, and the picture is
        // drawn in the wider fallback font, so the sides differ a little.
        for (read, own) in words[3..].iter().zip(&own) {
            assert!(
                (read.area.left - own.area.left).abs() < 8.0,
                "{read:?} {own:?}"
            );
            assert!(
                (read.area.right - own.area.right).abs() < 8.0,
                "{read:?} {own:?}"
            );
            assert!(
                (read.area.top - own.area.top).abs() < 8.0,
                "{read:?} {own:?}"
            );
            assert!(
                (read.area.bottom - own.area.bottom).abs() < 8.0,
                "{read:?} {own:?}"
            );
            assert!(read.block > own.block);
        }
        // The search finds the page's own text and the text read from it.
        assert_eq!(search_page(id, 0, "open").unwrap().len(), 2);
        close(id);
    }

    #[test]
    fn only_a_page_without_text_that_was_not_read_needs_reading() {
        let id = open(sample().save().unwrap(), "").unwrap();

        assert!(!needs_recognition(id, 0).unwrap());
        assert!(needs_recognition(id, 1).unwrap());
        assert_eq!(recognize_words(id, 1).unwrap(), 0);
        assert!(!needs_recognition(id, 1).unwrap());
        assert_eq!(needs_recognition(id, 7), Err(CoreError::PageOutOfRange));
        close(id);
    }

    /// The cache folder is one for the whole core, so one test covers it.
    #[test]
    fn what_was_read_comes_back_with_the_file_and_follows_a_save() {
        let folder = std::env::temp_dir().join(format!("tablet-core-ocr-{}", std::process::id()));
        set_cache_folder(&folder);
        let bytes = sample().save().unwrap();

        let first = open(bytes.clone(), "").unwrap();
        recognize_words(first, 0).unwrap();
        close(first);

        // The same file, opened again, has its read text without reading.
        let again = open(bytes, "").unwrap();
        assert_eq!(page_words(again, 0).unwrap().len(), 6);

        // Saved with a change, it is another file; the text goes with it.
        let saved = folder.join("saved.pdf");
        set_notes(again, "a note").unwrap();
        save_to_file(again, &saved).unwrap();
        close(again);
        let reopened = open_file(&saved, "").unwrap();
        assert_eq!(page_words(reopened, 0).unwrap().len(), 6);
        close(reopened);

        std::fs::remove_dir_all(&folder).unwrap();
    }
}
