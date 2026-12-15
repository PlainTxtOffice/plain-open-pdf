//! Changing the text a page shows: the selected run of text is erased and
//! the new text drawn in its place, on its baseline, as the desktop apps'
//! Replace Selected Text does.
//!
//! A PDF has no flowing text, so the new text stays on the run's one line:
//! longer text is made smaller to fit the run's width, down to a floor, and
//! runs on past it if it still does not fit. It is drawn in the standard
//! font closest to the run's own, which needs no font file.

use plain_open_pdf_engine::{Document, StandardFont, TextSpan};

use crate::documents::{CoreError, DocumentId, with_document};
use crate::reading::ViewRect;

/// The smallest size, in points, longer text is made to fit a run's width.
const MINIMUM_SIZE: f64 = 4.0;
/// How much smaller, in points, each try at fitting longer text is.
const SIZE_STEP: f64 = 0.5;

/// The text of the run the selected areas cover most, to show in the field
/// where the user types its replacement. `None` when they cover no text the
/// page itself shows, such as text read from a scanned page's image.
///
/// # Errors
///
/// [`CoreError::UnknownDocument`] when no document has this number,
/// [`CoreError::PageOutOfRange`] for a page it does not have, and
/// [`CoreError::PageFailed`] when the page's text cannot be read.
pub fn selected_run_text(
    id: DocumentId,
    page: usize,
    areas: &[ViewRect],
) -> Result<Option<String>, CoreError> {
    with_document(id, |opened| {
        Ok(covered_run(opened, page, areas)?.map(|run| run.text))
    })
}

/// Replace the run of text the selected areas cover most with `text`, and
/// return the text it had. Empty `text` removes the run. Links and other
/// annotations over it stay. The file changes only when it is saved.
///
/// # Errors
///
/// [`CoreError::UnknownDocument`] when no document has this number,
/// [`CoreError::PageOutOfRange`] for a page it does not have,
/// [`CoreError::NoEditableText`] when the areas cover no text the page
/// shows, and [`CoreError::PageFailed`] when the page cannot be changed.
pub fn replace_selected_text(
    id: DocumentId,
    page: usize,
    areas: &[ViewRect],
    text: &str,
) -> Result<String, CoreError> {
    with_document(id, |opened| {
        let run = covered_run(opened, page, areas)?.ok_or(CoreError::NoEditableText)?;
        // Annotations stay: a replaced line under a link keeps its link.
        opened
            .erase(page, &[run.bounds], Some([1.0, 1.0, 1.0]))
            .map_err(|_| CoreError::PageFailed)?;
        if !text.is_empty() {
            let font = standard_font(&run.font);
            let mut size = run.size;
            while size > MINIMUM_SIZE && font.text_width(text, size) > run.bounds.width() {
                size -= SIZE_STEP;
            }
            let color = run.color.map(|part| f64::from(part) / 255.0);
            opened
                .insert_text(page, (run.x, run.y), text, font, size, color)
                .map_err(|_| CoreError::PageFailed)?;
        }
        Ok(run.text)
    })
}

/// The run the areas cover most; the earlier one when two tie.
fn covered_run(
    opened: &mut Document,
    page: usize,
    areas: &[ViewRect],
) -> Result<Option<TextSpan>, CoreError> {
    let on = opened
        .pages()
        .get(page)
        .copied()
        .ok_or(CoreError::PageOutOfRange)?;
    let runs = opened.page_spans(page).map_err(|_| CoreError::PageFailed)?;
    let mut best: Option<(f64, TextSpan)> = None;
    for run in runs {
        let shown = ViewRect::of(&on, &run.bounds);
        let covered: f64 = areas.iter().map(|area| overlap(area, &shown)).sum();
        if covered > 0.0 && best.as_ref().is_none_or(|(most, _)| covered > *most) {
            best = Some((covered, run));
        }
    }
    Ok(best.map(|(_, run)| run))
}

/// How much of two rectangles lies in both, in square points.
fn overlap(first: &ViewRect, second: &ViewRect) -> f64 {
    let across = first.right.min(second.right) - first.left.max(second.left);
    let down = first.bottom.min(second.bottom) - first.top.max(second.top);
    if across > 0.0 && down > 0.0 {
        across * down
    } else {
        0.0
    }
}

