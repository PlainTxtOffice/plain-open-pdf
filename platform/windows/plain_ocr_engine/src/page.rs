//! Reading a whole page: finding its lines, reading each, and placing
//! every word on the page.

use crate::layout::{TextLine, find_lines};
use crate::model::decode::Symbol;
use crate::normalize::{columns_on_page, normalized_line};
use crate::skew::{Turn, estimate_skew, straighten};
use crate::{GrayImage, PixelBox, Recognizer};

/// One word read from a page.
#[derive(Debug, Clone, PartialEq)]
pub struct Word {
    /// The word's characters.
    pub text: String,
    /// Where the word lies, in pixels of the page image. Its top and
    /// bottom are its line's; its sides are placed from where the network
    /// read its first and last characters, to within a few pixels.
    pub bounds: PixelBox,
    /// How sure the network was, from 0 to 1: its least sure character.
    pub confidence: f32,
}

/// One line of text read from a page.
#[derive(Debug, Clone, PartialEq)]
pub struct Line {
    /// Which block of the page the line is in, counting from 0 in reading
    /// order.
    pub block: usize,
    /// The box that holds the line's ink, in pixels of the page image.
    pub bounds: PixelBox,
    /// The line's words from left to right.
    pub words: Vec<Word>,
}

impl Line {
    /// The line's text, its words joined by single spaces.
    pub fn text(&self) -> String {
        let words: Vec<&str> = self.words.iter().map(|word| word.text.as_str()).collect();
        words.join(" ")
    }
}

/// The text read from a page image.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Page {
    /// The lines in reading order. Lines in which nothing was read, or
    /// of which the network was too unsure for them to be text, are left
    /// out.
    pub lines: Vec<Line>,
    /// How far the page's lines sloped, in degrees, before the page was
    /// straightened to be read: positive when they rose to the right, and
    /// 0 when the page was read as it came. Boxes are given on the page
    /// as it came, so on a sloping page each holds its slanted word or
    /// line and a little of what is beside it.
    pub skew_degrees: f64,
}

impl Page {
    /// The page's text: one line of text to a line, with an empty line
    /// between blocks.
    pub fn text(&self) -> String {
        let mut text = String::new();
        let mut block = None;
        for line in &self.lines {
            if block.is_some_and(|block| block != line.block) {
                text.push('\n');
            }
            block = Some(line.block);
            text.push_str(&line.text());
            text.push('\n');
        }
        text
    }
}

/// A line is kept only when the network was at least this sure of its
/// words, taken together. Ink that is not text, such as the shading of a
/// picture, reads as a string of unsure marks.
const MIN_LINE_CONFIDENCE: f32 = 0.5;

/// Whether the network was sure enough of a line's words for them to be
/// text: the mean of the words' confidences, each counted by its length.
fn sure_enough(words: &[Word]) -> bool {
    let (mut total, mut characters) = (0.0_f32, 0.0_f32);
    for word in words {
        let length = word.text.chars().count() as f32;
        total += word.confidence * length;
        characters += length;
    }
    characters > 0.0 && total / characters >= MIN_LINE_CONFIDENCE
}

/// Split a line's characters into words at its spaces, and place each
/// word on the page.
///
/// The network marks a character at a few steps near its middle, not
/// across its whole width, so a word's sides cannot be read from its
/// characters alone. The line's ends are known from its ink, and between
/// two words the side is put at the middle of the space the network read.
fn words(symbols: &[Symbol], line: PixelBox, width: usize) -> Vec<Word> {
    let (origin, step) = columns_on_page(line, width);
    let place = |column: f64| {
        let x = (origin + column * step).round().max(0.0) as usize;
        x.clamp(line.left, line.right)
    };
    let mut found = Vec::new();
    let mut left = line.left;
    let mut text = String::new();
    let mut confidence = 1.0_f32;
    let mut close = |text: &mut String, confidence: &mut f32, left: usize, right: usize| {
        if !text.is_empty() {
            found.push(Word {
                text: std::mem::take(text),
                bounds: PixelBox {
                    left,
                    top: line.top,
                    right: right.max(left + 1).min(line.right.max(left + 1)),
                    bottom: line.bottom,
                },
                confidence: *confidence,
            });
        }
        *confidence = 1.0;
    };
    for symbol in symbols {
        if symbol.character == ' ' {
            let middle = place((symbol.start + symbol.end) as f64 / 2.0);
            close(&mut text, &mut confidence, left, middle);
            left = middle;
        } else {
            text.push(symbol.character);
            confidence = confidence.min(symbol.confidence);
        }
    }
    close(&mut text, &mut confidence, left, line.right);
    found
}

impl Recognizer {
    /// Read one line that layout found. Returns `None` when nothing was
    /// read in it.
    fn read_line(&self, image: &GrayImage, line: TextLine) -> Option<Line> {
        let cut = normalized_line(image, line.bounds).ok()?;
        let read = self.recognize_line(&cut).ok()?;
        let words = words(&read.symbols, line.bounds, cut.width());
        sure_enough(&words).then_some(Line {
            block: line.block,
            bounds: line.bounds,
            words,
        })
    }

