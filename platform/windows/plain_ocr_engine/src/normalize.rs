//! Cutting one text line out of a page image and bringing it to the size
//! and contrast the recognizer reads.
//!
//! The training lab makes its line images with this same code, through the
//! Python bindings, so that the recognizer is trained on exactly what it
//! will later be given.

use crate::model::network::{LINE_HEIGHT, MAX_LINE_WIDTH};
use crate::{GrayImage, OcrError};

/// The gray level of paper, which fills what lies outside the page image.
const PAPER: f32 = 255.0;
/// How much of the line's height is added as margin on every side.
const MARGIN: f64 = 0.1;
/// The share of pixels, in thousandths, taken as the darkest ink when
/// stretching contrast.
const INK_SHARE: usize = 20;
/// The share of pixels, in thousandths, below the level taken as paper. A
/// line's box is mostly paper, so this level lies well inside it.
const PAPER_SHARE: usize = 700;
/// The least difference between ink and paper for contrast to be
/// stretched; below it the line is taken as blank.
const MIN_CONTRAST: usize = 24;

/// A rectangle of pixels: `left` and `top` are inside it, `right` and
/// `bottom` just past it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PixelBox {
    /// The first column.
    pub left: usize,
    /// The first row.
    pub top: usize,
    /// The column after the last.
    pub right: usize,
    /// The row after the last.
    pub bottom: usize,
}

impl PixelBox {
    /// The width in pixels.
    pub fn width(&self) -> usize {
        self.right.saturating_sub(self.left)
    }

    /// The height in pixels.
    pub fn height(&self) -> usize {
        self.bottom.saturating_sub(self.top)
    }
}

/// The share of each source pixel that one output pixel covers, when
/// `count` source pixels starting at `start` become `outputs` pixels.
///
/// When shrinking, an output pixel averages every source pixel under it,
/// each by how much of it lies under. When enlarging, it takes the two
/// nearest source pixels by how near their middles are.
fn weights(start: f64, count: f64, outputs: usize) -> Vec<Vec<(isize, f32)>> {
    let step = count / outputs as f64;
    (0..outputs)
        .map(|output| {
            let from = start + output as f64 * step;
            let mut shares = Vec::new();
            if step >= 1.0 {
                let to = from + step;
                let mut pixel = from.floor();
                while pixel < to {
                    let covered = (pixel + 1.0).min(to) - pixel.max(from);
                    if covered > 0.0 {
                        shares.push((pixel as isize, (covered / step) as f32));
                    }
                    pixel += 1.0;
                }
            } else {
                // The middle of the output pixel, measured from the middle
                // of source pixel 0.
                let middle = from + step / 2.0 - 0.5;
                let below = middle.floor();
                let share = (middle - below) as f32;
                shares.push((below as isize, 1.0 - share));
                shares.push((below as isize + 1, share));
            }
            shares
        })
        .collect()
}

/// Where the columns of a line image lie on the page it was cut from:
/// the page column that the line image's left edge stands for, and how
/// many page pixels one of its columns covers. `width` is the line
/// image's width, as [`normalized_line`] gave it for `bounds`.
pub(crate) fn columns_on_page(bounds: PixelBox, width: usize) -> (f64, f64) {
    let margin = bounds.height() as f64 * MARGIN;
    let source_width = bounds.width() as f64 + 2.0 * margin;
    (
        bounds.left as f64 - margin,
        source_width / width.max(1) as f64,
    )
}

