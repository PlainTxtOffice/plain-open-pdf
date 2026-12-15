//! C functions behind `include/plain_open_pdf_core.h`, called from Swift.
//!
//! Keep this crate thin: it converts values and catches panics, and holds no
//! document logic. Every function catches a panic from the core and reports
//! a failure instead, because a damaged PDF must not end the app.
//!
//! Functions that can fail return 0 for success or the number of a
//! `CoreError`. A buffer handed to the caller (`PopBuffer`) is freed with
//! `pop_buffer_free` and nothing else.

use std::ffi::{CStr, CString, c_char};
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::sync::OnceLock;

use plain_open_pdf_tablet_core as core;
use plain_open_pdf_tablet_core::CoreError;

/// The core's version, ending in a zero byte, built once at compile time.
const VERSION: &CStr =
    match CStr::from_bytes_with_nul(concat!(env!("CARGO_PKG_VERSION"), "\0").as_bytes()) {
        Ok(version) => version,
        Err(_) => panic!("the version holds a zero byte"),
    };

/// Bytes owned by the core and lent to the caller until `pop_buffer_free`.
#[repr(C)]
pub struct PopBuffer {
    /// The first byte, or null when the buffer is empty.
    pub data: *mut u8,
    /// How many bytes `data` holds.
    pub length: usize,
}

impl PopBuffer {
    const EMPTY: Self = Self {
        data: std::ptr::null_mut(),
        length: 0,
    };

    fn new(bytes: Vec<u8>) -> Self {
        if bytes.is_empty() {
            return Self::EMPTY;
        }
        let boxed = bytes.into_boxed_slice();
        let length = boxed.len();
        Self {
            data: Box::into_raw(boxed).cast::<u8>(),
            length,
        }
    }
}

/// Run `body`, giving the code of its error, or of `CoreError::Internal`
/// when it panics.
fn guarded(body: impl FnOnce() -> Result<(), CoreError>) -> i32 {
    match catch_unwind(AssertUnwindSafe(body)) {
        Ok(Ok(())) => 0,
        Ok(Err(error)) => error.code(),
        Err(_) => CoreError::Internal.code(),
    }
}

/// The core's version as a C string. The text lives as long as the program;
/// the caller must not free it.
#[unsafe(no_mangle)]
pub extern "C" fn pop_core_version() -> *const c_char {
    VERSION.as_ptr()
}

/// The licence notices as a C string. The text lives as long as the program;
/// the caller must not free it.
#[unsafe(no_mangle)]
pub extern "C" fn pop_core_notices() -> *const c_char {
    static NOTICES: OnceLock<CString> = OnceLock::new();
    NOTICES
        .get_or_init(|| CString::new(core::notices()).unwrap_or_default())
        .as_ptr()
}

/// 1 when the PDF and OCR engines work in this build, otherwise 0.
#[unsafe(no_mangle)]
pub extern "C" fn pop_core_self_check() -> i32 {
    catch_unwind(AssertUnwindSafe(core::self_check)).map_or(0, i32::from)
}

/// Free a buffer the core handed out. Freeing an empty buffer does nothing.
///
/// # Safety
///
/// `buffer` must come from a function of this library and must not have
/// been freed before.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_buffer_free(buffer: PopBuffer) {
    if buffer.data.is_null() {
        return;
    }
    let slice = std::ptr::slice_from_raw_parts_mut(buffer.data, buffer.length);
    // SAFETY: the caller promises the buffer came from `PopBuffer::new`,
    // which made it from a boxed slice of exactly this length, and that it
    // is freed once.
    drop(unsafe { Box::from_raw(slice) });
}

/// Copy `length` bytes at `data` into a vector. A null pointer or zero
/// length gives an empty one.
///
/// # Safety
///
/// `data` must be null or point to `length` readable bytes.
unsafe fn copy_bytes(data: *const u8, length: usize) -> Vec<u8> {
    if data.is_null() || length == 0 {
        return Vec::new();
    }
    // SAFETY: the caller promises `data` points to `length` readable bytes.
    unsafe { std::slice::from_raw_parts(data, length) }.to_vec()
}

