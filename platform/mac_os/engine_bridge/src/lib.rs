//! C interface of the PlainOpenPDF macOS app to the project's PDF and OCR
//! engines.
//!
//! The crate is thin: it converts values, keeps open documents in a table,
//! and catches panics, because a damaged PDF must not end the app. Document
//! rules live in the engines and in the app's Swift code.
//!
//! Conventions, the same for every function:
//!
//! - A document crosses the boundary as a number from a table, never as a
//!   pointer. Calls on one document run one at a time.
//! - A function returns a status: `POP_OK` or one of the failures below. On
//!   a failure, `error` (when not null) receives a message as UTF-8 text.
//! - Structured results are JSON text in a `PopBuffer`; pixels and file
//!   bytes are raw bytes in one. Every buffer handed out is freed with
//!   `pop_buffer_free`, and with nothing else.
//! - Text arguments are null-terminated UTF-8. Rectangles are (left, bottom,
//!   right, top) in points from the bottom left of the unrotated page.
//!
//! Change `include/plain_open_pdf_bridge.h` together with this file.

mod json;

use json::Json;
use plain_open_pdf_engine as engine;
use std::collections::HashMap;
use std::ffi::{CStr, c_char};
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex, MutexGuard, PoisonError};

/// The call succeeded.
pub const POP_OK: i32 = 0;
/// The call failed; the message says why.
pub const POP_FAILED: i32 = 1;
/// The PDF is encrypted and needs a password.
pub const POP_PASSWORD_REQUIRED: i32 = 2;
/// The PDF is encrypted and the password given is wrong.
pub const POP_WRONG_PASSWORD: i32 = 3;
/// No open document has the number given.
pub const POP_NO_DOCUMENT: i32 = 4;
/// An argument is not usable, such as text that is not UTF-8.
pub const POP_BAD_ARGUMENT: i32 = 5;
/// The engine met something it could not cope with and gave up the call.
pub const POP_PANIC: i32 = 6;

/// The most pixels a page is rendered at for reading: about a US Letter
/// page at 400 pixels per inch.
const MAX_OCR_PIXELS: f64 = 15_000_000.0;

/// Bytes handed to the app. Free them with `pop_buffer_free`.
#[repr(C)]
pub struct PopBuffer {
    /// The first byte, or null for an empty buffer.
    pub data: *mut u8,
    /// How many bytes there are.
    pub length: usize,
}

impl PopBuffer {
    fn from_bytes(bytes: Vec<u8>) -> Self {
        if bytes.is_empty() {
            return Self {
                data: std::ptr::null_mut(),
                length: 0,
            };
        }
        let boxed = bytes.into_boxed_slice();
        let length = boxed.len();
        Self {
            data: Box::into_raw(boxed).cast::<u8>(),
            length,
        }
    }
}

/// Free a buffer the bridge handed out. A buffer is freed once.
///
/// # Safety
///
/// `buffer` must come from this library and must not have been freed.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_buffer_free(buffer: PopBuffer) {
    if buffer.data.is_null() {
        return;
    }
    let slice = std::ptr::slice_from_raw_parts_mut(buffer.data, buffer.length);
    // SAFETY: the pointer and length came from `Box::into_raw` in
    // `PopBuffer::from_bytes`, by the caller's promise.
    drop(unsafe { Box::from_raw(slice) });
}

/// Why a call failed: its status and message.
struct Failure {
    status: i32,
    message: String,
}

impl Failure {
    fn new(status: i32, message: impl Into<String>) -> Self {
        Self {
            status,
            message: message.into(),
        }
    }

    fn argument(message: impl Into<String>) -> Self {
        Self::new(POP_BAD_ARGUMENT, message)
    }
}

impl From<engine::DocumentError> for Failure {
    fn from(error: engine::DocumentError) -> Self {
        let status = match error {
            engine::DocumentError::PasswordRequired => POP_PASSWORD_REQUIRED,
            engine::DocumentError::WrongPassword => POP_WRONG_PASSWORD,
            _ => POP_FAILED,
        };
        Self::new(status, error.to_string())
    }
}

impl From<plain_ocr_engine::OcrError> for Failure {
    fn from(error: plain_ocr_engine::OcrError) -> Self {
        Self::new(POP_FAILED, error.to_string())
    }
}

type Outcome<T> = Result<T, Failure>;

/// Run a call's work, catching a panic, and report how it went.
fn run(error: *mut PopBuffer, work: impl FnOnce() -> Outcome<()>) -> i32 {
    let failure = match catch_unwind(AssertUnwindSafe(work)) {
        Ok(Ok(())) => return POP_OK,
        Ok(Err(failure)) => failure,
        Err(_) => Failure::new(POP_PANIC, "The PDF engine could not process this document."),
    };
    if !error.is_null() {
        // SAFETY: the caller passes null or a place for one buffer.
        unsafe { error.write(PopBuffer::from_bytes(failure.message.into_bytes())) };
    }
    failure.status
}

/// Put a result where the caller asked for it.
fn give<T>(place: *mut T, value: T) -> Outcome<()> {
    if place.is_null() {
        return Err(Failure::argument("a place for the result is missing"));
    }
    // SAFETY: the caller passes a place for one value of this type.
    unsafe { place.write(value) };
    Ok(())
}

fn give_bytes(place: *mut PopBuffer, bytes: Vec<u8>) -> Outcome<()> {
    give(place, PopBuffer::from_bytes(bytes))
}

fn give_json(place: *mut PopBuffer, json: Json) -> Outcome<()> {
    give_bytes(place, json.finish().into_bytes())
}

