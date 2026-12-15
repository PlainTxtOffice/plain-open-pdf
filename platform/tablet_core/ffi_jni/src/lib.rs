//! JNI functions behind `com.plaintxtoffice.plainopenpdf.core.NativeCore`.
//!
//! Keep this crate thin: it converts values and catches panics, and holds no
//! document logic. Every function catches a panic from the core and reports
//! a failure instead, because a damaged PDF must not end the app.
//!
//! `open` returns the document's number, or the number of a `CoreError`
//! made negative. The other functions return null when they fail.

use std::panic::{AssertUnwindSafe, catch_unwind};

use jni::JNIEnv;
use jni::objects::{JByteArray, JDoubleArray, JObject, JString};
use jni::sys::{jboolean, jbyteArray, jdouble, jdoubleArray, jint, jintArray, jlong, jstring};
use plain_open_pdf_tablet_core as core;
use plain_open_pdf_tablet_core::CoreError;

/// Run `body`, giving `None` when it fails or panics.
fn guarded<T>(body: impl FnOnce() -> Result<T, CoreError>) -> Option<T> {
    catch_unwind(AssertUnwindSafe(body)).ok()?.ok()
}

/// A document number as the core knows it. Kotlin holds it as a `Long`.
fn document(handle: jlong) -> u64 {
    u64::try_from(handle).unwrap_or(0)
}

/// The core's version, such as `0.1.0`, or null when it cannot be given.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_version<'local>(
    env: JNIEnv<'local>,
    _this: JObject<'local>,
) -> jstring {
    match env.new_string(core::version()) {
        Ok(version) => version.into_raw(),
        Err(_) => std::ptr::null_mut(),
    }
}

/// The licence notices of everything built into the library, or null when
/// they cannot be given.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_notices<'local>(
    env: JNIEnv<'local>,
    _this: JObject<'local>,
) -> jstring {
    match env.new_string(core::notices()) {
        Ok(notices) => notices.into_raw(),
        Err(_) => std::ptr::null_mut(),
    }
}

/// Whether the PDF and OCR engines work in this build.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_selfCheck<'local>(
    _env: JNIEnv<'local>,
    _this: JObject<'local>,
) -> jboolean {
    let works = catch_unwind(AssertUnwindSafe(core::self_check));
    jboolean::from(works.unwrap_or(false))
}

/// Open the PDF held in `bytes`. `password` is null or empty for none.
/// Returns the document's number, which is positive, or the number of the
/// error made negative.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_open<'local>(
    mut env: JNIEnv<'local>,
    _this: JObject<'local>,
    bytes: JByteArray<'local>,
    password: JString<'local>,
) -> jlong {
    let failure = -jlong::from(CoreError::Internal.code());
    let Ok(bytes) = env.convert_byte_array(&bytes) else {
        return failure;
    };
    let password: String = if password.is_null() {
        String::new()
    } else {
        match env.get_string(&password) {
            Ok(password) => password.into(),
            Err(_) => return failure,
        }
    };
    match catch_unwind(AssertUnwindSafe(|| core::open(bytes, &password))) {
        Ok(Ok(opened)) => jlong::try_from(opened).unwrap_or(failure),
        Ok(Err(error)) => -jlong::from(error.code()),
        Err(_) => failure,
    }
}

/// Read the PDF from a descriptor the app holds open. The descriptor is read
/// as it is and never opened again by path: a file chosen in the system's
/// picker is often one the app may not open by any path.
#[cfg(unix)]
fn open_descriptor(descriptor: jint, password: &str) -> Result<u64, CoreError> {
    use std::fs::File;
    use std::mem::ManuallyDrop;
    use std::os::fd::FromRawFd;

    // SAFETY: the app passes a descriptor it holds open for the length of
    // this call. `ManuallyDrop` keeps the `File` from closing it, because the
    // app closes it itself.
    let file = ManuallyDrop::new(unsafe { File::from_raw_fd(descriptor) });
    core::open_reader(&*file, password)
}

/// Descriptors are an Android matter; elsewhere this crate is only compiled
/// for its checks.
#[cfg(not(unix))]
fn open_descriptor(_descriptor: jint, _password: &str) -> Result<u64, CoreError> {
    Err(CoreError::FileUnreadable)
}