/// The text of a C string, or an empty string for a null pointer.
///
/// # Safety
///
/// `text` must be null or a zero-terminated string.
unsafe fn text_or_empty(text: *const c_char) -> String {
    if text.is_null() {
        return String::new();
    }
    // SAFETY: the caller promises a zero-terminated string.
    unsafe { CStr::from_ptr(text) }
        .to_string_lossy()
        .into_owned()
}

/// Open the PDF in the `length` bytes at `data`, which are copied.
/// `password` is a UTF-8 C string, or null for none. On success
/// `*out_document` names the document; close it with `pop_document_close`.
///
/// # Safety
///
/// `data` must be null or point to `length` readable bytes, `password` must
/// be null or a zero-terminated string, and `out_document` must be null or
/// point to writable memory for one number.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_open(
    data: *const u8,
    length: usize,
    password: *const c_char,
    out_document: *mut u64,
) -> i32 {
    if out_document.is_null() {
        return CoreError::Internal.code();
    }
    // SAFETY: the caller's promise is the one `copy_bytes` needs.
    let bytes = unsafe { copy_bytes(data, length) };
    // SAFETY: the caller's promise is the one `text_or_empty` needs.
    let password = unsafe { text_or_empty(password) };
    let mut opened = 0;
    let code = guarded(|| {
        opened = core::open(bytes, &password)?;
        Ok(())
    });
    if code == 0 {
        // SAFETY: checked above to be non-null; the caller promises it is
        // writable.
        unsafe { out_document.write(opened) };
    }
    code
}

/// Open the PDF in the file at `path`, a UTF-8 C string. The core reads the
/// file itself, so the app never holds its bytes. `password` and
/// `out_document` are as for `pop_document_open`.
///
/// # Safety
///
/// `path` must be a zero-terminated string, `password` must be null or a
/// zero-terminated string, and `out_document` must be null or point to
/// writable memory for one number.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_open_file(
    path: *const c_char,
    password: *const c_char,
    out_document: *mut u64,
) -> i32 {
    if out_document.is_null() || path.is_null() {
        return CoreError::Internal.code();
    }
    // SAFETY: checked above to be non-null; the caller promises a
    // zero-terminated string.
    let path = unsafe { CStr::from_ptr(path) }
        .to_string_lossy()
        .into_owned();
    // SAFETY: the caller's promise is the one `text_or_empty` needs.
    let password = unsafe { text_or_empty(password) };
    let mut opened = 0;
    let code = guarded(|| {
        opened = core::open_file(std::path::Path::new(&path), &password)?;
        Ok(())
    });
    if code == 0 {
        // SAFETY: checked above to be non-null; the caller promises it is
        // writable.
        unsafe { out_document.write(opened) };
    }
    code
}

/// Forget a document. Closing a number that names nothing does nothing.
#[unsafe(no_mangle)]
pub extern "C" fn pop_document_close(document: u64) {
    let _ = catch_unwind(AssertUnwindSafe(|| core::close(document)));
}

/// The size of every page as it is displayed, in points. On success
/// `*out_sizes` holds two 64-bit floating-point numbers for each page, its
/// width then its height, in the byte order of the machine.
///
/// # Safety
///
/// `out_sizes` must be null or point to writable memory for one `PopBuffer`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_page_sizes(document: u64, out_sizes: *mut PopBuffer) -> i32 {
    if out_sizes.is_null() {
        return CoreError::Internal.code();
    }
    let mut bytes = Vec::new();
    let code = guarded(|| {
        for (width, height) in core::page_sizes(document)? {
            bytes.extend_from_slice(&width.to_ne_bytes());
            bytes.extend_from_slice(&height.to_ne_bytes());
        }
        Ok(())
    });
    if code == 0 {
        // SAFETY: checked above to be non-null; the caller promises it is
        // writable.
        unsafe { out_sizes.write(PopBuffer::new(bytes)) };
    }
    code
}