/// Required text from the app.
fn text<'a>(pointer: *const c_char) -> Outcome<&'a str> {
    optional_text(pointer)?.ok_or_else(|| Failure::argument("a text argument is missing"))
}

/// Text from the app that may be left out by passing null.
fn optional_text<'a>(pointer: *const c_char) -> Outcome<Option<&'a str>> {
    if pointer.is_null() {
        return Ok(None);
    }
    // SAFETY: the caller passes null-terminated text that outlives the call.
    let text = unsafe { CStr::from_ptr(pointer) };
    let text = text
        .to_str()
        .map_err(|_| Failure::argument("a text argument is not UTF-8"))?;
    Ok(Some(text))
}

/// Bytes from the app; null with a length of 0 is an empty slice.
fn bytes<'a>(data: *const u8, length: usize) -> Outcome<&'a [u8]> {
    if length == 0 {
        return Ok(&[]);
    }
    if data.is_null() {
        return Err(Failure::argument("a data argument is missing"));
    }
    // SAFETY: the caller passes `length` readable bytes that outlive the call.
    Ok(unsafe { std::slice::from_raw_parts(data, length) })
}

/// Numbers from the app, `count` of them.
fn numbers<'a, T>(data: *const T, count: usize) -> Outcome<&'a [T]> {
    if count == 0 {
        return Ok(&[]);
    }
    if data.is_null() {
        return Err(Failure::argument("a list argument is missing"));
    }
    // SAFETY: the caller passes `count` readable values that outlive the call.
    Ok(unsafe { std::slice::from_raw_parts(data, count) })
}

/// An open document and the outline being collected for it.
struct Entry {
    document: Mutex<engine::Document>,
    new_outline: Mutex<Vec<engine::OutlineItem>>,
}

impl Entry {
    fn new(document: engine::Document) -> Self {
        Self {
            document: Mutex::new(document),
            new_outline: Mutex::new(Vec::new()),
        }
    }

    fn lock(&self) -> MutexGuard<'_, engine::Document> {
        // The engine holds no invariant that a panic could leave broken.
        self.document.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

static DOCUMENTS: Mutex<Option<HashMap<u64, Arc<Entry>>>> = Mutex::new(None);
static NEXT_DOCUMENT: AtomicU64 = AtomicU64::new(1);

fn register(document: engine::Document) -> u64 {
    let number = NEXT_DOCUMENT.fetch_add(1, Ordering::Relaxed);
    let mut table = DOCUMENTS.lock().unwrap_or_else(PoisonError::into_inner);
    table
        .get_or_insert_with(HashMap::new)
        .insert(number, Arc::new(Entry::new(document)));
    number
}

fn entry(number: u64) -> Outcome<Arc<Entry>> {
    let table = DOCUMENTS.lock().unwrap_or_else(PoisonError::into_inner);
    table
        .as_ref()
        .and_then(|table| table.get(&number))
        .cloned()
        .ok_or_else(|| Failure::new(POP_NO_DOCUMENT, "the document is not open"))
}

fn rectangle(json: &mut Json, area: engine::Rectangle) {
    json.begin_array();
    json.number(area.left);
    json.number(area.bottom);
    json.number(area.right);
    json.number(area.top);
    json.end_array();
}

/// Write a view as {"fit", "left", "top", "zoom", "area"}, or null.
fn view(json: &mut Json, view: Option<engine::View>) {
    let Some(view) = view else {
        json.null();
        return;
    };
    let (left, top) = view.point();
    json.begin_object();
    json.key("fit");
    json.string(view.name());
    json.key("left");
    json.optional_number(left);
    json.key("top");
    json.optional_number(top);
    json.key("zoom");
    json.optional_number(view.zoom());
    json.key("area");
    match view {
        engine::View::FitR(area) => rectangle(json, area),
        _ => json.null(),
    }
    json.end_object();
}

/// The engine's view for a kind's name and its values; a value that is not
/// finite counts as left out.
fn engine_view(fit: &str, left: f64, top: f64, zoom: f64) -> engine::View {
    let given = |value: f64| value.is_finite().then_some(value);
    let (left, top) = (given(left), given(top));
    let zoom = given(zoom).filter(|&zoom| zoom > 0.0);
    match fit {
        "XYZ" => engine::View::Xyz { left, top, zoom },
        "FitH" => engine::View::FitH { top },
        "FitV" => engine::View::FitV { left },
        "FitB" => engine::View::FitB,
        "FitBH" => engine::View::FitBH { top },
        "FitBV" => engine::View::FitBV { left },
        _ => engine::View::Fit,
    }
}

fn areas(values: &[f64]) -> Outcome<Vec<engine::Rectangle>> {
    if !values.len().is_multiple_of(4) {
        return Err(Failure::argument("areas take four numbers each"));
    }
    Ok(values
        .as_chunks::<4>()
        .0
        .iter()
        .map(|area| engine::Rectangle {
            left: area[0],
            bottom: area[1],
            right: area[2],
            top: area[3],
        })
        .collect())
}

fn page(document: &engine::Document, page_index: usize) -> Outcome<engine::Page> {
    document
        .pages()
        .get(page_index)
        .copied()
        .ok_or_else(|| Failure::argument(format!("no page {page_index}")))
}

/// The bridge's version, such as "0.1.0". Do not free it.
#[unsafe(no_mangle)]
pub extern "C" fn pop_bridge_version() -> *const c_char {
    concat!(env!("CARGO_PKG_VERSION"), "\0").as_ptr().cast()
}

/// The identifier of the built-in OCR model, such as "english-1", as text
/// in `out`.
///
/// # Safety
///
/// `out` and `error` are null or places for one buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_ocr_model_id(out: *mut PopBuffer, error: *mut PopBuffer) -> i32 {
    run(error, || {
        let recognizer = plain_ocr_engine::Recognizer::embedded()?;
        give_bytes(out, recognizer.model_id().as_bytes().to_vec())
    })
}

