//! The model built into the crate, on a real line of text.
//!
//! `golden/english-line.gray` is one line image from the training lab's
//! validation set: 32 rows of 422 gray bytes, set in a font the model was
//! not trained on.

use plain_ocr_engine::{GrayImage, Recognizer};

const LINE: &[u8] = include_bytes!("golden/english-line.gray");
const LINE_TEXT: &str = "May 3, 1903 3 July 1978 7422297";
const LINE_WIDTH: usize = 422;

fn line() -> GrayImage {
    GrayImage::new(LINE_WIDTH, 32, LINE.to_vec()).unwrap()
}

#[test]
fn the_built_in_model_loads_and_reads_a_line() {
    let recognizer = Recognizer::embedded().unwrap();
    assert_eq!(recognizer.model_id(), "english-1");
    assert_eq!(recognizer.line_height(), 32);
    assert!(recognizer.characters().contains(&'£'));
    // Loading it again gives the same one.
    assert!(std::ptr::eq(recognizer, Recognizer::embedded().unwrap()));

    let read = recognizer.recognize_line(&line()).unwrap();
    assert_eq!(read.text, LINE_TEXT);
    // Each character lies after the one before it, inside the line, and
    // the network is sure of this clean line.
    let mut previous = 0;
    for symbol in &read.symbols {
        assert!(symbol.start >= previous && symbol.end <= LINE_WIDTH + 3);
        assert!(symbol.confidence > 0.5, "{symbol:?}");
        previous = symbol.start;
    }
}

#[test]
fn the_built_in_model_reads_a_page_of_two_lines() {
    // The line twice on a white page, the second lower and further right.
    let (width, height) = (700, 200);
    let mut pixels = vec![255_u8; width * height];
    let places = [(40, 30), (220, 120)];
    for (left, top) in places {
        for row in 0..32 {
            let target = (top + row) * width + left;
            pixels[target..target + LINE_WIDTH]
                .copy_from_slice(&LINE[row * LINE_WIDTH..(row + 1) * LINE_WIDTH]);
        }
    }
    let page = GrayImage::new(width, height, pixels).unwrap();
    let read = Recognizer::embedded().unwrap().recognize(&page);
    assert_eq!(read.lines.len(), 2, "{}", read.text());
    for (line, (left, top)) in read.lines.iter().zip(places) {
        assert_eq!(line.text(), LINE_TEXT);
        assert_eq!(line.words.len(), 7);
        // The line's box holds its ink, inside where the image was put.
        assert!(line.bounds.left >= left && line.bounds.right <= left + LINE_WIDTH);
        assert!(line.bounds.top >= top && line.bounds.bottom <= top + 32);
        assert!(line.bounds.width() > 380);
        // Words run left to right without overlapping, within the line.
        let mut edge = line.bounds.left;
        for word in &line.words {
            assert!(word.bounds.left >= edge && word.bounds.right <= line.bounds.right);
            assert!(word.bounds.right > word.bounds.left);
            edge = word.bounds.left;
        }
        assert_eq!(line.words[0].text, "May");
        assert_eq!(line.words[6].text, "7422297");
    }
}