/// Open the PDF behind the open file descriptor `descriptor`, which the
/// caller keeps and closes. The core reads the file itself from the
/// descriptor, so the app never holds its bytes in a Java array.
/// Returns as `open` does.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_openDescriptor<
    'local,
>(
    mut env: JNIEnv<'local>,
    _this: JObject<'local>,
    descriptor: jint,
    password: JString<'local>,
) -> jlong {
    let failure = -jlong::from(CoreError::Internal.code());
    let password: String = if password.is_null() {
        String::new()
    } else {
        match env.get_string(&password) {
            Ok(password) => password.into(),
            Err(_) => return failure,
        }
    };
    let opened = catch_unwind(AssertUnwindSafe(|| open_descriptor(descriptor, &password)));
    match opened {
        Ok(Ok(opened)) => jlong::try_from(opened).unwrap_or(failure),
        Ok(Err(error)) => -jlong::from(error.code()),
        Err(_) => failure,
    }
}

/// Forget a document.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_close<'local>(
    _env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
) {
    let _ = catch_unwind(AssertUnwindSafe(|| core::close(document(handle))));
}

/// The size of every page as it is displayed, in points: two numbers a
/// page, its width then its height. Null for an unknown document.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_pageSizes<'local>(
    env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
) -> jdoubleArray {
    let Some(sizes) = guarded(|| core::page_sizes(document(handle))) else {
        return std::ptr::null_mut();
    };
    let numbers: Vec<f64> = sizes
        .into_iter()
        .flat_map(|(width, height)| [width, height])
        .collect();
    let Ok(length) = i32::try_from(numbers.len()) else {
        return std::ptr::null_mut();
    };
    let Ok(array) = env.new_double_array(length) else {
        return std::ptr::null_mut();
    };
    if env.set_double_array_region(&array, 0, &numbers).is_err() {
        return std::ptr::null_mut();
    }
    array.into_raw()
}

/// Draw a page at `scale` pixels for each point, or smaller when the image
/// would be too large. The result is the width and the height as two
/// big-endian 32-bit numbers, then the pixels: red, green, blue, and alpha
/// bytes, row by row from the top. Null when the page cannot be drawn.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_renderPage<'local>(
    env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
    page: jint,
    scale: jdouble,
) -> jbyteArray {
    let image = guarded(|| {
        let page = usize::try_from(page).map_err(|_| CoreError::PageOutOfRange)?;
        let pixels = core::render_page(document(handle), page, scale)?;
        let mut image = Vec::with_capacity(8 + pixels.rgba.len());
        image.extend_from_slice(&pixels.width.to_be_bytes());
        image.extend_from_slice(&pixels.height.to_be_bytes());
        image.extend_from_slice(&pixels.rgba);
        Ok(image)
    });
    match image.and_then(|image| env.byte_array_from_slice(&image).ok()) {
        Some(array) => array.into_raw(),
        None => std::ptr::null_mut(),
    }
}

/// Read the text on a page's image with the built-in OCR model. Null when
/// the page cannot be read.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_recognizePage<
    'local,
>(
    env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
    page: jint,
) -> jstring {
    let text = guarded(|| {
        let page = usize::try_from(page).map_err(|_| CoreError::PageOutOfRange)?;
        core::recognize_page(document(handle), page)
    });
    match text.and_then(|text| env.new_string(text).ok()) {
        Some(text) => text.into_raw(),
        None => std::ptr::null_mut(),
    }
}

/// A Java string holding `text`, or null when there is none.
fn java_text(env: &JNIEnv, text: Option<String>) -> jstring {
    match text.and_then(|text| env.new_string(text).ok()) {
        Some(text) => text.into_raw(),
        None => std::ptr::null_mut(),
    }
}

/// The document's outline, one bookmark a line: its level from 1, the page
/// it leads to from 0 or `-`, how far down that page in points or `-`, and
/// its title, with tabs between them. Null for an unknown document.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_outline<'local>(
    env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
) -> jstring {
    java_text(&env, guarded(|| core::outline_lines(document(handle))))
}