/// Open the PDF stored in a file. `password` may be null.
///
/// # Safety
///
/// `path` is null-terminated text, `password` is that or null, and
/// `document` and `error` are places for their results.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_open(
    path: *const c_char,
    password: *const c_char,
    document: *mut u64,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let path = text(path)?;
        let password = optional_text(password)?.unwrap_or_default();
        let data = std::fs::read(path)
            .map_err(|error| Failure::new(POP_FAILED, format!("{path}: {error}")))?;
        let opened = engine::Document::open_with_password(data, password.as_bytes())?;
        give(document, register(opened))
    })
}

/// Open a PDF from its bytes, which are copied. `password` may be null.
///
/// # Safety
///
/// `data` points at `length` bytes, `password` is null-terminated text or
/// null, and `document` and `error` are places for their results.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_open_data(
    data: *const u8,
    length: usize,
    password: *const c_char,
    document: *mut u64,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let data = bytes(data, length)?.to_vec();
        let password = optional_text(password)?.unwrap_or_default();
        let opened = engine::Document::open_with_password(data, password.as_bytes())?;
        give(document, register(opened))
    })
}

/// Create a document without pages.
///
/// # Safety
///
/// `document` and `error` are places for their results.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_new(document: *mut u64, error: *mut PopBuffer) -> i32 {
    run(error, || give(document, register(engine::Document::new())))
}

/// Close a document. Its number is not used again. Closing a number that is
/// not open does nothing.
#[unsafe(no_mangle)]
pub extern "C" fn pop_document_close(document: u64) {
    let removed = {
        let mut table = DOCUMENTS.lock().unwrap_or_else(PoisonError::into_inner);
        table.as_mut().and_then(|table| table.remove(&document))
    };
    // Dropping a damaged document must not end the app either.
    let _ = catch_unwind(AssertUnwindSafe(|| drop(removed)));
}

/// The document's summary as JSON: {"version", "page_count", "encryption"
/// (text or null), "permissions" (an object of true and false by name, or
/// null when the document is not encrypted)}.
///
/// # Safety
///
/// `out` and `error` are places for one buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_summary(
    document: u64,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let document = entry.lock();
        let mut json = Json::new();
        json.begin_object();
        json.key("version");
        json.string(&document.version().to_string());
        json.key("page_count");
        json.integer(document.page_count());
        json.key("encryption");
        json.optional_string(document.encryption());
        json.key("permissions");
        match document.permissions() {
            None => json.null(),
            Some(permissions) => {
                let flags = [
                    ("print", permissions.print),
                    ("modify", permissions.modify),
                    ("copy", permissions.copy),
                    ("annotate", permissions.annotate),
                    ("fill_forms", permissions.fill_forms),
                    (
                        "extract_for_accessibility",
                        permissions.extract_for_accessibility,
                    ),
                    ("assemble", permissions.assemble),
                    ("print_high_quality", permissions.print_high_quality),
                ];
                json.begin_object();
                for (name, granted) in flags {
                    json.key(name);
                    json.boolean(granted);
                }
                json.end_object();
            }
        }
        json.end_object();
        give_json(out, json)
    })
}

/// The pages as a JSON array of {"media_box", "crop_box", "rotation",
/// "width", "height"}: the boxes before rotation, the clockwise rotation in
/// degrees, and the size of the page as displayed, in points.
///
/// # Safety
///
/// `out` and `error` are places for one buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_pages(
    document: u64,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let document = entry.lock();
        let mut json = Json::new();
        json.begin_array();
        for page in document.pages() {
            let (width, height) = page.view_size();
            json.begin_object();
            json.key("media_box");
            rectangle(&mut json, page.media_box);
            json.key("crop_box");
            rectangle(&mut json, page.crop_box);
            json.key("rotation");
            json.integer(usize::from(page.rotation));
            json.key("width");
            json.number(width);
            json.key("height");
            json.number(height);
            json.end_object();
        }
        json.end_array();
        give_json(out, json)
    })
}

/// Where a point of a page lies as the page is displayed: in points from
/// the top left of the displayed page, with the vertical axis running down.
///
/// # Safety
///
/// `view_x`, `view_y` and `error` are places for their results.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_page_to_view(
    document: u64,
    page_index: usize,
    x: f64,
    y: f64,
    view_x: *mut f64,
    view_y: *mut f64,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let (shown_x, shown_y) = page(&entry.lock(), page_index)?.to_view(x, y);
        give(view_x, shown_x)?;
        give(view_y, shown_y)
    })
}

/// The reverse of `pop_page_to_view`: the point of the page shown at a place.
///
/// # Safety
///
/// `x`, `y` and `error` are places for their results.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_page_from_view(
    document: u64,
    page_index: usize,
    view_x: f64,
    view_y: f64,
    x: *mut f64,
    y: *mut f64,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let (page_x, page_y) = page(&entry.lock(), page_index)?.from_view(view_x, view_y);
        give(x, page_x)?;
        give(y, page_y)
    })
}

