//! The notes a user keeps inside a PDF, and saving the document.
//!
//! Notes are a text attachment named `notes.txt`, the same one the Windows
//! and macOS apps read and write, so notes written on a tablet show on a PC
//! and the other way round. An older attachment name, `notes.md`, is read
//! when the new one is absent and removed when notes are written.

use std::path::Path;

use plain_open_pdf_engine::{Document, JoinOptions};

use crate::documents::{CoreError, DocumentId, FALLBACK_FONT, password_of, with_document};

/// The attachment that holds the notes.
const NOTES_NAME: &str = "notes.txt";
/// The name notes had in early versions of the desktop app.
const LEGACY_NOTES_NAME: &str = "notes.md";
/// The attachment's description. It keeps the app's earlier name so that
/// every version recognizes the notes it wrote.
const NOTES_DESCRIPTION: &str = "PlainOpenPDF document notes";

/// The document's notes; empty when it has none.
///
/// # Errors
///
/// [`CoreError::UnknownDocument`] when no document has this number and
/// [`CoreError::PageFailed`] when the attachments cannot be read.
pub fn notes(id: DocumentId) -> Result<String, CoreError> {
    with_document(id, |opened| {
        for name in [NOTES_NAME, LEGACY_NOTES_NAME] {
            let data = opened
                .attachment_data(name)
                .map_err(|_| CoreError::PageFailed)?;
            if let Some(data) = data {
                return Ok(String::from_utf8_lossy(&data).into_owned());
            }
        }
        Ok(String::new())
    })
}

/// Put `text` in the document as its notes, replacing any it had. Empty
/// text removes the notes. The file changes only when the document is saved.
///
/// # Errors
///
/// [`CoreError::UnknownDocument`] when no document has this number and
/// [`CoreError::SaveFailed`] when the document cannot be changed.
pub fn set_notes(id: DocumentId, text: &str) -> Result<(), CoreError> {
    with_document(id, |opened| {
        let changed = |_| CoreError::SaveFailed;
        if text.is_empty() {
            opened.remove_attachment(NOTES_NAME).map_err(changed)?;
        } else {
            opened
                .add_attachment(
                    NOTES_NAME,
                    text.as_bytes(),
                    Some(NOTES_NAME),
                    Some(NOTES_DESCRIPTION),
                )
                .map_err(changed)?;
        }
        opened
            .remove_attachment(LEGACY_NOTES_NAME)
            .map_err(changed)?;
        Ok(())
    })
}

/// Write the document, with its changes, to the file at `path`, and check
/// that what was written opens again. A protected document stays protected
/// by the same password. Returns how many damaged parts of the original
/// could not be read and were left out.
///
/// Write to a new file, not over the original: the app puts the new file in
/// the original's place only after this succeeds, so a failed save loses
/// nothing.
///
/// # Errors
///
/// [`CoreError::UnknownDocument`] when no document has this number and
/// [`CoreError::SaveFailed`] when the document cannot be written or what
/// was written does not open.
pub fn save_to_file(id: DocumentId, path: &Path) -> Result<usize, CoreError> {
    let password = password_of(id)?;
    let (bytes, left_out) = with_document(id, |opened| {
        let left_out = opened.unreadable_objects();
        let bytes = opened.save().map_err(|_| CoreError::SaveFailed)?;
        Ok((bytes, left_out))
    })?;
    std::fs::write(path, &bytes).map_err(|_| CoreError::SaveFailed)?;
    let written_file = crate::documents::fingerprint(&bytes);
    // The bytes are checked after they are written, so they are held once.
    let pages = with_document(id, |opened| Ok(opened.page_count()))?;
    match Document::open_with_password(bytes, password.as_bytes()) {
        Ok(written) if written.page_count() == pages => {
            // What was read from the pages stays with the file as saved.
            crate::documents::set_fingerprint(id, written_file);
            crate::ocr::store(id);
            Ok(left_out)
        }
        _ => {
            // Do not leave a file that looks like a saved document.
            let _ = std::fs::remove_file(path);
            Err(CoreError::SaveFailed)
        }
    }
}