/// Draw a page at `scale` pixels for each point, or smaller when the image
/// would be too large. On success `*out_pixels` holds four bytes for each
/// pixel, red, green, blue, and alpha, row by row from the top left, and
/// `*out_width` and `*out_height` give the image's size.
///
/// # Safety
///
/// Each `out_` pointer must be null or point to writable memory for its
/// type.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_render_page(
    document: u64,
    page: u32,
    scale: f64,
    out_width: *mut u32,
    out_height: *mut u32,
    out_pixels: *mut PopBuffer,
) -> i32 {
    if out_width.is_null() || out_height.is_null() || out_pixels.is_null() {
        return CoreError::Internal.code();
    }
    let mut drawn = None;
    let code = guarded(|| {
        drawn = Some(core::render_page(document, page as usize, scale)?);
        Ok(())
    });
    if let Some(pixels) = drawn {
        // SAFETY: all three were checked above to be non-null; the caller
        // promises they are writable.
        unsafe {
            out_width.write(pixels.width);
            out_height.write(pixels.height);
            out_pixels.write(PopBuffer::new(pixels.rgba));
        }
    }
    code
}

/// Read the text on a page's image with the built-in OCR model. On success
/// `*out_text` holds the text as UTF-8, without a zero byte at the end.
///
/// # Safety
///
/// `out_text` must be null or point to writable memory for one `PopBuffer`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_recognize_page(
    document: u64,
    page: u32,
    out_text: *mut PopBuffer,
) -> i32 {
    if out_text.is_null() {
        return CoreError::Internal.code();
    }
    let mut text = String::new();
    let code = guarded(|| {
        text = core::recognize_page(document, page as usize)?;
        Ok(())
    });
    if code == 0 {
        // SAFETY: checked above to be non-null; the caller promises it is
        // writable.
        unsafe { out_text.write(PopBuffer::new(text.into_bytes())) };
    }
    code
}

/// Hand `text` to the caller through `out_text` when `code` is 0.
///
/// # Safety
///
/// `out_text` must point to writable memory for one `PopBuffer`.
unsafe fn give_text(code: i32, text: String, out_text: *mut PopBuffer) -> i32 {
    if code == 0 {
        // SAFETY: the caller promises `out_text` is writable.
        unsafe { out_text.write(PopBuffer::new(text.into_bytes())) };
    }
    code
}

/// The document's outline as UTF-8 text, one bookmark a line: its level
/// from 1, the page it leads to from 0 or `-`, how far down that page in
/// points or `-`, and its title, with tabs between them.
///
/// # Safety
///
/// `out_text` must be null or point to writable memory for one `PopBuffer`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_outline(document: u64, out_text: *mut PopBuffer) -> i32 {
    if out_text.is_null() {
        return CoreError::Internal.code();
    }
    let mut text = String::new();
    let code = guarded(|| {
        text = core::outline_lines(document)?;
        Ok(())
    });
    // SAFETY: checked above to be non-null.
    unsafe { give_text(code, text, out_text) }
}

/// The links on a page as UTF-8 text, one a line: left, top, right, bottom
/// in points from the top left of the displayed page, the kind (`page`,
/// `uri`, or `other`), the page it leads to or `-`, how far down that page
/// or `-`, and the address, with tabs between them.
///
/// # Safety
///
/// `out_text` must be null or point to writable memory for one `PopBuffer`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_links(
    document: u64,
    page: u32,
    out_text: *mut PopBuffer,
) -> i32 {
    if out_text.is_null() {
        return CoreError::Internal.code();
    }
    let mut text = String::new();
    let code = guarded(|| {
        text = core::links_lines(document, page as usize)?;
        Ok(())
    });
    // SAFETY: checked above to be non-null.
    unsafe { give_text(code, text, out_text) }
}