/// Every text entry of the information dictionary as a JSON object, by its
/// key as the file spells it, such as "Title".
///
/// # Safety
///
/// `out` and `error` are places for one buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_information(
    document: u64,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let entries = entry.lock().information_entries()?;
        let mut json = Json::new();
        json.begin_object();
        for (key, value) in entries {
            json.key(&key);
            json.string(&value);
        }
        json.end_object();
        give_json(out, json)
    })
}

/// Set an information entry such as "Title", or remove it by passing null.
///
/// # Safety
///
/// `key` is null-terminated text, `value` is that or null, and `error` is a
/// place for one buffer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_set_information(
    document: u64,
    key: *const c_char,
    value: *const c_char,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let (key, value) = (text(key)?, optional_text(value)?);
        Ok(entry.lock().set_information(key, value)?)
    })
}

/// The XMP metadata as text in `out`; `found` is 0 when there is none.
///
/// # Safety
///
/// `found`, `out` and `error` are places for their results.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_xmp_metadata(
    document: u64,
    found: *mut i32,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let data = entry.lock().xmp_metadata()?;
        give(found, i32::from(data.is_some()))?;
        let text = data.map(|data| String::from_utf8_lossy(&data).into_owned());
        give_bytes(out, text.unwrap_or_default().into_bytes())
    })
}

/// Set the XMP metadata from text, or remove it by passing null.
///
/// # Safety
///
/// `xmp` is null-terminated text or null, and `error` is a place for one
/// buffer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_set_xmp_metadata(
    document: u64,
    xmp: *const c_char,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let xmp = optional_text(xmp)?;
        Ok(entry.lock().set_xmp_metadata(xmp.map(str::as_bytes))?)
    })
}

/// The outline (bookmarks) in reading order as a JSON array of {"level",
/// "title", "page" (zero-based, or null), "view" (or null)}.
///
/// # Safety
///
/// `out` and `error` are places for one buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_outline(
    document: u64,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let items = entry.lock().outline()?;
        let mut json = Json::new();
        json.begin_array();
        for item in items {
            json.begin_object();
            json.key("level");
            json.integer(item.level);
            json.key("title");
            json.string(&item.title);
            json.key("page");
            json.optional_integer(item.page);
            json.key("view");
            view(&mut json, item.view);
            json.end_object();
        }
        json.end_array();
        give_json(out, json)
    })
}

/// Start collecting a new outline for the document, dropping any items
/// collected and not yet written.
///
/// # Safety
///
/// `error` is a place for one buffer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_outline_begin(document: u64, error: *mut PopBuffer) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let mut items = entry
            .new_outline
            .lock()
            .unwrap_or_else(PoisonError::into_inner);
        items.clear();
        Ok(())
    })
}

/// Add an item to the outline being collected. `page` is a zero-based
/// index, or negative for an item that leads nowhere. `fit` names the view
/// ("XYZ", "Fit", "FitH", "FitV", "FitB", "FitBH", "FitBV"), or is null for
/// the top of the page; `left`, `top` and `zoom` are its values, NaN for one
/// left out.
///
/// # Safety
///
/// `title` is null-terminated text, `fit` is that or null, and `error` is a
/// place for one buffer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_outline_add(
    document: u64,
    level: usize,
    title: *const c_char,
    page: i64,
    fit: *const c_char,
    left: f64,
    top: f64,
    zoom: f64,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let title = text(title)?.to_owned();
        let view = optional_text(fit)?.map(|fit| engine_view(fit, left, top, zoom));
        let mut items = entry
            .new_outline
            .lock()
            .unwrap_or_else(PoisonError::into_inner);
        items.push(engine::OutlineItem {
            level,
            title,
            page: usize::try_from(page).ok(),
            view,
        });
        Ok(())
    })
}

/// Replace the document's outline with the items collected since
/// `pop_outline_begin`. No items removes the outline.
///
/// # Safety
///
/// `error` is a place for one buffer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_outline_commit(document: u64, error: *mut PopBuffer) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let items = {
            let mut items = entry
                .new_outline
                .lock()
                .unwrap_or_else(PoisonError::into_inner);
            std::mem::take(&mut *items)
        };
        Ok(entry.lock().set_outline(&items)?)
    })
}

/// The links on a page as a JSON array of {"rectangle", "kind", "page",
/// "uri", "file", "name", "view"}. "kind" is "page", "uri", "remote",
/// "launch" or "named"; the members a kind does not use are null.
///
/// # Safety
///
/// `out` and `error` are places for one buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_page_links(
    document: u64,
    page_index: usize,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let links = entry.lock().links(page_index)?;
        let mut json = Json::new();
        json.begin_array();
        for link in links {
            let (kind, page, uri, file, name) = match link.target {
                engine::LinkTarget::Page(page) => ("page", Some(page), None, None, None),
                engine::LinkTarget::Uri(uri) => ("uri", None, Some(uri), None, None),
                engine::LinkTarget::RemoteDocument { file, page } => {
                    ("remote", page, None, Some(file), None)
                }
                engine::LinkTarget::Launch(file) => ("launch", None, None, Some(file), None),
                engine::LinkTarget::Named(name) => ("named", None, None, None, Some(name)),
            };
            json.begin_object();
            json.key("rectangle");
            rectangle(&mut json, link.rectangle);
            json.key("kind");
            json.string(kind);
            json.key("page");
            json.optional_integer(page);
            json.key("uri");
            json.optional_string(uri.as_deref());
            json.key("file");
            json.optional_string(file.as_deref());
            json.key("name");
            json.optional_string(name.as_deref());
            json.key("view");
            view(&mut json, link.view);
            json.end_object();
        }
        json.end_array();
        give_json(out, json)
    })
}

