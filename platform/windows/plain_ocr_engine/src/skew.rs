//! Finding how far a scanned page is turned, and turning it back.
//!
//! A sheet fed into a scanner is rarely square to it. Lines of text that
//! slope across the page run into the rows above and below them, which
//! layout cannot separate, so a page is straightened before its lines are
//! looked for.

use crate::layout::{Letters, letters};
use crate::{GrayImage, PixelBox};

/// The largest turn looked for, in degrees, either way.
const MAX_SKEW: f64 = 6.0;
/// The steps of the first search and of the second, in degrees.
const COARSE_STEP: f64 = 0.5;
const FINE_STEP: f64 = 0.05;
/// A turn smaller than this is left alone: turning an image softens it a
/// little, and so small a slope does no harm.
const MIN_SKEW: f64 = 0.2;
/// The fewest letters a page must have for its turn to be judged.
const MIN_LETTERS: usize = 40;
/// How much sharper the rows of text must become for a turn to count.
const MIN_GAIN: f64 = 1.05;
/// The gray level of paper, for a scan with nothing on it to go by.
const PAPER: f32 = 255.0;

/// How sharply the letters fall into rows when the page is taken to slope
/// by `degrees`: each letter's foot is slid along the slope to the page's
/// left edge, the feet are counted row by row, and the counts are squared
/// and added. Letters standing on shared baselines pile into few rows and
/// give a large sum; anything else spreads them out.
fn sharpness(feet: &[(f64, f64)], degrees: f64, rows: usize) -> f64 {
    let slope = degrees.to_radians().tan();
    let mut counts = vec![0_u32; rows + 1];
    for &(x, y) in feet {
        let row = (y + x * slope).round();
        if row >= 0.0 && (row as usize) < counts.len() {
            counts[row as usize] += 1;
        }
    }
    counts.iter().map(|&count| f64::from(count).powi(2)).sum()
}

/// Estimate how far a page's lines of text slope, in degrees: positive
/// when they rise to the right, as when the page was turned
/// counter-clockwise. Returns 0 when the page is straight, has too little
/// text to tell, or slopes more than about six degrees.
pub fn estimate_skew(image: &GrayImage) -> f64 {
    let Some(Letters {
        factor,
        pieces,
        typical,
        ..
    }) = letters(image)
    else {
        return 0.0;
    };
    // The foot of each letter-sized piece: the middle of its bottom edge.
    // Dots, commas, and marks are left out, since they do not stand on
    // the baseline.
    let feet: Vec<(f64, f64)> = pieces
        .iter()
        .filter(|piece| piece.bottom - piece.top >= typical * 0.6)
        .map(|piece| ((piece.left + piece.right) / 2.0, piece.bottom))
        .collect();
    if feet.len() < MIN_LETTERS {
        return 0.0;
    }
    let rows = image.height() / factor + image.width() / factor;
    // Feet may slide above the top of the page; shift them down so that
    // every row has a place.
    let shift = (image.width() / factor) as f64 * MAX_SKEW.to_radians().tan();
    let feet: Vec<(f64, f64)> = feet.iter().map(|&(x, y)| (x, y + shift)).collect();
    let score = |degrees: f64| sharpness(&feet, degrees, rows);
    let search = |middle: f64, reach: f64, step: f64| {
        let steps = (reach / step).round() as i32;
        (-steps..=steps)
            .map(|index| middle + f64::from(index) * step)
            .map(|degrees| (score(degrees), degrees))
            .fold(
                (f64::MIN, 0.0),
                |best, found| if found.0 > best.0 { found } else { best },
            )
    };
    let (_, coarse) = search(0.0, MAX_SKEW, COARSE_STEP);
    let (best, degrees) = search(coarse, COARSE_STEP, FINE_STEP);
    if degrees.abs() < MIN_SKEW || degrees.abs() > MAX_SKEW || best < MIN_GAIN * score(0.0) {
        return 0.0;
    }
    degrees
}

/// A turn of the page about its middle.
#[derive(Debug, Clone, Copy)]
pub(crate) struct Turn {
    cos: f64,
    sin: f64,
    middle: (f64, f64),
}

impl Turn {
    /// The turn that straightens a page whose lines slope by `degrees`.
    pub(crate) fn straightening(image: &GrayImage, degrees: f64) -> Self {
        let angle = degrees.to_radians();
        Self {
            cos: angle.cos(),
            sin: angle.sin(),
            middle: (image.width() as f64 / 2.0, image.height() as f64 / 2.0),
        }
    }

    /// Where a point of the straightened page lies on the page as it was
    /// scanned.
    pub(crate) fn to_scan(self, x: f64, y: f64) -> (f64, f64) {
        let (dx, dy) = (x - self.middle.0, y - self.middle.1);
        (
            self.middle.0 + dx * self.cos + dy * self.sin,
            self.middle.1 - dx * self.sin + dy * self.cos,
        )
    }

    /// The box on the scanned page that holds a box of the straightened
    /// page, kept inside the page.
    pub(crate) fn box_on_scan(self, bounds: PixelBox, image: &GrayImage) -> PixelBox {
        let corners = [
            (bounds.left, bounds.top),
            (bounds.right, bounds.top),
            (bounds.left, bounds.bottom),
            (bounds.right, bounds.bottom),
        ]
        .map(|(x, y)| self.to_scan(x as f64, y as f64));
        let across = corners.map(|corner| corner.0);
        let down = corners.map(|corner| corner.1);
        let least = |values: [f64; 4]| values.into_iter().fold(f64::INFINITY, f64::min);
        let most = |values: [f64; 4]| values.into_iter().fold(f64::NEG_INFINITY, f64::max);
        let place = |value: f64, limit: usize| (value.max(0.0) as usize).min(limit);
        PixelBox {
            left: place(least(across).floor(), image.width()),
            top: place(least(down).floor(), image.height()),
            right: place(most(across).ceil(), image.width()),
            bottom: place(most(down).ceil(), image.height()),
        }
    }
}

