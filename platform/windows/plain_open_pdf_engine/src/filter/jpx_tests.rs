//! Tests of the JPEG 2000 decoder, on the files in `tests/fixtures/jpx`.
//! Its README says how each file was made and what it covers.

use super::{FilterError, jpx_decode};

/// A test file, by its name.
macro_rules! file {
    ($name:literal) => {
        include_bytes!(concat!("../../tests/fixtures/jpx/", $name)).as_slice()
    };
}

const LIMIT: usize = 1 << 24;

/// One sample of the source pictures, as `make_sources.py` makes it.
fn sample(x: usize, y: usize, channel: usize) -> u8 {
    let ramp = (x * 4 + y * 3 + channel * 50) % 510;
    let mut value = if ramp <= 255 { ramp } else { 510 - ramp };
    if (x / 8 + y / 8).is_multiple_of(2) {
        value = (value + 30).min(255);
    }
    if (x * 7 + y * 13 + channel).is_multiple_of(11) {
        value ^= 0x15;
    }
    value as u8
}

/// A whole source picture.
fn source(width: usize, height: usize, channels: usize) -> Vec<u8> {
    let mut samples = Vec::new();
    for y in 0..height {
        for x in 0..width {
            samples.extend((0..channels).map(|channel| sample(x, y, channel)));
        }
    }
    samples
}

fn decode(data: &[u8]) -> Vec<u8> {
    jpx_decode(data, None, LIMIT).unwrap()
}

/// The largest difference between two pictures of the same size.
fn worst(decoded: &[u8], expected: &[u8]) -> u8 {
    assert_eq!(decoded.len(), expected.len());
    let differences = decoded.iter().zip(expected).map(|(&a, &b)| a.abs_diff(b));
    differences.max().unwrap_or(0)
}

#[test]
fn decodes_files_that_lose_nothing_exactly() {
    assert_eq!(decode(file!("gray.jp2")), source(37, 29, 1));
    assert_eq!(decode(file!("rgb.jp2")), source(40, 30, 3));
    assert_eq!(decode(file!("one.jp2")), source(1, 1, 1));
    // Tiles that end inside a code-block, from another encoder.
    assert_eq!(decode(file!("tiles53.jp2")), source(40, 30, 3));
}

#[test]
fn decodes_the_coding_options_few_encoders_write() {
    // From OpenJPEG's own encoder; all of these lose nothing.
    let expected = source(40, 30, 3);
    // Every code-block style at once: bypass, reset, termination on
    // each pass, vertically causal contexts, predictable termination,
    // and segmentation symbols.
    assert_eq!(decode(file!("styles.jp2")), expected);
    // A region of interest: one component's bits shifted up.
    assert_eq!(decode(file!("interest.jp2")), expected);
    // `POC` marker segments, which change the packet order on the way.
    assert_eq!(decode(file!("changes.j2k")), expected);
    // Precincts smaller than their sub-bands, in an order by position.
    assert_eq!(decode(file!("precincts.jp2")), expected);
    // Tiles in several tile-parts, one for each resolution.
    assert_eq!(decode(file!("parts.jp2")), expected);
    // A picture and tiles that start away from the grid's origin.
    assert_eq!(decode(file!("offset.jp2")), expected);
    // Bypass with a region of interest. OpenJPEG 2.5.4 itself decodes
    // such a file to another picture; FFmpeg gives the source, as here.
    assert_eq!(decode(file!("bypass-interest.jp2")), source(37, 29, 1));
}

#[test]
fn undoes_the_color_transform_that_loses_detail() {
    // The styles again, with the 9-7 wavelet and its color transform.
    assert!(
        worst(
            &decode(file!("styles-lossy.jp2")),
            file!("styles-lossy.rgb")
        ) <= 1
    );
}

#[test]
fn decodes_a_bare_codestream() {
    assert_eq!(decode(file!("rgb.j2k")), source(40, 30, 3));
}

#[test]
fn spreads_deeper_samples_over_a_byte() {
    assert_eq!(decode(file!("deep.jp2")), file!("deep.gray"));
    assert_eq!(decode(file!("twelve.jp2")), file!("twelve.gray"));
}

#[test]
fn decodes_bit_planes_left_out_as_the_reference_decoder_does() {
    // Whole numbers throughout, so the result is the same to the bit.
    assert_eq!(decode(file!("cut.jp2")), file!("cut.rgb"));
}

#[test]
fn reads_layers_in_every_packet_order() {
    let expected = file!("layers.rgb");
    for data in [
        file!("layers-LRCP.jp2"),
        file!("layers-RLCP.jp2"),
        file!("layers-RPCL.jp2"),
        file!("layers-PCRL.jp2"),
        file!("layers-CPRL.jp2"),
    ] {
        assert_eq!(decode(data), expected);
    }
}

