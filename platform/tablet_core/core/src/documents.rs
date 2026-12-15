//! The table of open documents and what the apps do with one: open it, ask
//! its page sizes, draw a page, and read a scanned page's text.

use std::collections::HashMap;
use std::path::Path;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex, OnceLock};

use plain_ocr_engine::{GrayImage, Recognizer};
use plain_open_pdf_engine::{Document, DocumentError};

/// The number that names an open document. Never 0.
pub type DocumentId = u64;

/// The most pixels one drawn page may have. A larger request is drawn at a
/// smaller scale: 16 million pixels are 64 MB of image, which a tablet can
/// hold, where the engine's own limit suits a desktop.
const MAX_RENDER_PIXELS: f64 = 16_000_000.0;

/// The longest side of a drawn page, in pixels. The engine draws nothing
/// longer than 16,384, and a page joined into one tall page can be 200
/// inches long, so a narrow request could pass the pixel limit and still
/// fail. The margin keeps rounding inside the engine's limit.
const MAX_RENDER_SIDE: f64 = 16_000.0;

/// The most pixels of a page image handed to the OCR engine.
const MAX_OCR_PIXELS: f64 = 15_000_000.0;

/// The resolution a page is drawn at to be read, in pixels per inch.
const OCR_DPI: f64 = 300.0;

/// Why a request failed. The numbers are shared with both apps through
/// [`CoreError::code`]; never renumber one.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CoreError {
    /// No open document has this number.
    UnknownDocument,
    /// The bytes are not a PDF this engine can open.
    InvalidDocument,
    /// The document is protected and no password was given.
    PasswordRequired,
    /// The document is protected and the password is wrong.
    WrongPassword,
    /// The document has no such page.
    PageOutOfRange,
    /// The page could not be drawn or read.
    PageFailed,
    /// Something inside the core went wrong, such as a panic in the engine.
    Internal,
    /// The file could not be read.
    FileUnreadable,
    /// The document could not be changed or written.
    SaveFailed,
    /// The selection covers no text the page itself shows.
    NoEditableText,
}

impl CoreError {
    /// The number the apps see for this error. 0 means success and is never
    /// returned here.
    pub fn code(self) -> i32 {
        match self {
            Self::UnknownDocument => 1,
            Self::InvalidDocument => 2,
            Self::PasswordRequired => 3,
            Self::WrongPassword => 4,
            Self::PageOutOfRange => 5,
            Self::PageFailed => 6,
            Self::Internal => 7,
            Self::FileUnreadable => 8,
            Self::SaveFailed => 9,
            Self::NoEditableText => 10,
        }
    }
}

/// A drawn page: `width * height` pixels of four bytes each, red, green,
/// blue, and alpha, row by row from the top left.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Pixels {
    /// Pixels in a row.
    pub width: u32,
    /// Rows.
    pub height: u32,
    /// The pixel bytes.
    pub rgba: Vec<u8>,
}

type Shared = Arc<Mutex<Document>>;

static DOCUMENTS: OnceLock<Mutex<HashMap<DocumentId, Shared>>> = OnceLock::new();
static NEXT_ID: AtomicU64 = AtomicU64::new(1);
/// A number that tells each open document's file from other files, to keep
/// what was read from its pages under.
static FINGERPRINTS: Mutex<Option<HashMap<DocumentId, u64>>> = Mutex::new(None);
/// The password each protected document was opened with, to check a saved
/// copy with. It lives only in memory, while the document is open.
static PASSWORDS: Mutex<Option<HashMap<DocumentId, String>>> = Mutex::new(None);

/// DejaVu Sans, drawn for text whose own font is not embedded. The engine
/// reads no system fonts, and iPadOS offers an app no font file, so both
/// tablet apps carry this one and draw such text alike. Its licence is in
/// `assets/DejaVuSans-LICENSE.txt` and ships in the apps' notices.
pub(crate) static FALLBACK_FONT: &[u8] = include_bytes!("../assets/DejaVuSans.ttf");

fn documents() -> &'static Mutex<HashMap<DocumentId, Shared>> {
    DOCUMENTS.get_or_init(|| Mutex::new(HashMap::new()))
}

fn document(id: DocumentId) -> Result<Shared, CoreError> {
    documents()
        .lock()
        .map_err(|_| CoreError::Internal)?
        .get(&id)
        .cloned()
        .ok_or(CoreError::UnknownDocument)
}

/// The password the document was opened with; empty when it needed none.
pub(crate) fn password_of(id: DocumentId) -> Result<String, CoreError> {
    document(id)?;
    let passwords = PASSWORDS.lock().map_err(|_| CoreError::Internal)?;
    Ok(passwords
        .as_ref()
        .and_then(|passwords| passwords.get(&id))
        .cloned()
        .unwrap_or_default())
}