/// Write a copy of the document for printing to the file at `path`: as it
/// is now, with its changes, and without password protection, because the
/// system's print service cannot open a protected file. The app deletes the
/// copy when printing is done.
///
/// # Errors
///
/// [`CoreError::UnknownDocument`] when no document has this number and
/// [`CoreError::SaveFailed`] when the copy cannot be written.
pub fn write_print_copy(id: DocumentId, path: &Path) -> Result<(), CoreError> {
    let bytes = with_document(id, |opened| {
        opened.save_decrypted().map_err(|_| CoreError::SaveFailed)
    })?;
    std::fs::write(path, bytes).map_err(|_| CoreError::SaveFailed)
}

/// What [`save_continuous_copy`] wrote.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct JoinedPages {
    /// How many pages the copy has: one, or more when one page would have
    /// been taller than 200 inches.
    pub pages: usize,
    /// How many of the document's pages were placed.
    pub joined: usize,
    /// How many pages were left out because they show nothing.
    pub blank_left_out: usize,
}

/// Write a copy of the document to the file at `path` with its pages joined
/// into one tall page, as the desktop apps' Save as One Continuous Page does,
/// and check that the copy opens. With `trim_blank_space`, the blank space
/// above and below what each page shows, and pages that show nothing, are
/// left out. The open document keeps its pages: they are joined in a second
/// copy, which includes the unsaved changes and keeps the same password.
///
/// # Errors
///
/// [`CoreError::UnknownDocument`] when no document has this number and
/// [`CoreError::SaveFailed`] when the pages cannot be joined, the copy
/// cannot be written, or what was written does not open.
pub fn save_continuous_copy(
    id: DocumentId,
    path: &Path,
    trim_blank_space: bool,
) -> Result<JoinedPages, CoreError> {
    let password = password_of(id)?;
    let bytes = with_document(id, |opened| {
        opened.save().map_err(|_| CoreError::SaveFailed)
    })?;
    let mut copy = Document::open_with_password(bytes, password.as_bytes())
        .map_err(|_| CoreError::SaveFailed)?;
    // Trimming looks at what each page draws, which needs the font.
    let _ = copy.set_fallback_font(FALLBACK_FONT.to_vec());
    let report = copy
        .join_pages(JoinOptions {
            trim_blank_space,
            ..JoinOptions::default()
        })
        .map_err(|_| CoreError::SaveFailed)?;
    let written = copy.save().map_err(|_| CoreError::SaveFailed)?;
    drop(copy);
    std::fs::write(path, &written).map_err(|_| CoreError::SaveFailed)?;
    match Document::open_with_password(written, password.as_bytes()) {
        Ok(reopened) if reopened.page_count() == report.pages => Ok(JoinedPages {
            pages: report.pages,
            joined: report.joined,
            blank_left_out: report.blank_left_out,
        }),
        _ => {
            // Do not leave a file that looks like a saved document.
            let _ = std::fs::remove_file(path);
            Err(CoreError::SaveFailed)
        }
    }
}

#[cfg(test)]
mod tests {
    use plain_open_pdf_engine::Permissions;

    use super::*;
    use crate::documents::{close, open, open_file, page_sizes};

    fn sample() -> Document {
        let mut document = Document::new();
        for index in 0..2 {
            document.insert_blank_page(index, 612.0, 792.0).unwrap();
        }
        document
    }

    fn temporary(name: &str) -> std::path::PathBuf {
        std::env::temp_dir().join(format!("tablet-core-{}-{name}.pdf", std::process::id()))
    }

    #[test]
    fn a_document_without_notes_has_empty_notes() {
        let id = open(sample().save().unwrap(), "").unwrap();

        assert_eq!(notes(id).unwrap(), "");
        close(id);
        assert_eq!(notes(id), Err(CoreError::UnknownDocument));
    }

    #[test]
    fn notes_survive_saving_and_reopening() {
        let id = open(sample().save().unwrap(), "").unwrap();
        let path = temporary("notes");

        set_notes(id, "Call the printer.\nÄnd check page 2.").unwrap();
        assert_eq!(notes(id).unwrap(), "Call the printer.\nÄnd check page 2.");
        assert_eq!(save_to_file(id, &path).unwrap(), 0);
        close(id);

        let reopened = open_file(&path, "").unwrap();
        assert_eq!(
            notes(reopened).unwrap(),
            "Call the printer.\nÄnd check page 2."
        );
        assert_eq!(page_sizes(reopened).unwrap().len(), 2);
        close(reopened);
        std::fs::remove_file(&path).unwrap();
    }

