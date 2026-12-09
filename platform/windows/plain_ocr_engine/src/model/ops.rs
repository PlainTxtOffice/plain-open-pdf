//! The arithmetic a recognizer network is made of: convolution, pooling,
//! a recurrent layer, and a linear layer, on 32-bit floats.
//!
//! Everything works on plain slices in safe code. The inner loops add one
//! scaled row to another or take a dot product with several running sums,
//! which are the shapes a compiler can turn into vector instructions.

use super::format::Tensor;

/// A stack of feature images: `channels` images of `height` rows and
/// `width` columns, stored channel by channel, row by row.
#[derive(Debug, Clone, PartialEq)]
pub(crate) struct Map {
    pub channels: usize,
    pub height: usize,
    pub width: usize,
    pub data: Vec<f32>,
}

impl Map {
    pub fn zeros(channels: usize, height: usize, width: usize) -> Self {
        Self {
            channels,
            height,
            width,
            data: vec![0.0; channels * height * width],
        }
    }

    fn row(&self, channel: usize, y: usize) -> &[f32] {
        let start = (channel * self.height + y) * self.width;
        &self.data[start..start + self.width]
    }

    fn row_mut(&mut self, channel: usize, y: usize) -> &mut [f32] {
        let start = (channel * self.height + y) * self.width;
        &mut self.data[start..start + self.width]
    }
}

/// The dot product of two slices of the same length, summed in eight
/// lanes so that it can be computed with vector instructions.
pub(crate) fn dot(a: &[f32], b: &[f32]) -> f32 {
    let mut lanes = [0.0_f32; 8];
    let (a_chunks, a_rest) = a.as_chunks::<8>();
    let (b_chunks, b_rest) = b.as_chunks::<8>();
    for (a, b) in a_chunks.iter().zip(b_chunks) {
        for lane in 0..8 {
            lanes[lane] += a[lane] * b[lane];
        }
    }
    let mut sum: f32 = lanes.iter().sum();
    for (a, b) in a_rest.iter().zip(b_rest) {
        sum += a * b;
    }
    sum
}

/// Convolve with a kernel of any size, moving one pixel at a time, with
/// `pad_y` rows and `pad_x` columns of zeros around the input.
///
/// `weight` has the shape (outputs, inputs, kernel height, kernel width)
/// and `bias` one value for each output. The caller has checked that the
/// shapes agree with the input.
pub(crate) fn conv2d(
    input: &Map,
    weight: &Tensor,
    bias: &Tensor,
    pad_y: usize,
    pad_x: usize,
) -> Map {
    let [outputs, inputs, kernel_h, kernel_w] = weight.dims[..] else {
        return Map::zeros(0, 0, 0);
    };
    let height = (input.height + 2 * pad_y + 1).saturating_sub(kernel_h);
    let width = (input.width + 2 * pad_x + 1).saturating_sub(kernel_w);
    let mut output = Map::zeros(outputs, height, width);
    if height == 0 || width == 0 {
        return output;
    }
    for out_channel in 0..outputs {
        let start = out_channel * height * width;
        output.data[start..start + height * width].fill(bias.data[out_channel]);
        for in_channel in 0..inputs {
            for ky in 0..kernel_h {
                for kx in 0..kernel_w {
                    let index =
                        ((out_channel * inputs + in_channel) * kernel_h + ky) * kernel_w + kx;
                    let scale = weight.data[index];
                    if scale == 0.0 {
                        continue;
                    }
                    // Output column x reads input column x + kx - pad_x;
                    // only the columns that land inside the input count.
                    let first = pad_x.saturating_sub(kx);
                    let last = width.min((input.width + pad_x).saturating_sub(kx));
                    if first >= last {
                        continue;
                    }
                    for y in 0..height {
                        let Some(source_y) = (y + ky).checked_sub(pad_y) else {
                            continue;
                        };
                        if source_y >= input.height {
                            continue;
                        }
                        let source =
                            &input.row(in_channel, source_y)[first + kx - pad_x..last + kx - pad_x];
                        let target = &mut output.row_mut(out_channel, y)[first..last];
                        for (target, source) in target.iter_mut().zip(source) {
                            *target += scale * source;
                        }
                    }
                }
            }
        }
    }
    output
}

