//! Finding the lines of text on a page image, and the order to read them
//! in.
//!
//! 1. The page is shrunk to roughly 150 pixels per inch and each pixel
//!    marked as ink or paper.
//! 2. The connected pieces of ink are found. Rules, frames, pictures, and
//!    single-pixel specks are set aside by their size against the typical
//!    letter's.
//! 3. Pieces that sit side by side, alike in height and close together,
//!    are chained into lines. This leaves out what does not line up with a
//!    letter body: the dots of i and j, commas, quotation marks, hyphens.
//! 4. Each such leftover joins the line whose band it lies in.
//! 5. The lines are put in reading order by cutting the page at its widest
//!    blank strips: first into columns, then into the blocks down each
//!    column.
//!
//! Not handled yet: skewed pages, lines that touch the line above or
//! below, tables, and text over pictures.

use crate::binarize::{binarize, shrink};
use crate::components::{Component, components};
use crate::{GrayImage, PixelBox};

/// The length of a page's longer side, in pixels, that layout works at.
/// A larger image is shrunk by a whole factor to come near it.
const LAYOUT_SIDE: usize = 1650;
/// The least height, in layout pixels, of a piece counted when working out
/// the typical letter height.
const MIN_LETTER_HEIGHT: usize = 4;
/// Which piece's height stands for the typical letter's, as a share of
/// the way up the heights in order.
const TYPICAL_SHARE: f64 = 0.7;
/// A piece taller than this many typical letters is a picture, a frame,
/// or a rule down the page, not text.
const MAX_HEIGHT_RATIO: f64 = 10.0;
/// A piece wider than this many typical letter heights and flatter than
/// half of one is a rule across the page.
const RULE_WIDTH_RATIO: f64 = 20.0;
/// Two pieces chain when the gap between them is at most this many times
/// the taller one's height, or the typical letter's when that is more.
/// A letter's height is about half its font size, so this is about the
/// font size: more than the space between words, even in a widely spaced
/// or fixed-width font, and less than the gutter between columns.
const CHAIN_GAP: f64 = 2.0;
/// Two pieces chain only when neither is more than this many times the
/// other's height.
const CHAIN_HEIGHT_RATIO: f64 = 3.0;
/// Two pieces chain only when they share this much of the shorter one's
/// height.
const CHAIN_OVERLAP: f64 = 0.5;
/// A leftover joins a line only when it is at most this tall against it.
const MINOR_HEIGHT: f64 = 0.7;
/// A leftover is at most this wide against the line's height: a mark or
/// two, not a run of text that happens to be short, such as a line with
/// no tall letters beside one that has them.
const MINOR_WIDTH: f64 = 1.5;
/// How far above a line, in its heights, a leftover's middle may lie.
const BAND_ABOVE: f64 = 0.6;
/// How far below a line, in its heights, a leftover's middle may lie.
const BAND_BELOW: f64 = 0.4;
/// A blank strip between columns is at least this many typical letter
/// heights wide.
const COLUMN_GAP: f64 = 2.0;
/// A blank strip between blocks is at least this many typical line heights
/// high.
const BLOCK_GAP: f64 = 1.0;
/// How near the page's edge, in layout pixels, a line counts as touching
/// it.
const EDGE: f64 = 1.0;
/// A line touching the edge is kept when its height is between these many
/// typical line heights and it is at least `EDGE_WIDE` times as wide as
/// it is high.
const EDGE_LOW: f64 = 0.6;
const EDGE_HIGH: f64 = 2.5;
const EDGE_WIDE: f64 = 2.0;
/// How many times the page may be cut in two when ordering lines.
const MAX_CUTS: usize = 64;
/// A chain of pieces taller than this many typical letters is not a line
/// of text: it is the pieces of a picture, which sit at every height and
/// so chain into one block. A heading in type three times the size of the
/// page's text still fits.
const MAX_LINE_RATIO: f64 = 6.0;
/// A chain this many times as tall as its tallest piece, and as the
/// typical letter, is several rows of pieces and so a picture too. A line
/// of text is hardly taller than its tallest letter.
const MAX_ROWS_RATIO: f64 = 3.0;
/// A piece too tall to be a letter is a picture when ink fills at least
/// this share of its box, and what lies inside it is not text. A frame
/// around a page or a table's grid fills far less.
const PICTURE_FILL: f64 = 0.1;

