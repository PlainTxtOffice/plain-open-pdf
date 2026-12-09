//! The recognizer network: from the image of one text line to a score for
//! every character at every step along the line.
//!
//! The layers are fixed and their sizes come from the model file:
//!
//! 1. Four 3×3 convolutions, each followed by a rectifier and a pooling
//!    step. The first two halve the height and the width; the last two
//!    halve only the height. A line 32 pixels high leaves them 2 rows high
//!    and a quarter as wide.
//! 2. A 2×1 convolution and rectifier that joins the two rows into one, so
//!    the image becomes a sequence of feature vectors, one for every four
//!    pixels of width.
//! 3. One or more bidirectional long short-term memory layers, which read
//!    the sequence in both directions so that each step sees its context.
//! 4. A linear layer giving each step a score for every class: class 0 is
//!    the blank between characters, and class n the model's nth character.

use super::format::{ModelFile, Tensor};
use super::ops::{self, Map};
use crate::{GrayImage, OcrError};

/// The line height the layers above are laid out for.
pub(crate) const LINE_HEIGHT: usize = 32;
/// How many pixels of line width one step of the output covers.
pub(crate) const WIDTH_STRIDE: usize = 4;
/// The widest line image read.
pub(crate) const MAX_LINE_WIDTH: usize = 1 << 14;
/// The most recurrent layers a model may have.
const MAX_RECURRENT_LAYERS: usize = 4;
/// How the four convolutions pool: rows, then columns.
const POOLS: [(usize, usize); 4] = [(2, 2), (2, 2), (2, 1), (2, 1)];

/// One direction of a recurrent layer.
#[derive(Debug, Clone)]
struct Direction {
    w_ih: Tensor,
    w_hh: Tensor,
    bias: Tensor,
}

/// A network ready to run.
#[derive(Debug, Clone)]
pub(crate) struct Network {
    convolutions: Vec<(Tensor, Tensor)>,
    collapse: (Tensor, Tensor),
    recurrent: Vec<[Direction; 2]>,
    output: (Tensor, Tensor),
}

/// The score of every class at every step along a line.
#[derive(Debug, Clone, PartialEq)]
pub struct Scores {
    /// How many steps the line has: its width divided by four.
    pub steps: usize,
    /// How many classes each step scores: the blank and each character.
    pub classes: usize,
    /// The scores, step by step, before any normalizing.
    pub values: Vec<f32>,
}

const SHAPE: OcrError = OcrError::Model("a tensor has the wrong shape");

fn take(model: &mut ModelFile, name: &str) -> Result<Tensor, OcrError> {
    model
        .tensors
        .remove(name)
        .ok_or(OcrError::Model("the model lacks a tensor"))
}

/// Take a layer's weights and its bias, which has one value for each of
/// the weights' first dimension.
fn layer(model: &mut ModelFile, name: &str, rank: usize) -> Result<(Tensor, Tensor), OcrError> {
    let weight = take(model, &format!("{name}.weight"))?;
    let bias = take(model, &format!("{name}.bias"))?;
    if weight.dims.len() != rank || bias.dims != [weight.dims[0]] {
        return Err(SHAPE);
    }
    Ok((weight, bias))
}

fn direction(model: &mut ModelFile, name: &str, size: usize) -> Result<Direction, OcrError> {
    let w_ih = take(model, &format!("{name}.w_ih"))?;
    let w_hh = take(model, &format!("{name}.w_hh"))?;
    let bias = take(model, &format!("{name}.bias"))?;
    let [gates, units] = w_hh.dims[..] else {
        return Err(SHAPE);
    };
    if units == 0 || gates != 4 * units || w_ih.dims != [gates, size] || bias.dims != [gates] {
        return Err(SHAPE);
    }
    Ok(Direction { w_ih, w_hh, bias })
}

