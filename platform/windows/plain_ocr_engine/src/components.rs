//! Finding the connected pieces of ink on a page: letters, dots, rules,
//! and specks.

use crate::binarize::Bitmap;

/// One connected piece of ink: its box, with `right` and `bottom` just
/// past it, and how many pixels it has.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct Component {
    pub left: usize,
    pub top: usize,
    pub right: usize,
    pub bottom: usize,
    pub area: usize,
}

impl Component {
    pub fn width(&self) -> usize {
        self.right - self.left
    }

    pub fn height(&self) -> usize {
        self.bottom - self.top
    }
}

/// A run of ink along one row, and the piece it has been put in.
struct Run {
    start: usize,
    end: usize,
    piece: usize,
}

/// The piece that stands for the one given, after merges.
fn root(parents: &mut [usize], mut piece: usize) -> usize {
    while parents[piece] != piece {
        parents[piece] = parents[parents[piece]];
        piece = parents[piece];
    }
    piece
}

/// Find every connected piece of ink. Pixels that touch at a side or a
/// corner are in the same piece.
///
/// Each row is read as runs of ink. A run joins the piece of any run it
/// touches in the row above; when it touches runs of two pieces, those
/// pieces are merged.
pub(crate) fn components(bitmap: &Bitmap) -> Vec<Component> {
    let mut parents: Vec<usize> = Vec::new();
    let mut boxes: Vec<Component> = Vec::new();
    let mut above: Vec<Run> = Vec::new();
    for y in 0..bitmap.height {
        let row = &bitmap.ink[y * bitmap.width..(y + 1) * bitmap.width];
        let mut current: Vec<Run> = Vec::new();
        let mut x = 0;
        let mut first = 0;
        while x < bitmap.width {
            if !row[x] {
                x += 1;
                continue;
            }
            let start = x;
            while x < bitmap.width && row[x] {
                x += 1;
            }
            // Runs above that end before this one starts cannot touch it
            // or any later run.
            while first < above.len() && above[first].end < start {
                first += 1;
            }
            let mut piece = None;
            let mut at = first;
            while at < above.len() && above[at].start <= x {
                let other = root(&mut parents, above[at].piece);
                match piece {
                    None => piece = Some(other),
                    Some(mine) if mine != other => {
                        let (keep, gone) = (mine.min(other), mine.max(other));
                        parents[gone] = keep;
                        piece = Some(keep);
                    }
                    Some(_) => {}
                }
                at += 1;
            }
            let piece = piece.unwrap_or_else(|| {
                parents.push(parents.len());
                boxes.push(Component {
                    left: start,
                    top: y,
                    right: x,
                    bottom: y + 1,
                    area: 0,
                });
                parents.len() - 1
            });
            let found = &mut boxes[piece];
            found.left = found.left.min(start);
            found.right = found.right.max(x);
            found.bottom = y + 1;
            found.area += x - start;
            current.push(Run {
                start,
                end: x,
                piece,
            });
        }
        above = current;
    }
    // Fold each merged piece into the one that stands for it.
    for piece in (0..boxes.len()).rev() {
        let keep = root(&mut parents, piece);
        if keep != piece {
            let gone = boxes[piece];
            let kept = &mut boxes[keep];
            kept.left = kept.left.min(gone.left);
            kept.top = kept.top.min(gone.top);
            kept.right = kept.right.max(gone.right);
            kept.bottom = kept.bottom.max(gone.bottom);
            kept.area += gone.area;
        }
    }
    (0..boxes.len())
        .filter(|&piece| parents[piece] == piece)
        .map(|piece| boxes[piece])
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn bitmap(rows: &[&str]) -> Bitmap {
        Bitmap {
            width: rows[0].len(),
            height: rows.len(),
            ink: rows
                .iter()
                .flat_map(|row| row.bytes().map(|byte| byte == b'#'))
                .collect(),
        }
    }

    #[test]
    fn pieces_join_at_sides_and_corners() {
        let found = components(&bitmap(&[
            "#..#....#",
            "#..#...#.",
            "####.....",
            ".....##..",
            "....#....",
        ]));
        // A "U", whose arms meet only at the bottom; a diagonal pair; and
        // a piece that joins at a corner.
        let mut boxes: Vec<_> = found
            .iter()
            .map(|c| (c.left, c.top, c.right, c.bottom, c.area))
            .collect();
        boxes.sort_unstable();
        assert_eq!(boxes, [(0, 0, 4, 3, 8), (4, 3, 7, 5, 3), (7, 0, 9, 2, 2)]);
    }

    #[test]
    fn a_piece_that_merges_late_is_counted_once() {
        // Two combs that turn out to be one piece on the last row.
        let found = components(&bitmap(&[
            "#.#.#.#", "#.#.#.#", "###.###", "..#.#..", "..###..",
        ]));
        assert_eq!(found.len(), 1);
        let piece = found[0];
        assert_eq!((piece.width(), piece.height(), piece.area), (7, 5, 19));
        assert!(components(&bitmap(&["....", "...."])).is_empty());
    }
}
