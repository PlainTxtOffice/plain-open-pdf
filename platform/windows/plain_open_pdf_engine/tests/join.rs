//! Joining a document's pages into one tall page.

use plain_open_pdf_engine::{
    Document, DocumentError, JoinOptions, LinkTarget, MAX_PAGE_SIDE, OutlineItem, Rectangle, View,
};

/// Assembles a PDF file from numbered objects.
struct Builder {
    bytes: Vec<u8>,
    offsets: Vec<(u32, usize)>,
}

impl Builder {
    fn new() -> Self {
        Self {
            bytes: b"%PDF-1.7\n".to_vec(),
            offsets: Vec::new(),
        }
    }

    fn object(&mut self, number: u32, body: &str) {
        self.offsets.push((number, self.bytes.len()));
        let text = format!("{number} 0 obj\n{body}\nendobj\n");
        self.bytes.extend(text.as_bytes());
    }

    fn stream(&mut self, number: u32, data: &str) {
        self.offsets.push((number, self.bytes.len()));
        let head = format!(
            "{number} 0 obj\n<< /Length {} >>\nstream\n{data}\nendstream\nendobj\n",
            data.len()
        );
        self.bytes.extend(head.as_bytes());
    }

    fn finish(mut self) -> Vec<u8> {
        let start = self.bytes.len();
        let mut text = String::from("xref\n");
        for &(number, offset) in &self.offsets {
            text += &format!("{number} 1\n{offset:010} 00000 n \n");
        }
        let size = self.offsets.iter().map(|entry| entry.0).max().unwrap_or(0) + 1;
        text += &format!("trailer\n<< /Root 1 0 R /Size {size} >>\nstartxref\n{start}\n%%EOF\n");
        self.bytes.extend(text.as_bytes());
        self.bytes
    }
}