impl Network {
    /// Build the network from a model file's tensors, checking that every
    /// layer's shape fits the one before it.
    pub(crate) fn new(mut model: ModelFile) -> Result<Self, OcrError> {
        if model.input_height != LINE_HEIGHT {
            return Err(OcrError::Model("the model's line height is not 32"));
        }
        let mut channels = 1;
        let mut convolutions = Vec::new();
        for number in 1..=POOLS.len() {
            let (weight, bias) = layer(&mut model, &format!("conv{number}"), 4)?;
            if weight.dims[1..] != [channels, 3, 3] {
                return Err(SHAPE);
            }
            channels = weight.dims[0];
            convolutions.push((weight, bias));
        }
        let collapse = layer(&mut model, "collapse", 4)?;
        if collapse.0.dims[1..] != [channels, 2, 1] {
            return Err(SHAPE);
        }
        let mut size = collapse.0.dims[0];
        let mut recurrent = Vec::new();
        for number in 1..=MAX_RECURRENT_LAYERS {
            if !model
                .tensors
                .contains_key(&format!("lstm{number}.fwd.w_ih"))
            {
                break;
            }
            let forwards = direction(&mut model, &format!("lstm{number}.fwd"), size)?;
            let backwards = direction(&mut model, &format!("lstm{number}.bwd"), size)?;
            if forwards.w_hh.dims != backwards.w_hh.dims {
                return Err(SHAPE);
            }
            size = 2 * forwards.w_hh.dims[1];
            recurrent.push([forwards, backwards]);
        }
        if recurrent.is_empty() {
            return Err(OcrError::Model("the model has no recurrent layer"));
        }
        let output = layer(&mut model, "out", 2)?;
        if output.0.dims != [model.characters.len() + 1, size] {
            return Err(SHAPE);
        }
        if !model.tensors.is_empty() {
            return Err(OcrError::Model(
                "the model has a tensor this crate does not use",
            ));
        }
        Ok(Self {
            convolutions,
            collapse,
            recurrent,
            output,
        })
    }

    /// Score every class at every step along a line image, which must be
    /// 32 pixels high. Ink counts as 1 and paper as 0, so the zeros that
    /// pad the edges read as paper.
    pub(crate) fn scores(&self, line: &GrayImage) -> Result<Scores, OcrError> {
        if line.height() != LINE_HEIGHT {
            return Err(OcrError::Image("a line image must be 32 pixels high"));
        }
        if line.width() > MAX_LINE_WIDTH {
            return Err(OcrError::Limit("a line image is too wide"));
        }
        let classes = self.output.0.dims[0];
        let mut map = Map {
            channels: 1,
            height: line.height(),
            width: line.width(),
            data: line
                .data()
                .iter()
                .map(|&gray| 1.0 - f32::from(gray) / 255.0)
                .collect(),
        };
        for ((weight, bias), (pool_y, pool_x)) in self.convolutions.iter().zip(POOLS) {
            map = ops::conv2d(&map, weight, bias, 1, 1);
            ops::relu(&mut map);
            map = ops::max_pool(&map, pool_y, pool_x);
        }
        map = ops::conv2d(&map, &self.collapse.0, &self.collapse.1, 0, 0);
        ops::relu(&mut map);
        let steps = map.width;
        if map.height != 1 || steps == 0 {
            return Ok(Scores {
                steps: 0,
                classes,
                values: Vec::new(),
            });
        }
        // From channel by channel to step by step.
        let mut size = map.channels;
        let mut sequence = vec![0.0; steps * size];
        for channel in 0..size {
            for step in 0..steps {
                sequence[step * size + channel] = map.data[channel * steps + step];
            }
        }
        for [forwards, backwards] in &self.recurrent {
            let units = forwards.w_hh.dims[1];
            let ahead = ops::lstm(
                &sequence,
                size,
                &forwards.w_ih,
                &forwards.w_hh,
                &forwards.bias,
                false,
            );
            let behind = ops::lstm(
                &sequence,
                size,
                &backwards.w_ih,
                &backwards.w_hh,
                &backwards.bias,
                true,
            );
            let mut joined = Vec::with_capacity(steps * 2 * units);
            for step in 0..steps {
                joined.extend(&ahead[step * units..(step + 1) * units]);
                joined.extend(&behind[step * units..(step + 1) * units]);
            }
            sequence = joined;
            size = 2 * units;
        }
        let values = ops::linear(&sequence, size, &self.output.0, &self.output.1);
        Ok(Scores {
            steps,
            classes,
            values,
        })
    }
}
