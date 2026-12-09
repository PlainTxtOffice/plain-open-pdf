//! Time the recognizer on one line image.
//!
//! ```text
//! cargo run --release --example time_line -- MODEL.pocr [WIDTH] [RUNS]
//! ```
//!
//! The line is noise, so what is read means nothing; the time does not
//! depend on what the pixels show.

use plain_ocr_engine::{GrayImage, Recognizer};
use std::time::Instant;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut arguments = std::env::args().skip(1);
    let Some(path) = arguments.next() else {
        return Err("give the path of a model file".into());
    };
    let width: usize = arguments.next().map_or(Ok(1500), |text| text.parse())?;
    let runs: u32 = arguments.next().map_or(Ok(5), |text| text.parse())?;
    let recognizer = Recognizer::from_bytes(&std::fs::read(path)?)?;
    let height = recognizer.line_height();
    let pixels = (0..width * height)
        .map(|index| (index.wrapping_mul(2_654_435_761) >> 13) as u8)
        .collect();
    let line = GrayImage::new(width, height, pixels)?;
    let mut best = f64::INFINITY;
    for _ in 0..runs.max(1) {
        let start = Instant::now();
        let read = recognizer.recognize_line(&line)?;
        best = best.min(start.elapsed().as_secs_f64());
        std::hint::black_box(read);
    }
    println!(
        "model {}: a line {width} pixels wide takes {:.1} ms (best of {runs})",
        recognizer.model_id(),
        best * 1000.0
    );
    Ok(())
}