/// One line of text found on a page.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct TextLine {
    /// Which block of the page the line is in, counting from 0 in reading
    /// order. A block is a column, or a part of one set off by space.
    pub block: usize,
    /// The box that holds the line's ink, in pixels of the page image.
    pub bounds: PixelBox,
}

/// A box in layout pixels.
#[derive(Debug, Clone, Copy)]
pub(crate) struct Area {
    pub left: f64,
    pub top: f64,
    pub right: f64,
    pub bottom: f64,
}

impl Area {
    fn of(piece: &Component) -> Self {
        Self {
            left: piece.left as f64,
            top: piece.top as f64,
            right: piece.right as f64,
            bottom: piece.bottom as f64,
        }
    }

    fn height(&self) -> f64 {
        self.bottom - self.top
    }

    fn join(&mut self, other: &Self) {
        self.left = self.left.min(other.left);
        self.top = self.top.min(other.top);
        self.right = self.right.max(other.right);
        self.bottom = self.bottom.max(other.bottom);
    }
}

fn median(values: &mut [f64]) -> f64 {
    ranked(values, 0.5)
}

/// The value a given share of the way up the values in order: 0.5 is the
/// median. Returns 0 for no values.
fn ranked(values: &mut [f64], share: f64) -> f64 {
    values.sort_by(f64::total_cmp);
    let index = (values.len() as f64 * share) as usize;
    let last = values.len().saturating_sub(1);
    values.get(index.min(last)).copied().unwrap_or(0.0)
}

fn root(parents: &mut [usize], mut item: usize) -> usize {
    while parents[item] != item {
        parents[item] = parents[parents[item]];
        item = parents[item];
    }
    item
}

/// Chain pieces that sit side by side into lines, and return each line's
/// box with the height of its tallest piece.
fn chain(pieces: &[Area], typical: f64) -> Vec<(Area, f64)> {
    let mut order: Vec<usize> = (0..pieces.len()).collect();
    order.sort_by(|&a, &b| pieces[a].left.total_cmp(&pieces[b].left));
    let tallest = pieces.iter().map(Area::height).fold(typical, f64::max);
    let mut parents: Vec<usize> = (0..pieces.len()).collect();
    for (at, &first) in order.iter().enumerate() {
        let a = pieces[first];
        for &second in &order[at + 1..] {
            let b = pieces[second];
            let gap = b.left - a.right;
            if gap > CHAIN_GAP * tallest {
                break;
            }
            let (short, tall) = (a.height().min(b.height()), a.height().max(b.height()));
            let shared = a.bottom.min(b.bottom) - a.top.max(b.top);
            if gap <= CHAIN_GAP * tall.max(typical)
                && tall <= CHAIN_HEIGHT_RATIO * short
                && shared >= CHAIN_OVERLAP * short
            {
                let (one, other) = (root(&mut parents, first), root(&mut parents, second));
                parents[one.max(other)] = one.min(other);
            }
        }
    }
    let mut lines: Vec<Option<(Area, f64)>> = vec![None; pieces.len()];
    for (item, piece) in pieces.iter().enumerate() {
        let line = root(&mut parents, item);
        match &mut lines[line] {
            Some((area, tallest)) => {
                area.join(piece);
                *tallest = tallest.max(piece.height());
            }
            empty => *empty = Some((*piece, piece.height())),
        }
    }
    lines.into_iter().flatten().collect()
}