/// Replace each negative value with zero.
pub(crate) fn relu(map: &mut Map) {
    for value in &mut map.data {
        *value = value.max(0.0);
    }
}

/// Keep the largest value of each block of `pool_y` rows by `pool_x`
/// columns; rows and columns left over at the edges are dropped.
pub(crate) fn max_pool(input: &Map, pool_y: usize, pool_x: usize) -> Map {
    let height = input.height / pool_y;
    let width = input.width / pool_x;
    let mut output = Map::zeros(input.channels, height, width);
    for channel in 0..input.channels {
        for y in 0..height {
            let target = output.row_mut(channel, y);
            target.fill(f32::NEG_INFINITY);
            for dy in 0..pool_y {
                let source = input.row(channel, y * pool_y + dy);
                for (x, target) in target.iter_mut().enumerate() {
                    for dx in 0..pool_x {
                        *target = target.max(source[x * pool_x + dx]);
                    }
                }
            }
        }
    }
    output
}

fn sigmoid(value: f32) -> f32 {
    1.0 / (1.0 + (-value).exp())
}

/// One direction of a long short-term memory layer.
///
/// `input` holds `steps` vectors of `size` values. `w_ih` has the shape
/// (4 × units, size), `w_hh` (4 × units, units), and `bias` 4 × units
/// values, with the gates in the order input, forget, cell, output. The
/// result holds `steps` vectors of `units` values, in the input's order
/// even when the layer reads it backwards.
pub(crate) fn lstm(
    input: &[f32],
    size: usize,
    w_ih: &Tensor,
    w_hh: &Tensor,
    bias: &Tensor,
    backwards: bool,
) -> Vec<f32> {
    let units = w_hh.dims[1];
    let steps = input.len().checked_div(size).unwrap_or(0);
    let mut output = vec![0.0; steps * units];
    let mut hidden = vec![0.0_f32; units];
    let mut cell = vec![0.0_f32; units];
    let mut gates = vec![0.0_f32; 4 * units];
    for step in 0..steps {
        let at = if backwards { steps - 1 - step } else { step };
        let x = &input[at * size..(at + 1) * size];
        for (gate, value) in gates.iter_mut().enumerate() {
            *value = bias.data[gate]
                + dot(&w_ih.data[gate * size..(gate + 1) * size], x)
                + dot(&w_hh.data[gate * units..(gate + 1) * units], &hidden);
        }
        for unit in 0..units {
            let input_gate = sigmoid(gates[unit]);
            let forget_gate = sigmoid(gates[units + unit]);
            let candidate = gates[2 * units + unit].tanh();
            let output_gate = sigmoid(gates[3 * units + unit]);
            cell[unit] = forget_gate * cell[unit] + input_gate * candidate;
            hidden[unit] = output_gate * cell[unit].tanh();
        }
        output[at * units..(at + 1) * units].copy_from_slice(&hidden);
    }
    output
}

/// Apply a linear layer to each of the vectors of `size` values in
/// `input`. `weight` has the shape (outputs, size).
pub(crate) fn linear(input: &[f32], size: usize, weight: &Tensor, bias: &Tensor) -> Vec<f32> {
    let outputs = weight.dims[0];
    let steps = input.len().checked_div(size).unwrap_or(0);
    let mut output = Vec::with_capacity(steps * outputs);
    for step in 0..steps {
        let x = &input[step * size..(step + 1) * size];
        for out in 0..outputs {
            output.push(bias.data[out] + dot(&weight.data[out * size..(out + 1) * size], x));
        }
    }
    output
}
