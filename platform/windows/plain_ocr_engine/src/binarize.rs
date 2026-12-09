//! Telling ink from paper, for finding where the text is.
//!
//! Layout works on a two-level image: each pixel is ink or paper. The
//! recognizer does not; it reads the gray levels of each line.

use crate::GrayImage;

/// How far the window used to judge a pixel reaches on each side of it.
const REACH: usize = 12;
/// How far below its surroundings' mean a pixel must be to count as ink,
/// as a share of the way down to the page's ink level, where the
/// surroundings are flat. This is the `k` of Wolf and Jolion's method.
const SENSITIVITY: f64 = 0.5;
/// The share of the page's pixels, in thousandths, taken as its darkest
/// ink when finding the ink level. A handful of specks do not set it.
const INK_SHARE: usize = 5;
/// The least spread of gray levels, anywhere on the page, for the page to
/// have anything on it.
const MIN_SPREAD: f64 = 4.0;
/// The share of the page's windows, in thousandths, taken as bare paper
/// when measuring its grain: even a full page has margins.
const GRAIN_SHARE: usize = 100;
/// How many times the paper's grain a pixel must lie below its
/// surroundings' mean to count as ink. Next to faint print the level
/// would otherwise rise into the grain and join the lines together.
const GRAIN_MARGIN: f64 = 2.5;
/// A pixel this dark is ink whatever surrounds it, so that the inside of
/// a stroke wider than the window is not taken for paper.
const SURELY_INK: u8 = 60;

/// A two-level image: `true` where there is ink.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Bitmap {
    pub width: usize,
    pub height: usize,
    pub ink: Vec<bool>,
}

/// Shrink an image by a whole factor, each pixel becoming the mean of the
/// block it stands for. Rows and columns left over at the edges are
/// dropped.
pub(crate) fn shrink(image: &GrayImage, factor: usize) -> (usize, usize, Vec<u8>) {
    let factor = factor.max(1);
    let (width, height) = (image.width() / factor, image.height() / factor);
    let mut sums = vec![0_u32; width];
    let mut pixels = Vec::with_capacity(width * height);
    let area = (factor * factor) as u32;
    for y in 0..height {
        sums.fill(0);
        for row in 0..factor {
            let start = (y * factor + row) * image.width();
            let source = &image.data()[start..start + width * factor];
            for (sum, block) in sums.iter_mut().zip(source.chunks_exact(factor)) {
                *sum += block.iter().map(|&gray| u32::from(gray)).sum::<u32>();
            }
        }
        pixels.extend(sums.iter().map(|&sum| ((sum + area / 2) / area) as u8));
    }
    (width, height, pixels)
}