/// Turn a page image so that lines sloping by `degrees` become level. The
/// result is the same size; what the turn leaves uncovered is paper, and
/// what it pushes off the page is lost.
pub(crate) fn straighten(image: &GrayImage, degrees: f64) -> GrayImage {
    let turn = Turn::straightening(image, degrees);
    let (width, height) = (image.width(), image.height());
    let source = image.data();
    // What lies outside the scan is filled with the scan's own paper
    // level, its middle gray level; white beside gray paper would leave an
    // edge that looks like ink.
    let mut counts = [0_usize; 256];
    for &gray in source {
        counts[usize::from(gray)] += 1;
    }
    let mut seen = 0;
    let mut paper = PAPER;
    for (gray, &count) in counts.iter().enumerate() {
        seen += count;
        if seen * 2 >= source.len() {
            paper = gray as f32;
            break;
        }
    }
    let level = |x: isize, y: isize| {
        if x < 0 || y < 0 || x as usize >= width || y as usize >= height {
            paper
        } else {
            f32::from(source[y as usize * width + x as usize])
        }
    };
    let mut pixels = Vec::with_capacity(width * height);
    for y in 0..height {
        // A row of the straightened page is a straight run across the
        // scan, so each pixel is one step along it from the last.
        let (mut scan_x, mut scan_y) = turn.to_scan(0.5, y as f64 + 0.5);
        for _ in 0..width {
            // Blend the four scan pixels around the point.
            let (fx, fy) = (scan_x - 0.5, scan_y - 0.5);
            let (x0, y0) = (fx.floor(), fy.floor());
            let (share_x, share_y) = ((fx - x0) as f32, (fy - y0) as f32);
            let (x0, y0) = (x0 as isize, y0 as isize);
            let top = level(x0, y0) * (1.0 - share_x) + level(x0 + 1, y0) * share_x;
            let bottom = level(x0, y0 + 1) * (1.0 - share_x) + level(x0 + 1, y0 + 1) * share_x;
            pixels.push((top * (1.0 - share_y) + bottom * share_y).round() as u8);
            scan_x += turn.cos;
            scan_y -= turn.sin;
        }
    }
    // The size is the image's own, so this cannot fail; an image that did
    // would be returned as it was.
    GrayImage::new(width, height, pixels).unwrap_or_else(|_| image.clone())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A page of "text": rows of small boxes, the whole turned so that
    /// its lines rise to the right by `degrees`.
    fn page(degrees: f64) -> GrayImage {
        let (width, height) = (900_usize, 700_usize);
        let mut pixels = vec![255_u8; width * height];
        let slope = degrees.to_radians().tan();
        for row in 0..14 {
            for letter in 0..48 {
                let left = 60 + letter * 16;
                let level = 90.0 + row as f64 * 38.0;
                // The row's baseline rises as it goes right.
                let top = (level - (left as f64 - 450.0) * slope).round() as usize;
                for y in top..top + 14 {
                    pixels[y * width + left..][..10].fill(0);
                }
            }
        }
        GrayImage::new(width, height, pixels).unwrap()
    }

    #[test]
    fn the_slope_of_a_turned_page_is_found() {
        assert_eq!(estimate_skew(&page(0.0)), 0.0);
        for degrees in [-4.0, -1.5, 0.6, 2.0, 5.0] {
            let found = estimate_skew(&page(degrees));
            assert!((found - degrees).abs() < 0.15, "{degrees}: found {found}");
        }
        // Too little text to judge, and a blank page.
        let blank = GrayImage::new(300, 300, vec![255; 90_000]).unwrap();
        assert_eq!(estimate_skew(&blank), 0.0);
    }

    #[test]
    fn a_straightened_page_is_level_again() {
        let turned = page(3.0);
        let level = straighten(&turned, estimate_skew(&turned));
        assert_eq!((level.width(), level.height()), (900, 700));
        assert_eq!(estimate_skew(&level), 0.0);
        // The rows are apart again: between two rows of text, a whole row
        // of pixels across the text's width is paper.
        let lines = crate::find_lines(&level);
        assert_eq!(lines.len(), 14);
        for line in &lines {
            assert!(line.bounds.height() <= 18, "{line:?}");
            assert!(line.bounds.width() > 700, "{line:?}");
        }
    }

    #[test]
    fn a_point_of_the_straightened_page_is_found_on_the_scan() {
        let image = GrayImage::new(200, 100, vec![255; 20_000]).unwrap();
        let turn = Turn::straightening(&image, 90.0);
        // The middle stays put; a point to its right on the level page
        // lies above it on a scan whose lines rise at a right angle.
        let (x, y) = turn.to_scan(100.0, 50.0);
        assert!((x - 100.0).abs() < 1e-9 && (y - 50.0).abs() < 1e-9);
        let (x, y) = turn.to_scan(130.0, 50.0);
        assert!((x - 100.0).abs() < 1e-9 && (y - 20.0).abs() < 1e-9);

        // A small turn moves a box a little and widens its bounds.
        let turn = Turn::straightening(&image, 2.0);
        let bounds = PixelBox {
            left: 150,
            top: 40,
            right: 190,
            bottom: 60,
        };
        let on_scan = turn.box_on_scan(bounds, &image);
        assert!(on_scan.left >= 148 && on_scan.right <= 200);
        // Right of the middle, rising lines lie higher on the scan.
        assert!(on_scan.top < 40 && on_scan.bottom < 60);
        assert!(on_scan.height() >= 20);
    }
}