    /// Read the text of a page image: dark text on a light background,
    /// upright, at about 300 pixels per inch for ordinary print.
    ///
    /// A page that was scanned at a slight angle is straightened first;
    /// see [`estimate_skew`]. The lines are found by [`find_lines`] and
    /// read on several threads at once.
    pub fn recognize(&self, image: &GrayImage) -> Page {
        let skew_degrees = estimate_skew(image);
        if skew_degrees == 0.0 {
            return Page {
                lines: self.read_lines(image),
                skew_degrees,
            };
        }
        let level = straighten(image, skew_degrees);
        let turn = Turn::straightening(image, skew_degrees);
        let mut lines = self.read_lines(&level);
        // Put every box back on the page as it came.
        for line in &mut lines {
            line.bounds = turn.box_on_scan(line.bounds, image);
            for word in &mut line.words {
                word.bounds = turn.box_on_scan(word.bounds, image);
            }
        }
        Page {
            lines,
            skew_degrees,
        }
    }

    /// Find and read the lines of an upright page image.
    fn read_lines(&self, image: &GrayImage) -> Vec<Line> {
        let found = find_lines(image);
        let threads = std::thread::available_parallelism()
            .map_or(1, |count| count.get().saturating_sub(1))
            .clamp(1, found.len().max(1));
        let mut read: Vec<(usize, Line)> = std::thread::scope(|scope| {
            let workers: Vec<_> = (0..threads)
                .map(|worker| {
                    let found = &found;
                    scope.spawn(move || {
                        // Every `threads`-th line, so that long and short
                        // lines are shared out evenly.
                        let mut lines = Vec::new();
                        for (index, line) in found.iter().enumerate() {
                            if index % threads == worker
                                && let Some(line) = self.read_line(image, *line)
                            {
                                lines.push((index, line));
                            }
                        }
                        lines
                    })
                })
                .collect();
            workers
                .into_iter()
                .flat_map(|worker| worker.join().unwrap_or_default())
                .collect()
        });
        read.sort_by_key(|(index, _)| *index);
        read.into_iter().map(|(_, line)| line).collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_line_of_unsure_marks_is_not_text() {
        let word = |text: &str, confidence: f32| Word {
            text: text.to_owned(),
            bounds: PixelBox {
                left: 0,
                top: 0,
                right: 1,
                bottom: 1,
            },
            confidence,
        };
        assert!(sure_enough(&[word("general", 1.0), word("custom", 0.4)]));
        // One sure letter does not carry a string of unsure marks.
        assert!(!sure_enough(&[word("a", 1.0), word(".p.@.e.@.e", 0.3)]));
        assert!(!sure_enough(&[]));
    }

    fn symbol(character: char, start: usize, end: usize, confidence: f32) -> Symbol {
        Symbol {
            character,
            start,
            end,
            confidence,
        }
    }

    #[test]
    fn words_are_split_at_spaces_and_placed_on_the_page() {
        // A line 100 pixels high whose box starts at column 1,000: with
        // its margin it is 120 high and 760 wide, read as 203 columns, so
        // a column is about 3.74 page pixels, starting 10 before the box.
        let line = PixelBox {
            left: 1000,
            top: 500,
            right: 1740,
            bottom: 600,
        };
        let symbols = [
            symbol('H', 8, 12, 0.9),
            symbol('i', 16, 20, 0.6),
            symbol(' ', 40, 48, 0.99),
            symbol('y', 60, 64, 0.8),
            symbol('o', 72, 76, 0.95),
            symbol('u', 84, 88, 0.7),
            symbol(' ', 100, 104, 0.99),
            symbol(' ', 104, 108, 0.99),
        ];
        let found = words(&symbols, line, 203);
        assert_eq!(found.len(), 2);
        assert_eq!(
            (found[0].text.as_str(), found[1].text.as_str()),
            ("Hi", "you")
        );
        // The first word runs from the line's left to the middle of the
        // space, at column 44: 990 + 44 x 3.74 is 1,155.
        assert_eq!((found[0].bounds.left, found[0].bounds.right), (1000, 1155));
        // The second ends at the middle of the space after it, column 102.
        assert_eq!((found[1].bounds.left, found[1].bounds.right), (1155, 1372));
        assert_eq!((found[0].bounds.top, found[0].bounds.bottom), (500, 600));
        assert_eq!(found[0].confidence, 0.6);
        assert_eq!(found[1].confidence, 0.7);

        // A last word with nothing after it runs to the line's right end.
        let last = words(&symbols[..6], line, 203);
        assert_eq!(last[1].bounds.right, 1740);
        assert!(words(&symbols[6..], line, 203).is_empty());
        assert!(words(&[], line, 203).is_empty());
    }

    #[test]
    fn a_page_gives_its_text_block_by_block() {
        let word = |text: &str| Word {
            text: text.into(),
            bounds: PixelBox {
                left: 0,
                top: 0,
                right: 1,
                bottom: 1,
            },
            confidence: 1.0,
        };
        let line = |block: usize, texts: &[&str]| Line {
            block,
            bounds: PixelBox {
                left: 0,
                top: 0,
                right: 1,
                bottom: 1,
            },
            words: texts.iter().map(|text| word(text)).collect(),
        };
        let page = Page {
            lines: vec![
                line(0, &["A", "heading"]),
                line(1, &["first", "line"]),
                line(1, &["second"]),
            ],
            skew_degrees: 0.0,
        };
        assert_eq!(page.text(), "A heading\n\nfirst line\nsecond\n");
        assert_eq!(Page::default().text(), "");
    }
}