/// Mark each pixel as ink or paper by Wolf and Jolion's method.
///
/// A pixel is ink when it is darker than a level set from the gray levels
/// around it and from the page as a whole:
///
/// - Where the surroundings are flat, the level lies part of the way from
///   their mean down to the page's ink level, so paper grain is not ink.
/// - Where they vary as much as anywhere on the page, as at a stroke's
///   edge, the level rises to their mean, so the whole stroke is ink.
///
/// Because the level is set against the page's own ink and its own
/// contrast, faint thin print is marked as fully as bold black print, and
/// a shadow across a scan does not turn into ink.
pub(crate) fn binarize(width: usize, height: usize, pixels: &[u8]) -> Bitmap {
    let blank = || Bitmap {
        width,
        height,
        ink: vec![false; width * height],
    };
    if width == 0 || height == 0 {
        return blank();
    }
    // Running totals: the entry at (x, y) holds the sum over every pixel
    // above and to the left of it, so the sum over any rectangle comes
    // from four entries.
    let stride = width + 1;
    let mut sums = vec![0_u64; stride * (height + 1)];
    let mut squares = vec![0_u64; stride * (height + 1)];
    let mut counts = [0_usize; 256];
    for y in 0..height {
        let (mut row_sum, mut row_squares) = (0_u64, 0_u64);
        for x in 0..width {
            let gray = pixels[y * width + x];
            counts[usize::from(gray)] += 1;
            let gray = u64::from(gray);
            row_sum += gray;
            row_squares += gray * gray;
            let at = (y + 1) * stride + x + 1;
            sums[at] = sums[at - stride] + row_sum;
            squares[at] = squares[at - stride] + row_squares;
        }
    }
    // The page's ink level: the gray level its darkest few pixels reach.
    let wanted = (width * height * INK_SHARE / 1000).max(1);
    let mut seen = 0;
    let mut ink_level = 0.0;
    for (level, &count) in counts.iter().enumerate() {
        seen += count;
        if seen >= wanted {
            ink_level = level as f64;
            break;
        }
    }
    let total = |table: &[u64], left: usize, top: usize, right: usize, bottom: usize| {
        table[bottom * stride + right] + table[top * stride + left]
            - table[top * stride + right]
            - table[bottom * stride + left]
    };
    // The mean and spread around every pixel, and the widest spread.
    let mut means = Vec::with_capacity(width * height);
    let mut spreads = Vec::with_capacity(width * height);
    let mut widest = 0.0_f32;
    for y in 0..height {
        let (top, bottom) = (y.saturating_sub(REACH), (y + REACH + 1).min(height));
        for x in 0..width {
            let (left, right) = (x.saturating_sub(REACH), (x + REACH + 1).min(width));
            let count = ((right - left) * (bottom - top)) as f64;
            let mean = total(&sums, left, top, right, bottom) as f64 / count;
            let variance = total(&squares, left, top, right, bottom) as f64 / count - mean * mean;
            let spread = variance.max(0.0).sqrt() as f32;
            widest = widest.max(spread);
            means.push(mean as f32);
            spreads.push(spread);
        }
    }
    if f64::from(widest) < MIN_SPREAD {
        return blank();
    }
    // The paper's grain: the spread in the flattest windows, counted in
    // quarter levels.
    let mut spread_counts = [0_usize; 512];
    for &spread in &spreads {
        spread_counts[((spread * 4.0) as usize).min(511)] += 1;
    }
    let wanted = (width * height * GRAIN_SHARE / 1000).max(1);
    let mut seen = 0;
    let mut grain = 0.0;
    for (quarters, &count) in spread_counts.iter().enumerate() {
        seen += count;
        if seen >= wanted {
            grain = quarters as f64 / 4.0;
            break;
        }
    }
    let ink = pixels
        .iter()
        .zip(means.iter().zip(&spreads))
        .map(|(&gray, (&mean, &spread))| {
            let (mean, spread) = (f64::from(mean), f64::from(spread));
            let flatness = 1.0 - spread / f64::from(widest);
            let margin = (SENSITIVITY * flatness * (mean - ink_level)).max(GRAIN_MARGIN * grain);
            let level = mean - margin;
            gray <= SURELY_INK || f64::from(gray) < level
        })
        .collect();
    Bitmap { width, height, ink }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn shrinking_takes_the_mean_of_each_block() {
        let image = GrayImage::new(5, 4, (0..20).map(|value| value * 10).collect()).unwrap();
        let (width, height, pixels) = shrink(&image, 2);
        assert_eq!((width, height), (2, 2));
        // The first block holds 0, 10, 50, and 60.
        assert_eq!(pixels, [30, 50, 130, 150]);
        let (width, height, same) = shrink(&image, 1);
        assert_eq!((width, height), (5, 4));
        assert_eq!(same, image.data());
    }

    #[test]
    fn dark_strokes_are_ink_whatever_the_background() {
        // A page whose background darkens from left to right, with a
        // stroke three pixels wide near each side, as far darker than its
        // own background as the other.
        let (width, height) = (200, 60);
        let mut pixels = Vec::new();
        for _ in 0..height {
            for x in 0..width {
                let paper = 250 - x / 2;
                let stroke = (20..23).contains(&x) || (170..173).contains(&x);
                pixels.push(if stroke { paper - 90 } else { paper } as u8);
            }
        }
        let bitmap = binarize(width, height, &pixels);
        let row = &bitmap.ink[30 * width..31 * width];
        let marked: Vec<usize> = (0..width).filter(|&x| row[x]).collect();
        assert_eq!(marked, [20, 21, 22, 170, 171, 172]);
    }

    #[test]
    fn a_blank_page_has_no_ink_and_a_wide_stroke_is_ink_throughout() {
        let blank = binarize(50, 50, &[240; 2500]);
        assert!(blank.ink.iter().all(|&ink| !ink));
        // A black bar 40 pixels high, taller than the window.
        let mut pixels = vec![255_u8; 100 * 100];
        for y in 30..70 {
            pixels[y * 100..(y + 1) * 100].fill(0);
        }
        let bar = binarize(100, 100, &pixels);
        assert!(bar.ink[50 * 100 + 50]);
        assert!(!bar.ink[10 * 100 + 50]);
    }
}