/// A number that tells these bytes from other files': from their length and
/// their first and last 64 KB, which is quick however large the file is.
/// The same bytes always give the same number, on every system.
pub(crate) fn fingerprint(bytes: &[u8]) -> u64 {
    const EDGE: usize = 64 * 1024;
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    let mut mix = |byte: u8| {
        hash ^= u64::from(byte);
        hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
    };
    for byte in (bytes.len() as u64).to_le_bytes() {
        mix(byte);
    }
    let head = bytes.len().min(EDGE);
    let tail = bytes.len().saturating_sub(EDGE).max(head);
    for &byte in bytes[..head].iter().chain(&bytes[tail..]) {
        mix(byte);
    }
    hash
}

/// The fingerprint of the file the document was opened from.
pub(crate) fn fingerprint_of(id: DocumentId) -> Option<u64> {
    FINGERPRINTS.lock().ok()?.as_ref()?.get(&id).copied()
}

/// Record that the document's file now has other bytes, after a save.
pub(crate) fn set_fingerprint(id: DocumentId, fingerprint: u64) {
    if let Ok(mut fingerprints) = FINGERPRINTS.lock() {
        fingerprints
            .get_or_insert_with(HashMap::new)
            .insert(id, fingerprint);
    }
}

/// Run `body` on an open document, holding it for that long.
pub(crate) fn with_document<T>(
    id: DocumentId,
    body: impl FnOnce(&mut Document) -> Result<T, CoreError>,
) -> Result<T, CoreError> {
    let shared = document(id)?;
    let mut opened = shared.lock().map_err(|_| CoreError::Internal)?;
    body(&mut opened)
}

/// Open the PDF held in `bytes`. `password` is empty for a document that
/// needs none.
///
/// # Errors
///
/// [`CoreError::PasswordRequired`] or [`CoreError::WrongPassword`] for a
/// protected document, and [`CoreError::InvalidDocument`] for bytes the
/// engine cannot open.
pub fn open(bytes: Vec<u8>, password: &str) -> Result<DocumentId, CoreError> {
    let file = fingerprint(&bytes);
    let mut opened =
        Document::open_with_password(bytes, password.as_bytes()).map_err(|error| match error {
            DocumentError::PasswordRequired => CoreError::PasswordRequired,
            DocumentError::WrongPassword => CoreError::WrongPassword,
            _ => CoreError::InvalidDocument,
        })?;
    opened.set_fallback_font(FALLBACK_FONT.to_vec());
    let id = NEXT_ID.fetch_add(1, Ordering::Relaxed);
    if !password.is_empty() {
        PASSWORDS
            .lock()
            .map_err(|_| CoreError::Internal)?
            .get_or_insert_with(HashMap::new)
            .insert(id, password.to_owned());
    }
    documents()
        .lock()
        .map_err(|_| CoreError::Internal)?
        .insert(id, Arc::new(Mutex::new(opened)));
    set_fingerprint(id, file);
    crate::ocr::load(id);
    Ok(id)
}

/// Open the PDF in the file at `path`, as [`open`] does. The file is read
/// here, so its bytes are held once, by the engine, and never by the app.
///
/// # Errors
///
/// [`CoreError::FileUnreadable`] when the file cannot be read, and otherwise
/// the errors of [`open`].
pub fn open_file(path: &Path, password: &str) -> Result<DocumentId, CoreError> {
    let bytes = std::fs::read(path).map_err(|_| CoreError::FileUnreadable)?;
    open(bytes, password)
}

/// Open the PDF that `source` yields, read to its end. For a file an app
/// already holds open, which may not be reachable by any path.
pub fn open_reader(
    mut source: impl std::io::Read,
    password: &str,
) -> Result<DocumentId, CoreError> {
    let mut bytes = Vec::new();
    source
        .read_to_end(&mut bytes)
        .map_err(|_| CoreError::FileUnreadable)?;
    open(bytes, password)
}

/// Forget a document. Its memory is freed once no request is using it.
/// Closing a number that names nothing does nothing.
pub fn close(id: DocumentId) {
    if let Ok(mut table) = documents().lock() {
        table.remove(&id);
    }
    if let Ok(mut passwords) = PASSWORDS.lock()
        && let Some(passwords) = passwords.as_mut()
    {
        passwords.remove(&id);
    }
    if let Ok(mut fingerprints) = FINGERPRINTS.lock()
        && let Some(fingerprints) = fingerprints.as_mut()
    {
        fingerprints.remove(&id);
    }
    crate::ocr::forget(id);
}