/// Set aside the chains that are pictures, and whatever lies in them or
/// in the pictures already found.
///
/// The pieces of a drawing or a photograph chain into a block many lines
/// high. Left among the lines, such a block would take every line of text
/// near it for one of its own marks and join them all into itself.
fn without_pictures(chains: Vec<(Area, f64)>, mut pictures: Vec<Area>, typical: f64) -> Vec<Area> {
    let (blocks, lines): (Vec<_>, Vec<_>) = chains.into_iter().partition(|(chain, tallest)| {
        let height = chain.height();
        height > MAX_LINE_RATIO * typical
            || (height > MAX_ROWS_RATIO * typical && height > MAX_ROWS_RATIO * tallest)
    });
    pictures.extend(blocks.into_iter().map(|(block, _)| block));
    lines
        .into_iter()
        .map(|(line, _)| line)
        .filter(|line| {
            let (across, down) = (
                (line.left + line.right) / 2.0,
                (line.top + line.bottom) / 2.0,
            );
            !pictures.iter().any(|picture| {
                (picture.left..=picture.right).contains(&across)
                    && (picture.top..=picture.bottom).contains(&down)
            })
        })
        .collect()
}

/// Join each small line, such as a dot or a comma on its own, to the line
/// whose band it lies in.
fn join_leftovers(lines: Vec<Area>, typical: f64) -> Vec<Area> {
    // A leftover is judged against each line as chaining left it. A line
    // that grew with every mark it took would reach into the lines above
    // and below it and take those too.
    let chained = lines.clone();
    let mut lines: Vec<Option<Area>> = lines.into_iter().map(Some).collect();
    let mut order: Vec<usize> = (0..lines.len()).collect();
    order.sort_by(|&a, &b| {
        let height = |index: usize| lines[index].map_or(0.0, |line| line.height());
        height(a).total_cmp(&height(b))
    });
    for &small in &order {
        let Some(joined) = lines[small] else {
            continue;
        };
        let leftover = chained[small];
        let middle = (leftover.top + leftover.bottom) / 2.0;
        // The nearest line whose band holds the leftover's middle: first
        // by how far the middle is from the line's own rows, then by the
        // gap along the line.
        let mut best: Option<(f64, f64, usize)> = None;
        for (index, line) in chained.iter().enumerate() {
            if lines[index].is_none() {
                continue;
            }
            let height = line.height();
            if index == small
                || leftover.height() > MINOR_HEIGHT * height
                || leftover.right - leftover.left > MINOR_WIDTH * height
            {
                continue;
            }
            if middle < line.top - BAND_ABOVE * height || middle > line.bottom + BAND_BELOW * height
            {
                continue;
            }
            let gap = (leftover.left - line.right)
                .max(line.left - leftover.right)
                .max(0.0);
            if gap > CHAIN_GAP * height.max(typical) {
                continue;
            }
            let outside = (line.top - middle).max(middle - line.bottom).max(0.0);
            if best.is_none_or(|(far, along, _)| (outside, gap) < (far, along)) {
                best = Some((outside, gap, index));
            }
        }
        if let Some((_, _, index)) = best {
            if let Some(line) = &mut lines[index] {
                line.join(&joined);
            }
            lines[small] = None;
        }
    }
    lines.into_iter().flatten().collect()
}

/// The widest blank strip, at least `least` wide, that divides spans laid
/// along one axis; returns where it starts.
fn widest_gap(spans: &mut [(f64, f64)], least: f64) -> Option<f64> {
    spans.sort_by(|a, b| a.0.total_cmp(&b.0));
    let mut reach = spans.first()?.1;
    let mut best: Option<(f64, f64)> = None;
    for &(start, end) in spans.iter() {
        let gap = start - reach;
        if gap >= least && best.is_none_or(|(widest, _)| gap > widest) {
            best = Some((gap, reach));
        }
        reach = reach.max(end);
    }
    best.map(|(_, at)| at)
}