/// A document whose pages are given as (page entries, content).
///
/// Every page names its font `F1`, and the pages take turns between two
/// fonts, so a joined page that mixed up resources would show.
fn document(pages: &[(&str, &str)]) -> Document {
    let mut builder = Builder::new();
    builder.object(1, "<< /Type /Catalog /Pages 2 0 R >>");
    let kids: Vec<String> = (0..pages.len())
        .map(|index| format!("{} 0 R", 10 + 2 * index))
        .collect();
    builder.object(
        2,
        &format!(
            "<< /Type /Pages /Count {} /Kids [{}] >>",
            pages.len(),
            kids.join(" ")
        ),
    );
    builder.object(3, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>");
    builder.object(4, "<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>");
    for (index, (entries, content)) in pages.iter().enumerate() {
        let number = 10 + 2 * index as u32;
        let font = 3 + index % 2;
        builder.object(
            number,
            &format!(
                "<< /Type /Page /Parent 2 0 R {entries} /Contents {} 0 R \
                 /Resources << /Font << /F1 {font} 0 R >> >> >>",
                number + 1
            ),
        );
        builder.stream(number + 1, content);
    }
    Document::open(builder.finish()).unwrap()
}

fn rectangle(left: f64, bottom: f64, right: f64, top: f64) -> Rectangle {
    Rectangle {
        left,
        bottom,
        right,
        top,
    }
}

fn close(actual: f64, expected: f64) -> bool {
    (actual - expected).abs() < 0.01
}

#[test]
fn joined_pages_keep_their_text_selectable_and_in_place() {
    let mut document = document(&[
        (
            "/MediaBox [0 0 200 300]",
            "BT /F1 10 Tf 20 250 Td (First) Tj ET",
        ),
        (
            "/MediaBox [0 0 200 300]",
            "BT /F1 10 Tf 20 250 Td (Second) Tj ET",
        ),
        (
            "/MediaBox [0 0 100 150]",
            "BT /F1 10 Tf 10 100 Td (Third) Tj ET",
        ),
    ]);
    let report = document.join_pages(JoinOptions::default()).unwrap();
    assert_eq!(
        (report.pages, report.joined, report.blank_left_out),
        (1, 3, 0)
    );

    let saved = document.save().unwrap();
    for mut document in [document, Document::open(saved).unwrap()] {
        assert_eq!(document.page_count(), 1);
        // As wide as the widest page, as tall as all of them together.
        assert_eq!(
            document.pages()[0].media_box,
            rectangle(0.0, 0.0, 200.0, 750.0)
        );
        assert_eq!(document.page_text(0).unwrap(), "First\nSecond\nThird\n");
        let glyphs = document.page_glyphs(0).unwrap();
        let start = |text: &str| {
            let words = ["First", "Second", "Third"];
            let before: usize = words
                .iter()
                .take_while(|word| **word != text)
                .map(|word| word.len())
                .sum();
            (glyphs[before].x, glyphs[before].y)
        };
        // The first page is at the top; the narrow last page is centred.
        assert_eq!(start("First"), (20.0, 700.0));
        assert_eq!(start("Second"), (20.0, 400.0));
        assert_eq!(start("Third"), (60.0, 100.0));
        assert_eq!(document.search_page(0, "second").unwrap().len(), 1);
        assert_eq!(document.page_words(0).unwrap().len(), 3);
    }
}

#[test]
fn a_turned_page_is_joined_as_it_is_displayed() {
    let mut document = document(&[(
        "/MediaBox [0 0 200 300] /Rotate 90",
        "BT /F1 10 Tf 20 250 Td (Turned) Tj ET",
    )]);
    document.join_pages(JoinOptions::default()).unwrap();
    // A page 200 by 300 turned a quarter is displayed 300 by 200.
    let page = document.pages()[0];
    assert_eq!(page.media_box, rectangle(0.0, 0.0, 300.0, 200.0));
    assert_eq!(page.rotation, 0);
    let glyph = &document.page_glyphs(0).unwrap()[0];
    assert!(close(glyph.x, 250.0) && close(glyph.y, 180.0), "{glyph:?}");
    assert_eq!(document.page_text(0).unwrap(), "Turned\n");
}

#[test]
fn a_crop_box_limits_what_is_joined() {
    let mut document = document(&[(
        "/MediaBox [0 0 200 300] /CropBox [50 100 150 200]",
        "BT /F1 10 Tf 60 150 Td (Inside) Tj ET",
    )]);
    document.join_pages(JoinOptions::default()).unwrap();
    assert_eq!(
        document.pages()[0].media_box,
        rectangle(0.0, 0.0, 100.0, 100.0)
    );
    let glyph = &document.page_glyphs(0).unwrap()[0];
    assert!(close(glyph.x, 10.0) && close(glyph.y, 50.0), "{glyph:?}");
}

#[test]
fn trimming_leaves_out_blank_space_and_blank_pages() {
    // A red block 40 points tall, a blank page, and a block 20 points tall.
    let mut document = document(&[
        ("/MediaBox [0 0 200 300]", "1 0 0 rg 10 100 40 40 re f"),
        ("/MediaBox [0 0 200 300]", ""),
        ("/MediaBox [0 0 200 300]", "0 0 1 rg 10 200 40 20 re f"),
    ]);
    let options = JoinOptions {
        trim_blank_space: true,
        gap: 12.0,
    };
    let report = document.join_pages(options).unwrap();
    assert_eq!(
        (report.pages, report.joined, report.blank_left_out),
        (1, 2, 1)
    );
    // Three gaps of 12, and each block with a point of room on both sides.
    let page = document.pages()[0];
    assert!(close(page.media_box.width(), 200.0));
    assert!(
        close(page.media_box.height(), 36.0 + 42.0 + 22.0),
        "{page:?}"
    );

    let image = document.render_page(0, 1.0).unwrap();
    let pixel = |x: usize, y: usize| {
        let start = (y * image.width() + x) * 4;
        image.data()[start..start + 3].to_vec()
    };
    // The red block starts 13 points down, the blue one 67 points down.
    assert_eq!(pixel(30, 5), [255, 255, 255]);
    assert_eq!(pixel(30, 30), [255, 0, 0]);
    assert_eq!(pixel(30, 60), [255, 255, 255]);
    assert_eq!(pixel(30, 78), [0, 0, 255]);
    assert_eq!(pixel(120, 30), [255, 255, 255]);
}

#[test]
fn trimming_keeps_text_that_no_font_can_draw() {
    // No fallback font is set, so this text draws nothing; its page still
    // counts as showing something, and only its blank space goes.
    let mut document = document(&[
        (
            "/MediaBox [0 0 200 300]",
            "BT /F1 10 Tf 20 250 Td (Kept) Tj ET",
        ),
        ("/MediaBox [0 0 200 300]", ""),
    ]);
    let options = JoinOptions {
        trim_blank_space: true,
        gap: 12.0,
    };
    let report = document.join_pages(options).unwrap();
    assert_eq!(
        (report.pages, report.joined, report.blank_left_out),
        (1, 1, 1)
    );
    assert_eq!(document.page_text(0).unwrap(), "Kept\n");
    // Two gaps, the glyph from 10 points above its baseline to 3 below,
    // and a point of room on each side.
    let height = document.pages()[0].media_box.height();
    assert!(close(height, 24.0 + 13.0 + 2.0), "{height}");
    let glyph = &document.page_glyphs(0).unwrap()[0];
    assert!(
        close(glyph.x, 20.0) && close(glyph.y, 12.0 + 1.0 + 3.0),
        "{glyph:?}"
    );
}

#[test]
fn a_document_of_blank_pages_keeps_them() {
    let mut document = document(&[
        ("/MediaBox [0 0 200 300]", ""),
        ("/MediaBox [0 0 200 100]", ""),
    ]);
    let options = JoinOptions {
        trim_blank_space: true,
        gap: 12.0,
    };
    let report = document.join_pages(options).unwrap();
    assert_eq!(
        (report.pages, report.joined, report.blank_left_out),
        (1, 2, 0)
    );
    assert!(close(
        document.pages()[0].media_box.height(),
        400.0 + 3.0 * 12.0
    ));
}

#[test]
fn links_and_outline_items_lead_to_the_same_place() {
    let mut document = document(&[
        (
            "/MediaBox [0 0 200 300]",
            "BT /F1 10 Tf 20 250 Td (One) Tj ET",
        ),
        (
            "/MediaBox [0 0 200 300]",
            "BT /F1 10 Tf 20 250 Td (Two) Tj ET",
        ),
    ]);
    document
        .add_link(
            0,
            rectangle(0.0, 240.0, 50.0, 260.0),
            &LinkTarget::Page(1),
            Some(View::Fit),
        )
        .unwrap();
    document
        .add_link(
            1,
            rectangle(0.0, 90.0, 50.0, 110.0),
            &LinkTarget::Uri("https://example.com/".to_owned()),
            None,
        )
        .unwrap();
    document
        .set_outline(&[
            OutlineItem {
                level: 1,
                title: "Second page".to_owned(),
                page: Some(1),
                view: Some(View::Xyz {
                    left: Some(0.0),
                    top: Some(200.0),
                    zoom: None,
                }),
            },
            OutlineItem {
                level: 1,
                title: "Nowhere".to_owned(),
                page: None,
                view: None,
            },
        ])
        .unwrap();

    document.join_pages(JoinOptions::default()).unwrap();
    let saved = document.save().unwrap();
    for mut document in [document, Document::open(saved).unwrap()] {
        let links = document.links(0).unwrap();
        assert_eq!(links.len(), 2);
        // The first page is the upper half of the tall page.
        assert_eq!(links[0].rectangle, rectangle(0.0, 540.0, 50.0, 560.0));
        assert_eq!(links[0].target, LinkTarget::Page(0));
        // A view that fitted the second page now names its top.
        assert_eq!(
            links[0].view,
            Some(View::Xyz {
                left: None,
                top: Some(300.0),
                zoom: None
            })
        );
        assert_eq!(links[1].rectangle, rectangle(0.0, 90.0, 50.0, 110.0));
        assert_eq!(
            links[1].target,
            LinkTarget::Uri("https://example.com/".to_owned())
        );

        let outline = document.outline().unwrap();
        assert_eq!(outline.len(), 2);
        assert_eq!(outline[0].page, Some(0));
        assert_eq!(
            outline[0].view,
            Some(View::Xyz {
                left: Some(0.0),
                top: Some(200.0),
                zoom: None
            })
        );
        assert_eq!(outline[1].page, None);
    }
}

#[test]
fn a_long_document_becomes_several_tall_pages() {
    let pages: Vec<(&str, &str)> = (0..20)
        .map(|_| ("/MediaBox [0 0 612 792]", "0 g 10 10 20 20 re f"))
        .collect();
    let mut document = document(&pages);
    let report = document.join_pages(JoinOptions::default()).unwrap();
    // Eighteen Letter pages fit in 200 inches; the other two follow.
    assert_eq!((report.pages, report.joined), (2, 20));
    let heights: Vec<f64> = document
        .pages()
        .iter()
        .map(|page| page.media_box.height())
        .collect();
    assert_eq!(heights, [18.0 * 792.0, 2.0 * 792.0]);
    assert!(heights.iter().all(|&height| height <= MAX_PAGE_SIDE));
}

#[test]
fn a_document_without_pages_is_refused() {
    let mut document = Document::new();
    assert_eq!(
        document.join_pages(JoinOptions::default()),
        Err(DocumentError::Structure(
            "a document needs at least one page"
        ))
    );
}