/// Cut the line inside `bounds` out of a page image, with a small margin
/// around it, and return it [`LINE_HEIGHT`](crate::Recognizer::line_height)
/// pixels high with its width scaled alike and its contrast stretched so
/// that ink is black and paper white.
///
/// `bounds` should hold the line's ink closely, as layout finds it. What
/// the margin reaches outside the page reads as paper.
///
/// # Errors
///
/// Returns [`OcrError::Image`] when `bounds` is empty or lies outside the
/// image.
pub fn normalized_line(image: &GrayImage, bounds: PixelBox) -> Result<GrayImage, OcrError> {
    if bounds.width() == 0
        || bounds.height() == 0
        || bounds.right > image.width()
        || bounds.bottom > image.height()
    {
        return Err(OcrError::Image(
            "a line's box is empty or outside the image",
        ));
    }
    let margin = bounds.height() as f64 * MARGIN;
    let source_height = bounds.height() as f64 + 2.0 * margin;
    let source_width = bounds.width() as f64 + 2.0 * margin;
    let scale = LINE_HEIGHT as f64 / source_height;
    let width = ((source_width * scale).round() as usize).clamp(1, MAX_LINE_WIDTH);
    let columns = weights(bounds.left as f64 - margin, source_width, width);
    let rows = weights(bounds.top as f64 - margin, source_height, LINE_HEIGHT);

    // Columns first, for each source row the output rows read.
    let first_row = rows.first().and_then(|row| row.first()).map_or(0, |s| s.0);
    let last_row = rows.last().and_then(|row| row.last()).map_or(0, |s| s.0);
    let band = (last_row - first_row + 1).max(1) as usize;
    let mut across = vec![PAPER; band * width];
    for (index, target) in across.chunks_exact_mut(width).enumerate() {
        let y = first_row + index as isize;
        if y < 0 || y as usize >= image.height() {
            continue;
        }
        let source = &image.data()[y as usize * image.width()..][..image.width()];
        for (value, shares) in target.iter_mut().zip(&columns) {
            *value = shares
                .iter()
                .map(|&(x, share)| {
                    let gray = usize::try_from(x)
                        .ok()
                        .and_then(|x| source.get(x))
                        .map_or(PAPER, |&gray| f32::from(gray));
                    gray * share
                })
                .sum();
        }
    }
    let mut pixels = Vec::with_capacity(width * LINE_HEIGHT);
    for shares in &rows {
        for x in 0..width {
            let value: f32 = shares
                .iter()
                .map(|&(y, share)| across[(y - first_row) as usize * width + x] * share)
                .sum();
            pixels.push(value.round().clamp(0.0, 255.0) as u8);
        }
    }
    stretch(&mut pixels);
    GrayImage::new(width, LINE_HEIGHT, pixels)
}