/// The width and height of every page as it is displayed, in points.
///
/// # Errors
///
/// [`CoreError::UnknownDocument`] when no document has this number.
pub fn page_sizes(id: DocumentId) -> Result<Vec<(f64, f64)>, CoreError> {
    let shared = document(id)?;
    let opened = shared.lock().map_err(|_| CoreError::Internal)?;
    Ok(opened.pages().iter().map(|page| page.view_size()).collect())
}

/// The scale to draw a page of `size` points at: `wanted`, or less when the
/// image would have more than `max_pixels` pixels.
fn limited_scale(size: (f64, f64), wanted: f64, max_pixels: f64) -> f64 {
    let area = (size.0 * size.1).max(1.0);
    let longest = size.0.max(size.1).max(1.0);
    wanted
        .min((max_pixels / area).sqrt())
        .min(MAX_RENDER_SIDE / longest)
}

/// Draw a page at `scale` pixels for each point, or at a smaller scale when
/// the image would be too large for a tablet. The image's size says which
/// scale was used.
///
/// # Errors
///
/// [`CoreError::PageOutOfRange`] for a page the document does not have and
/// [`CoreError::PageFailed`] when the scale is not a positive number or the
/// page cannot be drawn.
pub fn render_page(id: DocumentId, page: usize, scale: f64) -> Result<Pixels, CoreError> {
    if !(scale.is_finite() && scale > 0.0) {
        return Err(CoreError::PageFailed);
    }
    let shared = document(id)?;
    let mut opened = shared.lock().map_err(|_| CoreError::Internal)?;
    let size = opened
        .pages()
        .get(page)
        .ok_or(CoreError::PageOutOfRange)?
        .view_size();
    let scale = limited_scale(size, scale, MAX_RENDER_PIXELS);
    let pixmap = opened
        .render_page(page, scale)
        .map_err(|_| CoreError::PageFailed)?;
    Ok(Pixels {
        width: u32::try_from(pixmap.width()).map_err(|_| CoreError::PageFailed)?,
        height: u32::try_from(pixmap.height()).map_err(|_| CoreError::PageFailed)?,
        rgba: pixmap.data().to_vec(),
    })
}

/// Read the text on a page's image with the built-in OCR model: for a
/// scanned page, which has pictures of text and no text of its own. The
/// result has one line of text to a line and an empty line between blocks.
///
/// # Errors
///
/// [`CoreError::PageOutOfRange`] for a page the document does not have and
/// [`CoreError::PageFailed`] when the page cannot be drawn or read.
pub fn recognize_page(id: DocumentId, page: usize) -> Result<String, CoreError> {
    Ok(read_page_image(id, page)?.0.text())
}

/// Draw a page and read it with the OCR model. Gives what was read and the
/// scale the page was drawn at, in pixels for each point, to place the
/// words on the page with.
pub(crate) fn read_page_image(
    id: DocumentId,
    page: usize,
) -> Result<(plain_ocr_engine::Page, f64), CoreError> {
    let recognizer = Recognizer::embedded().map_err(|_| CoreError::Internal)?;
    let shared = document(id)?;
    // The document is held only while the page is drawn, not while it is read.
    let (image, scale) = {
        let mut opened = shared.lock().map_err(|_| CoreError::Internal)?;
        let size = opened
            .pages()
            .get(page)
            .ok_or(CoreError::PageOutOfRange)?
            .view_size();
        let scale = limited_scale(size, OCR_DPI / 72.0, MAX_OCR_PIXELS);
        let image = opened
            .render_page(page, scale)
            .map_err(|_| CoreError::PageFailed)?;
        (image, scale)
    };
    let gray = GrayImage::new(image.width(), image.height(), image.gray())
        .map_err(|_| CoreError::PageFailed)?;
    Ok((recognizer.recognize(&gray), scale))
}

#[cfg(test)]
mod tests {
    use plain_open_pdf_engine::{Permissions, StandardFont};

    use super::*;

    /// A document of US Letter pages, the first showing a line of text.
    fn sample(pages: usize) -> Document {
        let mut document = Document::new();
        for index in 0..pages {
            document.insert_blank_page(index, 612.0, 792.0).unwrap();
        }
        document
            .insert_text(
                0,
                (72.0, 700.0),
                "Plain Open PDF reads this line",
                StandardFont::Helvetica,
                24.0,
                [0.0, 0.0, 0.0],
            )
            .unwrap();
        document
    }

    #[test]
    fn opens_a_document_and_reports_its_pages() {
        let id = open(sample(3).save().unwrap(), "").unwrap();

        assert_eq!(page_sizes(id).unwrap(), vec![(612.0, 792.0); 3]);

        close(id);
        assert_eq!(page_sizes(id), Err(CoreError::UnknownDocument));
    }

