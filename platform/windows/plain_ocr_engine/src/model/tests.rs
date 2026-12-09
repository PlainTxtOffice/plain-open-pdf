//! Tests of the model file reader, the arithmetic, and the decoder on
//! values small enough to work out by hand.

use super::decode::greedy;
use super::format::{self, ModelFile, Tensor};
use super::network::{Network, Scores};
use super::ops::{self, Map};
use crate::{GrayImage, OcrError, Recognizer};
use std::collections::BTreeMap;

fn tensor(dims: &[usize], data: Vec<f32>) -> Tensor {
    assert_eq!(dims.iter().product::<usize>(), data.len());
    Tensor {
        dims: dims.to_vec(),
        data,
    }
}

/// Values that differ from one another, so that a wrong index shows.
fn ramp(dims: &[usize], scale: f32) -> Tensor {
    let count: usize = dims.iter().product();
    let data = (0..count)
        .map(|index| ((index * 7 + 3) % 11) as f32 * scale - 5.0 * scale)
        .collect();
    tensor(dims, data)
}

/// A small model with the layout the network expects: `channels` in each
/// convolution, `units` in each direction of one recurrent layer.
fn small_model(channels: usize, units: usize, characters: &str) -> ModelFile {
    let mut tensors = BTreeMap::new();
    let mut inputs = 1;
    for number in 1..=4 {
        let weight = ramp(&[channels, inputs, 3, 3], 0.05);
        tensors.insert(format!("conv{number}.weight"), weight);
        tensors.insert(format!("conv{number}.bias"), ramp(&[channels], 0.01));
        inputs = channels;
    }
    tensors.insert(
        "collapse.weight".into(),
        ramp(&[channels, channels, 2, 1], 0.05),
    );
    tensors.insert("collapse.bias".into(), ramp(&[channels], 0.01));
    for way in ["fwd", "bwd"] {
        tensors.insert(
            format!("lstm1.{way}.w_ih"),
            ramp(&[4 * units, channels], 0.05),
        );
        tensors.insert(format!("lstm1.{way}.w_hh"), ramp(&[4 * units, units], 0.05));
        tensors.insert(format!("lstm1.{way}.bias"), ramp(&[4 * units], 0.01));
    }
    let classes = characters.chars().count() + 1;
    tensors.insert("out.weight".into(), ramp(&[classes, 2 * units], 0.05));
    tensors.insert("out.bias".into(), ramp(&[classes], 0.01));
    ModelFile {
        id: "test-1".into(),
        characters: characters.chars().collect(),
        input_height: 32,
        tensors,
    }
}

#[test]
fn a_model_file_reads_back_as_it_was_written() {
    let model = small_model(2, 3, "ab£");
    let bytes = format::write(&model);
    assert_eq!(format::parse(&bytes).unwrap(), model);
    let recognizer = Recognizer::from_bytes(&bytes).unwrap();
    assert_eq!(recognizer.model_id(), "test-1");
    assert_eq!(recognizer.characters(), ['a', 'b', '£']);
    assert_eq!(recognizer.line_height(), 32);
}

#[test]
fn quantized_tensors_are_scaled_slice_by_slice() {
    // One tensor of two slices of three values, with scales 0.5 and 2.
    let mut bytes = b"POCR".to_vec();
    bytes.extend(1_u16.to_le_bytes());
    bytes.extend(1_u16.to_le_bytes());
    bytes.push(b'm');
    bytes.extend(1_u16.to_le_bytes());
    bytes.extend(u32::from('a').to_le_bytes());
    bytes.extend(32_u16.to_le_bytes());
    bytes.extend(1_u16.to_le_bytes());
    bytes.push(1);
    bytes.push(b't');
    bytes.push(2);
    bytes.extend(2_u32.to_le_bytes());
    bytes.extend(3_u32.to_le_bytes());
    bytes.push(1);
    bytes.extend(0.5_f32.to_le_bytes());
    bytes.extend(2.0_f32.to_le_bytes());
    bytes.extend([1_i8, -2, 127, -128, 0, 3].map(|value| value as u8));
    let hash = format::checksum(&bytes);
    bytes.extend(hash.to_le_bytes());

    let model = format::parse(&bytes).unwrap();
    let read = &model.tensors["t"];
    assert_eq!(read.dims, [2, 3]);
    assert_eq!(read.data, [0.5, -1.0, 63.5, -256.0, 0.0, 6.0]);
}