/// Stretch gray levels so that the line's ink becomes black and its paper
/// white, whatever the scan's exposure. A line without enough contrast is
/// left as it is.
fn stretch(pixels: &mut [u8]) {
    let mut counts = [0_usize; 256];
    for &pixel in pixels.iter() {
        counts[usize::from(pixel)] += 1;
    }
    let level = |share: usize| {
        let wanted = pixels.len() * share / 1000;
        let mut seen = 0;
        for (level, &count) in counts.iter().enumerate() {
            seen += count;
            if seen > wanted {
                return level;
            }
        }
        255
    };
    let (ink, paper) = (level(INK_SHARE), level(PAPER_SHARE));
    if paper < ink + MIN_CONTRAST {
        return;
    }
    let range = (paper - ink) as f32;
    for pixel in pixels.iter_mut() {
        let level = (f32::from(*pixel) - ink as f32) / range;
        *pixel = (level.clamp(0.0, 1.0) * 255.0).round() as u8;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn image(width: usize, height: usize, level: impl Fn(usize, usize) -> u8) -> GrayImage {
        let mut data = Vec::new();
        for y in 0..height {
            for x in 0..width {
                data.push(level(x, y));
            }
        }
        GrayImage::new(width, height, data).unwrap()
    }

    fn whole(image: &GrayImage) -> PixelBox {
        PixelBox {
            left: 0,
            top: 0,
            right: image.width(),
            bottom: image.height(),
        }
    }

    #[test]
    fn a_line_comes_out_32_high_with_its_shape_kept() {
        // A box 80 high and 400 wide: with the margin, 96 by 416, which is
        // a third of the size at 32 high.
        let page = image(600, 200, |_, _| 255);
        let bounds = PixelBox {
            left: 100,
            top: 50,
            right: 500,
            bottom: 130,
        };
        let line = normalized_line(&page, bounds).unwrap();
        assert_eq!((line.width(), line.height()), (139, 32));
        assert!(line.data().iter().all(|&pixel| pixel == 255));

        // Enlarging keeps the shape too: 10 high and 50 wide becomes 12 by
        // 52, scaled by 32 over 12.
        let small = normalized_line(
            &page,
            PixelBox {
                left: 10,
                top: 10,
                right: 60,
                bottom: 20,
            },
        )
        .unwrap();
        assert_eq!((small.width(), small.height()), (139, 32));
    }

    #[test]
    fn ink_becomes_black_and_paper_white() {
        // A faint scan: paper at 200, a band of ink at 120 across the
        // middle fifth of the rows.
        let page = image(
            300,
            100,
            |_, y| if (40..60).contains(&y) { 120 } else { 200 },
        );
        let line = normalized_line(&page, whole(&page)).unwrap();
        let column: Vec<u8> = (0..32)
            .map(|y| line.data()[y * line.width() + 50])
            .collect();
        assert_eq!(column[0], 255);
        assert_eq!(column[31], 255);
        assert_eq!(column[16], 0);
        // The band keeps its place: rows 40 to 60 of 120 with the margin.
        let dark = column.iter().filter(|&&pixel| pixel < 128).count();
        assert!((4..=7).contains(&dark), "{dark} dark rows");
    }

    #[test]
    fn what_lies_outside_the_page_reads_as_paper() {
        // Ink fills the whole image, so only the margin can be paper.
        let page = image(40, 20, |x, _| if x < 30 { 0 } else { 255 });
        let line = normalized_line(&page, whole(&page)).unwrap();
        assert_eq!(line.data()[0], 255);
        assert_eq!(line.data()[16 * line.width() + line.width() / 2], 0);
        assert_eq!(*line.data().last().unwrap(), 255);
    }

    #[test]
    fn a_blank_line_is_left_as_it_is_and_bad_boxes_are_refused() {
        let page = image(64, 32, |x, _| 180 + (x % 8) as u8);
        let line = normalized_line(&page, whole(&page)).unwrap();
        assert!(
            line.data()
                .iter()
                .all(|&pixel| (170..=255).contains(&pixel))
        );
        for bounds in [
            PixelBox {
                left: 5,
                top: 5,
                right: 5,
                bottom: 20,
            },
            PixelBox {
                left: 0,
                top: 0,
                right: 65,
                bottom: 10,
            },
            PixelBox {
                left: 0,
                top: 10,
                right: 10,
                bottom: 33,
            },
        ] {
            assert!(normalized_line(&page, bounds).is_err());
        }
    }

    #[test]
    fn shrinking_averages_and_enlarging_blends() {
        // Shrinking by two: each output pixel is the mean of two.
        let halves = weights(0.0, 8.0, 4);
        assert_eq!(halves[1], [(2, 0.5), (3, 0.5)]);
        // By one and a half: pixel 0, and half of pixel 1.
        let uneven = weights(0.0, 3.0, 2);
        assert_eq!(uneven[0].len(), 2);
        assert!((uneven[0][0].1 - 2.0 / 3.0).abs() < 1e-6);
        assert!((uneven[0][1].1 - 1.0 / 3.0).abs() < 1e-6);
        // Enlarging by two: the first output pixel's middle lies a quarter
        // of a pixel before source pixel 0's middle.
        let doubled = weights(0.0, 2.0, 4);
        assert_eq!(doubled[0], [(-1, 0.25), (0, 0.75)]);
        assert_eq!(doubled[1], [(0, 0.75), (1, 0.25)]);
    }
}