/// The page a named destination leads to, as JSON {"page", "view"}, or the
/// JSON text null when no destination has the name.
///
/// # Safety
///
/// `name` is null-terminated text, and `out` and `error` are places for one
/// buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_named_destination(
    document: u64,
    name: *const c_char,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let found = entry.lock().named_destination(text(name)?.as_bytes())?;
        let mut json = Json::new();
        match found {
            None => json.null(),
            Some((page, shown)) => {
                json.begin_object();
                json.key("page");
                json.integer(page);
                json.key("view");
                view(&mut json, shown);
                json.end_object();
            }
        }
        give_json(out, json)
    })
}

/// The embedded files as a JSON array of {"name", "file_name",
/// "description"}.
///
/// # Safety
///
/// `out` and `error` are places for one buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_attachments(
    document: u64,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let attachments = entry.lock().attachments()?;
        let mut json = Json::new();
        json.begin_array();
        for attachment in attachments {
            json.begin_object();
            json.key("name");
            json.string(&attachment.name);
            json.key("file_name");
            json.optional_string(attachment.file_name.as_deref());
            json.key("description");
            json.optional_string(attachment.description.as_deref());
            json.end_object();
        }
        json.end_array();
        give_json(out, json)
    })
}

/// The bytes of the embedded file listed under a name; `found` is 0 when no
/// file has the name.
///
/// # Safety
///
/// `name` is null-terminated text, and `found`, `out` and `error` are places
/// for their results.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_attachment_data(
    document: u64,
    name: *const c_char,
    found: *mut i32,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let data = entry.lock().attachment_data(text(name)?)?;
        give(found, i32::from(data.is_some()))?;
        give_bytes(out, data.unwrap_or_default())
    })
}

/// Embed a file under a name, replacing any file listed under it.
/// `file_name` and `description` may be null.
///
/// # Safety
///
/// `name` is null-terminated text, `data` points at `length` bytes,
/// `file_name` and `description` are null-terminated text or null, and
/// `error` is a place for one buffer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_add_attachment(
    document: u64,
    name: *const c_char,
    data: *const u8,
    length: usize,
    file_name: *const c_char,
    description: *const c_char,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let (name, data) = (text(name)?, bytes(data, length)?);
        let (file_name, description) = (optional_text(file_name)?, optional_text(description)?);
        Ok(entry
            .lock()
            .add_attachment(name, data, file_name, description)?)
    })
}

/// Remove the embedded file listed under a name; `removed` is 1 when there
/// was one.
///
/// # Safety
///
/// `name` is null-terminated text, and `removed` and `error` are places for
/// their results.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_remove_attachment(
    document: u64,
    name: *const c_char,
    removed: *mut i32,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let was_there = entry.lock().remove_attachment(text(name)?)?;
        give(removed, i32::from(was_there))
    })
}

/// The text a page shows, in content order, as UTF-8 in `out`.
///
/// # Safety
///
/// `out` and `error` are places for one buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_page_text(
    document: u64,
    page_index: usize,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let text = entry.lock().page_text(page_index)?;
        give_bytes(out, text.into_bytes())
    })
}

/// The words of a page as a JSON array of [left, bottom, right, top, text,
/// block, line, word].
///
/// # Safety
///
/// `out` and `error` are places for one buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_page_words(
    document: u64,
    page_index: usize,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let words = entry.lock().page_words(page_index)?;
        let mut json = Json::new();
        json.begin_array();
        for word in words {
            json.begin_array();
            json.number(word.bounds.left);
            json.number(word.bounds.bottom);
            json.number(word.bounds.right);
            json.number(word.bounds.top);
            json.string(&word.text);
            json.integer(word.block);
            json.integer(word.line);
            json.integer(word.word);
            json.end_array();
        }
        json.end_array();
        give_json(out, json)
    })
}

/// The runs of text of a page that share a line, a font, a size and a
/// color, as a JSON array of {"text", "bounds", "x", "y", "font", "size",
/// "color"}: the origin of the first baseline, and the color as [red,
/// green, blue] from 0 to 255.
///
/// # Safety
///
/// `out` and `error` are places for one buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_page_spans(
    document: u64,
    page_index: usize,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let spans = entry.lock().page_spans(page_index)?;
        let mut json = Json::new();
        json.begin_array();
        for span in spans {
            json.begin_object();
            json.key("text");
            json.string(&span.text);
            json.key("bounds");
            rectangle(&mut json, span.bounds);
            json.key("x");
            json.number(span.x);
            json.key("y");
            json.number(span.y);
            json.key("font");
            json.string(span.font.as_ref());
            json.key("size");
            json.number(span.size);
            json.key("color");
            json.begin_array();
            for part in span.color {
                json.integer(usize::from(part));
            }
            json.end_array();
            json.end_object();
        }
        json.end_array();
        give_json(out, json)
    })
}

/// Find text on a page, ignoring case. The result is a JSON array with one
/// array for each place found, holding a rectangle for each line it touches.
///
/// # Safety
///
/// `needle` is null-terminated text, and `out` and `error` are places for
/// one buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_page_search(
    document: u64,
    page_index: usize,
    needle: *const c_char,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let hits = entry.lock().search_page(page_index, text(needle)?)?;
        let mut json = Json::new();
        json.begin_array();
        for lines in hits {
            json.begin_array();
            for line in lines {
                rectangle(&mut json, line);
            }
            json.end_array();
        }
        json.end_array();
        give_json(out, json)
    })
}

