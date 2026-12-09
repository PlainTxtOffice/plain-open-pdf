//! The grayscale images the engine reads.

use crate::OcrError;

/// The most pixels an image may hold: enough for a large page at 600
/// pixels per inch.
const MAX_PIXELS: usize = 1 << 28;

/// An 8-bit grayscale image: rows from the top, one byte per pixel, 0 for
/// black and 255 for white, with no padding between rows.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct GrayImage {
    width: usize,
    height: usize,
    data: Vec<u8>,
}

impl GrayImage {
    /// Wrap pixel data of the given size.
    ///
    /// # Errors
    ///
    /// Returns [`OcrError::Image`] when `data` does not hold exactly
    /// `width * height` bytes, and [`OcrError::Limit`] when the image is too
    /// large.
    pub fn new(width: usize, height: usize, data: Vec<u8>) -> Result<Self, OcrError> {
        let pixels = width
            .checked_mul(height)
            .filter(|&pixels| pixels <= MAX_PIXELS)
            .ok_or(OcrError::Limit("the image has too many pixels"))?;
        if data.len() != pixels {
            return Err(OcrError::Image(
                "the pixel data does not match the image size",
            ));
        }
        Ok(Self {
            width,
            height,
            data,
        })
    }

    /// The width in pixels.
    pub fn width(&self) -> usize {
        self.width
    }

    /// The height in pixels.
    pub fn height(&self) -> usize {
        self.height
    }

    /// The pixels, row by row from the top.
    pub fn data(&self) -> &[u8] {
        &self.data
    }
}
