//! What can go wrong when loading a model or reading an image.

use std::fmt;

/// Why a model could not be loaded or an image could not be read.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OcrError {
    /// The model file is not in the format this crate reads, or is damaged.
    Model(&'static str),
    /// The model or image is larger than this crate accepts.
    Limit(&'static str),
    /// The image's size and its pixel data do not agree.
    Image(&'static str),
}

impl fmt::Display for OcrError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Model(reason) => write!(formatter, "the OCR model is not usable: {reason}"),
            Self::Limit(reason) => write!(formatter, "an OCR limit was exceeded: {reason}"),
            Self::Image(reason) => write!(formatter, "the image is not usable: {reason}"),
        }
    }
}

impl std::error::Error for OcrError {}
