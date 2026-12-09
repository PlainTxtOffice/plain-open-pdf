//! The network's scores against PyTorch's.
//!
//! `golden/random-1.pocr` is a small model with random weights and
//! `golden/random-1.golden` holds line images with the scores PyTorch gives
//! them from the same stored weights. Both are written by the training lab:
//! run `python -m pocr.golden` in `platform/windows/ocr_lab/`. If the
//! network in this crate and the one in the lab ever differ, in a layer, a
//! gate order, a padding, or how weights are stored, this test shows it.

use plain_ocr_engine::{GrayImage, Recognizer};

const MODEL: &[u8] = include_bytes!("golden/random-1.pocr");
const GOLDEN: &[u8] = include_bytes!("golden/random-1.golden");

/// How far a score may be from PyTorch's. The two add the same numbers in
/// different orders, which moves 32-bit sums by far less than this.
const TOLERANCE: f32 = 1e-3;

/// One line image and the scores expected for it.
struct Case {
    line: GrayImage,
    steps: usize,
    classes: usize,
    scores: Vec<f32>,
}

fn take<'a>(rest: &mut &'a [u8], count: usize) -> &'a [u8] {
    let (taken, after) = rest.split_at(count);
    *rest = after;
    taken
}

fn number(rest: &mut &[u8]) -> usize {
    u32::from_le_bytes(take(rest, 4).try_into().unwrap()) as usize
}

fn cases() -> Vec<Case> {
    let mut rest = GOLDEN;
    assert_eq!(take(&mut rest, 4), b"POCG");
    let count = u16::from_le_bytes(take(&mut rest, 2).try_into().unwrap());
    let mut cases = Vec::new();
    for _ in 0..count {
        let width = number(&mut rest);
        let pixels = take(&mut rest, 32 * width).to_vec();
        let steps = number(&mut rest);
        let classes = number(&mut rest);
        let scores = take(&mut rest, 4 * steps * classes)
            .as_chunks::<4>()
            .0
            .iter()
            .map(|bytes| f32::from_le_bytes(*bytes))
            .collect();
        cases.push(Case {
            line: GrayImage::new(width, 32, pixels).unwrap(),
            steps,
            classes,
            scores,
        });
    }
    assert!(rest.is_empty());
    cases
}

#[test]
fn the_network_scores_lines_as_pytorch_does() {
    let recognizer = Recognizer::from_bytes(MODEL).unwrap();
    assert_eq!(recognizer.model_id(), "random-1");
    let cases = cases();
    assert!(cases.len() >= 4);
    let mut compared = 0;
    for case in &cases {
        let scores = recognizer.line_scores(&case.line).unwrap();
        let width = case.line.width();
        assert_eq!(scores.steps, case.steps, "width {width}");
        assert_eq!(scores.steps, width / 4, "width {width}");
        if scores.steps == 0 {
            continue;
        }
        assert_eq!(scores.classes, case.classes, "width {width}");
        assert_eq!(scores.classes, recognizer.characters().len() + 1);
        let worst = scores
            .values
            .iter()
            .zip(&case.scores)
            .map(|(ours, theirs)| (ours - theirs).abs())
            .fold(0.0_f32, f32::max);
        assert!(worst < TOLERANCE, "width {width}: off by {worst}");
        // The scores are not all alike, so agreeing means something.
        let spread = case.scores.iter().copied().fold(f32::MIN, f32::max)
            - case.scores.iter().copied().fold(f32::MAX, f32::min);
        assert!(spread > 0.1, "width {width}: spread {spread}");
        compared += scores.values.len();
    }
    assert!(compared > 10_000);
}

#[test]
fn the_same_characters_are_read_from_either_set_of_scores() {
    let recognizer = Recognizer::from_bytes(MODEL).unwrap();
    for case in cases() {
        let read = recognizer.recognize_line(&case.line).unwrap();
        // The best class at each step of PyTorch's scores, with repeats
        // joined and blanks dropped.
        let mut expected = String::new();
        let mut previous = 0;
        for step in case.scores.chunks_exact(case.classes.max(1)) {
            let mut class = 0;
            for (index, &score) in step.iter().enumerate() {
                if score > step[class] {
                    class = index;
                }
            }
            if class != 0 && class != previous {
                expected.push(recognizer.characters()[class - 1]);
            }
            previous = class;
        }
        assert_eq!(read.text, expected, "width {}", case.line.width());
    }
}