/// The standard font closest to a run's own: the same family and style
/// when the name says, otherwise Helvetica.
fn standard_font(name: &str) -> StandardFont {
    if let Some(font) = StandardFont::from_name(name) {
        return font;
    }
    let base = name.rsplit('+').next().unwrap_or(name).to_lowercase();
    if base.starts_with("tiro") || base.starts_with("times") {
        StandardFont::TimesRoman
    } else if base.starts_with("cour") {
        StandardFont::Courier
    } else {
        StandardFont::Helvetica
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::documents::{close, open};
    use crate::reading::own_page_words;

    /// A page with "Total sales rose" in Times at 12 points, and a line in
    /// bold Helvetica below it.
    fn sample() -> DocumentId {
        let mut document = Document::new();
        document.insert_blank_page(0, 612.0, 792.0).unwrap();
        document
            .insert_text(
                0,
                (72.0, 700.0),
                "Total sales rose",
                StandardFont::TimesRoman,
                12.0,
                [0.0, 0.0, 0.0],
            )
            .unwrap();
        document
            .insert_text(
                0,
                (72.0, 600.0),
                "Second line",
                StandardFont::HelveticaBold,
                12.0,
                [0.0, 0.0, 0.0],
            )
            .unwrap();
        open(document.save().unwrap(), "").unwrap()
    }

    /// The area of the first word of a line on page 0.
    fn word(id: DocumentId, text: &str) -> ViewRect {
        own_page_words(id, 0)
            .unwrap()
            .into_iter()
            .find(|word| word.text == text)
            .unwrap()
            .area
    }

    /// The page's words, sorted, since new text comes last in the page's content.
    fn page_text(id: DocumentId) -> Vec<String> {
        let mut words: Vec<String> = own_page_words(id, 0)
            .unwrap()
            .into_iter()
            .map(|word| word.text)
            .collect();
        words.sort();
        words
    }

    #[test]
    fn finds_the_run_a_selected_word_is_in() {
        let id = sample();
        let sales = word(id, "sales");

        assert_eq!(
            selected_run_text(id, 0, &[sales]).unwrap(),
            Some("Total sales rose".to_string())
        );
        close(id);
    }

    #[test]
    fn replaces_the_selected_run_and_leaves_the_others() {
        let id = sample();
        let sales = word(id, "sales");

        let old = replace_selected_text(id, 0, &[sales], "Sales fell").unwrap();

        assert_eq!(old, "Total sales rose");
        assert_eq!(page_text(id), ["Sales", "Second", "fell", "line"]);
        close(id);
    }

    #[test]
    fn longer_text_is_made_smaller_to_stay_on_the_line() {
        let id = sample();
        let total = word(id, "Total");
        let before = word(id, "Second");

        replace_selected_text(
            id,
            0,
            &[total],
            "Total sales rose sharply in the third quarter",
        )
        .unwrap();

        let first = word(id, "Total");
        // The new words are shorter than 12 points and still on that line.
        assert!(
            first.bottom - first.top < total.bottom - total.top,
            "{first:?}"
        );
        assert!((first.bottom - total.bottom).abs() < 3.0, "{first:?}");
        assert_eq!(word(id, "Second"), before);
        close(id);
    }

    #[test]
    fn empty_text_removes_the_run() {
        let id = sample();

        replace_selected_text(id, 0, &[word(id, "Second")], "").unwrap();

        assert_eq!(page_text(id), ["Total", "rose", "sales"]);
        close(id);
    }

    #[test]
    fn a_selection_over_no_text_cannot_be_replaced() {
        let id = sample();
        let blank = ViewRect {
            left: 300.0,
            top: 400.0,
            right: 400.0,
            bottom: 450.0,
        };

        assert_eq!(selected_run_text(id, 0, &[blank]).unwrap(), None);
        assert_eq!(
            replace_selected_text(id, 0, &[blank], "new"),
            Err(CoreError::NoEditableText)
        );
        assert_eq!(
            replace_selected_text(id, 3, &[blank], "new"),
            Err(CoreError::PageOutOfRange)
        );
        close(id);
        assert_eq!(
            selected_run_text(id, 0, &[blank]),
            Err(CoreError::UnknownDocument)
        );
    }

    #[test]
    fn keeps_the_style_a_runs_font_name_gives() {
        assert_eq!(standard_font("Helvetica-Bold"), StandardFont::HelveticaBold);
        assert_eq!(
            standard_font("ABCDEF+Times-Roman"),
            StandardFont::TimesRoman
        );
        assert_eq!(standard_font("CourierNewPSMT"), StandardFont::Courier);
        assert_eq!(standard_font("SomethingUnusual"), StandardFont::Helvetica);
    }
}