#[test]
fn damaged_and_oversized_model_files_are_refused() {
    let bytes = format::write(&small_model(2, 3, "ab"));
    // Every shorter file, and every single changed byte, is refused.
    for length in 0..bytes.len() {
        assert!(format::parse(&bytes[..length]).is_err(), "length {length}");
    }
    for at in (0..bytes.len()).step_by(7) {
        let mut changed = bytes.clone();
        changed[at] ^= 0x40;
        assert!(Recognizer::from_bytes(&changed).is_err(), "byte {at}");
    }
    assert_eq!(
        Recognizer::from_bytes(b"not a model at all").unwrap_err(),
        OcrError::Model("the file is not an OCR model")
    );

    // A tensor that claims more values than any model holds.
    let mut huge = b"POCR".to_vec();
    huge.extend(1_u16.to_le_bytes());
    huge.extend(0_u16.to_le_bytes());
    huge.extend(1_u16.to_le_bytes());
    huge.extend(u32::from('a').to_le_bytes());
    huge.extend(32_u16.to_le_bytes());
    huge.extend(1_u16.to_le_bytes());
    huge.extend([1, b't', 2]);
    huge.extend(u32::MAX.to_le_bytes());
    huge.extend(u32::MAX.to_le_bytes());
    huge.push(0);
    let hash = format::checksum(&huge);
    huge.extend(hash.to_le_bytes());
    assert_eq!(
        format::parse(&huge).unwrap_err(),
        OcrError::Limit("a tensor is too large")
    );
}

#[test]
fn models_whose_layers_do_not_fit_are_refused() {
    let good = small_model(2, 3, "ab");
    assert!(Network::new(good.clone()).is_ok());

    let mut missing = good.clone();
    missing.tensors.remove("conv3.bias");
    assert!(Network::new(missing).is_err());

    let mut extra = good.clone();
    extra.tensors.insert("unused".into(), ramp(&[2], 1.0));
    assert!(Network::new(extra).is_err());

    let mut wrong_height = good.clone();
    wrong_height.input_height = 48;
    assert!(Network::new(wrong_height).is_err());

    // The output layer must score the blank and each character.
    let mut classes = good.clone();
    classes.characters.push('c');
    assert!(Network::new(classes).is_err());

    let mut kernel = good.clone();
    kernel
        .tensors
        .insert("conv2.weight".into(), ramp(&[2, 2, 5, 5], 0.1));
    assert!(Network::new(kernel).is_err());

    let mut gates = good;
    gates
        .tensors
        .insert("lstm1.bwd.w_hh".into(), ramp(&[9, 3], 0.1));
    assert!(Network::new(gates).is_err());
}