/// Give the renderer a TrueType font, as bytes, to draw text with when a
/// page's own font cannot be drawn; `usable` is 1 when the font can be used.
///
/// # Safety
///
/// `data` points at `length` bytes, and `usable` and `error` are places for
/// their results.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_set_fallback_font(
    document: u64,
    data: *const u8,
    length: usize,
    usable: *mut i32,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let font = bytes(data, length)?.to_vec();
        let accepted = entry.lock().set_fallback_font(font);
        give(usable, i32::from(accepted))
    })
}

/// Render one rectangle of a page's image at `scale` pixels per point: the
/// pixels from column `left` and row `top`, `width` columns across and
/// `height` rows down, as RGBA rows from the top with no padding. A
/// rectangle that reaches past the image is cut to it, so `out_width` and
/// `out_height` may be smaller than asked for. Pass a `width` and `height`
/// of 0 for the whole page.
///
/// # Safety
///
/// `out_width`, `out_height`, `pixels` and `error` are places for their
/// results.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_page_render(
    document: u64,
    page_index: usize,
    scale: f64,
    left: usize,
    top: usize,
    width: usize,
    height: usize,
    out_width: *mut usize,
    out_height: *mut usize,
    pixels: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let image = if width == 0 && height == 0 {
            entry.lock().render_page(page_index, scale)?
        } else {
            let region = engine::PixelRegion {
                left,
                top,
                width,
                height,
            };
            entry.lock().render_page_region(page_index, scale, region)?
        };
        give(out_width, image.width())?;
        give(out_height, image.height())?;
        give_bytes(pixels, image.data().to_vec())
    })
}

/// Read the words on a page's image with the built-in OCR model, for a
/// scanned page. The page is rendered at `dpi` pixels per inch, or fewer
/// when it is very large. The result is a JSON array of [left, bottom,
/// right, top, text, block, line, word, confidence], positions in the
/// page's own space and confidence from 0 to 1, in reading order.
///
/// # Safety
///
/// `out` and `error` are places for one buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_page_recognize(
    document: u64,
    page_index: usize,
    dpi: f64,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        if !(dpi.is_finite() && dpi > 0.0) {
            return Err(Failure::argument("dpi is a positive number"));
        }
        let shown = page(&entry.lock(), page_index)?;
        let (width, height) = shown.view_size();
        let area = (width * height).max(1.0);
        let scale = (dpi / 72.0).min((MAX_OCR_PIXELS / area).sqrt());
        let recognizer = plain_ocr_engine::Recognizer::embedded()?;
        // The document is held only while the page is drawn, not while it
        // is read.
        let image = entry.lock().render_page(page_index, scale)?;
        let gray = plain_ocr_engine::GrayImage::new(image.width(), image.height(), image.gray())?;
        drop(image);
        let read = recognizer.recognize(&gray);
        let mut json = Json::new();
        json.begin_array();
        for (line_number, line) in read.lines.iter().enumerate() {
            for (word_number, word) in line.words.iter().enumerate() {
                // From pixels of the displayed page to its points, then to
                // the page's own space, which a rotation turns about.
                let corner =
                    |x: usize, y: usize| shown.from_view(x as f64 / scale, y as f64 / scale);
                let (x0, y0) = corner(word.bounds.left, word.bounds.top);
                let (x1, y1) = corner(word.bounds.right, word.bounds.bottom);
                json.begin_array();
                json.number(x0.min(x1));
                json.number(y0.min(y1));
                json.number(x0.max(x1));
                json.number(y0.max(y1));
                json.string(&word.text);
                json.integer(line.block);
                json.integer(line_number);
                json.integer(word_number);
                json.number(f64::from(word.confidence));
                json.end_array();
            }
        }
        json.end_array();
        give_json(out, json)
    })
}

/// How many objects the document refers to cannot be read; saving leaves
/// them out.
///
/// # Safety
///
/// `count` and `error` are places for their results.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_unreadable_objects(
    document: u64,
    count: *mut usize,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let unreadable = entry.lock().unreadable_objects();
        give(count, unreadable)
    })
}

/// Set a page's display rotation, clockwise, to a multiple of 90 degrees.
///
/// # Safety
///
/// `error` is a place for one buffer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_page_set_rotation(
    document: u64,
    page_index: usize,
    degrees: i32,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        Ok(entry.lock().set_page_rotation(page_index, degrees)?)
    })
}

/// Insert a blank page, sized in points, before the page with the given
/// index, or at the end when the index is the page count.
///
/// # Safety
///
/// `error` is a place for one buffer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_insert_blank_page(
    document: u64,
    page_index: usize,
    width: f64,
    height: f64,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        Ok(entry.lock().insert_blank_page(page_index, width, height)?)
    })
}

/// Break a page in two at a height in points from the bottom of the
/// unrotated page: what lies below moves to the top of a new page that
/// follows.
///
/// # Safety
///
/// `error` is a place for one buffer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_page_break(
    document: u64,
    page_index: usize,
    height: f64,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        Ok(entry.lock().break_page(page_index, height)?)
    })
}

/// Keep only the pages with the given zero-based indexes, in that order:
/// this reorders, removes and repeats pages.
///
/// # Safety
///
/// `indexes` points at `count` values, and `error` is a place for one
/// buffer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_select_pages(
    document: u64,
    indexes: *const usize,
    count: usize,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        Ok(entry.lock().select_pages(numbers(indexes, count)?)?)
    })
}