    #[test]
    fn new_notes_replace_old_ones_and_empty_notes_remove_them() {
        let id = open(sample().save().unwrap(), "").unwrap();

        set_notes(id, "first").unwrap();
        set_notes(id, "second").unwrap();
        assert_eq!(notes(id).unwrap(), "second");

        set_notes(id, "").unwrap();
        assert_eq!(notes(id).unwrap(), "");
        close(id);
    }

    #[test]
    fn reads_the_desktop_apps_notes_and_its_older_name() {
        let mut desktop = sample();
        desktop
            .add_attachment(
                NOTES_NAME,
                b"from Windows",
                Some(NOTES_NAME),
                Some(NOTES_DESCRIPTION),
            )
            .unwrap();
        let id = open(desktop.save().unwrap(), "").unwrap();
        assert_eq!(notes(id).unwrap(), "from Windows");
        close(id);

        let mut older = sample();
        older
            .add_attachment(
                LEGACY_NOTES_NAME,
                b"older notes",
                Some(LEGACY_NOTES_NAME),
                None,
            )
            .unwrap();
        let id = open(older.save().unwrap(), "").unwrap();
        assert_eq!(notes(id).unwrap(), "older notes");

        // Writing notes moves them to the current name.
        set_notes(id, "newer notes").unwrap();
        let path = temporary("legacy");
        save_to_file(id, &path).unwrap();
        close(id);
        let mut written = Document::open(std::fs::read(&path).unwrap()).unwrap();
        assert_eq!(written.attachment_data(LEGACY_NOTES_NAME).unwrap(), None);
        assert_eq!(
            written.attachment_data(NOTES_NAME).unwrap(),
            Some(b"newer notes".to_vec())
        );
        std::fs::remove_file(&path).unwrap();
    }

    #[test]
    fn a_protected_document_stays_protected_when_saved() {
        let bytes = sample()
            .save_encrypted("open", "owner", Permissions::ALL)
            .unwrap();
        let id = open(bytes, "open").unwrap();
        let path = temporary("protected");

        set_notes(id, "secret notes").unwrap();
        save_to_file(id, &path).unwrap();
        close(id);

        assert_eq!(open_file(&path, ""), Err(CoreError::PasswordRequired));
        let reopened = open_file(&path, "open").unwrap();
        assert_eq!(notes(reopened).unwrap(), "secret notes");
        close(reopened);
        std::fs::remove_file(&path).unwrap();
    }

    #[test]
    fn a_print_copy_of_a_protected_document_opens_without_its_password() {
        let bytes = sample()
            .save_encrypted("open", "owner", Permissions::ALL)
            .unwrap();
        let id = open(bytes, "open").unwrap();
        let path = temporary("print");

        write_print_copy(id, &path).unwrap();
        close(id);

        let copy = open_file(&path, "").unwrap();
        assert_eq!(page_sizes(copy).unwrap().len(), 2);
        close(copy);
        std::fs::remove_file(&path).unwrap();
    }

    #[test]
    fn a_continuous_copy_joins_the_pages_and_leaves_the_document_as_it_is() {
        let id = open(sample().save().unwrap(), "").unwrap();
        set_notes(id, "unsaved notes").unwrap();
        let path = temporary("continuous");

        let joined = save_continuous_copy(id, &path, false).unwrap();
        assert_eq!(
            joined,
            JoinedPages {
                pages: 1,
                joined: 2,
                blank_left_out: 0
            }
        );
        // The open document still has its two pages.
        assert_eq!(page_sizes(id).unwrap().len(), 2);
        close(id);

        let copy = open_file(&path, "").unwrap();
        assert_eq!(page_sizes(copy).unwrap(), vec![(612.0, 1584.0)]);
        assert_eq!(notes(copy).unwrap(), "unsaved notes");
        close(copy);
        std::fs::remove_file(&path).unwrap();
    }