#[test]
fn decodes_the_wavelet_that_loses_detail_within_one_level() {
    // Fractions are rounded at the end, where two decoders may differ.
    assert!(worst(&decode(file!("wavelet97.jp2")), file!("wavelet97.rgb")) <= 1);
    assert!(worst(&decode(file!("tiles97.jp2")), file!("tiles97.rgb")) <= 1);
    assert!(worst(&decode(file!("position.jp2")), file!("position.rgb")) <= 1);
    // And the picture is the source, give or take what was lost.
    let decoded = decode(file!("wavelet97.jp2"));
    let expected = source(40, 30, 3);
    let total: u32 = decoded
        .iter()
        .zip(&expected)
        .map(|(&a, &b)| u32::from(a.abs_diff(b)))
        .sum();
    assert!(
        total / (decoded.len() as u32) < 12,
        "mean difference {total}"
    );
}

#[test]
fn enlarges_color_components_stored_smaller_and_converts_sycc() {
    // The reference decoder uses slightly different conversion numbers.
    assert!(worst(&decode(file!("subsampled.jp2")), file!("subsampled.rgb")) <= 4);
}

#[test]
fn applies_a_palette() {
    assert_eq!(decode(file!("palette.jp2")), file!("palette.rgb"));
}

#[test]
fn leaves_out_a_channel_that_is_not_a_color() {
    assert_eq!(decode(file!("opacity.jp2")), source(40, 30, 3));
}

#[test]
fn resamples_to_the_size_the_dictionary_gives() {
    let same = jpx_decode(file!("gray.jp2"), Some((37, 29)), LIMIT).unwrap();
    assert_eq!(same, source(37, 29, 1));
    let doubled = jpx_decode(file!("gray.jp2"), Some((74, 58)), LIMIT).unwrap();
    assert_eq!(doubled.len(), 74 * 58);
    for (x, y) in [(0, 0), (73, 57), (20, 31), (41, 8)] {
        assert_eq!(doubled[y * 74 + x], sample(x / 2, y / 2, 0));
    }
    let none = jpx_decode(file!("gray.jp2"), Some((0, 5)), LIMIT).unwrap();
    assert!(none.is_empty());
}

#[test]
fn refuses_a_picture_larger_than_the_limit() {
    let refused = jpx_decode(file!("rgb.jp2"), None, 40 * 30 * 3 - 1);
    assert_eq!(refused, Err(FilterError::LimitExceeded));
    assert!(jpx_decode(file!("rgb.jp2"), None, 40 * 30 * 3).is_ok());
    let enlarged = jpx_decode(file!("gray.jp2"), Some((4000, 4000)), 1 << 20);
    assert_eq!(enlarged, Err(FilterError::LimitExceeded));
}

#[test]
fn refuses_data_that_is_not_jpeg_2000() {
    for data in [&b""[..], b"\xFF", b"not a picture", &file!("rgb.jp2")[..40]] {
        assert_eq!(jpx_decode(data, None, LIMIT), Err(FilterError::Corrupt));
    }
}

#[test]
fn refuses_packet_headers_kept_apart_from_their_packets() {
    // A `PPM` marker segment where the comment of the codestream was.
    let mut data = file!("rgb.j2k").to_vec();
    let comment = data
        .windows(2)
        .position(|pair| pair == [0xFF, 0x64])
        .unwrap();
    data[comment + 1] = 0x60;
    assert_eq!(
        jpx_decode(&data, None, LIMIT),
        Err(FilterError::Unsupported)
    );
}

#[test]
fn a_file_cut_short_still_gives_a_picture() {
    let data = file!("layers-LRCP.jp2");
    let decoded = jpx_decode(&data[..data.len() * 2 / 3], None, LIMIT).unwrap();
    assert_eq!(decoded.len(), 40 * 30 * 3);
    // The first layers were read: the picture is close to the whole one.
    let total: u32 = decoded
        .iter()
        .zip(file!("layers.rgb"))
        .map(|(&a, &b)| u32::from(a.abs_diff(b)))
        .sum();
    assert!(
        total / (decoded.len() as u32) < 40,
        "mean difference {total}"
    );
}

#[test]
fn damaged_files_are_refused_or_decoded_without_a_panic() {
    let mut state = 0x2545_F491_4F6C_DD1D_u64;
    let mut random = move || {
        state ^= state << 13;
        state ^= state >> 7;
        state ^= state << 17;
        state
    };
    for data in [
        file!("gray.jp2"),
        file!("rgb.j2k"),
        file!("layers-RPCL.jp2"),
        file!("tiles97.jp2"),
        file!("subsampled.jp2"),
        file!("palette.jp2"),
        file!("opacity.jp2"),
        file!("deep.jp2"),
        file!("styles.jp2"),
        file!("changes.j2k"),
        file!("precincts.jp2"),
    ] {
        for round in 0..60 {
            let mut damaged = data.to_vec();
            if round % 3 == 0 {
                damaged.truncate(random() as usize % data.len());
            }
            for _ in 0..1 + random() % 4 {
                if damaged.is_empty() {
                    break;
                }
                // Mostly the headers, where one byte changes the most.
                let span = match random() % 2 {
                    0 => damaged.len().min(300),
                    _ => damaged.len(),
                };
                let place = random() as usize % span;
                damaged[place] = random() as u8;
            }
            let _ = jpx_decode(&damaged, None, 1 << 22);
        }
    }
}