/// The words on a page as UTF-8 text, one a line: left, top, right, bottom
/// in points from the top left of the displayed page, the word's block,
/// its line within the block, and its text, with tabs between them.
///
/// # Safety
///
/// `out_text` must be null or point to writable memory for one `PopBuffer`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_words(
    document: u64,
    page: u32,
    out_text: *mut PopBuffer,
) -> i32 {
    if out_text.is_null() {
        return CoreError::Internal.code();
    }
    let mut text = String::new();
    let code = guarded(|| {
        text = core::page_words_lines(document, page as usize)?;
        Ok(())
    });
    // SAFETY: checked above to be non-null.
    unsafe { give_text(code, text, out_text) }
}

/// Where `needle`, a UTF-8 C string, is found on a page, ignoring case, as
/// UTF-8 text with one rectangle a line: the place's number on the page
/// from 0, then left, top, right, bottom in points from the top left of the
/// displayed page, with tabs between them.
///
/// # Safety
///
/// `needle` must be null or a zero-terminated string, and `out_text` must
/// be null or point to writable memory for one `PopBuffer`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_search(
    document: u64,
    page: u32,
    needle: *const c_char,
    out_text: *mut PopBuffer,
) -> i32 {
    if out_text.is_null() {
        return CoreError::Internal.code();
    }
    // SAFETY: the caller's promise is the one `text_or_empty` needs.
    let needle = unsafe { text_or_empty(needle) };
    let mut text = String::new();
    let code = guarded(|| {
        text = core::search_page_lines(document, page as usize, &needle)?;
        Ok(())
    });
    // SAFETY: checked above to be non-null.
    unsafe { give_text(code, text, out_text) }
}

/// The areas a selection covers: `area_count` rectangles of four numbers
/// each, left, top, right and bottom, in points from the displayed page's
/// top left.
///
/// # Safety
///
/// `areas` must be null or point to `4 * area_count` numbers.
unsafe fn view_areas(areas: *const f64, area_count: u32) -> Vec<core::ViewRect> {
    let count = usize::try_from(area_count).unwrap_or(0);
    if areas.is_null() || count == 0 {
        return Vec::new();
    }
    // SAFETY: the caller promises `4 * area_count` readable numbers.
    let numbers = unsafe { std::slice::from_raw_parts(areas, count * 4) };
    numbers
        .as_chunks::<4>()
        .0
        .iter()
        .map(|area| core::ViewRect {
            left: area[0],
            top: area[1],
            right: area[2],
            bottom: area[3],
        })
        .collect()
}

/// The text of the run the selected areas cover most, as UTF-8 text, to
/// show where the user types its replacement. Returns
/// `POP_ERROR_NO_EDITABLE_TEXT` when they cover no text the page shows.
///
/// # Safety
///
/// `areas` must be null or point to `4 * area_count` numbers, and
/// `out_text` must be null or point to writable memory for one `PopBuffer`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_selected_text_run(
    document: u64,
    page: u32,
    areas: *const f64,
    area_count: u32,
    out_text: *mut PopBuffer,
) -> i32 {
    if out_text.is_null() {
        return CoreError::Internal.code();
    }
    // SAFETY: the caller promises `4 * area_count` readable numbers.
    let areas = unsafe { view_areas(areas, area_count) };
    let mut text = String::new();
    let code = guarded(|| {
        let page = usize::try_from(page).map_err(|_| CoreError::PageOutOfRange)?;
        text = core::selected_run_text(document, page, &areas)?.ok_or(CoreError::NoEditableText)?;
        Ok(())
    });
    // SAFETY: checked above to be non-null.
    unsafe { give_text(code, text, out_text) }
}