/// The links on a page, one a line: left, top, right, bottom in points
/// from the top left of the displayed page, the kind (`page`, `uri`, or
/// `other`), the page it leads to or `-`, how far down that page or `-`,
/// and the address, with tabs between them. Null when the page cannot be
/// read.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_links<'local>(
    env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
    page: jint,
) -> jstring {
    let text = guarded(|| {
        let page = usize::try_from(page).map_err(|_| CoreError::PageOutOfRange)?;
        core::links_lines(document(handle), page)
    });
    java_text(&env, text)
}

/// The words on a page, one a line: left, top, right, bottom in points
/// from the top left of the displayed page, the word's block, its line
/// within the block, and its text, with tabs between them. Null when the
/// page cannot be read.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_words<'local>(
    env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
    page: jint,
) -> jstring {
    let text = guarded(|| {
        let page = usize::try_from(page).map_err(|_| CoreError::PageOutOfRange)?;
        core::page_words_lines(document(handle), page)
    });
    java_text(&env, text)
}

/// Where `needle` is found on a page, ignoring case, one rectangle a line:
/// the place's number on the page from 0, then left, top, right, bottom in
/// points from the top left of the displayed page, with tabs between them.
/// Null when the page cannot be read.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_search<'local>(
    mut env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
    page: jint,
    needle: JString<'local>,
) -> jstring {
    let needle: String = if needle.is_null() {
        String::new()
    } else {
        match env.get_string(&needle) {
            Ok(needle) => needle.into(),
            Err(_) => return std::ptr::null_mut(),
        }
    };
    let text = guarded(|| {
        let page = usize::try_from(page).map_err(|_| CoreError::PageOutOfRange)?;
        core::search_page_lines(document(handle), page, &needle)
    });
    java_text(&env, text)
}

/// The notes kept inside the document; empty when it has none. Null for an
/// unknown document.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_notes<'local>(
    env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
) -> jstring {
    java_text(&env, guarded(|| core::notes(document(handle))))
}

/// A selection's areas from Kotlin: four numbers a rectangle, left, top,
/// right and bottom, in points from the displayed page's top left. `None`
/// when the array cannot be read.
fn view_areas(env: &JNIEnv, areas: &JDoubleArray) -> Option<Vec<core::ViewRect>> {
    let length = usize::try_from(env.get_array_length(areas).ok()?).ok()?;
    let mut numbers = vec![0.0; length];
    env.get_double_array_region(areas, 0, &mut numbers).ok()?;
    Some(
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
            .collect(),
    )
}

/// The text of the run of text the selected `areas` cover most, to show
/// where the user types its replacement. Null when they cover no text the
/// page shows, or on failure.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_selectedTextRun<
    'local,
>(
    env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
    page: jint,
    areas: JDoubleArray<'local>,
) -> jstring {
    let Some(areas) = view_areas(&env, &areas) else {
        return std::ptr::null_mut();
    };
    let text = guarded(|| {
        let page = usize::try_from(page).map_err(|_| CoreError::PageOutOfRange)?;
        core::selected_run_text(document(handle), page, &areas)
    });
    java_text(&env, text.flatten())
}

/// Replace the run of text the selected `areas` cover most with `text`;
/// empty text removes it. Returns 0 when it worked, or the number of the
/// `CoreError`, such as 10 when the areas cover no text the page shows.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_replaceText<'local>(
    mut env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
    page: jint,
    areas: JDoubleArray<'local>,
    text: JString<'local>,
) -> jint {
    let Some(areas) = view_areas(&env, &areas) else {
        return CoreError::Internal.code();
    };
    let Ok(text) = env.get_string(&text) else {
        return CoreError::Internal.code();
    };
    let text: String = text.into();
    let outcome = catch_unwind(AssertUnwindSafe(|| {
        let page = usize::try_from(page).map_err(|_| CoreError::PageOutOfRange)?;
        core::replace_selected_text(document(handle), page, &areas, &text)
    }));
    match outcome {
        Ok(Ok(_)) => 0,
        Ok(Err(error)) => error.code(),
        Err(_) => CoreError::Internal.code(),
    }
}

