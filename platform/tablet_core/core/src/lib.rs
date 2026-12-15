//! Document logic shared by the PlainOpenPDF tablet apps.
//!
//! The iPad and Android tablet apps hold the interface and file access; the
//! rules for documents live here, once, on top of the project's own PDF and
//! OCR engines. This crate has no `unsafe` code. The apps reach it through
//! the `ffi_c` (Swift) and `ffi_jni` (Kotlin) crates beside it.
//!
//! Open documents are kept in a table and named by a number, so that no
//! pointer crosses into an app.

mod documents;
mod editing;
mod notes;
mod ocr;
mod reading;

pub use documents::{
    CoreError, DocumentId, Pixels, close, open, open_file, open_reader, page_sizes, recognize_page,
    render_page,
};

pub use editing::{replace_selected_text, selected_run_text};
pub use notes::{
    JoinedPages, notes, save_continuous_copy, save_to_file, set_notes, write_print_copy,
};
pub use ocr::{needs_recognition, recognize_words, set_cache_folder};
pub use reading::{
    Bookmark, LinkKind, PageLink, PageWord, ViewRect, links, links_lines, outline, outline_lines,
    own_page_words, page_words, page_words_lines, search_page, search_page_lines,
};

use plain_ocr_engine::Recognizer;
use plain_open_pdf_engine::Document;

/// The version of this crate, such as `0.1.0`.
pub fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

/// The licence notices of everything built into the apps' libraries, as plain
/// text. `scripts/make_notices.py` writes the file.
pub fn notices() -> &'static str {
    include_str!("../assets/NOTICES.txt")
}

/// Whether both engines work in this build: the PDF engine can make an empty
/// document and the OCR engine can load its built-in model.
pub fn self_check() -> bool {
    Document::new().page_count() == 0 && Recognizer::embedded().is_ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn version_has_three_parts() {
        assert_eq!(version().split('.').count(), 3);
    }

    #[test]
    fn notices_name_the_font_and_the_engines_licence() {
        assert!(notices().starts_with("PlainOpenPDF Licence Notices"));
        assert!(notices().contains("DejaVu Sans"));
        assert!(notices().contains("Adobe Systems Incorporated"));
    }

    #[test]
    fn both_engines_work() {
        assert!(self_check());
    }
}