    #[test]
    fn opens_a_document_from_a_file() {
        let path = std::env::temp_dir().join(format!("tablet-core-{}.pdf", std::process::id()));
        std::fs::write(&path, sample(2).save().unwrap()).unwrap();

        let id = open_file(&path, "").unwrap();

        assert_eq!(page_sizes(id).unwrap().len(), 2);
        close(id);
        std::fs::remove_file(&path).unwrap();
        assert_eq!(open_file(&path, ""), Err(CoreError::FileUnreadable));
    }

    #[test]
    fn opens_a_document_from_an_open_file() {
        let path =
            std::env::temp_dir().join(format!("tablet-core-open-{}.pdf", std::process::id()));
        std::fs::write(&path, sample(3).save().unwrap()).unwrap();
        let file = std::fs::File::open(&path).unwrap();
        // The file is gone by name, as a picked file is unreachable by path.
        let removed = std::fs::remove_file(&path).is_ok();

        let id = open_reader(&file, "").unwrap();

        assert_eq!(page_sizes(id).unwrap().len(), 3);
        close(id);
        if !removed {
            drop(file);
            std::fs::remove_file(&path).unwrap();
        }
    }

    #[test]
    fn rejects_bytes_that_are_not_a_pdf() {
        assert_eq!(
            open(b"not a pdf".to_vec(), ""),
            Err(CoreError::InvalidDocument)
        );
    }

    #[test]
    fn asks_for_the_password_of_a_protected_document() {
        let bytes = sample(1)
            .save_encrypted("open", "owner", Permissions::ALL)
            .unwrap();

        assert_eq!(open(bytes.clone(), ""), Err(CoreError::PasswordRequired));
        assert_eq!(open(bytes.clone(), "nope"), Err(CoreError::WrongPassword));
        let id = open(bytes, "open").unwrap();
        assert_eq!(page_sizes(id).unwrap().len(), 1);
        close(id);
    }

    #[test]
    fn draws_a_page_at_the_scale_asked_for() {
        let id = open(sample(1).save().unwrap(), "").unwrap();

        let pixels = render_page(id, 0, 0.5).unwrap();

        assert_eq!((pixels.width, pixels.height), (306, 396));
        assert_eq!(pixels.rgba.len(), 306 * 396 * 4);
        assert_eq!(render_page(id, 1, 0.5), Err(CoreError::PageOutOfRange));
        assert_eq!(render_page(id, 0, 0.0), Err(CoreError::PageFailed));
        assert_eq!(render_page(id, 0, f64::NAN), Err(CoreError::PageFailed));
        close(id);
    }

    #[test]
    fn draws_a_huge_request_at_a_smaller_scale() {
        let id = open(sample(1).save().unwrap(), "").unwrap();

        let pixels = render_page(id, 0, 20.0).unwrap();

        let count = f64::from(pixels.width) * f64::from(pixels.height);
        assert!(count <= MAX_RENDER_PIXELS * 1.01, "{count} pixels");
        assert!(count >= MAX_RENDER_PIXELS * 0.9, "{count} pixels");
        close(id);
    }

    #[test]
    fn draws_a_very_tall_page_within_the_engines_longest_side() {
        // A page as tall as a long document joined into one page.
        let mut tall = Document::new();
        tall.insert_blank_page(0, 576.0, 14_364.0).unwrap();
        let id = open(tall.save().unwrap(), "").unwrap();

        let pixels = render_page(id, 0, 2048.0 / 576.0).unwrap();

        assert!(
            f64::from(pixels.height) <= MAX_RENDER_SIDE + 1.0,
            "{} high",
            pixels.height
        );
        assert!(
            f64::from(pixels.height) >= MAX_RENDER_SIDE * 0.95,
            "{} high",
            pixels.height
        );
        close(id);
    }

    #[test]
    fn reads_nothing_on_a_blank_page() {
        let id = open(sample(2).save().unwrap(), "").unwrap();

        assert_eq!(recognize_page(id, 1).unwrap(), "");
        assert_eq!(recognize_page(id, 4), Err(CoreError::PageOutOfRange));
        close(id);
    }

    /// The sample's text is in Helvetica, which is not embedded, so reading
    /// it shows that the built-in fallback font draws it.
    #[test]
    fn reads_the_text_of_a_page_image() {
        let id = open(sample(1).save().unwrap(), "").unwrap();

        let text = recognize_page(id, 0).unwrap();

        assert_eq!(text.trim(), "Plain Open PDF reads this line");
        close(id);
    }
}