/// Replace the run of text the selected areas cover most with `text`, a
/// UTF-8 C string; empty or null text removes the run. It stays on one
/// line and is made smaller when longer. The file changes only when it is
/// saved. Returns `POP_ERROR_NO_EDITABLE_TEXT` when the areas cover no
/// text the page shows.
///
/// # Safety
///
/// `areas` must be null or point to `4 * area_count` numbers, and `text`
/// must be null or a zero-terminated string.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_replace_text(
    document: u64,
    page: u32,
    areas: *const f64,
    area_count: u32,
    text: *const c_char,
) -> i32 {
    // SAFETY: the caller promises `4 * area_count` readable numbers.
    let areas = unsafe { view_areas(areas, area_count) };
    // SAFETY: the caller promises null or a zero-terminated string.
    let text = unsafe { text_or_empty(text) };
    guarded(|| {
        let page = usize::try_from(page).map_err(|_| CoreError::PageOutOfRange)?;
        core::replace_selected_text(document, page, &areas, &text)?;
        Ok(())
    })
}

/// The notes kept inside the document, as UTF-8 text; empty when it has none.
///
/// # Safety
///
/// `out_text` must be null or point to writable memory for one `PopBuffer`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_notes(document: u64, out_text: *mut PopBuffer) -> i32 {
    if out_text.is_null() {
        return CoreError::Internal.code();
    }
    let mut text = String::new();
    let code = guarded(|| {
        text = core::notes(document)?;
        Ok(())
    });
    // SAFETY: checked above to be non-null.
    unsafe { give_text(code, text, out_text) }
}

/// Put `text`, a UTF-8 C string, in the document as its notes. Empty or
/// null text removes the notes. The file changes only when it is saved.
///
/// # Safety
///
/// `text` must be null or a zero-terminated string.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_set_notes(document: u64, text: *const c_char) -> i32 {
    // SAFETY: the caller's promise is the one `text_or_empty` needs.
    let text = unsafe { text_or_empty(text) };
    guarded(|| core::set_notes(document, &text))
}

/// Write the document, with its changes, to the file at `path`, a UTF-8 C
/// string, and check that what was written opens again. `path` is a new
/// file, not the original. On success `*out_left_out` is how many damaged
/// parts of the original could not be read and were left out.
///
/// # Safety
///
/// `path` must be null or a zero-terminated string, and `out_left_out` must
/// be null or point to writable memory for one number.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_save_file(
    document: u64,
    path: *const c_char,
    out_left_out: *mut u32,
) -> i32 {
    if path.is_null() || out_left_out.is_null() {
        return CoreError::Internal.code();
    }
    // SAFETY: checked above to be non-null; the caller promises a
    // zero-terminated string.
    let path = unsafe { text_or_empty(path) };
    let mut left_out = 0;
    let code = guarded(|| {
        left_out = core::save_to_file(document, std::path::Path::new(&path))?;
        Ok(())
    });
    if code == 0 {
        // SAFETY: checked above to be non-null; the caller promises it is
        // writable.
        unsafe { out_left_out.write(u32::try_from(left_out).unwrap_or(u32::MAX)) };
    }
    code
}

/// Write a copy of the document to the new file at `path`, a UTF-8 C
/// string, with its pages joined into one tall page, and check that it
/// opens. With `trim_blank_space` not 0, the blank space above and below
/// what each page shows, and pages that show nothing, are left out. The
/// open document keeps its pages. On success `out_counts` receives three
/// numbers: the copy's pages, the pages placed, and the blank pages left out.
///
/// # Safety
///
/// `path` must be null or a zero-terminated string, and `out_counts` must
/// be null or point to writable memory for three numbers.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_save_continuous_file(
    document: u64,
    path: *const c_char,
    trim_blank_space: i32,
    out_counts: *mut u32,
) -> i32 {
    if path.is_null() || out_counts.is_null() {
        return CoreError::Internal.code();
    }
    // SAFETY: checked above to be non-null; the caller promises a
    // zero-terminated string.
    let path = unsafe { text_or_empty(path) };
    let mut joined = None;
    let code = guarded(|| {
        joined = Some(core::save_continuous_copy(
            document,
            std::path::Path::new(&path),
            trim_blank_space != 0,
        )?);
        Ok(())
    });
    if let (0, Some(joined)) = (code, joined) {
        let count = |value: usize| u32::try_from(value).unwrap_or(u32::MAX);
        // SAFETY: checked above to be non-null; the caller promises room
        // for three numbers.
        unsafe {
            out_counts.write(count(joined.pages));
            out_counts.add(1).write(count(joined.joined));
            out_counts.add(2).write(count(joined.blank_left_out));
        }
    }
    code
}