/// Join the pages into one tall page, in order from top to bottom, each
/// as it is displayed. With `trim_blank_space` not 0, the blank space
/// above and below what each page shows is left out, as are pages that
/// show nothing, and `gap` points are put between the pages. A document
/// too long for one page of 200 inches becomes several tall pages.
///
/// `counts` receives three numbers: the pages the document has now, the
/// original pages placed, and the blank pages left out.
///
/// # Safety
///
/// `counts` is null or points at room for three numbers, and `error` is a
/// place for one buffer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_join_pages(
    document: u64,
    trim_blank_space: i32,
    gap: f64,
    counts: *mut usize,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let options = engine::JoinOptions {
            trim_blank_space: trim_blank_space != 0,
            gap,
        };
        let report = entry.lock().join_pages(options)?;
        if !counts.is_null() {
            // SAFETY: the caller passes null or room for three numbers.
            unsafe {
                counts.write(report.pages);
                counts.add(1).write(report.joined);
                counts.add(2).write(report.blank_left_out);
            }
        }
        Ok(())
    })
}

/// Remove what a page shows inside areas, four numbers each, and paint each
/// area with a color from 0 to 1 when `fill` is not 0. With `annotations`
/// not 0, annotations that reach into an area go too, as redaction needs;
/// pass 0 when changing what a page shows and not hiding it.
///
/// The result is a JSON object of counts: "glyphs", "images", "graphics",
/// "kept_images", "still_used", "annotations" and "kept_forms".
///
/// # Safety
///
/// `area_values` points at `value_count` numbers, and `out` and `error` are
/// places for one buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_page_redact(
    document: u64,
    page_index: usize,
    area_values: *const f64,
    value_count: usize,
    fill: i32,
    red: f64,
    green: f64,
    blue: f64,
    annotations: i32,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let areas = areas(numbers(area_values, value_count)?)?;
        let fill = (fill != 0).then_some([red, green, blue]);
        let result = if annotations != 0 {
            entry.lock().redact(page_index, &areas, fill)?
        } else {
            entry.lock().erase(page_index, &areas, fill)?
        };
        let counts = [
            ("glyphs", result.glyphs),
            ("images", result.images),
            ("graphics", result.graphics),
            ("kept_images", result.kept_images),
            ("still_used", result.still_used),
            ("annotations", result.annotations),
            ("kept_forms", result.kept_forms),
        ];
        let mut json = Json::new();
        json.begin_object();
        for (name, count) in counts {
            json.key(name);
            json.integer(count);
        }
        json.end_object();
        give_json(out, json)
    })
}

fn standard_font(name: &str) -> Outcome<engine::StandardFont> {
    engine::StandardFont::from_name(name)
        .ok_or_else(|| Failure::argument(format!("not a standard font: {name:?}")))
}

/// The width in points of text shown in a standard 14 font at a size, as
/// `pop_page_insert_text` shows it.
///
/// # Safety
///
/// `text_value` and `font` are null-terminated text, and `width` and
/// `error` are places for their results.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_text_width(
    text_value: *const c_char,
    font: *const c_char,
    size: f64,
    width: *mut f64,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let font = standard_font(text(font)?)?;
        give(width, font.text_width(text(text_value)?, size))
    })
}

/// Show text on a page in a standard 14 font, from (x, y), the start of its
/// first baseline; `width` receives the width of its widest line. Each line
/// feed starts a line 1.2 times the size lower. The color is from 0 to 1.
///
/// # Safety
///
/// `text_value` and `font` are null-terminated text, and `width` and
/// `error` are places for their results.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_page_insert_text(
    document: u64,
    page_index: usize,
    x: f64,
    y: f64,
    text_value: *const c_char,
    font: *const c_char,
    size: f64,
    red: f64,
    green: f64,
    blue: f64,
    width: *mut f64,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let font = standard_font(text(font)?)?;
        let color = [red, green, blue];
        let widest =
            entry
                .lock()
                .insert_text(page_index, (x, y), text(text_value)?, font, size, color)?;
        give(width, widest)
    })
}

/// The document, with the changes made to it, as the bytes of a new file.
/// An encrypted document stays encrypted the way it was.
///
/// # Safety
///
/// `out` and `error` are places for one buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_save(
    document: u64,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let data = entry.lock().save()?;
        give_bytes(out, data)
    })
}

/// The document as `pop_document_save` writes it, without any encryption.
///
/// # Safety
///
/// `out` and `error` are places for one buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_save_decrypted(
    document: u64,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let data = entry.lock().save_decrypted()?;
        give_bytes(out, data)
    })
}

