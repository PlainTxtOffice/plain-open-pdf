# Plain OCR Engine

An independent Rust library for reading text from images, licensed under MIT.
It is being built so that Plain Open PDF can recognize the text of scanned
pages without Tesseract or any other program to install. It is written to be
used by other Plain Text Office apps as well, so it does not depend on the PDF
engine: its input is a plain grayscale image.

See [OCR status](OCR_STATUS.md) for what works and the order of work.

## How it works

The engine has two parts:

- **Layout**, written by hand: it finds the lines of a page image and the
  order to read them in. `src/layout.rs` describes the steps.
- **Recognition**, by a small neural network that this project trains itself:
  it reads the characters of one line image. The network's arithmetic is
  written in this crate, so the app ships no machine-learning runtime, only a
  weights file of well under a megabyte.

## Current capability

- Reads a model file: the character set and the weights. The format is this
  project's own; `src/model/format.rs` describes it byte by byte.
- Runs the recognizer network on a line image 32 pixels high: four
  convolutions, a step that joins the rows, bidirectional long short-term
  memory layers, and a linear layer.
- Reads the characters from the network's scores, with the pixel columns each
  character covers and how sure the network was.
- Gives the same scores as PyTorch for the same weights: `tests/golden.rs`
  compares them on a small model with random weights, written by the
  [training lab](../ocr_lab/README.md).
- Finds the lines of a page: it marks ink by Sauvola's method, finds the
  connected pieces of ink, chains them into lines, joins dots and commas to
  their lines, and orders the lines by columns and blocks.
- Reads a whole page on several threads and places each word on the page.

The built-in model, `models/english-1.pocr` (539 KB), was trained in
`ocr_lab/` on clean and scan-like lines. On generated pages in fonts it was
not trained on, it gets 0.46% of characters wrong on clean renders and 0.57%
on scan-like copies, at 0.2 to 0.3 seconds a page. Pages turned by a few
degrees are straightened first. Real scanned pages have not been measured
yet, and upside-down pages are not detected. Time a line with
`cargo run --release --example time_line -- MODEL.pocr`.

## The built-in model

`models/english-1.pocr` is this project's own work and is under the MIT
license with the rest of the crate. It holds only the network's weights; no
font and no text is inside it.

- **Reads:** printed English, in the printable ASCII characters and
  `£ € § ° • ©`.
- **Shape:** four convolution layers, a two-layer bidirectional LSTM, and a
  linear layer, about half a million weights stored as 8-bit numbers.
- **Trained on:** lines cut from pages that `ocr_lab/` generated and the PDF
  engine rendered, clean and made to look scanned. Nothing was scanned or
  collected from users.
- **Fonts:** 83 families from the Google Fonts repository, each under the SIL
  Open Font License 1.1 or the Apache License 2.0, listed in
  `ocr_lab/sources/fonts.json`.
- **Texts:** 24 books from Project Gutenberg that are in the public domain in
  the United States, listed in
  `ocr_lab/sources/texts.json`, and made-up numbers, dates, addresses, and
  codes.
- **Not good at:** noisy or low-resolution scans, print under about 8 points,
  tables and forms, photographed pages, upside-down pages, handwriting, and
  other languages.

## Use

```rust
use plain_ocr_engine::{GrayImage, Recognizer};

let recognizer = Recognizer::from_bytes(&model_bytes)?;
let page = GrayImage::new(width, height, gray_pixels)?;
for line in recognizer.recognize(&page).lines {
    println!("{}", line.text());
}
```

## Rules for this crate

- No dependencies and no `unsafe` code. Review any dependency before adding
  one, as the PDF engine does.
- Write from published algorithms and this project's own tests. Never copy or
  translate the source of Tesseract or another OCR engine.
- A model file and an image can come from anywhere. Check every size against
  what is there and against a named limit, and never panic on input.

## Build and validate

Run these commands from `platform/windows/plain_ocr_engine/` with the stable
Rust toolchain:

```powershell
cargo build --offline
cargo test --offline
cargo fmt --check
cargo clippy --offline --all-targets -- -D warnings
```

Cargo writes generated outputs to the ignored `target/` directory. Commit
`Cargo.lock`. The crate is not enabled for publication to a package registry.