/// Write a copy of the document for printing to the file at `path`, a UTF-8
/// C string: as it is now and without password protection. Delete the copy
/// when printing is done.
///
/// # Safety
///
/// `path` must be null or a zero-terminated string.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_print_file(document: u64, path: *const c_char) -> i32 {
    if path.is_null() {
        return CoreError::Internal.code();
    }
    // SAFETY: checked above to be non-null; the caller promises a
    // zero-terminated string.
    let path = unsafe { text_or_empty(path) };
    guarded(|| core::write_print_copy(document, std::path::Path::new(&path)))
}

/// Tell the core the folder, a UTF-8 C string, where it keeps what it reads
/// from page images: the app's cache folder.
///
/// # Safety
///
/// `folder` must be null or a zero-terminated string.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_core_set_cache_folder(folder: *const c_char) {
    // SAFETY: the caller's promise is the one `text_or_empty` needs.
    let folder = unsafe { text_or_empty(folder) };
    if folder.is_empty() {
        return;
    }
    let _ = catch_unwind(AssertUnwindSafe(|| {
        core::set_cache_folder(std::path::Path::new(&folder));
    }));
}

/// Read a page's image with the OCR model and keep its words, so that the
/// words and search results of the page include them. On success
/// `*out_words` is how many words were read.
///
/// # Safety
///
/// `out_words` must be null or point to writable memory for one number.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pop_document_recognize_words(
    document: u64,
    page: u32,
    out_words: *mut u32,
) -> i32 {
    if out_words.is_null() {
        return CoreError::Internal.code();
    }
    let mut words = 0;
    let code = guarded(|| {
        words = core::recognize_words(document, page as usize)?;
        Ok(())
    });
    if code == 0 {
        // SAFETY: checked above to be non-null; the caller promises it is
        // writable.
        unsafe { out_words.write(u32::try_from(words).unwrap_or(u32::MAX)) };
    }
    code
}

/// 1 when reading the page's image would add text: the page has none of
/// its own and has not been read. 0 otherwise, and when the page cannot be
/// read.
#[unsafe(no_mangle)]
pub extern "C" fn pop_document_needs_recognition(document: u64, page: u32) -> i32 {
    let mut needed = false;
    let code = guarded(|| {
        needed = core::needs_recognition(document, page as usize)?;
        Ok(())
    });
    i32::from(code == 0 && needed)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_buffer_round_trips_and_frees() {
        let buffer = PopBuffer::new(vec![1, 2, 3]);
        assert_eq!(buffer.length, 3);
        // SAFETY: the buffer was just made by `PopBuffer::new`.
        let copy = unsafe { copy_bytes(buffer.data, buffer.length) };
        assert_eq!(copy, [1, 2, 3]);
        // SAFETY: the buffer came from `PopBuffer::new` and is freed once.
        unsafe { pop_buffer_free(buffer) };
        // SAFETY: an empty buffer is always safe to free.
        unsafe { pop_buffer_free(PopBuffer::new(Vec::new())) };
    }

    #[test]
    fn opening_rubbish_reports_an_invalid_document() {
        let rubbish = b"not a pdf";
        let mut document = 0;
        // SAFETY: the pointers name live local values of the right size.
        let code = unsafe {
            pop_document_open(
                rubbish.as_ptr(),
                rubbish.len(),
                std::ptr::null(),
                &mut document,
            )
        };
        assert_eq!(code, CoreError::InvalidDocument.code());
        assert_eq!(document, 0);
    }

    #[test]
    fn null_outputs_are_refused() {
        // SAFETY: null outputs are allowed and checked.
        let code = unsafe { pop_document_page_sizes(1, std::ptr::null_mut()) };
        assert_eq!(code, CoreError::Internal.code());
    }
}