/// The document as `pop_document_save` writes it, protected with AES-256.
/// `permissions` has a bit set for each permission the user password
/// grants, from bit 0: print, modify, copy, annotate, fill forms, extract
/// for accessibility, assemble, print in high quality.
///
/// # Safety
///
/// `user_password` and `owner_password` are null-terminated text, and `out`
/// and `error` are places for one buffer each.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_save_encrypted(
    document: u64,
    user_password: *const c_char,
    owner_password: *const c_char,
    permissions: u32,
    out: *mut PopBuffer,
    error: *mut PopBuffer,
) -> i32 {
    run(error, || {
        let entry = entry(document)?;
        let has = |bit: u32| permissions & (1 << bit) != 0;
        let granted = engine::Permissions {
            print: has(0),
            modify: has(1),
            copy: has(2),
            annotate: has(3),
            fill_forms: has(4),
            extract_for_accessibility: has(5),
            assemble: has(6),
            print_high_quality: has(7),
        };
        let (user, owner) = (text(user_password)?, text(owner_password)?);
        let data = entry.lock().save_encrypted(user, owner, granted)?;
        give_bytes(out, data)
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::ffi::CString;

    fn empty() -> PopBuffer {
        PopBuffer {
            data: std::ptr::null_mut(),
            length: 0,
        }
    }

    /// Copy a buffer's bytes out and free it.
    fn take(buffer: PopBuffer) -> Vec<u8> {
        let copy = if buffer.data.is_null() {
            Vec::new()
        } else {
            unsafe { std::slice::from_raw_parts(buffer.data, buffer.length) }.to_vec()
        };
        unsafe { pop_buffer_free(buffer) };
        copy
    }

    fn take_text(buffer: PopBuffer) -> String {
        String::from_utf8(take(buffer)).expect("UTF-8")
    }

    /// A one-page document showing a line of text.
    fn sample() -> u64 {
        let (mut document, mut error) = (0, empty());
        unsafe {
            assert_eq!(pop_document_new(&mut document, &mut error), POP_OK);
            let status = pop_document_insert_blank_page(document, 0, 612.0, 792.0, &mut error);
            assert_eq!(status, POP_OK);
            let (words, font) = (
                CString::new("Hello bridge").unwrap(),
                CString::new("Helvetica").unwrap(),
            );
            let mut width = 0.0;
            let status = pop_page_insert_text(
                document,
                0,
                72.0,
                700.0,
                words.as_ptr(),
                font.as_ptr(),
                12.0,
                0.0,
                0.0,
                0.0,
                &mut width,
                &mut error,
            );
            assert_eq!(status, POP_OK);
            assert!(width > 0.0);
        }
        document
    }

    #[test]
    fn saves_and_reopens_a_document_with_its_text() {
        let document = sample();
        let (mut saved, mut error) = (empty(), empty());
        assert_eq!(
            unsafe { pop_document_save(document, &mut saved, &mut error) },
            POP_OK
        );
        pop_document_close(document);
        let saved = take(saved);
        assert!(saved.starts_with(b"%PDF-"));

        let mut reopened = 0;
        let status = unsafe {
            pop_document_open_data(
                saved.as_ptr(),
                saved.len(),
                std::ptr::null(),
                &mut reopened,
                &mut error,
            )
        };
        assert_eq!(status, POP_OK);
        let mut pages = empty();
        assert_eq!(
            unsafe { pop_document_pages(reopened, &mut pages, &mut error) },
            POP_OK
        );
        let pages = take_text(pages);
        assert!(pages.contains("\"width\":612"), "{pages}");
        let mut shown = empty();
        assert_eq!(
            unsafe { pop_page_text(reopened, 0, &mut shown, &mut error) },
            POP_OK
        );
        assert!(take_text(shown).contains("Hello bridge"));

        let needle = CString::new("BRIDGE").unwrap();
        let mut hits = empty();
        let status =
            unsafe { pop_page_search(reopened, 0, needle.as_ptr(), &mut hits, &mut error) };
        assert_eq!(status, POP_OK);
        assert!(take_text(hits).starts_with("[[["));
        pop_document_close(reopened);
    }

    #[test]
    fn renders_a_region_as_rgba() {
        let document = sample();
        let (mut width, mut height) = (0, 0);
        let (mut pixels, mut error) = (empty(), empty());
        let status = unsafe {
            pop_page_render(
                document,
                0,
                1.0,
                10,
                20,
                100,
                50,
                &mut width,
                &mut height,
                &mut pixels,
                &mut error,
            )
        };
        assert_eq!(status, POP_OK);
        assert_eq!((width, height), (100, 50));
        assert_eq!(take(pixels).len(), 100 * 50 * 4);
        pop_document_close(document);
    }

    #[test]
    fn reports_failures_with_a_message() {
        let mut error = empty();
        let mut out = empty();
        let status = unsafe { pop_document_pages(987_654, &mut out, &mut error) };
        assert_eq!(status, POP_NO_DOCUMENT);
        assert!(!take_text(error).is_empty());

        let mut document = 0;
        let mut error = empty();
        let junk = b"not a pdf";
        let status = unsafe {
            pop_document_open_data(
                junk.as_ptr(),
                junk.len(),
                std::ptr::null(),
                &mut document,
                &mut error,
            )
        };
        assert_eq!(status, POP_FAILED);
        assert!(!take_text(error).is_empty());
    }

    #[test]
    fn replaces_the_outline() {
        let document = sample();
        let mut error = empty();
        let title = CString::new("Start").unwrap();
        unsafe {
            assert_eq!(pop_outline_begin(document, &mut error), POP_OK);
            let status = pop_outline_add(
                document,
                1,
                title.as_ptr(),
                0,
                std::ptr::null(),
                f64::NAN,
                f64::NAN,
                f64::NAN,
                &mut error,
            );
            assert_eq!(status, POP_OK);
            assert_eq!(pop_outline_commit(document, &mut error), POP_OK);
        }
        let mut outline = empty();
        assert_eq!(
            unsafe { pop_document_outline(document, &mut outline, &mut error) },
            POP_OK
        );
        let outline = take_text(outline);
        assert!(outline.contains("\"title\":\"Start\""), "{outline}");
        assert!(outline.contains("\"page\":0"), "{outline}");
        pop_document_close(document);
    }

    #[test]
    fn has_an_ocr_model() {
        let (mut out, mut error) = (empty(), empty());
        assert_eq!(unsafe { pop_ocr_model_id(&mut out, &mut error) }, POP_OK);
        assert!(!take_text(out).is_empty());
    }
}