    /// A PDF of three 200 by 300 point pages: a black block 40 points
    /// tall, a page that draws nothing, and a block 20 points tall.
    fn blocks() -> Vec<u8> {
        let contents = [
            "0 0 0 rg 10 100 40 40 re f",
            "",
            "0 0 0 rg 10 200 40 20 re f",
        ];
        let mut bytes = b"%PDF-1.7\n".to_vec();
        let mut offsets = Vec::new();
        let mut object = |bytes: &mut Vec<u8>, number: usize, body: String| {
            offsets.push((number, bytes.len()));
            bytes.extend(format!("{number} 0 obj\n{body}\nendobj\n").as_bytes());
        };
        object(&mut bytes, 1, "<< /Type /Catalog /Pages 2 0 R >>".into());
        object(
            &mut bytes,
            2,
            "<< /Type /Pages /Kids [3 0 R 5 0 R 7 0 R] /Count 3 >>".into(),
        );
        for (index, content) in contents.iter().enumerate() {
            let page = 3 + index * 2;
            object(
                &mut bytes,
                page,
                format!(
                    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 300] /Contents {} 0 R >>",
                    page + 1
                ),
            );
            object(
                &mut bytes,
                page + 1,
                format!(
                    "<< /Length {} >>\nstream\n{content}\nendstream",
                    content.len()
                ),
            );
        }
        let start = bytes.len();
        let mut table = String::from("xref\n0 1\n0000000000 65535 f \n");
        for (number, offset) in &offsets {
            table += &format!("{number} 1\n{offset:010} 00000 n \n");
        }
        table += &format!("trailer\n<< /Root 1 0 R /Size 9 >>\nstartxref\n{start}\n%%EOF\n");
        bytes.extend(table.as_bytes());
        bytes
    }

    #[test]
    fn trimming_leaves_out_blank_space_and_blank_pages() {
        let id = open(blocks(), "").unwrap();
        let path = temporary("continuous-trimmed");

        let joined = save_continuous_copy(id, &path, true).unwrap();
        close(id);

        assert_eq!(
            joined,
            JoinedPages {
                pages: 1,
                joined: 2,
                blank_left_out: 1
            }
        );
        // Three gaps of 12, and each block with a point of room on both sides.
        let copy = open_file(&path, "").unwrap();
        let sizes = page_sizes(copy).unwrap();
        assert_eq!(sizes.len(), 1);
        assert!((sizes[0].0 - 200.0).abs() < 0.01, "{sizes:?}");
        assert!(
            (sizes[0].1 - (36.0 + 42.0 + 22.0)).abs() < 0.01,
            "{sizes:?}"
        );
        close(copy);
        std::fs::remove_file(&path).unwrap();
    }

    #[test]
    fn a_continuous_copy_of_a_protected_document_keeps_its_password() {
        let bytes = sample()
            .save_encrypted("open", "owner", Permissions::ALL)
            .unwrap();
        let id = open(bytes, "open").unwrap();
        let path = temporary("continuous-protected");

        save_continuous_copy(id, &path, false).unwrap();
        close(id);

        assert_eq!(open_file(&path, ""), Err(CoreError::PasswordRequired));
        let copy = open_file(&path, "open").unwrap();
        assert_eq!(page_sizes(copy).unwrap().len(), 1);
        close(copy);
        std::fs::remove_file(&path).unwrap();
    }

    #[test]
    fn a_continuous_copy_that_cannot_be_written_reports_it() {
        let id = open(sample().save().unwrap(), "").unwrap();
        let nowhere = std::env::temp_dir().join("no-such-folder-for-tablet-core/joined.pdf");

        assert_eq!(
            save_continuous_copy(id, &nowhere, false),
            Err(CoreError::SaveFailed)
        );
        assert_eq!(
            save_continuous_copy(DocumentId::MAX, &nowhere, false),
            Err(CoreError::UnknownDocument)
        );
        close(id);
    }

    #[test]
    fn a_save_that_cannot_be_written_reports_it_and_keeps_the_notes() {
        let id = open(sample().save().unwrap(), "").unwrap();
        set_notes(id, "kept").unwrap();
        let nowhere = std::env::temp_dir().join("no-such-folder-for-tablet-core/out.pdf");

        assert_eq!(save_to_file(id, &nowhere), Err(CoreError::SaveFailed));

        assert_eq!(notes(id).unwrap(), "kept");
        close(id);
    }
}
