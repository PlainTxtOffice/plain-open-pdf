//! An independent OCR engine under development for Plain Text Office apps.
//!
//! A [`Recognizer`] loads a model, the character set and weights of a small
//! neural network trained by this project. [`Recognizer::recognize`] finds
//! the lines of a page image, reads each with the network, and places every
//! word on the page.
//!
//! The crate has no dependencies and no `unsafe` code: the network runs on
//! the standard library alone.

mod binarize;
mod components;
mod error;
mod image;
mod layout;
mod model;
mod normalize;
mod page;
mod skew;

pub use error::OcrError;
pub use image::GrayImage;
pub use layout::{TextLine, find_lines};
pub use model::decode::Symbol;
pub use model::network::Scores;
pub use normalize::{PixelBox, normalized_line};
pub use page::{Line, Page, Word};
pub use skew::estimate_skew;

use model::network::Network;
use std::sync::OnceLock;

/// The model that ships inside this crate.
const EMBEDDED_MODEL: &[u8] = include_bytes!("../models/english-1.pocr");

/// The text read from one line image.
#[derive(Debug, Clone, PartialEq)]
pub struct LineText {
    /// The characters in reading order.
    pub text: String,
    /// Each character with where it lies along the line and how sure the
    /// network was of it.
    pub symbols: Vec<Symbol>,
}

/// Reads text from line images with a loaded model.
#[derive(Debug, Clone)]
pub struct Recognizer {
    id: String,
    characters: Vec<char>,
    network: Network,
}

impl Recognizer {
    /// Load a model from the bytes of a model file.
    ///
    /// # Errors
    ///
    /// Returns [`OcrError::Model`] when the bytes are not a model this
    /// crate can run, and [`OcrError::Limit`] when it is too large.
    pub fn from_bytes(bytes: &[u8]) -> Result<Self, OcrError> {
        let mut file = model::format::parse(bytes)?;
        let id = std::mem::take(&mut file.id);
        let characters = file.characters.clone();
        Ok(Self {
            id,
            characters,
            network: Network::new(file)?,
        })
    }

    /// The model that ships inside this crate, loaded once and shared.
    ///
    /// # Errors
    ///
    /// Returns an [`OcrError`] when the model built into the crate cannot
    /// be loaded, which a test guards against.
    pub fn embedded() -> Result<&'static Self, OcrError> {
        static EMBEDDED: OnceLock<Result<Recognizer, OcrError>> = OnceLock::new();
        EMBEDDED
            .get_or_init(|| Self::from_bytes(EMBEDDED_MODEL))
            .as_ref()
            .map_err(|error| *error)
    }

    /// The model's identifier, such as "english-1".
    pub fn model_id(&self) -> &str {
        &self.id
    }

    /// The characters the model can read.
    pub fn characters(&self) -> &[char] {
        &self.characters
    }

    /// The height in pixels a line image must have.
    pub fn line_height(&self) -> usize {
        model::network::LINE_HEIGHT
    }

    /// The network's score for every class at every step along a line,
    /// which is what [`recognize_line`](Self::recognize_line) reads the
    /// characters from. The training lab compares these with its own.
    ///
    /// # Errors
    ///
    /// Returns [`OcrError::Image`] when the line is not
    /// [`line_height`](Self::line_height) pixels high, and
    /// [`OcrError::Limit`] when it is too wide.
    pub fn line_scores(&self, line: &GrayImage) -> Result<Scores, OcrError> {
        self.network.scores(line)
    }

    /// Read the text of one line image: dark text on a light background,
    /// [`line_height`](Self::line_height) pixels high.
    ///
    /// # Errors
    ///
    /// Returns what [`line_scores`](Self::line_scores) does.
    pub fn recognize_line(&self, line: &GrayImage) -> Result<LineText, OcrError> {
        let scores = self.network.scores(line)?;
        let symbols = model::decode::greedy(&scores, &self.characters);
        Ok(LineText {
            text: symbols.iter().map(|symbol| symbol.character).collect(),
            symbols,
        })
    }
}