/// Put lines in reading order: cut the page at its widest blank strip,
/// into columns when there is one between them and otherwise into the
/// blocks down the page, and read each part in turn.
fn read_in_order(
    lines: &[Area],
    part: Vec<usize>,
    gaps: (f64, f64),
    cuts: usize,
    blocks: &mut Vec<Vec<usize>>,
) {
    if part.len() > 1 && cuts < MAX_CUTS {
        let mut across: Vec<_> = part
            .iter()
            .map(|&i| (lines[i].left, lines[i].right))
            .collect();
        if let Some(at) = widest_gap(&mut across, gaps.0) {
            let (first, second) = part.into_iter().partition(|&i| lines[i].right <= at);
            read_in_order(lines, first, gaps, cuts + 1, blocks);
            read_in_order(lines, second, gaps, cuts + 1, blocks);
            return;
        }
        let mut down: Vec<_> = part
            .iter()
            .map(|&i| (lines[i].top, lines[i].bottom))
            .collect();
        if let Some(at) = widest_gap(&mut down, gaps.1) {
            let (first, second) = part.into_iter().partition(|&i| lines[i].bottom <= at);
            read_in_order(lines, first, gaps, cuts + 1, blocks);
            read_in_order(lines, second, gaps, cuts + 1, blocks);
            return;
        }
    }
    let mut part = part;
    part.sort_by(|&a, &b| lines[a].top.total_cmp(&lines[b].top));
    // Lines side by side on one row read from the left, whichever starts
    // a pixel higher.
    for at in 1..part.len() {
        let mut slot = at;
        while slot > 0 {
            let (before, this) = (lines[part[slot - 1]], lines[part[slot]]);
            let shared = before.bottom.min(this.bottom) - before.top.max(this.top);
            let short = before.height().min(this.height());
            if shared >= CHAIN_OVERLAP * short && this.left < before.left {
                part.swap(slot - 1, slot);
                slot -= 1;
            } else {
                break;
            }
        }
    }
    if !part.is_empty() {
        blocks.push(part);
    }
}

/// The letter-sized pieces of ink on a page, as layout sees them.
pub(crate) struct Letters {
    /// How many page pixels one layout pixel stands for.
    pub factor: usize,
    /// The pieces, in layout pixels.
    pub pieces: Vec<Area>,
    /// The typical letter height, in layout pixels.
    pub typical: f64,
    /// The pieces too tall to be letters and filled with ink: pictures.
    pub pictures: Vec<Area>,
}

/// Shrink a page for layout, mark its ink, and find the pieces of ink
/// that could be letters, dots, or marks. Returns `None` for a page with
/// nothing on it.
pub(crate) fn letters(image: &GrayImage) -> Option<Letters> {
    let longer = image.width().max(image.height());
    let factor = ((longer + LAYOUT_SIDE / 2) / LAYOUT_SIDE).max(1);
    let (width, height, pixels) = shrink(image, factor);
    if width == 0 || height == 0 {
        return None;
    }
    let found = components(&binarize(width, height, &pixels));
    let mut heights: Vec<f64> = found
        .iter()
        .filter(|piece| piece.height() >= MIN_LETTER_HEIGHT)
        .map(|piece| piece.height() as f64)
        .collect();
    // Faint or blurred print breaks letters into pieces, which drags the
    // median down, so the typical letter is taken from higher up.
    let typical = ranked(&mut heights, TYPICAL_SHARE);
    if typical == 0.0 {
        return None;
    }
    let pieces = found
        .iter()
        .filter(|piece| {
            let (wide, tall) = (piece.width() as f64, piece.height() as f64);
            piece.area > 2
                && tall <= MAX_HEIGHT_RATIO * typical
                && !(wide > RULE_WIDTH_RATIO * typical && tall < typical / 2.0)
        })
        .map(Area::of)
        .collect();
    let pictures = found
        .iter()
        .filter(|piece| {
            piece.height() as f64 > MAX_HEIGHT_RATIO * typical
                && piece.area as f64 >= PICTURE_FILL * (piece.width() * piece.height()) as f64
        })
        .map(Area::of)
        .collect();
    Some(Letters {
        factor,
        pieces,
        typical,
        pictures,
    })
}