/// Put `text` in the document as its notes. Empty text removes the notes.
/// The file changes only when it is saved. Returns whether it worked.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_setNotes<'local>(
    mut env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
    text: JString<'local>,
) -> jboolean {
    let text: String = if text.is_null() {
        String::new()
    } else {
        match env.get_string(&text) {
            Ok(text) => text.into(),
            Err(_) => return jboolean::from(false),
        }
    };
    jboolean::from(guarded(|| core::set_notes(document(handle), &text)).is_some())
}

/// Write the document, with its changes, to a new file at `path` and check
/// that what was written opens again. Returns how many damaged parts of the
/// original were left out, or -1 when the document could not be written.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_saveToFile<'local>(
    mut env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
    path: JString<'local>,
) -> jint {
    let Ok(path) = env.get_string(&path) else {
        return -1;
    };
    let path: String = path.into();
    guarded(|| core::save_to_file(document(handle), std::path::Path::new(&path)))
        .map_or(-1, |left_out| jint::try_from(left_out).unwrap_or(jint::MAX))
}

/// Write a copy of the document to a new file at `path` with its pages
/// joined into one tall page, and check that it opens. With `trimBlankSpace`,
/// blank space above and below each page, and blank pages, are left out. The
/// open document keeps its pages. Returns three numbers: the copy's pages,
/// the pages placed, and the blank pages left out; null when it failed.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_saveContinuousToFile<
    'local,
>(
    mut env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
    path: JString<'local>,
    trim_blank_space: jboolean,
) -> jintArray {
    let Ok(path) = env.get_string(&path) else {
        return std::ptr::null_mut();
    };
    let path: String = path.into();
    let Some(joined) = guarded(|| {
        core::save_continuous_copy(
            document(handle),
            std::path::Path::new(&path),
            trim_blank_space != 0,
        )
    }) else {
        return std::ptr::null_mut();
    };
    let count = |value: usize| jint::try_from(value).unwrap_or(jint::MAX);
    let numbers = [
        count(joined.pages),
        count(joined.joined),
        count(joined.blank_left_out),
    ];
    let Ok(array) = env.new_int_array(3) else {
        return std::ptr::null_mut();
    };
    if env.set_int_array_region(&array, 0, &numbers).is_err() {
        return std::ptr::null_mut();
    }
    array.into_raw()
}

/// Write a copy of the document for printing to a file at `path`: as it is
/// now and without password protection. Returns whether it worked. Delete
/// the copy when printing is done.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_printToFile<'local>(
    mut env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
    path: JString<'local>,
) -> jboolean {
    let Ok(path) = env.get_string(&path) else {
        return jboolean::from(false);
    };
    let path: String = path.into();
    let written = guarded(|| core::write_print_copy(document(handle), std::path::Path::new(&path)));
    jboolean::from(written.is_some())
}

/// Tell the core the folder where it keeps what it reads from page images:
/// the app's cache folder.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_setCacheFolder<
    'local,
>(
    mut env: JNIEnv<'local>,
    _this: JObject<'local>,
    folder: JString<'local>,
) {
    let Ok(folder) = env.get_string(&folder) else {
        return;
    };
    let folder: String = folder.into();
    let _ = catch_unwind(AssertUnwindSafe(|| {
        core::set_cache_folder(std::path::Path::new(&folder));
    }));
}

/// Read a page's image with the OCR model and keep its words, so that the
/// words and search results of the page include them. Returns how many
/// words were read, or -1 when the page cannot be read.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_recognizeWords<
    'local,
>(
    _env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
    page: jint,
) -> jint {
    guarded(|| {
        let page = usize::try_from(page).map_err(|_| CoreError::PageOutOfRange)?;
        core::recognize_words(document(handle), page)
    })
    .map_or(-1, |words| jint::try_from(words).unwrap_or(jint::MAX))
}

/// Whether reading the page's image would add text: the page has none of
/// its own and has not been read.
#[unsafe(no_mangle)]
pub extern "system" fn Java_com_plaintxtoffice_plainopenpdf_core_NativeCore_needsRecognition<
    'local,
>(
    _env: JNIEnv<'local>,
    _this: JObject<'local>,
    handle: jlong,
    page: jint,
) -> jboolean {
    let needed = guarded(|| {
        let page = usize::try_from(page).map_err(|_| CoreError::PageOutOfRange)?;
        core::needs_recognition(document(handle), page)
    });
    jboolean::from(needed.unwrap_or(false))
}
