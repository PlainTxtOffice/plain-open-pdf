//! Turning the network's scores into characters.
//!
//! The network is trained so that each character appears as a run of one
//! or more steps scoring it highest, with the blank class between two
//! equal characters. Reading the best class at each step, joining runs,
//! and dropping blanks gives the text.

use super::network::{Scores, WIDTH_STRIDE};

/// One character read from a line.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Symbol {
    /// The character.
    pub character: char,
    /// The first pixel column of the line image that the character's run
    /// of steps covers.
    pub start: usize,
    /// The column after the last one its run covers.
    pub end: usize,
    /// How sure the network was, from 0 to 1: the highest share of the
    /// scores that the character took at any step of its run.
    pub confidence: f32,
}

/// The best class at one step, and its share of that step's scores after
/// they are made into probabilities.
fn best(scores: &[f32]) -> (usize, f32) {
    let mut class = 0;
    for (index, &score) in scores.iter().enumerate() {
        if score > scores[class] {
            class = index;
        }
    }
    let top = scores[class];
    // Taking the top score off first keeps the exponentials from
    // overflowing.
    let total: f32 = scores.iter().map(|&score| (score - top).exp()).sum();
    (class, 1.0 / total)
}

/// Read the characters from a line's scores. `characters` are the model's:
/// class n stands for `characters[n - 1]`.
pub(crate) fn greedy(scores: &Scores, characters: &[char]) -> Vec<Symbol> {
    let mut symbols: Vec<Symbol> = Vec::new();
    let mut previous = 0;
    for (step, values) in scores
        .values
        .chunks_exact(scores.classes.max(1))
        .enumerate()
    {
        let (class, share) = best(values);
        if class != 0 && class == previous {
            if let Some(last) = symbols.last_mut() {
                last.end = (step + 1) * WIDTH_STRIDE;
                last.confidence = last.confidence.max(share);
            }
        } else if let Some(&character) = class.checked_sub(1).and_then(|at| characters.get(at)) {
            symbols.push(Symbol {
                character,
                start: step * WIDTH_STRIDE,
                end: (step + 1) * WIDTH_STRIDE,
                confidence: share,
            });
        }
        previous = class;
    }
    symbols
}