/// Find the lines of text on a page image: dark text on a light
/// background, upright. The lines come in reading order.
pub fn find_lines(image: &GrayImage) -> Vec<TextLine> {
    let Some(Letters {
        factor,
        pieces: letters,
        typical,
        pictures,
    }) = letters(image)
    else {
        return Vec::new();
    };
    let lines: Vec<Area> = join_leftovers(
        without_pictures(chain(&letters, typical), pictures, typical),
        typical,
    )
    .into_iter()
    // What is left on its own and far smaller than a letter is a speck.
    .filter(|line| line.height() >= typical * 0.3 || line.right - line.left >= typical * 3.0)
    .collect();
    let mut line_heights: Vec<f64> = lines.iter().map(Area::height).collect();
    let line_height = median(&mut line_heights);
    // A scan's edges carry shadows and slivers of whatever lay beside the
    // page. What touches an edge is kept only if it is shaped like a line.
    let (wide, tall) = (
        (image.width() / factor) as f64,
        (image.height() / factor) as f64,
    );
    let lines: Vec<Area> = lines
        .into_iter()
        .filter(|line| {
            let at_edge = line.left <= EDGE
                || line.top <= EDGE
                || line.right >= wide - EDGE
                || line.bottom >= tall - EDGE;
            let (width, height) = (line.right - line.left, line.height());
            !at_edge
                || (height >= EDGE_LOW * line_height
                    && height <= EDGE_HIGH * line_height
                    && width >= EDGE_WIDE * height)
        })
        .collect();
    let mut blocks = Vec::new();
    read_in_order(
        &lines,
        (0..lines.len()).collect(),
        (COLUMN_GAP * typical, BLOCK_GAP * line_height),
        0,
        &mut blocks,
    );
    let scale = |value: f64, limit: usize| ((value as usize) * factor).min(limit);
    let mut found = Vec::with_capacity(lines.len());
    for (block, members) in blocks.iter().enumerate() {
        for &index in members {
            let line = lines[index];
            let bounds = PixelBox {
                left: scale(line.left, image.width()),
                top: scale(line.top, image.height()),
                right: scale(line.right, image.width()),
                bottom: scale(line.bottom, image.height()),
            };
            if bounds.width() > 0 && bounds.height() > 0 {
                found.push(TextLine { block, bounds });
            }
        }
    }
    found
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A white page on which boxes of ink can be drawn.
    struct Sheet {
        width: usize,
        height: usize,
        pixels: Vec<u8>,
    }

    impl Sheet {
        fn new(width: usize, height: usize) -> Self {
            Self {
                width,
                height,
                pixels: vec![255; width * height],
            }
        }

        fn ink(&mut self, left: usize, top: usize, wide: usize, tall: usize) {
            for y in top..top + tall {
                self.pixels[y * self.width + left..][..wide].fill(0);
            }
        }

        /// Draw a line of "words": letters 8 wide and 12 tall, 3 apart,
        /// with a wider space after every fifth. Returns its right edge.
        fn text(&mut self, left: usize, top: usize, letters: usize) -> usize {
            let mut x = left;
            for letter in 0..letters {
                self.ink(x, top, 8, 12);
                x += if letter % 5 == 4 { 18 } else { 11 };
            }
            x - 3
        }

        fn lines(&self) -> Vec<TextLine> {
            let image = GrayImage::new(self.width, self.height, self.pixels.clone()).unwrap();
            find_lines(&image)
        }
    }

    fn close(a: usize, b: usize) -> bool {
        a.abs_diff(b) <= 1
    }

    #[test]
    fn lines_are_found_with_their_dots_and_commas() {
        let mut sheet = Sheet::new(600, 200);
        for row in 0..3 {
            sheet.text(40, 30 + row * 22, 30);
        }
        // A dot above a letter of the second line, as on an i, and a comma
        // that hangs below it.
        sheet.ink(52, 46, 3, 3);
        sheet.ink(200, 62, 3, 6);
        let lines = sheet.lines();
        assert_eq!(lines.len(), 3);
        for (row, line) in lines.iter().enumerate() {
            assert_eq!(line.block, 0);
            assert!(close(line.bounds.left, 40), "{line:?}");
            assert!(line.bounds.width() > 300, "{line:?}");
            let top = 30 + row * 22;
            let (above, below) = if row == 1 { (6, 4) } else { (0, 0) };
            assert!(close(line.bounds.top, top - above), "{line:?}");
            assert!(close(line.bounds.bottom, top + 12 + below), "{line:?}");
        }
    }

    #[test]
    fn columns_are_read_one_after_the_other_below_a_heading() {
        let mut sheet = Sheet::new(800, 400);
        // A heading across the page, then two columns whose lines are level
        // with each other.
        sheet.text(60, 20, 55);
        for row in 0..5 {
            sheet.text(40, 80 + row * 20, 25);
            sheet.text(430, 80 + row * 20, 25);
        }
        let lines = sheet.lines();
        assert_eq!(lines.len(), 11);
        let blocks: Vec<usize> = lines.iter().map(|line| line.block).collect();
        assert_eq!(blocks, [0, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2]);
        assert!(close(lines[0].bounds.top, 20));
        // The left column first, top to bottom, then the right.
        for row in 0..5 {
            assert!(close(lines[1 + row].bounds.left, 40));
            assert!(close(lines[1 + row].bounds.top, 80 + row * 20));
            assert!(close(lines[6 + row].bounds.left, 430));
            assert!(close(lines[6 + row].bounds.top, 80 + row * 20));
        }
    }

    #[test]
    fn rules_pictures_and_specks_are_not_lines() {
        let mut sheet = Sheet::new(700, 500);
        sheet.text(50, 40, 30);
        sheet.text(50, 420, 30);
        // A rule across the page, a picture, and a speck far from any text.
        sheet.ink(50, 80, 600, 2);
        sheet.ink(100, 120, 300, 250);
        sheet.ink(600, 300, 1, 1);
        let lines = sheet.lines();
        assert_eq!(lines.len(), 2, "{lines:?}");
        assert!(close(lines[0].bounds.top, 40));
        assert!(close(lines[1].bounds.top, 420));
        assert!(Sheet::new(300, 300).lines().is_empty());
    }

    #[test]
    fn a_picture_made_of_many_pieces_does_not_take_the_text_around_it() {
        let mut sheet = Sheet::new(700, 620);
        for row in 0..3 {
            sheet.text(50, 30 + row * 22, 40);
            sheet.text(50, 520 + row * 22, 40);
        }
        // A drawing: strokes the size of letters at every height, each
        // overlapping the rows of the strokes beside it.
        for column in 0..36 {
            for row in 0..22 {
                let top = 130 + row * 16 + (column % 3) * 5;
                sheet.ink(60 + column * 16, top, 10, 13);
            }
        }
        let lines = sheet.lines();
        assert_eq!(lines.len(), 6, "{lines:?}");
        for (row, line) in lines.iter().enumerate() {
            let top = if row < 3 {
                30 + row * 22
            } else {
                520 + (row - 3) * 22
            };
            assert!(close(line.bounds.top, top), "{line:?}");
            assert!(close(line.bounds.bottom, top + 12), "{line:?}");
        }
    }

    #[test]
    fn a_large_page_is_measured_in_its_own_pixels() {
        // As a 300 pixel per inch scan: letters 24 by 36, shrunk by two
        // for layout.
        let mut sheet = Sheet::new(2400, 3300);
        for row in 0..4 {
            let mut x = 300;
            for letter in 0..40 {
                sheet.ink(x, 400 + row * 80, 24, 36);
                x += if letter % 5 == 4 { 54 } else { 33 };
            }
        }
        let lines = sheet.lines();
        assert_eq!(lines.len(), 4);
        for (row, line) in lines.iter().enumerate() {
            assert!(line.bounds.left.abs_diff(300) <= 2, "{line:?}");
            assert!(line.bounds.top.abs_diff(400 + row * 80) <= 2, "{line:?}");
            assert!(line.bounds.height().abs_diff(36) <= 4, "{line:?}");
            assert!(line.bounds.right > 1500 && line.bounds.right <= 2400);
        }
    }
}