#[test]
fn convolution_pads_with_zeros_and_adds_the_bias() {
    // A 2 by 3 image, one channel.
    let input = Map {
        channels: 1,
        height: 2,
        width: 3,
        data: vec![1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
    };
    // A kernel that takes the pixel to the left plus twice the pixel below.
    let mut kernel = vec![0.0; 9];
    kernel[3] = 1.0;
    kernel[7] = 2.0;
    let output = ops::conv2d(
        &input,
        &tensor(&[1, 1, 3, 3], kernel),
        &tensor(&[1], vec![0.5]),
        1,
        1,
    );
    assert_eq!((output.channels, output.height, output.width), (1, 2, 3));
    assert_eq!(output.data, [8.5, 11.5, 14.5, 0.5, 4.5, 5.5]);

    // Without padding, a 2 by 1 kernel joins the two rows of each channel.
    let joined = ops::conv2d(
        &input,
        &tensor(&[2, 1, 2, 1], vec![1.0, 1.0, 1.0, -1.0]),
        &tensor(&[2], vec![0.0, 0.0]),
        0,
        0,
    );
    assert_eq!((joined.channels, joined.height, joined.width), (2, 1, 3));
    assert_eq!(joined.data, [5.0, 7.0, 9.0, -3.0, -3.0, -3.0]);
}

#[test]
fn pooling_keeps_the_largest_and_drops_what_is_left_over() {
    let mut input = Map {
        channels: 1,
        height: 3,
        width: 5,
        data: vec![
            1.0, -2.0, 3.0, 4.0, 9.0, //
            5.0, 0.0, -7.0, 8.0, 9.0, //
            9.0, 9.0, 9.0, 9.0, 9.0,
        ],
    };
    let pooled = ops::max_pool(&input, 2, 2);
    assert_eq!((pooled.height, pooled.width), (1, 2));
    assert_eq!(pooled.data, [5.0, 8.0]);
    let rows = ops::max_pool(&input, 2, 1);
    assert_eq!((rows.height, rows.width), (1, 5));
    assert_eq!(rows.data, [5.0, 0.0, 3.0, 8.0, 9.0]);
    ops::relu(&mut input);
    assert_eq!(input.data[1], 0.0);
    assert_eq!(input.data[7], 0.0);
}

#[test]
fn the_dot_product_sums_every_pair() {
    let a: Vec<f32> = (1..=19).map(|value| value as f32).collect();
    let b: Vec<f32> = (1..=19).map(|value| (20 - value) as f32).collect();
    let expected: f32 = a.iter().zip(&b).map(|(a, b)| a * b).sum();
    assert_eq!(ops::dot(&a, &b), expected);
    assert_eq!(ops::dot(&[], &[]), 0.0);
}

#[test]
fn the_recurrent_layer_follows_its_gates() {
    // One unit and one input. Only the cell gate reads the input, and the
    // input and output gates are held open by their biases.
    let w_ih = tensor(&[4, 1], vec![0.0, 0.0, 1.0, 0.0]);
    let w_hh = tensor(&[4, 1], vec![0.0; 4]);
    let bias = tensor(&[4], vec![100.0, -100.0, 0.0, 100.0]);
    // With the forget gate shut, each step is tanh(tanh(x)).
    let input = [0.5_f32, -1.0, 2.0];
    let expected: Vec<f32> = input.iter().map(|x| x.tanh().tanh()).collect();
    let output = ops::lstm(&input, 1, &w_ih, &w_hh, &bias, false);
    for (got, want) in output.iter().zip(&expected) {
        assert!((got - want).abs() < 1e-6, "{got} is not {want}");
    }
    // Read backwards, the results stay in the input's order.
    let backwards = ops::lstm(&input, 1, &w_ih, &w_hh, &bias, true);
    assert_eq!(backwards, output);

    // With the forget gate open, the cell adds up what it has seen, so
    // the direction shows.
    let bias = tensor(&[4], vec![100.0, 100.0, 0.0, 100.0]);
    let ahead = ops::lstm(&input, 1, &w_ih, &w_hh, &bias, false);
    let behind = ops::lstm(&input, 1, &w_ih, &w_hh, &bias, true);
    let sums = [0.5_f32.tanh(), 0.5_f32.tanh() + (-1.0_f32).tanh()];
    assert!((ahead[1] - sums[1].tanh()).abs() < 1e-6);
    assert!((behind[2] - 2.0_f32.tanh().tanh()).abs() < 1e-6);
    assert!((ahead[0] - sums[0].tanh()).abs() < 1e-6);
    assert!((behind[0] - ahead[2]).abs() < 1e-6);
}

#[test]
fn the_linear_layer_weighs_each_step() {
    let weight = tensor(&[2, 3], vec![1.0, 0.0, -1.0, 2.0, 2.0, 2.0]);
    let bias = tensor(&[2], vec![0.5, -0.5]);
    let output = ops::linear(&[1.0, 2.0, 3.0, 0.0, 1.0, 0.0], 3, &weight, &bias);
    assert_eq!(output, [-1.5, 11.5, 0.5, 1.5]);
}

#[test]
fn decoding_joins_repeats_and_drops_blanks() {
    // Classes: blank, a, b. Steps: a a blank a b b blank.
    let steps = [1, 1, 0, 1, 2, 2, 0];
    let mut values = Vec::new();
    for (step, class) in steps.into_iter().enumerate() {
        let mut scores = [0.0_f32; 3];
        // The second step of each run is surer than the first.
        scores[class] = 2.0 + step as f32;
        values.extend(scores);
    }
    let scores = Scores {
        steps: steps.len(),
        classes: 3,
        values,
    };
    let symbols = greedy(&scores, &['a', 'b']);
    let text: String = symbols.iter().map(|symbol| symbol.character).collect();
    assert_eq!(text, "aab");
    let spans: Vec<(usize, usize)> = symbols.iter().map(|s| (s.start, s.end)).collect();
    assert_eq!(spans, [(0, 8), (12, 16), (16, 24)]);
    // A run's confidence is its surest step's share of the scores.
    let share = |top: f32| 1.0 / (1.0 + 2.0 * (-top).exp());
    assert!((symbols[0].confidence - share(3.0)).abs() < 1e-6);
    assert!((symbols[2].confidence - share(7.0)).abs() < 1e-6);
    assert!(
        greedy(
            &Scores {
                steps: 0,
                classes: 3,
                values: Vec::new()
            },
            &['a']
        )
        .is_empty()
    );
}

#[test]
fn a_line_is_scored_once_for_every_four_pixels() {
    let recognizer = Recognizer::from_bytes(&format::write(&small_model(3, 4, "abc"))).unwrap();
    let line = |width: usize| {
        let data = (0..32 * width)
            .map(|index| (index * 37 % 256) as u8)
            .collect();
        GrayImage::new(width, 32, data).unwrap()
    };
    let scores = recognizer.line_scores(&line(41)).unwrap();
    assert_eq!((scores.steps, scores.classes), (10, 4));
    assert_eq!(scores.values.len(), 40);
    assert!(scores.values.iter().all(|value| value.is_finite()));
    // The same image gives the same scores, and reading it gives one
    // character at most for each step.
    assert_eq!(recognizer.line_scores(&line(41)).unwrap(), scores);
    let text = recognizer.recognize_line(&line(41)).unwrap();
    assert!(text.symbols.len() <= 10);
    assert_eq!(text.text.chars().count(), text.symbols.len());

    // Lines too narrow for one step read as nothing; other heights and
    // widths past the limit are refused.
    assert_eq!(recognizer.line_scores(&line(3)).unwrap().steps, 0);
    assert_eq!(recognizer.recognize_line(&line(0)).unwrap().text, "");
    let tall = GrayImage::new(8, 33, vec![0; 8 * 33]).unwrap();
    assert!(recognizer.line_scores(&tall).is_err());
    assert_eq!(
        recognizer.line_scores(&line(20_000)).unwrap_err(),
        OcrError::Limit("a line image is too wide")
    );
}

#[test]
fn an_image_must_match_its_size() {
    assert!(GrayImage::new(3, 2, vec![0; 6]).is_ok());
    assert_eq!(
        GrayImage::new(3, 2, vec![0; 5]).unwrap_err(),
        OcrError::Image("the pixel data does not match the image size")
    );
    assert!(matches!(
        GrayImage::new(usize::MAX, 2, Vec::new()),
        Err(OcrError::Limit(_))
    ));
}
