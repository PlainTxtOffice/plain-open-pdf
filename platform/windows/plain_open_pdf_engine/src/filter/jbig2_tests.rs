//! Checks of the JBIG2 decoder against streams built here.
//!
//! No JBIG2 encoder is at hand, so this file holds small encoders written
//! from the same standard (ITU-T T.88): the arithmetic coder of annex E.2,
//! the integer codes of annex A, and each kind of region. They place the
//! template pixels from lists of coordinates, where the decoder slides
//! windows along rows, so that a slip in one does not hide in the other.
//!
//! Setting `JBIG2_DUMP` to a folder makes each check write its stream,
//! its globals, and the picture expected there, to compare with what
//! another decoder makes of them.

use super::*;

/// A picture as rows of pixels, 1 for black.
type Image = Vec<Vec<u8>>;

/// A picture from rows of text, `#` for black.
fn picture(rows: &[&str]) -> Image {
    rows.iter()
        .map(|row| row.bytes().map(|byte| u8::from(byte == b'#')).collect())
        .collect()
}

fn blank(width: usize, height: usize) -> Image {
    vec![vec![0; width]; height]
}

/// A picture as rows of text, which read well when a check fails.
fn show(image: &Image) -> Vec<String> {
    image
        .iter()
        .map(|row| {
            row.iter()
                .map(|&pixel| if pixel == 1 { '#' } else { '.' })
                .collect()
        })
        .collect()
}

/// The pixel at a place; outside the picture it is 0.
fn pixel(image: &Image, x: i64, y: i64) -> u32 {
    if x < 0 || y < 0 {
        return 0;
    }
    let row = image.get(y as usize);
    u32::from(
        row.and_then(|row| row.get(x as usize))
            .copied()
            .unwrap_or(0),
    )
}

/// Pseudo-random pixels that are the same on every run, with runs of one
/// color so that the coder's estimates move.
fn noise(width: usize, height: usize, seed: u32) -> Image {
    let mut state = seed;
    let mut image = blank(width, height);
    for y in 0..height {
        for x in 0..width {
            state = state.wrapping_mul(1_103_515_245).wrapping_add(12_345);
            let random = state >> 16 & 7;
            image[y][x] = match random {
                0 => 1,
                1 => 0,
                _ if x > 0 => image[y][x - 1],
                _ => u8::from(y > 0 && image[y - 1][x] == 1),
            };
        }
    }
    image
}

/// Combine one picture into another as a region is combined.
fn paint(target: &mut Image, source: &Image, x: i64, y: i64, operator: u8) {
    for (source_y, row) in source.iter().enumerate() {
        for (source_x, &value) in row.iter().enumerate() {
            let (target_x, target_y) = (x + source_x as i64, y + source_y as i64);
            if target_x < 0 || target_y < 0 {
                continue;
            }
            let Some(cell) = target
                .get_mut(target_y as usize)
                .and_then(|row| row.get_mut(target_x as usize))
            else {
                continue;
            };
            *cell = match operator {
                0 => *cell | value,
                1 => *cell & value,
                2 => *cell ^ value,
                3 => 1 - (*cell ^ value),
                _ => value,
            };
        }
    }
}

/// The rows the filter gives, as a picture. The filter gives 0 for black.
fn unpack(data: &[u8], width: usize) -> Image {
    data.chunks(width.div_ceil(8))
        .map(|row| {
            (0..width)
                .map(|x| 1 - (row[x / 8] >> (7 - x % 8) & 1))
                .collect()
        })
        .collect()
}

/// Decode a stream to its page, whatever size that is.
fn decode_whole(stream: &[u8], globals: Option<&[u8]>, max_output: usize) -> Decoded<Vec<u8>> {
    jbig2_decode(stream, globals, None, max_output)
}

/// Decode a stream and compare the page with the picture expected.
#[track_caller]
fn check(name: &str, stream: &[u8], globals: Option<&[u8]>, expected: &Image) {
    if let Some(folder) = std::env::var_os("JBIG2_DUMP") {
        let folder = std::path::PathBuf::from(folder);
        std::fs::write(folder.join(format!("{name}.jb2")), stream).unwrap();
        if let Some(globals) = globals {
            std::fs::write(folder.join(format!("{name}.globals")), globals).unwrap();
        }
        let rows: Vec<String> = show(expected);
        let text = format!(
            "{} {}\n{}\n",
            expected[0].len(),
            expected.len(),
            rows.join("\n")
        );
        std::fs::write(folder.join(format!("{name}.txt")), text).unwrap();
    }
    let decoded = decode_whole(stream, globals, 1 << 20).unwrap();
    assert_eq!(
        show(&unpack(&decoded, expected[0].len())),
        show(expected),
        "{name}"
    );
}

/// The arithmetic encoder (T.88 annex E.2).
struct Encoder {
    /// The bytes put out; the first stands for the byte before the data.
    bytes: Vec<u8>,
    code: u32,
    interval: u32,
    count: u32,
}

impl Encoder {
    fn new() -> Self {
        Self {
            bytes: vec![0],
            code: 0,
            interval: 0x8000,
            count: 12,
        }
    }

    fn encode(&mut self, context: &mut u8, bit: u32) {
        let likely = u32::from(*context & 1);
        let (estimate, after_likely, after_unlikely, switch) =
            ESTIMATES[usize::from(*context >> 1)];
        self.interval -= estimate;
        if bit == likely {
            if self.interval & 0x8000 != 0 {
                self.code += estimate;
                return;
            }
            if self.interval < estimate {
                self.interval = estimate;
            } else {
                self.code += estimate;
            }
            *context = after_likely << 1 | likely as u8;
        } else {
            if self.interval < estimate {
                self.code += estimate;
            } else {
                self.interval = estimate;
            }
            let likely = if switch { 1 - likely } else { likely };
            *context = after_unlikely << 1 | likely as u8;
        }
        loop {
            self.interval <<= 1;
            self.code <<= 1;
            self.count -= 1;
            if self.count == 0 {
                self.byte_out();
            }
            if self.interval & 0x8000 != 0 {
                break;
            }
        }
    }

    fn byte_out(&mut self) {
        let last = self.bytes.last_mut().unwrap();
        if *last != 0xFF && self.code >= 0x800_0000 {
            // A carry into the byte already put out.
            *last += 1;
            self.code &= 0x7FF_FFFF;
        }
        if *last == 0xFF {
            // A bit is stuffed after 0xFF, so that no marker appears.
            self.bytes.push((self.code >> 20) as u8);
            self.code &= 0xF_FFFF;
            self.count = 7;
        } else {
            self.bytes.push((self.code >> 19) as u8);
            self.code &= 0x7_FFFF;
            self.count = 8;
        }
    }

    /// End the data with the marker 0xFF 0xAC (FLUSH).
    fn finish(mut self) -> Vec<u8> {
        let limit = self.code + self.interval;
        self.code |= 0xFFFF;
        if self.code >= limit {
            self.code -= 0x8000;
        }
        self.code <<= self.count;
        self.byte_out();
        self.code <<= self.count;
        self.byte_out();
        if self.bytes.last() != Some(&0xFF) {
            self.bytes.push(0xFF);
        }
        self.bytes.push(0xAC);
        self.bytes.split_off(1)
    }
}

/// Encode an integer (T.88 annex A.2); `None` is the out-of-band value.
fn put_integer(encoder: &mut Encoder, contexts: &mut [u8], value: Option<i64>) {
    let mut previous = 1_usize;
    let mut put = |encoder: &mut Encoder, bit: u32| {
        encoder.encode(&mut contexts[previous], bit);
        let next = previous << 1 | bit as usize;
        previous = if previous < 256 {
            next
        } else {
            (next & 511) | 256
        };
    };
    let (negative, size) = match value {
        None => (true, 0),
        Some(value) => (value < 0, value.abs()),
    };
    put(encoder, u32::from(negative));
    let ranges = [
        (2, 0, 0),
        (4, 4, 1),
        (6, 20, 2),
        (8, 84, 3),
        (12, 340, 4),
        (32, 4436, 5),
    ];
    let index = ranges
        .iter()
        .position(|&(bits, low, _)| size < low + (1_i64 << bits))
        .unwrap();
    let (bits, low, ones) = ranges[index];
    for _ in 0..ones {
        put(encoder, 1);
    }
    if index < 5 {
        put(encoder, 0);
    }
    for bit in (0..bits).rev() {
        put(encoder, ((size - low) >> bit & 1) as u32);
    }
}

/// Encode a symbol number of `length` bits (T.88 annex A.3).
fn put_id(encoder: &mut Encoder, contexts: &mut [u8], length: u32, id: usize) {
    let mut previous = 1;
    for bit in (0..length).rev() {
        let bit = (id >> bit & 1) as u32;
        encoder.encode(&mut contexts[previous], bit);
        previous = previous << 1 | bit as usize;
    }
}

/// The fixed pixels of each generic region template, each with its place
/// from the pixel being coded and its context bit (T.88 figures 3 to 6).
const FIXED: [&[(i64, i64, u32)]; 4] = [
    &[
        (-1, -2, 14),
        (0, -2, 13),
        (1, -2, 12),
        (-2, -1, 9),
        (-1, -1, 8),
        (0, -1, 7),
        (1, -1, 6),
        (2, -1, 5),
        (-4, 0, 3),
        (-3, 0, 2),
        (-2, 0, 1),
        (-1, 0, 0),
    ],
    &[
        (-1, -2, 12),
        (0, -2, 11),
        (1, -2, 10),
        (2, -2, 9),
        (-2, -1, 8),
        (-1, -1, 7),
        (0, -1, 6),
        (1, -1, 5),
        (2, -1, 4),
        (-3, 0, 2),
        (-2, 0, 1),
        (-1, 0, 0),
    ],
    &[
        (-1, -2, 9),
        (0, -2, 8),
        (1, -2, 7),
        (-2, -1, 6),
        (-1, -1, 5),
        (0, -1, 4),
        (1, -1, 3),
        (-2, 0, 1),
        (-1, 0, 0),
    ],
    &[
        (-3, -1, 9),
        (-2, -1, 8),
        (-1, -1, 7),
        (0, -1, 6),
        (1, -1, 5),
        (-4, 0, 3),
        (-3, 0, 2),
        (-2, 0, 1),
        (-1, 0, 0),
    ],
];

/// The context bits of the adaptive pixels of each template.
const ADAPTIVE_BITS: [&[u32]; 4] = [&[4, 10, 11, 15], &[3], &[2], &[4]];

/// The contexts that code whether a row repeats the one above.
const SAME_ROW: [usize; 4] = [0x9B25, 0x0795, 0x00E5, 0x0195];

/// Where the adaptive pixels of a template usually are (T.88 7.4.6.3).
fn usual(template: u8) -> Vec<(i64, i64)> {
    match template {
        0 => vec![(3, -1), (-3, -1), (2, -2), (-2, -2)],
        1 => vec![(3, -1)],
        _ => vec![(2, -1)],
    }
}

/// Encode a generic region (T.88 6.2.5).
fn put_generic(
    encoder: &mut Encoder,
    contexts: &mut [u8],
    image: &Image,
    template: u8,
    adaptive: &[(i64, i64)],
    typical: bool,
    skip: Option<&Image>,
) {
    let template = usize::from(template);
    let mut same = false;
    for y in 0..image.len() {
        if typical {
            let repeats = if y == 0 {
                image[0].iter().all(|&pixel| pixel == 0)
            } else {
                image[y] == image[y - 1]
            };
            encoder.encode(
                &mut contexts[SAME_ROW[template]],
                u32::from(repeats != same),
            );
            same = repeats;
            if repeats {
                continue;
            }
        }
        for x in 0..image[y].len() {
            let (at_x, at_y) = (x as i64, y as i64);
            if skip.is_some_and(|skip| skip[y][x] == 1) {
                continue;
            }
            let mut context = 0;
            for &(dx, dy, bit) in FIXED[template] {
                context |= pixel(image, at_x + dx, at_y + dy) << bit;
            }
            for (&(dx, dy), bit) in adaptive.iter().zip(ADAPTIVE_BITS[template]) {
                context |= pixel(image, at_x + dx, at_y + dy) << bit;
            }
            encoder.encode(&mut contexts[context as usize], u32::from(image[y][x]));
        }
    }
}

/// Encode a generic refinement region (T.88 6.3.5). The reference's pixel
/// for the pixel (x, y) is at (x - `dx`, y - `dy`).
#[allow(clippy::too_many_arguments)]
fn put_refinement(
    encoder: &mut Encoder,
    contexts: &mut [u8],
    image: &Image,
    reference: &Image,
    (dx, dy): (i64, i64),
    template: u8,
    adaptive: [(i64, i64); 2],
    typical: bool,
) {
    let from_region: &[(i64, i64, u32)] = if template == 0 {
        &[
            (-1, 0, 0),
            (1, -1, 1),
            (0, -1, 2),
            (adaptive[0].0, adaptive[0].1, 3),
        ]
    } else {
        &[(-1, 0, 0), (1, -1, 1), (0, -1, 2), (-1, -1, 3)]
    };
    let from_reference: &[(i64, i64, u32)] = if template == 0 {
        &[
            (1, 1, 4),
            (0, 1, 5),
            (-1, 1, 6),
            (1, 0, 7),
            (0, 0, 8),
            (-1, 0, 9),
            (1, -1, 10),
            (0, -1, 11),
            (adaptive[1].0, adaptive[1].1, 12),
        ]
    } else {
        &[
            (1, 1, 4),
            (0, 1, 5),
            (1, 0, 6),
            (0, 0, 7),
            (-1, 0, 8),
            (0, -1, 9),
        ]
    };
    // The context in which only the reference pixel underneath is black.
    let row_context = if template == 0 { 1 << 8 } else { 1 << 7 };
    // The color a pixel is given without being coded, where the
    // reference is one color all around it.
    let settled = |x: i64, y: i64| {
        let middle = pixel(reference, x - dx, y - dy);
        let uniform = (-1..=1).all(|down| {
            (-1..=1).all(|across| pixel(reference, x - dx + across, y - dy + down) == middle)
        });
        uniform.then_some(middle)
    };
    let mut was_typical = false;
    for y in 0..image.len() {
        let places = (0..image[y].len()).map(|x| (x as i64, y as i64));
        let mut row_typical = false;
        if typical {
            row_typical = places
                .clone()
                .all(|(x, y)| settled(x, y).is_none_or(|color| color == pixel(image, x, y)));
            encoder.encode(
                &mut contexts[row_context],
                u32::from(row_typical != was_typical),
            );
            was_typical = row_typical;
        }
        for (x, y) in places {
            if row_typical && settled(x, y).is_some() {
                continue;
            }
            let mut context = 0;
            for &(across, down, bit) in from_region {
                context |= pixel(image, x + across, y + down) << bit;
            }
            for &(across, down, bit) in from_reference {
                context |= pixel(reference, x - dx + across, y - dy + down) << bit;
            }
            encoder.encode(&mut contexts[context as usize], pixel(image, x, y));
        }
    }
}

/// A segment with its header (T.88 7.2), on page 1.
fn segment(number: u32, kind: u8, referred: &[u32], data: &[u8]) -> Vec<u8> {
    segment_of_length(number, kind, referred, data, data.len() as u32)
}

/// A segment whose header claims a length of its own choosing.
fn segment_of_length(number: u32, kind: u8, referred: &[u32], data: &[u8], length: u32) -> Vec<u8> {
    assert!(referred.len() <= 4 && number <= 256);
    let mut bytes = number.to_be_bytes().to_vec();
    bytes.push(kind);
    bytes.push((referred.len() as u8) << 5);
    bytes.extend(referred.iter().map(|&other| other as u8));
    bytes.push(1);
    bytes.extend(length.to_be_bytes());
    bytes.extend(data);
    bytes
}

/// A page information segment (T.88 7.4.8) for a white page.
fn page(number: u32, width: u32, height: u32) -> Vec<u8> {
    let mut data = [width.to_be_bytes(), height.to_be_bytes()].concat();
    data.extend([0; 11]);
    segment(number, 48, &[], &data)
}

/// Region information (T.88 7.4.1).
fn region(width: usize, height: usize, x: u32, y: u32, operator: u8) -> Vec<u8> {
    let mut bytes = (width as u32).to_be_bytes().to_vec();
    bytes.extend((height as u32).to_be_bytes());
    bytes.extend(x.to_be_bytes());
    bytes.extend(y.to_be_bytes());
    bytes.push(operator);
    bytes
}

fn offsets(places: &[(i64, i64)]) -> Vec<u8> {
    let bytes = places
        .iter()
        .flat_map(|&(x, y)| [x as i8 as u8, y as i8 as u8]);
    bytes.collect()
}

/// The data of an arithmetic-coded generic region segment (T.88 7.4.6).
fn generic_data(
    image: &Image,
    (x, y, operator): (u32, u32, u8),
    template: u8,
    adaptive: &[(i64, i64)],
    typical: bool,
) -> Vec<u8> {
    let mut data = region(image[0].len(), image.len(), x, y, operator);
    data.push(template << 1 | u8::from(typical) << 3);
    data.extend(offsets(adaptive));
    let mut encoder = Encoder::new();
    let mut contexts = generic_contexts(template);
    put_generic(
        &mut encoder,
        &mut contexts,
        image,
        template,
        adaptive,
        typical,
        None,
    );
    data.extend(encoder.finish());
    data
}

/// A stream of one page that holds one generic region.
fn generic_stream(image: &Image, template: u8, adaptive: &[(i64, i64)], typical: bool) -> Vec<u8> {
    let mut stream = page(0, image[0].len() as u32, image.len() as u32);
    let data = generic_data(image, (0, 0, 0), template, adaptive, typical);
    stream.extend(segment(1, 38, &[], &data));
    stream
}

/// Bits written most significant first.
#[derive(Default)]
struct BitWriter {
    bytes: Vec<u8>,
    used: usize,
}

impl BitWriter {
    fn put(&mut self, value: u64, bits: u32) {
        for bit in (0..bits).rev() {
            if self.used.is_multiple_of(8) {
                self.bytes.push(0);
            }
            *self.bytes.last_mut().unwrap() |= ((value >> bit & 1) as u8) << (7 - self.used % 8);
            self.used += 1;
        }
    }

    /// Bits given as text, such as fax codes.
    fn text(&mut self, bits: &str) {
        for bit in bits.bytes().filter(|bit| !bit.is_ascii_whitespace()) {
            self.put(u64::from(bit - b'0'), 1);
        }
    }

    fn align(&mut self) {
        self.used = self.bytes.len() * 8;
    }

    fn bytes(&mut self, bytes: &[u8]) {
        self.align();
        self.bytes.extend(bytes);
        self.used = self.bytes.len() * 8;
    }

    /// Write a value with the code a Huffman table gives it.
    fn huffman(&mut self, table: &HuffmanTable, value: Option<i64>) {
        let fits = |line: &Line| match (line.kind, value) {
            (Range::OutOfBand, None) => true,
            (Range::Normal, Some(value)) => {
                value >= line.low && value - line.low < 1_i64 << line.range
            }
            (Range::Lower, Some(value)) => value <= line.low,
            (Range::Upper, Some(value)) => value >= line.low,
            _ => false,
        };
        let index = table.lines.iter().position(fits).unwrap();
        let line = table.lines[index];
        let (first, _, start) = table.lengths[line.prefix as usize];
        self.put(first + (index - start) as u64, line.prefix);
        if let Some(value) = value {
            self.put((value - line.low).unsigned_abs(), line.range);
        }
    }
}

#[test]
fn the_arithmetic_coder_reproduces_the_standards_test_sequence() {
    // T.88 annex H.2: 256 bits coded in one context.
    let plain: [u8; 32] = [
        0x00, 0x02, 0x00, 0x51, 0x00, 0x00, 0x00, 0xC0, 0x03, 0x52, 0x87, 0x2A, 0xAA, 0xAA, 0xAA,
        0xAA, 0x82, 0xC0, 0x20, 0x00, 0xFC, 0xD7, 0x9E, 0xF6, 0xBF, 0x7F, 0xED, 0x90, 0x4F, 0x46,
        0xA3, 0xBF,
    ];
    let coded: [u8; 30] = [
        0x84, 0xC7, 0x3B, 0xFC, 0xE1, 0xA1, 0x43, 0x04, 0x02, 0x20, 0x00, 0x00, 0x41, 0x0D, 0xBB,
        0x86, 0xF4, 0x31, 0x7F, 0xFF, 0x88, 0xFF, 0x37, 0x47, 0x1A, 0xDB, 0x6A, 0xDF, 0xFF, 0xAC,
    ];
    let mut decoder = Arithmetic::new(&coded);
    let mut context = 0;
    let mut decoded = [0_u8; 32];
    for index in 0..256 {
        decoded[index / 8] |= (decoder.decode(&mut context) as u8) << (7 - index % 8);
    }
    assert_eq!(decoded, plain);

    let mut encoder = Encoder::new();
    let mut context = 0;
    for index in 0..256 {
        encoder.encode(
            &mut context,
            u32::from(plain[index / 8] >> (7 - index % 8) & 1),
        );
    }
    assert_eq!(encoder.finish(), coded);
}

#[test]
fn integers_and_symbol_numbers_decode_as_coded() {
    let values = [
        Some(0),
        Some(3),
        Some(-3),
        Some(4),
        Some(19),
        Some(-20),
        Some(83),
        Some(84),
        Some(-339),
        Some(340),
        Some(4435),
        Some(-4436),
        Some(70_000),
        Some(4_294_971_731),
        None,
        Some(1),
        None,
    ];
    let mut encoder = Encoder::new();
    let mut contexts = integer_contexts();
    let mut ids = vec![0; 1 << 6];
    for &value in &values {
        put_integer(&mut encoder, &mut contexts, value);
        put_id(
            &mut encoder,
            &mut ids,
            5,
            value.unwrap_or(21).unsigned_abs() as usize % 32,
        );
    }
    let coded = encoder.finish();
    let mut decoder = Arithmetic::new(&coded);
    let mut contexts = integer_contexts();
    let mut ids = vec![0; 1 << 6];
    for &value in &values {
        assert_eq!(decode_integer(&mut decoder, &mut contexts), value);
        let id = value.unwrap_or(21).unsigned_abs() as usize % 32;
        assert_eq!(decode_id(&mut decoder, &mut ids, 5), id);
    }
}

#[test]
fn generic_regions_decode_with_every_template() {
    let image = noise(37, 23, 7);
    for template in 0..4 {
        for typical in [false, true] {
            let name = format!("generic_template_{template}_typical_{typical}");
            let stream = generic_stream(&image, template, &usual(template), typical);
            check(&name, &stream, None, &image);
        }
    }
    // Rows that repeat, a blank first row, and a blank picture.
    let mut striped = noise(20, 12, 3);
    striped[0] = vec![0; 20];
    striped[1] = vec![0; 20];
    striped[5] = striped[4].clone();
    striped[6] = striped[4].clone();
    for template in 0..4 {
        let stream = generic_stream(&striped, template, &usual(template), true);
        check(
            &format!("generic_repeated_rows_{template}"),
            &stream,
            None,
            &striped,
        );
        let stream = generic_stream(&blank(9, 5), template, &usual(template), true);
        check(
            &format!("generic_blank_{template}"),
            &stream,
            None,
            &blank(9, 5),
        );
    }
}

#[test]
fn generic_regions_decode_with_moved_adaptive_pixels() {
    let image = noise(41, 19, 11);
    let moved: [&[(i64, i64)]; 4] = [
        &[(-7, 0), (5, -3), (-128, -1), (127, -128)],
        &[(-1, -5)],
        &[(-9, 0)],
        &[(12, -2)],
    ];
    for (template, adaptive) in moved.iter().enumerate() {
        let stream = generic_stream(&image, template as u8, adaptive, true);
        check(&format!("generic_moved_{template}"), &stream, None, &image);
    }
    // An adaptive pixel may not be one that is not yet decoded.
    for adaptive in [[(0, 0)], [(1, 0)], [(0, 1)]] {
        let stream = generic_stream(&image, 1, &adaptive, false);
        assert_eq!(decode_whole(&stream, None, 1 << 20), Err(CORRUPT));
    }
}

/// One symbol placed by a text region, as the region codes it.
#[derive(Clone)]
struct Placed {
    id: usize,
    /// The step across: from the first symbol of the strip before, for
    /// the first of a strip, and from the symbol before otherwise.
    step: i64,
    /// The row within the strip.
    row: i64,
    /// The refined symbol, with how much wider and taller it is and how
    /// far across and down it is moved.
    refined: Option<(Image, [i64; 4])>,
}

fn placed(id: usize, step: i64) -> Placed {
    Placed {
        id,
        step,
        row: 0,
        refined: None,
    }
}

/// A strip of a text region: its step down, in strips, and its symbols.
type Strip = (i64, Vec<Placed>);

/// How a text region is coded (T.88 6.4.2).
#[derive(Clone)]
struct TextCoding<'a> {
    symbols: &'a [Image],
    refine: bool,
    log_strips: u32,
    /// Bottom left, top left, bottom right, or top right, from 0.
    corner: u8,
    transposed: bool,
    operator: u8,
    default_pixel: bool,
    offset: i64,
    template: u8,
    code_length: u32,
}

impl<'a> TextCoding<'a> {
    /// Symbols placed by their top left corners and combined with OR.
    fn plain(symbols: &'a [Image]) -> Self {
        Self {
            symbols,
            refine: false,
            log_strips: 0,
            corner: 1,
            transposed: false,
            operator: 0,
            default_pixel: false,
            offset: 0,
            template: 0,
            code_length: bits_for(symbols.len()),
        }
    }

    fn count(strips: &[Strip]) -> u32 {
        strips.iter().map(|strip| strip.1.len() as u32).sum()
    }
}

/// Where the adaptive pixels of a refinement template usually are.
const USUAL_REFINEMENT: [(i64, i64); 2] = [(-1, -1), (-1, -1)];

/// Where the values of a text region are written.
enum Sink<'a> {
    Arithmetic {
        encoder: &'a mut Encoder,
        contexts: &'a mut TextContexts,
    },
    Huffman {
        bits: &'a mut BitWriter,
        tables: &'a TextTables,
        codes: &'a SymbolCodes,
        refinement: &'a mut Vec<u8>,
    },
}

impl Sink<'_> {
    fn integer(&mut self, field: Field, value: Option<i64>) {
        match self {
            Self::Arithmetic { encoder, contexts } => {
                put_integer(encoder, &mut contexts.integers[field as usize], value);
            }
            Self::Huffman { bits, tables, .. } => {
                bits.huffman(&tables.integers[field as usize], value);
            }
        }
    }

    fn row(&mut self, log_strips: u32, row: i64) {
        match self {
            Self::Arithmetic { encoder, contexts } => {
                put_integer(encoder, &mut contexts.row, Some(row));
            }
            Self::Huffman { bits, .. } => bits.put(row as u64, log_strips),
        }
    }

    fn symbol(&mut self, code_length: u32, id: usize) {
        match self {
            Self::Arithmetic { encoder, contexts } => {
                put_id(encoder, &mut contexts.id, code_length, id);
            }
            Self::Huffman { bits, codes, .. } => match codes {
                SymbolCodes::Fixed(length) => bits.put(id as u64, *length),
                SymbolCodes::Table(table) => bits.huffman(table, Some(id as i64)),
            },
        }
    }

    fn is_refined(&mut self, refined: bool) {
        match self {
            Self::Arithmetic { encoder, contexts } => {
                put_integer(encoder, &mut contexts.refined, Some(i64::from(refined)));
            }
            Self::Huffman { bits, .. } => bits.put(u64::from(refined), 1),
        }
    }

    /// Write the pixels of a refined symbol.
    fn refinement(&mut self, image: &Image, reference: &Image, shift: (i64, i64), template: u8) {
        match self {
            Self::Arithmetic { encoder, contexts } => put_refinement(
                encoder,
                &mut contexts.refinement,
                image,
                reference,
                shift,
                template,
                USUAL_REFINEMENT,
                false,
            ),
            Self::Huffman {
                bits,
                tables,
                refinement,
                ..
            } => {
                let mut encoder = Encoder::new();
                put_refinement(
                    &mut encoder,
                    refinement,
                    image,
                    reference,
                    shift,
                    template,
                    USUAL_REFINEMENT,
                    false,
                );
                let coded = encoder.finish();
                bits.huffman(&tables.size, Some(coded.len() as i64));
                bits.bytes(&coded);
            }
        }
    }
}

/// Encode the symbols a text region places (T.88 6.4.5).
fn put_text(sink: &mut Sink<'_>, coding: &TextCoding<'_>, first_step: i64, strips: &[Strip]) {
    sink.integer(Field::StripStep, Some(first_step));
    for (step, symbols) in strips {
        sink.integer(Field::StripStep, Some(*step));
        for (index, symbol) in symbols.iter().enumerate() {
            let field = if index == 0 {
                Field::FirstStep
            } else {
                Field::NextStep
            };
            sink.integer(field, Some(symbol.step));
            if coding.log_strips > 0 {
                sink.row(coding.log_strips, symbol.row);
            }
            sink.symbol(coding.code_length, symbol.id);
            if coding.refine {
                sink.is_refined(symbol.refined.is_some());
            }
            if let Some((image, [wider, taller, across, down])) = &symbol.refined {
                for (field, value) in [
                    (Field::WidthChange, wider),
                    (Field::HeightChange, taller),
                    (Field::ShiftAcross, across),
                    (Field::ShiftDown, down),
                ] {
                    sink.integer(field, Some(*value));
                }
                let shift = (wider.div_euclid(2) + across, taller.div_euclid(2) + down);
                sink.refinement(image, &coding.symbols[symbol.id], shift, coding.template);
            }
        }
        sink.integer(Field::NextStep, None);
    }
}

/// The picture a text region makes, placing each symbol as T.88 6.4.5
/// step 3c says for each corner and direction.
fn lay_out(
    coding: &TextCoding<'_>,
    (width, height): (usize, usize),
    first_step: i64,
    strips: &[Strip],
) -> Image {
    let mut region = vec![vec![u8::from(coding.default_pixel); width]; height];
    let strip_rows = 1 << coding.log_strips;
    let mut strip_t = -first_step * strip_rows;
    let mut first_s = 0;
    for (step, symbols) in strips {
        strip_t += step * strip_rows;
        let mut s = 0;
        for (index, symbol) in symbols.iter().enumerate() {
            if index == 0 {
                first_s += symbol.step;
                s = first_s;
            } else {
                s += symbol.step + coding.offset;
            }
            let t = strip_t + symbol.row;
            let image = match &symbol.refined {
                Some((image, _)) => image,
                None => &coding.symbols[symbol.id],
            };
            let (w, h) = (image[0].len() as i64, image.len() as i64);
            let (x, y);
            match (coding.transposed, coding.corner) {
                (false, 1) => {
                    (x, y) = (s, t);
                    s += w - 1;
                }
                (false, 0) => {
                    (x, y) = (s, t - h + 1);
                    s += w - 1;
                }
                (false, 3) => {
                    s += w - 1;
                    (x, y) = (s - w + 1, t);
                }
                (false, _) => {
                    s += w - 1;
                    (x, y) = (s - w + 1, t - h + 1);
                }
                (true, 1) => {
                    (x, y) = (t, s);
                    s += h - 1;
                }
                (true, 3) => {
                    (x, y) = (t - w + 1, s);
                    s += h - 1;
                }
                (true, 0) => {
                    s += h - 1;
                    (x, y) = (t, s - h + 1);
                }
                (true, _) => {
                    s += h - 1;
                    (x, y) = (t - w + 1, s - h + 1);
                }
            }
            paint(&mut region, image, x, y, coding.operator);
        }
    }
    region
}

/// The fields of a text region segment before its coded data (T.88
/// 7.4.3.1), without the Huffman flags.
fn text_head(
    coding: &TextCoding<'_>,
    place: (usize, usize, u32, u32, u8),
    huffman: bool,
) -> Vec<u8> {
    let flags = u16::from(huffman)
        | u16::from(coding.refine) << 1
        | (coding.log_strips as u16) << 2
        | u16::from(coding.corner) << 4
        | u16::from(coding.transposed) << 6
        | u16::from(coding.operator) << 7
        | u16::from(coding.default_pixel) << 9
        | ((coding.offset & 31) as u16) << 10
        | u16::from(coding.template) << 15;
    let mut data = region(place.0, place.1, place.2, place.3, place.4);
    data.extend(flags.to_be_bytes());
    data
}

/// The data of an arithmetic-coded text region segment.
fn text_data(
    coding: &TextCoding<'_>,
    place: (usize, usize, u32, u32, u8),
    first_step: i64,
    strips: &[Strip],
) -> Vec<u8> {
    let mut data = text_head(coding, place, false);
    if coding.refine && coding.template == 0 {
        data.extend(offsets(&USUAL_REFINEMENT));
    }
    data.extend(TextCoding::count(strips).to_be_bytes());
    let mut encoder = Encoder::new();
    let mut contexts = TextContexts::new(coding.code_length, refinement_contexts(coding.template));
    let mut sink = Sink::Arithmetic {
        encoder: &mut encoder,
        contexts: &mut contexts,
    };
    put_text(&mut sink, coding, first_step, strips);
    data.extend(encoder.finish());
    data
}

/// A symbol a dictionary defines.
enum Made {
    /// Coded as a generic region.
    Plain(Image),
    /// Coded as a refinement of a symbol already known, moved by a shift.
    Refined {
        id: usize,
        shift: (i64, i64),
        image: Image,
    },
    /// Coded as symbols already known, placed as in a text region.
    Built {
        image: Image,
        first_step: i64,
        strips: Vec<Strip>,
    },
}

impl Made {
    fn image(&self) -> &Image {
        match self {
            Self::Plain(image) | Self::Refined { image, .. } | Self::Built { image, .. } => image,
        }
    }
}

/// How a symbol dictionary is coded (T.88 7.4.2).
struct Dictionary<'a> {
    /// The symbols of the dictionaries it refers to.
    inputs: &'a [Image],
    made: &'a [Made],
    template: u8,
    refinement_template: u8,
    /// Which of the symbols it gives on; all of them when `None`.
    export: Option<&'a [bool]>,
    uses_contexts: bool,
    keeps_contexts: bool,
}

impl<'a> Dictionary<'a> {
    fn of(made: &'a [Made]) -> Self {
        Self {
            inputs: &[],
            made,
            template: 0,
            refinement_template: 0,
            export: None,
            uses_contexts: false,
            keeps_contexts: false,
        }
    }

    fn exported(&self) -> Vec<bool> {
        let total = self.inputs.len() + self.made.len();
        self.export.map_or(vec![true; total], <[bool]>::to_vec)
    }

    fn aggregate(&self) -> bool {
        !matches!(self.made.first(), Some(Made::Plain(_)) | None)
    }

    /// The fields before the coded data.
    fn head(&self, huffman: bool) -> Vec<u8> {
        let flags = u16::from(huffman)
            | u16::from(self.aggregate()) << 1
            | u16::from(self.uses_contexts) << 8
            | u16::from(self.keeps_contexts) << 9
            | u16::from(self.template) << 10
            | u16::from(self.refinement_template) << 12;
        let mut data = flags.to_be_bytes().to_vec();
        if !huffman {
            data.extend(offsets(&usual(self.template)));
        }
        if self.aggregate() && self.refinement_template == 0 {
            data.extend(offsets(&USUAL_REFINEMENT));
        }
        let exported = self.exported().iter().filter(|&&kept| kept).count();
        data.extend((exported as u32).to_be_bytes());
        data.extend((self.made.len() as u32).to_be_bytes());
        data
    }

    /// The lengths of the runs of symbols left out and kept, in turn.
    fn export_runs(&self) -> Vec<i64> {
        let exported = self.exported();
        let mut runs = Vec::new();
        let (mut index, mut kept) = (0, false);
        while index < exported.len() {
            let run = exported[index..]
                .iter()
                .take_while(|&&flag| flag == kept)
                .count();
            runs.push(run as i64);
            index += run;
            kept = !kept;
        }
        runs
    }

    /// The data of an arithmetic-coded dictionary segment, and the pixel
    /// contexts it ends with. `carried` are the contexts it starts from.
    fn data(&self, carried: Option<(Vec<u8>, Vec<u8>)>) -> (Vec<u8>, (Vec<u8>, Vec<u8>)) {
        let total = self.inputs.len() + self.made.len();
        let code_length = bits_for(total);
        let mut data = self.head(false);
        let (mut generic, refinement) = carried.unwrap_or_else(|| {
            (
                generic_contexts(self.template),
                refinement_contexts(self.refinement_template),
            )
        });
        let mut encoder = Encoder::new();
        let mut heights = integer_contexts();
        let mut widths = integer_contexts();
        let mut counts = integer_contexts();
        let mut exports = integer_contexts();
        let mut text = TextContexts::new(code_length, refinement);
        let mut all: Vec<Image> = self.inputs.to_vec();
        let (mut index, mut height) = (0, 0);
        while index < self.made.len() {
            let class_height = self.made[index].image().len() as i64;
            put_integer(&mut encoder, &mut heights, Some(class_height - height));
            height = class_height;
            let mut width = 0;
            while index < self.made.len() && self.made[index].image().len() as i64 == height {
                let made = &self.made[index];
                let symbol_width = made.image()[0].len() as i64;
                put_integer(&mut encoder, &mut widths, Some(symbol_width - width));
                width = symbol_width;
                match made {
                    Made::Plain(image) => put_generic(
                        &mut encoder,
                        &mut generic,
                        image,
                        self.template,
                        &usual(self.template),
                        false,
                        None,
                    ),
                    Made::Refined { id, shift, image } => {
                        put_integer(&mut encoder, &mut counts, Some(1));
                        put_id(&mut encoder, &mut text.id, code_length, *id);
                        let across = &mut text.integers[Field::ShiftAcross as usize];
                        put_integer(&mut encoder, across, Some(shift.0));
                        let down = &mut text.integers[Field::ShiftDown as usize];
                        put_integer(&mut encoder, down, Some(shift.1));
                        put_refinement(
                            &mut encoder,
                            &mut text.refinement,
                            image,
                            &all[*id],
                            *shift,
                            self.refinement_template,
                            USUAL_REFINEMENT,
                            false,
                        );
                    }
                    Made::Built {
                        first_step, strips, ..
                    } => {
                        let count = i64::from(TextCoding::count(strips));
                        put_integer(&mut encoder, &mut counts, Some(count));
                        let coding = TextCoding {
                            refine: true,
                            template: self.refinement_template,
                            code_length,
                            ..TextCoding::plain(&all)
                        };
                        let mut sink = Sink::Arithmetic {
                            encoder: &mut encoder,
                            contexts: &mut text,
                        };
                        put_text(&mut sink, &coding, *first_step, strips);
                    }
                }
                all.push(made.image().clone());
                index += 1;
            }
            put_integer(&mut encoder, &mut widths, None);
        }
        for run in self.export_runs() {
            put_integer(&mut encoder, &mut exports, Some(run));
        }
        data.extend(encoder.finish());
        (data, (generic, text.refinement))
    }
}

/// Three small symbols of two heights.
fn letters() -> Vec<Image> {
    vec![
        picture(&["###", "#.#", "###", "#.#"]),
        picture(&["#....", "#....", "#....", "####."]),
        picture(&[".##.", "#..#", "#...", "#..#", ".##.", "...."]),
    ]
}

fn plain(symbols: &[Image]) -> Vec<Made> {
    symbols.iter().cloned().map(Made::Plain).collect()
}

/// A page stream that refers to a dictionary in segment 1: the page, then
/// each segment given, numbered from 2.
fn page_with(width: usize, height: usize, segments: &[(u8, &[u32], Vec<u8>)]) -> Vec<u8> {
    let mut stream = page(0, width as u32, height as u32);
    for (index, (kind, referred, data)) in segments.iter().enumerate() {
        stream.extend(segment(index as u32 + 2, *kind, referred, data));
    }
    stream
}

#[test]
fn text_regions_place_symbols_from_a_dictionary() {
    let symbols = letters();
    let made = plain(&symbols);
    for template in 0..4 {
        let dictionary = Dictionary {
            template,
            ..Dictionary::of(&made)
        };
        let globals = segment(1, 0, &[], &dictionary.data(None).0);
        let coding = TextCoding::plain(&symbols);
        let strips = vec![
            (2, vec![placed(0, 1), placed(1, 2), placed(2, 3)]),
            (9, vec![placed(2, 4), placed(0, -3), placed(0, 12)]),
        ];
        let data = text_data(&coding, (30, 20, 0, 0, 0), 0, &strips);
        let stream = page_with(30, 20, &[(6, &[1], data)]);
        let expected = lay_out(&coding, (30, 20), 0, &strips);
        // Worked by hand: the tops of the three symbols of the first
        // strip are in row 2, at columns 1, 5, and 12.
        assert_eq!(show(&expected)[2], ".###.#.......##...............");
        check(
            &format!("text_template_{template}"),
            &stream,
            Some(&globals),
            &expected,
        );
    }
}

#[test]
fn text_regions_place_symbols_by_each_corner_and_direction() {
    let symbols = letters();
    let globals = segment(1, 0, &[], &Dictionary::of(&plain(&symbols)).data(None).0);
    let strips = vec![
        (5, vec![placed(0, 6), placed(1, 2), placed(2, 1)]),
        (7, vec![placed(1, 2), placed(2, -1)]),
    ];
    for corner in 0..4 {
        for transposed in [false, true] {
            let coding = TextCoding {
                corner,
                transposed,
                ..TextCoding::plain(&symbols)
            };
            let data = text_data(&coding, (26, 24, 0, 0, 0), 0, &strips);
            let stream = page_with(26, 24, &[(6, &[1], data)]);
            let expected = lay_out(&coding, (26, 24), 0, &strips);
            let name = format!("text_corner_{corner}_transposed_{transposed}");
            check(&name, &stream, Some(&globals), &expected);
        }
    }
}

#[test]
fn text_regions_honor_strips_offsets_and_operators() {
    let symbols = letters();
    let globals = segment(1, 0, &[], &Dictionary::of(&plain(&symbols)).data(None).0);
    let row = |id, step, row| Placed {
        row,
        ..placed(id, step)
    };
    // Strips four rows high, a first strip step that is not zero, a step
    // offset, and symbols that overlap and reach past the region's edges.
    let strips = vec![
        (
            2,
            vec![row(0, 0, 3), row(1, 1, 0), row(2, -4, 2), row(0, 5, 1)],
        ),
        (1, vec![row(2, -2, 3), row(2, 20, 0)]),
        (3, vec![row(1, 9, 2), row(0, -6, 3)]),
    ];
    for (operator, default_pixel) in [(0, false), (1, true), (2, false), (2, true), (3, false)] {
        for offset in [0, 3, -2] {
            let coding = TextCoding {
                log_strips: 2,
                operator,
                default_pixel,
                offset,
                ..TextCoding::plain(&symbols)
            };
            let data = text_data(&coding, (24, 30, 0, 0, 0), -1, &strips);
            let stream = page_with(24, 30, &[(6, &[1], data)]);
            let expected = lay_out(&coding, (24, 30), -1, &strips);
            let name = format!("text_operator_{operator}_{default_pixel}_offset_{offset}");
            check(&name, &stream, Some(&globals), &expected);
        }
    }
}

/// A picture with a few pixels changed, as a refinement would change it.
fn touched(image: &Image, seed: u32) -> Image {
    let mut touched = image.clone();
    let mut state = seed;
    for row in &mut touched {
        for cell in row {
            state = state.wrapping_mul(1_103_515_245).wrapping_add(12_345);
            if state >> 16 & 7 == 0 {
                *cell ^= 1;
            }
        }
    }
    touched
}

#[test]
fn text_regions_refine_symbols_as_they_place_them() {
    let symbols = letters();
    let globals = segment(1, 0, &[], &Dictionary::of(&plain(&symbols)).data(None).0);
    // A symbol changed in size by `changes[0]` and `changes[1]`, moved by
    // the other two, and with some pixels changed.
    let refined = |id: usize, step, changes: [i64; 4], seed| {
        let symbol = &symbols[id];
        let width = (symbol[0].len() as i64 + changes[0]) as usize;
        let height = (symbol.len() as i64 + changes[1]) as usize;
        let mut image = blank(width, height);
        let (across, down) = (changes[0].div_euclid(2), changes[1].div_euclid(2));
        paint(&mut image, symbol, across, down, 4);
        Placed {
            refined: Some((touched(&image, seed), changes)),
            ..placed(id, step)
        }
    };
    let strips = vec![
        (
            3,
            vec![
                refined(0, 2, [1, 2, 0, 0], 1),
                placed(1, 2),
                refined(2, 2, [-1, -3, 1, -1], 2),
            ],
        ),
        (
            10,
            vec![
                refined(1, 1, [0, 0, 0, 0], 3),
                placed(0, 3),
                refined(0, 3, [3, 1, -1, 2], 4),
            ],
        ),
    ];
    for template in 0..2 {
        let coding = TextCoding {
            refine: true,
            template,
            ..TextCoding::plain(&symbols)
        };
        let data = text_data(&coding, (28, 22, 0, 0, 0), 0, &strips);
        let stream = page_with(28, 22, &[(6, &[1], data)]);
        let expected = lay_out(&coding, (28, 22), 0, &strips);
        let name = format!("text_refined_{template}");
        check(&name, &stream, Some(&globals), &expected);
    }
}

#[test]
fn dictionaries_build_on_each_other() {
    let symbols = letters();
    // The second dictionary keeps two of the first's symbols and adds one
    // refined from a symbol, one built from two symbols side by side, and
    // one refined from that.
    let bold = touched(&symbols[1], 5);
    let mut pair = blank(9, 4);
    paint(&mut pair, &symbols[0], 0, 0, 0);
    paint(&mut pair, &touched(&symbols[1], 9), 4, 0, 0);
    let mut wider = blank(10, 4);
    paint(&mut wider, &pair, 1, 0, 0);
    let wider = touched(&wider, 6);
    let refined_second = Placed {
        refined: Some((touched(&symbols[1], 9), [0; 4])),
        ..placed(1, 2)
    };
    let made = vec![
        Made::Refined {
            id: 1,
            shift: (0, 0),
            image: bold.clone(),
        },
        Made::Built {
            image: pair.clone(),
            first_step: 0,
            strips: vec![(0, vec![placed(0, 0), refined_second])],
        },
        Made::Refined {
            id: 4,
            shift: (1, 0),
            image: wider.clone(),
        },
    ];
    for refinement_template in 0..2 {
        let first = Dictionary::of(&plain(&symbols)).data(None).0;
        let second = Dictionary {
            inputs: &symbols,
            made: &made,
            refinement_template,
            export: Some(&[true, false, true, true, false, true]),
            ..Dictionary::of(&[])
        };
        let mut globals = segment(1, 0, &[], &first);
        globals.extend(segment(2, 0, &[1], &second.data(None).0));
        let kept = vec![
            symbols[0].clone(),
            symbols[2].clone(),
            bold.clone(),
            wider.clone(),
        ];
        let coding = TextCoding::plain(&kept);
        let strips = vec![(
            1,
            vec![placed(0, 1), placed(1, 1), placed(2, 1), placed(3, 1)],
        )];
        let data = text_data(&coding, (30, 8, 0, 0, 0), 0, &strips);
        let mut stream = page(0, 30, 8);
        stream.extend(segment(3, 6, &[2], &data));
        let expected = lay_out(&coding, (30, 8), 0, &strips);
        let name = format!("dictionary_built_{refinement_template}");
        check(&name, &stream, Some(&globals), &expected);
    }
}

#[test]
fn a_text_region_takes_symbols_from_several_dictionaries() {
    let symbols = letters();
    let first = Dictionary::of(&plain(&symbols[..2])).data(None).0;
    let second = Dictionary::of(&plain(&symbols[2..])).data(None).0;
    let mut stream = page(0, 20, 8);
    stream.extend(segment(1, 0, &[], &first));
    stream.extend(segment(2, 0, &[], &second));
    let coding = TextCoding::plain(&symbols);
    let strips = vec![(1, vec![placed(2, 0), placed(0, 2), placed(1, 2)])];
    let data = text_data(&coding, (20, 8, 0, 0, 0), 0, &strips);
    stream.extend(segment(3, 6, &[1, 2], &data));
    let expected = lay_out(&coding, (20, 8), 0, &strips);
    check("text_two_dictionaries", &stream, None, &expected);
}

#[test]
fn a_dictionary_carries_on_from_the_contexts_of_another() {
    let symbols = letters();
    let more = vec![noise(7, 5, 21), noise(9, 5, 22)];
    let made = plain(&symbols);
    let first = Dictionary {
        keeps_contexts: true,
        ..Dictionary::of(&made)
    };
    let (first_data, contexts) = first.data(None);
    // The second dictionary refers to the first, so it takes in the
    // first's symbols; it gives on only its own.
    let made = plain(&more);
    let second = Dictionary {
        inputs: &symbols,
        export: Some(&[false, false, false, true, true]),
        uses_contexts: true,
        ..Dictionary::of(&made)
    };
    let mut stream = page(0, 20, 6);
    stream.extend(segment(1, 0, &[], &first_data));
    stream.extend(segment(2, 0, &[1], &second.data(Some(contexts)).0));
    let coding = TextCoding::plain(&more);
    let strips = vec![(0, vec![placed(0, 1), placed(1, 2)])];
    let data = text_data(&coding, (20, 6, 0, 0, 0), 0, &strips);
    stream.extend(segment(3, 6, &[2], &data));
    let expected = lay_out(&coding, (20, 6), 0, &strips);
    check("dictionary_contexts", &stream, None, &expected);

    // Contexts that the first dictionary did not keep cannot be used.
    let mut stream = page(0, 20, 6);
    let unkept = Dictionary::of(&plain(&symbols)).data(None).0;
    stream.extend(segment(1, 0, &[], &unkept));
    stream.extend(segment(2, 0, &[1], &second.data(None).0));
    assert_eq!(decode_whole(&stream, None, 1 << 20), Err(CORRUPT));
}

/// The codes of white runs of up to 15 pixels (T.4 table 2).
const WHITE_RUNS: [&str; 16] = [
    "00110101", "000111", "0111", "1000", "1011", "1100", "1110", "1111", "10011", "10100",
    "00111", "01000", "001000", "000011", "110100", "110101",
];

/// The codes of black runs of up to 15 pixels (T.4 table 2).
const BLACK_RUNS: [&str; 16] = [
    "0000110111",
    "010",
    "11",
    "10",
    "011",
    "0011",
    "0010",
    "00011",
    "000101",
    "000100",
    "0000100",
    "0000101",
    "0000111",
    "00000100",
    "00000111",
    "000011000",
];

/// A picture as Group 4 fax data, every row coded in horizontal mode: a
/// white run and a black run, again and again. Runs are at most 15 long.
fn fax(image: &Image, end_of_block: bool) -> Vec<u8> {
    let mut bits = BitWriter::default();
    for row in image {
        let mut x = 0;
        while x < row.len() {
            let white = row[x..].iter().take_while(|&&pixel| pixel == 0).count();
            x += white;
            let black = row[x..].iter().take_while(|&&pixel| pixel == 1).count();
            x += black;
            bits.text("001");
            bits.text(WHITE_RUNS[white]);
            bits.text(BLACK_RUNS[black]);
        }
    }
    if end_of_block {
        bits.text("000000000001 000000000001");
    }
    bits.bytes
}

#[test]
fn generic_regions_decode_from_fax_data() {
    let image = noise(15, 9, 31);
    for end_of_block in [false, true] {
        let mut data = region(15, 9, 0, 0, 0);
        data.push(1);
        data.extend(fax(&image, end_of_block));
        let mut stream = page(0, 15, 9);
        stream.extend(segment(1, 38, &[], &data));
        check(
            &format!("generic_fax_{end_of_block}"),
            &stream,
            None,
            &image,
        );
    }
}

#[test]
fn a_generic_region_of_unknown_length_ends_at_its_marker() {
    let image = noise(19, 11, 41);
    // The header claims two rows more than the data holds; the count of
    // rows after the data is what counts.
    let mut data = region(19, 13, 0, 0, 0);
    data.push(0);
    data.extend(offsets(&usual(0)));
    let mut encoder = Encoder::new();
    let mut contexts = generic_contexts(0);
    put_generic(
        &mut encoder,
        &mut contexts,
        &image,
        0,
        &usual(0),
        false,
        None,
    );
    data.extend(encoder.finish());
    data.extend(11_u32.to_be_bytes());
    let mut stream = page(0, 19, 11);
    stream.extend(segment_of_length(1, 38, &[], &data, u32::MAX));
    // A segment after it is still found.
    let dot = generic_data(&picture(&["#"]), (18, 10, 2), 0, &usual(0), false);
    stream.extend(segment(2, 38, &[], &dot));
    let mut expected = image.clone();
    expected[10][18] ^= 1;
    check("generic_unknown_length", &stream, None, &expected);

    let image = noise(15, 9, 43);
    let mut data = region(15, 9, 0, 0, 0);
    data.push(1);
    data.extend(fax(&image, false));
    data.extend([0, 0]);
    data.extend(9_u32.to_be_bytes());
    let mut stream = page(0, 15, 9);
    stream.extend(segment_of_length(1, 38, &[], &data, u32::MAX));
    check("generic_fax_unknown_length", &stream, None, &image);
}

/// The data of a generic refinement region segment (T.88 7.4.7).
fn refinement_data(
    image: &Image,
    reference: &Image,
    (x, y, operator): (u32, u32, u8),
    template: u8,
    adaptive: [(i64, i64); 2],
    typical: bool,
) -> Vec<u8> {
    let mut data = region(image[0].len(), image.len(), x, y, operator);
    data.push(template | u8::from(typical) << 1);
    if template == 0 {
        data.extend(offsets(&adaptive));
    }
    let mut encoder = Encoder::new();
    let mut contexts = refinement_contexts(template);
    put_refinement(
        &mut encoder,
        &mut contexts,
        image,
        reference,
        (0, 0),
        template,
        adaptive,
        typical,
    );
    data.extend(encoder.finish());
    data
}

#[test]
fn refinement_regions_refine_a_region_kept_for_them() {
    // Large areas of one color, so that typical prediction settles pixels.
    let mut reference = blank(33, 21);
    paint(&mut reference, &vec![vec![1; 14]; 9], 4, 3, 0);
    paint(&mut reference, &noise(10, 8, 51), 20, 10, 0);
    let image = touched(&reference, 52);
    let kept = generic_data(&reference, (0, 0, 0), 0, &usual(0), false);
    for template in 0..2 {
        for typical in [false, true] {
            let mut stream = page(0, 33, 21);
            stream.extend(segment(1, 36, &[], &kept));
            let place = (0, 0, 0);
            let data = refinement_data(
                &image,
                &reference,
                place,
                template,
                USUAL_REFINEMENT,
                typical,
            );
            stream.extend(segment(2, 42, &[1], &data));
            let name = format!("refinement_{template}_typical_{typical}");
            check(&name, &stream, None, &image);
        }
    }
    // Adaptive pixels away from their usual places.
    let mut stream = page(0, 33, 21);
    stream.extend(segment(1, 36, &[], &kept));
    let data = refinement_data(&image, &reference, (0, 0, 0), 0, [(-3, -1), (2, 2)], true);
    stream.extend(segment(2, 42, &[1], &data));
    check("refinement_moved", &stream, None, &image);
}

#[test]
fn refinement_regions_refine_the_whole_page() {
    let mut drawn = blank(33, 21);
    paint(&mut drawn, &vec![vec![1; 14]; 9], 4, 3, 0);
    paint(&mut drawn, &noise(10, 8, 51), 20, 10, 0);
    let first = generic_data(&drawn, (0, 0, 0), 1, &usual(1), false);
    for template in 0..2 {
        for typical in [false, true] {
            // A page left as it is, where every row is typical, and one
            // with pixels changed.
            for (kind, refined) in [("same", drawn.clone()), ("touched", touched(&drawn, 62))] {
                let mut stream = page(0, 33, 21);
                stream.extend(segment(1, 38, &[], &first));
                let place = (0, 0, 4);
                let data =
                    refinement_data(&refined, &drawn, place, template, USUAL_REFINEMENT, typical);
                stream.extend(segment(2, 42, &[], &data));
                let name = format!("refinement_page_{kind}_{template}_{typical}");
                check(&name, &stream, None, &refined);
            }
        }
    }
}

#[test]
fn a_refinement_region_without_a_reference_refines_the_page() {
    let drawn = noise(20, 12, 61);
    let mut stream = page(0, 26, 16);
    let data = generic_data(&drawn, (2, 1, 0), 1, &usual(1), false);
    stream.extend(segment(1, 38, &[], &data));
    // The part of the page under the region, and what it becomes.
    let mut before = blank(26, 16);
    paint(&mut before, &drawn, 2, 1, 0);
    let under: Image = before[3..13]
        .iter()
        .map(|row| row[5..23].to_vec())
        .collect();
    let refined = touched(&under, 62);
    // Such a region replaces what it refines, and says so.
    let data = refinement_data(&refined, &under, (5, 3, 4), 1, USUAL_REFINEMENT, true);
    stream.extend(segment(2, 42, &[], &data));
    let mut expected = before;
    paint(&mut expected, &refined, 5, 3, 4);
    check("refinement_of_page", &stream, None, &expected);
}

/// The data of a pattern dictionary segment (T.88 7.4.4).
fn pattern_data(patterns: &[Image], template: u8, as_fax: bool) -> Vec<u8> {
    let (width, height) = (patterns[0][0].len(), patterns[0].len());
    let mut together = blank(width * patterns.len(), height);
    for (index, pattern) in patterns.iter().enumerate() {
        paint(&mut together, pattern, (index * width) as i64, 0, 0);
    }
    let mut data = vec![template << 1 | u8::from(as_fax), width as u8, height as u8];
    data.extend((patterns.len() as u32 - 1).to_be_bytes());
    if as_fax {
        data.extend(fax(&together, false));
        return data;
    }
    let adaptive = [(-(width as i64), 0), (-3, -1), (2, -2), (-2, -2)];
    let mut encoder = Encoder::new();
    let mut contexts = generic_contexts(template);
    put_generic(
        &mut encoder,
        &mut contexts,
        &together,
        template,
        &adaptive,
        false,
        None,
    );
    data.extend(encoder.finish());
    data
}

/// A halftone region: gray values on a grid (T.88 6.6).
struct Halftone<'a> {
    patterns: &'a [Image],
    /// The gray value of each cell of the grid, by row.
    grays: Vec<Vec<usize>>,
    size: (usize, usize),
    /// Where the grid starts and its steps, in 256ths of a pixel.
    grid: (i32, i32, u16, u16),
    template: u8,
    operator: u8,
    default_pixel: bool,
    skips: bool,
    as_fax: bool,
}

impl Halftone<'_> {
    /// Where the pattern of a cell goes.
    fn place(&self, row: usize, column: usize) -> (i64, i64) {
        let (row, column) = (row as i64, column as i64);
        let (x, y) = (i64::from(self.grid.0), i64::from(self.grid.1));
        let (step_x, step_y) = (i64::from(self.grid.2), i64::from(self.grid.3));
        (
            (x + row * step_y + column * step_x) >> 8,
            (y + row * step_x - column * step_y) >> 8,
        )
    }

    /// The cells whose patterns fall wholly outside the region.
    fn skipped(&self) -> Image {
        let width = self.patterns[0][0].len() as i64;
        let height = self.patterns[0].len() as i64;
        let mut skipped = blank(self.grays[0].len(), self.grays.len());
        for (row, cells) in skipped.iter_mut().enumerate() {
            for (column, cell) in cells.iter_mut().enumerate() {
                let (x, y) = self.place(row, column);
                let outside = x + width <= 0
                    || x >= self.size.0 as i64
                    || y + height <= 0
                    || y >= self.size.1 as i64;
                *cell = u8::from(outside);
            }
        }
        skipped
    }

    fn picture(&self) -> Image {
        let mut region = vec![vec![u8::from(self.default_pixel); self.size.0]; self.size.1];
        for (row, cells) in self.grays.iter().enumerate() {
            for (column, &gray) in cells.iter().enumerate() {
                let (x, y) = self.place(row, column);
                paint(&mut region, &self.patterns[gray], x, y, self.operator);
            }
        }
        region
    }

    /// The data of the region's segment (T.88 7.4.5).
    fn data(&self, x: u32, y: u32) -> Vec<u8> {
        let mut data = region(self.size.0, self.size.1, x, y, 0);
        data.push(
            u8::from(self.as_fax)
                | self.template << 1
                | u8::from(self.skips) << 3
                | self.operator << 4
                | u8::from(self.default_pixel) << 7,
        );
        data.extend((self.grays[0].len() as u32).to_be_bytes());
        data.extend((self.grays.len() as u32).to_be_bytes());
        data.extend(self.grid.0.to_be_bytes());
        data.extend(self.grid.1.to_be_bytes());
        data.extend(self.grid.2.to_be_bytes());
        data.extend(self.grid.3.to_be_bytes());
        let skipped = self.skipped();
        let skip = self.skips.then_some(&skipped);
        // Bit planes from the highest down, each stored as its
        // difference from the plane above.
        let depth = bits_for(self.patterns.len());
        // A cell that is not coded is 0 in every plane.
        let plane = |bit: u32| -> Image {
            let mut plane = blank(self.grays[0].len(), self.grays.len());
            for (row, cells) in self.grays.iter().enumerate() {
                for (column, &gray) in cells.iter().enumerate() {
                    if skip.is_none_or(|skip| skip[row][column] == 0) {
                        plane[row][column] = ((gray >> bit ^ gray >> (bit + 1)) & 1) as u8;
                    }
                }
            }
            plane
        };
        let first = if self.template <= 1 { (3, -1) } else { (2, -1) };
        let adaptive = [first, (-3, -1), (2, -2), (-2, -2)];
        let mut encoder = Encoder::new();
        let mut contexts = generic_contexts(self.template);
        for bit in (0..depth).rev() {
            if self.as_fax {
                // Each plane ends with an end of block code, since
                // nothing else says where the next one starts.
                data.extend(fax(&plane(bit), true));
                continue;
            }
            put_generic(
                &mut encoder,
                &mut contexts,
                &plane(bit),
                self.template,
                &adaptive,
                false,
                skip,
            );
        }
        if !self.as_fax {
            data.extend(encoder.finish());
        }
        data
    }
}

/// Patterns four pixels wide and three high, darker as they go.
fn patterns(count: usize) -> Vec<Image> {
    (0..count)
        .map(|index| {
            let mut pattern = blank(4, 3);
            for cell in 0..index.min(12) {
                pattern[cell % 3][(cell * 7) % 4] = 1;
            }
            pattern[0][0] = (index % 2) as u8;
            pattern
        })
        .collect()
}

fn grays(columns: usize, rows: usize, count: usize) -> Vec<Vec<usize>> {
    let gray = |row: usize, column: usize| (row * 3 + column * 5 + row * column) % count;
    (0..rows)
        .map(|row| (0..columns).map(|column| gray(row, column)).collect())
        .collect()
}

#[test]
fn halftone_regions_draw_patterns_on_a_grid() {
    let cases = [
        (4, 0, false),
        (7, 1, false),
        (9, 2, false),
        (2, 3, false),
        (6, 0, true),
    ];
    for (count, template, as_fax) in cases {
        let patterns = patterns(count);
        let halftone = Halftone {
            patterns: &patterns,
            grays: grays(6, 5, count),
            size: (24, 15),
            grid: (0, 0, 4 << 8, 0),
            template,
            operator: 0,
            default_pixel: false,
            skips: false,
            as_fax,
        };
        let mut stream = page(0, 24, 15);
        let dictionary = pattern_data(&patterns, template, as_fax);
        stream.extend(segment(1, 16, &[], &dictionary));
        stream.extend(segment(2, 22, &[1], &halftone.data(0, 0)));
        let name = format!("halftone_{count}_{template}_{as_fax}");
        check(&name, &stream, None, &halftone.picture());
    }
}

#[test]
fn halftone_regions_turn_their_grid_and_skip_cells_outside() {
    let patterns = patterns(5);
    let cases = [
        (false, 0, false),
        (true, 0, false),
        (true, 2, true),
        (false, 4, true),
    ];
    for (skips, operator, default_pixel) in cases {
        // A grid turned a little, which starts above and left of the
        // region and reaches past it.
        let halftone = Halftone {
            patterns: &patterns,
            grays: grays(9, 8, 5),
            size: (22, 17),
            grid: (-1500, 700, 1000, 300),
            template: 0,
            operator,
            default_pixel,
            skips,
            as_fax: false,
        };
        let mut stream = page(0, 30, 20);
        stream.extend(segment(1, 16, &[], &pattern_data(&patterns, 0, false)));
        stream.extend(segment(2, 22, &[1], &halftone.data(3, 2)));
        let mut expected = blank(30, 20);
        paint(&mut expected, &halftone.picture(), 3, 2, 0);
        let name = format!("halftone_turned_{skips}_{operator}_{default_pixel}");
        check(&name, &stream, None, &expected);
    }
}

/// Write the code lengths of a text region's symbols (T.88 7.4.3.1.7),
/// with runs of unused symbols and of equal lengths as run codes.
fn put_code_lengths(bits: &mut BitWriter, lengths: &[u32]) {
    // Every run code is six bits long, so each is its own number.
    for _ in 0..35 {
        bits.put(6, 4);
    }
    let mut index = 0;
    while index < lengths.len() {
        let length = lengths[index];
        let same = |&other: &u32| other == length;
        let run = lengths[index..]
            .iter()
            .take_while(|other| same(other))
            .count();
        index += match (length, run) {
            (0, 11..) => {
                bits.put(34, 6);
                bits.put(run.min(138) as u64 - 11, 7);
                run.min(138)
            }
            (0, 3..) => {
                bits.put(33, 6);
                bits.put(run.min(10) as u64 - 3, 3);
                run.min(10)
            }
            (1.., 4..) => {
                // The length once, then a code that repeats it.
                bits.put(u64::from(length), 6);
                bits.put(32, 6);
                bits.put((run - 1).min(6) as u64 - 3, 2);
                1 + (run - 1).min(6)
            }
            _ => {
                bits.put(u64::from(length), 6);
                1
            }
        };
    }
    bits.align();
}

/// The data of a Huffman-coded text region segment. Its strip steps are
/// at least 1, the least the standard tables code. `numbers` names the
/// standard table for each `Field` and then for sizes; 0 takes the next
/// of `custom`.
fn huffman_text_data(
    coding: &TextCoding<'_>,
    place: (usize, usize, u32, u32, u8),
    (first_step, strips): (i64, &[Strip]),
    numbers: [usize; 8],
    custom: &[Rc<HuffmanTable>],
    lengths: &[u32],
) -> Vec<u8> {
    let select = |number: usize, standard: &[usize]| -> u16 {
        match standard.iter().position(|&other| other == number) {
            Some(index) => index as u16,
            None if standard.len() == 1 => 1,
            None => 3,
        }
    };
    let [strip, first, next, wider, taller, across, down, size] = numbers;
    let changes = [14, 15];
    let flags = select(first, &[6, 7])
        | select(next, &[8, 9, 10]) << 2
        | select(strip, &[11, 12, 13]) << 4
        | select(wider, &changes) << 6
        | select(taller, &changes) << 8
        | select(across, &changes) << 10
        | select(down, &changes) << 12
        | select(size, &[1]) << 14;
    let mut data = text_head(coding, place, true);
    data.extend(flags.to_be_bytes());
    if coding.refine && coding.template == 0 {
        data.extend(offsets(&USUAL_REFINEMENT));
    }
    data.extend(TextCoding::count(strips).to_be_bytes());
    // The segment's own tables come in the order the flags name them.
    let mut custom = custom.iter();
    let mut table = |number: usize| match number {
        0 => Rc::clone(custom.next().unwrap()),
        number => HuffmanTable::standard(number).unwrap(),
    };
    let [first, next, strip] = [first, next, strip].map(&mut table);
    let [wider, taller, across, down, size] = [wider, taller, across, down, size].map(&mut table);
    let tables = TextTables {
        integers: [strip, first, next, wider, taller, across, down],
        size,
    };
    let mut bits = BitWriter::default();
    put_code_lengths(&mut bits, lengths);
    let codes = SymbolCodes::Table(Box::new(HuffmanTable::from_lengths(lengths).unwrap()));
    let mut refinement = refinement_contexts(coding.template);
    let mut sink = Sink::Huffman {
        bits: &mut bits,
        tables: &tables,
        codes: &codes,
        refinement: &mut refinement,
    };
    put_text(&mut sink, coding, first_step, strips);
    data.extend(bits.bytes);
    data
}

/// The data of a table segment (T.88 B.2) with a line for each value of
/// `low..high`, given as the length of its prefix code, then lengths for
/// the values below, the values above, and the out-of-band value.
fn table_data(low: i32, high: i32, prefixes: &[u64], others: [u64; 3]) -> Vec<u8> {
    // Prefix lengths in 4 bits, range lengths in 1 bit, with out-of-band.
    let mut data = vec![1 | 3 << 1];
    data.extend(low.to_be_bytes());
    data.extend(high.to_be_bytes());
    let mut bits = BitWriter::default();
    for &prefix in prefixes {
        bits.put(prefix, 4);
        bits.put(0, 1);
    }
    for prefix in others {
        bits.put(prefix, 4);
    }
    data.extend(bits.bytes);
    data
}

#[test]
fn text_regions_decode_from_huffman_codes() {
    let symbols = letters();
    let globals = segment(1, 0, &[], &Dictionary::of(&plain(&symbols)).data(None).0);
    let row = |id, step, row| Placed {
        row,
        ..placed(id, step)
    };
    let strips = vec![
        (
            1,
            vec![row(0, 2, 1), row(1, 3, 0), row(2, -2, 1), row(2, 40, 0)],
        ),
        (2, vec![row(1, 5, 0), row(0, -1, 1), row(0, 9, 0)]),
        (4, vec![row(2, -300, 1), row(1, 303, 1)]),
    ];
    let coding = TextCoding {
        log_strips: 1,
        operator: 2,
        ..TextCoding::plain(&symbols)
    };
    let place = (60, 20, 0, 0, 0);
    let expected = lay_out(&coding, (60, 20), 1, &strips);
    for (name, numbers) in [
        ("first", [11, 6, 8, 14, 14, 14, 14, 1]),
        ("second", [12, 7, 9, 15, 15, 15, 15, 1]),
        ("third", [13, 6, 10, 15, 14, 15, 14, 1]),
    ] {
        let data = huffman_text_data(&coding, place, (1, &strips), numbers, &[], &[2, 1, 2]);
        let stream = page_with(60, 20, &[(6, &[1], data)]);
        let name = format!("text_huffman_{name}");
        check(&name, &stream, Some(&globals), &expected);
    }

    // Tables of the stream's own, for the first step of a strip and for
    // the step to a strip, and symbols that have no code.
    let mut many = symbols.clone();
    many.extend(std::iter::repeat_n(picture(&["#"]), 40));
    let mut globals = segment(1, 0, &[], &Dictionary::of(&plain(&many)).data(None).0);
    let firsts = table_data(-4, 4, &[3, 3, 3, 3, 3, 3, 4, 4], [5, 5, 4]);
    let steps = table_data(0, 3, &[1, 2, 3], [5, 5, 0]);
    globals.extend(segment(2, 53, &[], &firsts));
    globals.extend(segment(3, 53, &[], &steps));
    let custom = [
        Rc::new(decode_table(&firsts).unwrap()),
        Rc::new(decode_table(&steps).unwrap()),
    ];
    let mut lengths = vec![2, 2, 2];
    lengths.extend([0; 5]);
    lengths.extend([4; 4]);
    lengths.extend([0; 31]);
    let strips = vec![
        (
            1,
            vec![placed(0, 2), placed(1, 3), placed(9, 1), placed(2, 2)],
        ),
        (2, vec![placed(1, -4), placed(11, 9), placed(0, 2)]),
        (2, vec![placed(2, 3), placed(1, 3)]),
    ];
    let coding = TextCoding::plain(&many);
    let numbers = [0, 0, 8, 14, 14, 14, 14, 1];
    let data = huffman_text_data(&coding, place, (1, &strips), numbers, &custom, &lengths);
    let mut stream = page(0, 60, 20);
    stream.extend(segment(4, 6, &[1, 2, 3], &data));
    let expected = lay_out(&coding, (60, 20), 1, &strips);
    check(
        "text_huffman_own_tables",
        &stream,
        Some(&globals),
        &expected,
    );
}

#[test]
fn huffman_text_regions_refine_symbols() {
    let symbols = letters();
    let globals = segment(1, 0, &[], &Dictionary::of(&plain(&symbols)).data(None).0);
    let refined = |id: usize, step, seed| Placed {
        refined: Some((touched(&symbols[id], seed), [0; 4])),
        ..placed(id, step)
    };
    let mut bigger = blank(5, 6);
    paint(&mut bigger, &symbols[0], 1, 1, 0);
    let resized = Placed {
        refined: Some((bigger, [2, 2, 0, 0])),
        ..placed(0, 3)
    };
    let strips = vec![(
        2,
        vec![refined(0, 1, 71), placed(1, 2), refined(2, 2, 72), resized],
    )];
    for template in 0..2 {
        let coding = TextCoding {
            refine: true,
            template,
            ..TextCoding::plain(&symbols)
        };
        let numbers = [11, 6, 8, 15, 15, 15, 15, 1];
        let place = (30, 10, 0, 0, 0);
        let data = huffman_text_data(&coding, place, (1, &strips), numbers, &[], &[1, 2, 2]);
        let stream = page_with(30, 10, &[(6, &[1], data)]);
        let expected = lay_out(&coding, (30, 10), 1, &strips);
        let name = format!("text_huffman_refined_{template}");
        check(&name, &stream, Some(&globals), &expected);
    }
}

/// The data of a Huffman-coded dictionary segment whose symbols of one
/// height are stored together, as plain rows or as fax data. `wide`
/// picks the tables that allow steps of height and width below 1 and 0.
fn huffman_dictionary_data(dictionary: &Dictionary<'_>, as_fax: bool, wide: bool) -> Vec<u8> {
    let mut data = dictionary.head(true);
    if wide {
        data[1] |= 1 << 2 | 1 << 4;
    }
    let table = |number| HuffmanTable::standard(number).unwrap();
    let (heights, widths) = if wide {
        (table(5), table(3))
    } else {
        (table(4), table(2))
    };
    let sizes = table(1);
    let mut bits = BitWriter::default();
    let (mut index, mut height) = (0, 0);
    let made = dictionary.made;
    while index < made.len() {
        let class_height = made[index].image().len();
        bits.huffman(&heights, Some(class_height as i64 - height as i64));
        height = class_height;
        let mut together = blank(0, height);
        let mut width = 0;
        while index < made.len() && made[index].image().len() == height {
            let image = made[index].image();
            bits.huffman(&widths, Some(image[0].len() as i64 - width));
            width = image[0].len() as i64;
            for (row, pixels) in together.iter_mut().zip(image) {
                row.extend(pixels);
            }
            index += 1;
        }
        bits.huffman(&widths, None);
        if as_fax {
            let coded = fax(&together, false);
            bits.huffman(&sizes, Some(coded.len() as i64));
            bits.bytes(&coded);
        } else {
            bits.huffman(&sizes, Some(0));
            bits.align();
            for row in &together {
                for &pixel in row {
                    bits.put(u64::from(pixel), 1);
                }
                bits.align();
            }
        }
    }
    for run in dictionary.export_runs() {
        bits.huffman(&sizes, Some(run));
    }
    data.extend(bits.bytes);
    data
}

#[test]
fn dictionaries_decode_from_huffman_codes() {
    let symbols = letters();
    let coding = TextCoding::plain(&symbols);
    let strips = vec![(1, vec![placed(0, 1), placed(1, 2), placed(2, 2)])];
    let expected = lay_out(&coding, (20, 8), 0, &strips);
    let text = text_data(&coding, (20, 8, 0, 0, 0), 0, &strips);
    let made = plain(&symbols);
    for as_fax in [false, true] {
        let data = huffman_dictionary_data(&Dictionary::of(&made), as_fax, false);
        let mut stream = page(0, 20, 8);
        stream.extend(segment(1, 0, &[], &data));
        stream.extend(segment(2, 6, &[1], &text));
        let name = format!("dictionary_huffman_{as_fax}");
        check(&name, &stream, None, &expected);
    }
    // Heights that go down and widths that shrink, and a symbol left out.
    let shuffled = vec![symbols[2].clone(), symbols[1].clone(), symbols[0].clone()];
    let made = plain(&shuffled);
    let dictionary = Dictionary {
        export: Some(&[true, false, true]),
        ..Dictionary::of(&made)
    };
    let kept = vec![symbols[2].clone(), symbols[0].clone()];
    let coding = TextCoding::plain(&kept);
    let strips = vec![(1, vec![placed(0, 1), placed(1, 2), placed(0, 3)])];
    let mut stream = page(0, 20, 8);
    let data = huffman_dictionary_data(&dictionary, false, true);
    stream.extend(segment(1, 0, &[], &data));
    let data = text_data(&coding, (20, 8, 0, 0, 0), 0, &strips);
    stream.extend(segment(2, 6, &[1], &data));
    let expected = lay_out(&coding, (20, 8), 0, &strips);
    check("dictionary_huffman_wide", &stream, None, &expected);
}

/// The data of a Huffman-coded dictionary segment whose symbols are made
/// from symbols already known.
fn huffman_built_dictionary_data(dictionary: &Dictionary<'_>) -> Vec<u8> {
    let mut data = dictionary.head(true);
    let total = dictionary.inputs.len() + dictionary.made.len();
    let code_length = bits_for(total).max(1);
    let table = |number| HuffmanTable::standard(number).unwrap();
    let (heights, widths, sizes, shifts) = (table(4), table(2), table(1), table(15));
    let tables = TextTables {
        integers: [
            table(11),
            table(6),
            table(8),
            table(15),
            table(15),
            table(15),
            table(15),
        ],
        size: table(1),
    };
    let codes = SymbolCodes::Fixed(code_length);
    let template = dictionary.refinement_template;
    let mut refinement = refinement_contexts(template);
    let mut bits = BitWriter::default();
    let mut all: Vec<Image> = dictionary.inputs.to_vec();
    let (mut index, mut height) = (0, 0);
    let made = dictionary.made;
    while index < made.len() {
        let class_height = made[index].image().len();
        bits.huffman(&heights, Some(class_height as i64 - height as i64));
        height = class_height;
        let mut width = 0;
        while index < made.len() && made[index].image().len() == height {
            let image = made[index].image();
            bits.huffman(&widths, Some(image[0].len() as i64 - width));
            width = image[0].len() as i64;
            match &made[index] {
                Made::Plain(_) => panic!("a built dictionary has no plain symbols"),
                Made::Refined { id, shift, image } => {
                    bits.huffman(&sizes, Some(1));
                    bits.put(*id as u64, code_length);
                    bits.huffman(&shifts, Some(shift.0));
                    bits.huffman(&shifts, Some(shift.1));
                    let mut sink = Sink::Huffman {
                        bits: &mut bits,
                        tables: &tables,
                        codes: &codes,
                        refinement: &mut refinement,
                    };
                    sink.refinement(image, &all[*id], *shift, template);
                }
                Made::Built {
                    first_step, strips, ..
                } => {
                    bits.huffman(&sizes, Some(i64::from(TextCoding::count(strips))));
                    let coding = TextCoding {
                        refine: true,
                        template,
                        code_length,
                        ..TextCoding::plain(&all)
                    };
                    let mut sink = Sink::Huffman {
                        bits: &mut bits,
                        tables: &tables,
                        codes: &codes,
                        refinement: &mut refinement,
                    };
                    put_text(&mut sink, &coding, *first_step, strips);
                }
            }
            all.push(image.clone());
            index += 1;
        }
        bits.huffman(&widths, None);
    }
    for run in dictionary.export_runs() {
        bits.huffman(&sizes, Some(run));
    }
    data.extend(bits.bytes);
    data
}

/// The first two letters side by side, and how a dictionary builds them.
fn pair_of_letters(symbols: &[Image]) -> Made {
    let mut pair = blank(9, 4);
    paint(&mut pair, &symbols[0], 0, 0, 0);
    paint(&mut pair, &symbols[1], 4, 0, 0);
    Made::Built {
        image: pair,
        // The Huffman table for strip steps has no code for 0.
        first_step: 1,
        strips: vec![(1, vec![placed(0, 0), placed(1, 2)])],
    }
}

#[test]
fn huffman_dictionaries_build_symbols_from_symbols() {
    let symbols = letters();
    let bold = touched(&symbols[0], 81);
    let pair = pair_of_letters(&symbols);
    let kept = vec![bold.clone(), pair.image().clone()];
    let made = vec![
        Made::Refined {
            id: 0,
            shift: (0, 0),
            image: bold,
        },
        pair,
    ];
    for refinement_template in 0..2 {
        let dictionary = Dictionary {
            inputs: &symbols,
            made: &made,
            refinement_template,
            export: Some(&[false, false, false, true, true]),
            ..Dictionary::of(&[])
        };
        let coding = TextCoding::plain(&kept);
        let strips = vec![(1, vec![placed(0, 1), placed(1, 2)])];
        let mut stream = page(0, 20, 6);
        let first = Dictionary::of(&plain(&symbols)).data(None).0;
        stream.extend(segment(1, 0, &[], &first));
        let second = huffman_built_dictionary_data(&dictionary);
        stream.extend(segment(2, 0, &[1], &second));
        let data = text_data(&coding, (20, 6, 0, 0, 0), 0, &strips);
        stream.extend(segment(3, 6, &[2], &data));
        let name = format!("dictionary_huffman_built_{refinement_template}");
        let expected = lay_out(&coding, (20, 6), 0, &strips);
        check(&name, &stream, None, &expected);
    }
}

#[test]
fn the_standard_huffman_tables_are_prefix_codes() {
    // The share of all codes each table uses, in 512ths: every table
    // uses them all.
    for (index, lines) in STANDARD_TABLES.iter().enumerate() {
        let used: u32 = lines.iter().map(|line| 512 >> line.prefix).sum();
        assert_eq!(used, 512, "table B.{}", index + 1);
    }
    // Codes the standard prints: B.1 gives 16 the code 10 and then eight
    // bits, and B.2 gives the out-of-band value the code 111111.
    let mut bits = BitWriter::default();
    bits.huffman(&HuffmanTable::standard(1).unwrap(), Some(16));
    bits.huffman(&HuffmanTable::standard(2).unwrap(), None);
    assert_eq!(bits.bytes, [0b1000_0000, 0b0011_1111]);
    // Every value near a table's lines reads back as written.
    for number in 1..=15 {
        let table = HuffmanTable::standard(number).unwrap();
        let has = |kind: Range| table.lines.iter().any(|line| line.kind == kind);
        let low = table.lines.iter().map(|line| line.low).min().unwrap();
        let high = table.lines.iter().map(|line| line.low).max().unwrap();
        let from = if has(Range::Lower) { low - 300 } else { low };
        let to = if has(Range::Upper) {
            high + 300
        } else {
            high + 1
        };
        let values: Vec<Option<i64>> = (from..to)
            .map(Some)
            .chain(has(Range::OutOfBand).then_some(None))
            .collect();
        let mut bits = BitWriter::default();
        for &value in &values {
            bits.huffman(&table, value);
        }
        let mut reader = Bits::new(&bits.bytes);
        for &value in &values {
            assert_eq!(table.decode(&mut reader), Ok(value), "table B.{number}");
        }
    }
}

/// A page information segment with a default pixel and a height that
/// may be left open.
fn page_of(width: u32, height: Option<u32>, black: bool) -> Vec<u8> {
    let height = height.unwrap_or(u32::MAX);
    let mut data = [width.to_be_bytes(), height.to_be_bytes()].concat();
    data.extend([0; 8]);
    data.push(u8::from(black) << 2);
    // A page of unknown height is striped: here, up to 8 rows a stripe.
    data.extend(if height == u32::MAX {
        [0x80, 8]
    } else {
        [0, 0]
    });
    segment(0, 48, &[], &data)
}

#[test]
fn regions_combine_with_the_page_as_their_operators_say() {
    let first = noise(18, 10, 91);
    let second = noise(14, 12, 92);
    for black in [false, true] {
        for operator in 0..5 {
            let mut stream = page_of(24, Some(16), black);
            let data = generic_data(&first, (1, 2, operator), 0, &usual(0), false);
            stream.extend(segment(1, 38, &[], &data));
            // The second region reaches past the right and bottom edges.
            let data = generic_data(&second, (12, 6, operator), 2, &usual(2), true);
            stream.extend(segment(2, 38, &[], &data));
            let mut expected = vec![vec![u8::from(black); 24]; 16];
            paint(&mut expected, &first, 1, 2, operator);
            paint(&mut expected, &second, 12, 6, operator);
            let name = format!("page_operator_{operator}_{black}");
            check(&name, &stream, None, &expected);
        }
    }
}

#[test]
fn a_page_of_unknown_height_grows_stripe_by_stripe() {
    let first = noise(20, 8, 93);
    let second = noise(20, 5, 94);
    for black in [false, true] {
        let mut stream = page_of(20, None, black);
        let data = generic_data(&first, (0, 0, 4), 0, &usual(0), false);
        stream.extend(segment(1, 38, &[], &data));
        stream.extend(segment(2, 50, &[], &7_u32.to_be_bytes()));
        let data = generic_data(&second, (0, 8, 4), 0, &usual(0), false);
        stream.extend(segment(3, 38, &[], &data));
        // The last stripe has two rows that nothing is drawn on.
        stream.extend(segment(4, 50, &[], &14_u32.to_be_bytes()));
        stream.extend(segment(5, 49, &[], &[]));
        let mut expected = first.clone();
        expected.extend(second.clone());
        expected.extend(vec![vec![u8::from(black); 20]; 2]);
        check(&format!("page_striped_{black}"), &stream, None, &expected);
    }
}

#[test]
fn the_page_ends_at_its_end_segment_and_extras_are_passed_over() {
    let image = noise(12, 7, 95);
    let mut stream = segment(9, 52, &[], &[0, 0, 0, 1, 1, 1, 1, 1, 1]);
    stream.extend(page(0, 12, 7));
    stream.extend(segment(1, 62, &[], &[0x20, 0, 0, 0, b'h', b'i']));
    let data = generic_data(&image, (0, 0, 0), 3, &usual(3), false);
    stream.extend(segment(2, 39, &[], &data));
    let done = stream.len();
    stream.extend(segment(3, 49, &[], &[]));
    // Nothing after the end of the page is read: not a region, not a
    // second page, not bytes that are no segment at all.
    let black = generic_data(&vec![vec![1; 12]; 7], (0, 0, 0), 0, &usual(0), false);
    stream.extend(segment(4, 38, &[], &black));
    stream.extend(page(5, 300, 300));
    stream.extend([0xFF; 40]);
    check("page_end", &stream, None, &image);
    // A second page ends the first even with no end of page segment.
    let mut two_pages = stream[..done].to_vec();
    two_pages.extend(page(5, 300, 300));
    two_pages.extend(segment(6, 38, &[], &black));
    check("page_second", &two_pages, None, &image);
    // A few stray bytes after the last segment are let pass as well.
    stream.truncate(done);
    stream.extend([0x0D, 0x0A]);
    check("page_stray_bytes", &stream, None, &image);
}

/// Streams of every kind of segment, each with its dictionaries inside.
fn samples() -> Vec<Vec<u8>> {
    let symbols = letters();
    let coding = TextCoding {
        refine: true,
        log_strips: 1,
        ..TextCoding::plain(&symbols)
    };
    let refined = Placed {
        refined: Some((touched(&symbols[1], 3), [0; 4])),
        row: 1,
        ..placed(1, 2)
    };
    let strips = vec![(2, vec![placed(0, 1), refined, placed(2, 2)])];
    let place = (24, 12, 0, 0, 0);
    let dictionary = Dictionary::of(&plain(&symbols)).data(None).0;
    let mut text = page(0, 24, 12);
    text.extend(segment(1, 0, &[], &dictionary));
    text.extend(segment(2, 6, &[1], &text_data(&coding, place, 0, &strips)));

    let made = plain(&symbols);
    let mut huffman = page(0, 24, 12);
    let data = huffman_dictionary_data(&Dictionary::of(&made), true, false);
    huffman.extend(segment(1, 0, &[], &data));
    let numbers = [11, 6, 8, 15, 15, 15, 15, 1];
    let data = huffman_text_data(&coding, place, (1, &strips), numbers, &[], &[2, 1, 2]);
    huffman.extend(segment(2, 6, &[1], &data));

    let built = vec![pair_of_letters(&symbols)];
    let second = Dictionary {
        inputs: &symbols,
        made: &built,
        ..Dictionary::of(&[])
    };
    let mut aggregate = page(0, 24, 12);
    aggregate.extend(segment(1, 0, &[], &dictionary));
    aggregate.extend(segment(2, 0, &[1], &second.data(None).0));
    let data = huffman_built_dictionary_data(&second);
    aggregate.extend(segment(3, 0, &[1], &data));

    let reference = noise(16, 9, 5);
    let mut refinement = page(0, 16, 9);
    let data = generic_data(&reference, (0, 0, 0), 0, &usual(0), true);
    refinement.extend(segment(1, 36, &[], &data));
    let changed = touched(&reference, 6);
    let data = refinement_data(&changed, &reference, (0, 0, 0), 0, USUAL_REFINEMENT, true);
    refinement.extend(segment(2, 42, &[1], &data));

    let patterns = patterns(5);
    let mut halftones = page(0, 24, 15);
    for as_fax in [false, true] {
        let halftone = Halftone {
            patterns: &patterns,
            grays: grays(6, 5, 5),
            size: (24, 15),
            grid: (-300, 100, 1000, 200),
            template: 1,
            operator: 2,
            default_pixel: false,
            skips: !as_fax,
            as_fax,
        };
        let number = 1 + 2 * u32::from(as_fax);
        let data = pattern_data(&patterns, 1, as_fax);
        halftones.extend(segment(number, 16, &[], &data));
        halftones.extend(segment(number + 1, 22, &[number], &halftone.data(0, 0)));
    }

    let mut fax_region = region(15, 9, 0, 0, 0);
    fax_region.push(1);
    fax_region.extend(fax(&noise(15, 9, 8), true));
    let mut generic = page_of(15, None, false);
    generic.extend(segment(1, 38, &[], &fax_region));
    generic.extend(segment(2, 50, &[], &8_u32.to_be_bytes()));
    let data = generic_data(&noise(15, 6, 9), (0, 9, 2), 1, &usual(1), true);
    generic.extend(segment(3, 38, &[], &data));

    vec![text, huffman, aggregate, refinement, halftones, generic]
}

#[test]
fn damaged_streams_are_refused_or_decoded_without_panic() {
    // A small allowance keeps each of these thousands of decodes short.
    let work = 1 << 20;
    for (index, stream) in samples().iter().enumerate() {
        let whole = decode_with_work(stream, None, None, 1 << 20, work);
        assert!(whole.is_ok(), "sample {index}: {whole:?}");
        // Cut short anywhere. The arithmetic coder reads past the end of
        // its data as the standard says, so a cut inside coded pixels
        // may still decode; a cut inside a header may not.
        for length in 0..stream.len() {
            let _ = decode_with_work(&stream[..length], None, None, 1 << 20, work);
        }
        let cut = decode_with_work(&stream[..25], None, None, 1 << 20, work);
        assert_eq!(cut, Err(CORRUPT), "sample {index}");
        // Each byte in turn changed to other values.
        let mut damaged = stream.clone();
        for at in 0..stream.len() {
            for change in [0x01, 0x80, 0xFF] {
                damaged[at] = stream[at] ^ change;
                let _ = decode_with_work(&damaged, None, None, 1 << 20, work);
            }
            damaged[at] = stream[at];
        }
        // The stream given as its own globals, and the globals alone.
        let _ = decode_with_work(stream, Some(stream), None, 1 << 20, work);
        let _ = decode_with_work(&[], Some(stream), None, 1 << 20, work);
    }
    assert_eq!(decode_whole(&[], None, 1 << 20), Err(CORRUPT));
}

#[test]
fn sizes_past_the_limits_are_refused_at_once() {
    // A page of four thousand million pixels on each side.
    let stream = page(0, u32::MAX - 1, u32::MAX - 1);
    assert_eq!(decode_whole(&stream, None, usize::MAX), Err(TOO_LARGE));
    // A page within the pixel limit that the caller has no room for.
    let stream = page(0, 4000, 4000);
    assert_eq!(decode_whole(&stream, None, 1_999_999), Err(TOO_LARGE));
    assert!(decode_whole(&stream, None, 2_000_000).is_ok());
    // A page of unknown height that a stripe makes too high.
    let mut stream = page_of(1 << 16, None, false);
    stream.extend(segment(1, 50, &[], &(1_u32 << 13).to_be_bytes()));
    assert_eq!(decode_whole(&stream, None, usize::MAX), Err(TOO_LARGE));
    // A region far larger than its small page.
    let mut data = generic_data(&picture(&["#"]), (0, 0, 0), 0, &usual(0), false);
    data[..8].copy_from_slice(&[0x7F, 0xFF, 0xFF, 0xFF, 0x7F, 0xFF, 0xFF, 0xFF]);
    let mut stream = page(0, 8, 8);
    stream.extend(segment(1, 38, &[], &data));
    assert_eq!(decode_whole(&stream, None, 1 << 20), Err(TOO_LARGE));
    // A dictionary that says it makes more symbols than are allowed.
    let mut data = Dictionary::of(&plain(&letters())).data(None).0;
    data[14..18].copy_from_slice(&u32::MAX.to_be_bytes());
    let stream = segment(1, 0, &[], &data);
    assert_eq!(decode_whole(&stream, None, 1 << 20), Err(TOO_LARGE));
    // Patterns that would make a bitmap wider than any allowed.
    let mut data = pattern_data(&patterns(4), 0, false);
    data[3..7].copy_from_slice(&(MAX_SYMBOLS as u32).to_be_bytes());
    let stream = segment(1, 16, &[], &data);
    assert_eq!(decode_whole(&stream, None, 1 << 20), Err(TOO_LARGE));
    // A halftone grid of more cells than a bitmap may have pixels.
    let patterns = patterns(4);
    let halftone = Halftone {
        patterns: &patterns,
        grays: grays(6, 5, 4),
        size: (24, 15),
        grid: (0, 0, 4 << 8, 0),
        template: 0,
        operator: 0,
        default_pixel: false,
        skips: true,
        as_fax: false,
    };
    let mut data = halftone.data(0, 0);
    data[18..26].copy_from_slice(&[0x00, 0x10, 0x00, 0x00, 0x00, 0x10, 0x00, 0x00]);
    let mut stream = page(0, 24, 15);
    stream.extend(segment(1, 16, &[], &pattern_data(&patterns, 0, false)));
    stream.extend(segment(2, 22, &[1], &data));
    assert_eq!(decode_whole(&stream, None, 1 << 20), Err(TOO_LARGE));
    // A table with more lines than are allowed, and one whose lines
    // would not end: each line covers no more than its low value.
    let mut data = vec![0];
    data.extend(i32::MIN.to_be_bytes());
    data.extend(i32::MAX.to_be_bytes());
    data.extend(vec![0x10; MAX_TABLE_LINES]);
    let stream = segment(1, 53, &[], &data);
    assert_eq!(decode_whole(&stream, None, 1 << 20), Err(TOO_LARGE));
}

#[test]
fn work_without_end_stops_at_the_allowance() {
    let symbols = letters();
    let dictionary = Dictionary::of(&plain(&symbols)).data(None).0;
    let coding = TextCoding::plain(&symbols);
    let strips = vec![(1, vec![placed(0, 1), placed(1, 2)])];
    let mut text = text_data(&coding, (24, 12, 0, 0, 0), 0, &strips);
    // The region says it places four thousand million symbols. Its data
    // ends long before, but the arithmetic coder never runs dry.
    text[19..23].copy_from_slice(&u32::MAX.to_be_bytes());
    let mut stream = page(0, 24, 12);
    stream.extend(segment(1, 0, &[], &dictionary));
    stream.extend(segment(2, 6, &[1], &text));
    let result = decode_with_work(&stream, None, None, 1 << 20, 1 << 18);
    assert!(matches!(result, Err(TOO_LARGE | CORRUPT)), "{result:?}");

    // A dictionary of four thousand symbols, none of which its data
    // holds: height classes without end, or symbols without end.
    let mut data = dictionary.clone();
    data[14..18].copy_from_slice(&4000_u32.to_be_bytes());
    for cut in [18, 19, 22, 30] {
        let stream = segment(1, 0, &[], &data[..cut]);
        let result = decode_with_work(&stream, None, None, 1 << 20, 1 << 18);
        assert!(
            matches!(result, Err(TOO_LARGE | CORRUPT)),
            "{cut}: {result:?}"
        );
    }

    // Blank regions of the largest size, each a few bytes of data that
    // say every row repeats the one above. Four of them cost more than
    // the allowance of a real image.
    let mut data = region(1 << 14, 1 << 14, 0, 0, 0);
    data.push(0x08);
    data.extend(offsets(&usual(0)));
    let mut encoder = Encoder::new();
    let mut contexts = generic_contexts(0);
    for row in 0..1 << 14 {
        encoder.encode(&mut contexts[SAME_ROW[0]], u32::from(row == 0));
    }
    data.extend(encoder.finish());
    let mut stream = page(0, 8, 8);
    for number in 1..4 {
        stream.extend(segment(number, 38, &[], &data));
    }
    assert!(decode_whole(&stream, None, 1 << 30).is_ok());
    stream.extend(segment(4, 38, &[], &data));
    assert_eq!(decode_whole(&stream, None, 1 << 30), Err(TOO_LARGE));
}

#[test]
fn references_to_missing_later_or_unfit_segments_are_refused() {
    let symbols = letters();
    let coding = TextCoding::plain(&symbols);
    let strips = vec![(1, vec![placed(0, 1), placed(1, 2)])];
    let text = text_data(&coding, (24, 12, 0, 0, 0), 0, &strips);
    let dictionary = Dictionary::of(&plain(&symbols)).data(None).0;
    let decode = |segments: &[Vec<u8>]| {
        let mut stream = page(0, 24, 12);
        stream.extend(segments.concat());
        decode_whole(&stream, None, 1 << 20)
    };
    let good = [segment(1, 0, &[], &dictionary), segment(2, 6, &[1], &text)];
    assert!(decode(&good).is_ok());
    // A segment that is not there.
    assert_eq!(decode(&[segment(2, 6, &[1], &text)]), Err(CORRUPT));
    // A segment that comes later, and the segment itself.
    let later = [segment(1, 6, &[2], &text), segment(2, 0, &[], &dictionary)];
    assert_eq!(decode(&later), Err(CORRUPT));
    assert_eq!(decode(&[segment(3, 0, &[3], &dictionary)]), Err(CORRUPT));
    // Two dictionaries that name each other.
    let pair = [
        segment(1, 0, &[2], &dictionary),
        segment(2, 0, &[1], &dictionary),
    ];
    assert_eq!(decode(&pair), Err(CORRUPT));
    // A text region with no dictionary has no symbol to place.
    assert_eq!(decode(&[segment(1, 6, &[], &text)]), Err(CORRUPT));
    // A refinement of something that is not a region, and of a region
    // that is not its size.
    let reference = noise(16, 9, 5);
    let refinement = refinement_data(
        &reference,
        &reference,
        (0, 0, 0),
        0,
        USUAL_REFINEMENT,
        false,
    );
    let unfit = [
        segment(1, 0, &[], &dictionary),
        segment(2, 42, &[1], &refinement),
    ];
    assert_eq!(decode(&unfit), Err(CORRUPT));
    let small = generic_data(&noise(15, 9, 5), (0, 0, 0), 0, &usual(0), false);
    let unfit = [
        segment(1, 36, &[], &small),
        segment(2, 42, &[1], &refinement),
    ];
    assert_eq!(decode(&unfit), Err(CORRUPT));
    // A halftone region whose reference holds no patterns.
    let patterns = patterns(4);
    let halftone = Halftone {
        patterns: &patterns,
        grays: grays(3, 2, 4),
        size: (12, 6),
        grid: (0, 0, 4 << 8, 0),
        template: 0,
        operator: 0,
        default_pixel: false,
        skips: false,
        as_fax: false,
    };
    let unfit = [
        segment(1, 0, &[], &dictionary),
        segment(2, 22, &[1], &halftone.data(0, 0)),
    ];
    assert_eq!(decode(&unfit), Err(CORRUPT));
    // A region before any page, and a stream with no page at all.
    let region = segment(1, 38, &[], &small);
    assert_eq!(decode_whole(&region, None, 1 << 20), Err(CORRUPT));
    let alone = segment(1, 0, &[], &dictionary);
    assert_eq!(decode_whole(&alone, None, 1 << 20), Err(CORRUPT));
}

#[test]
fn what_is_not_supported_says_so() {
    let image = noise(12, 7, 95);
    let unsupported = Err(FilterError::Unsupported);
    // A segment type the standard keeps for color, and one it leaves free.
    for kind in [21, 3] {
        let mut stream = page(0, 12, 7);
        stream.extend(segment(1, kind, &[], &[0; 8]));
        assert_eq!(decode_whole(&stream, None, 1 << 20), unsupported);
    }
    // A generic region with the twelve adaptive pixels of amendment 2.
    let mut data = generic_data(&image, (0, 0, 0), 0, &usual(0), false);
    data[17] |= 0x10;
    let mut stream = page(0, 12, 7);
    stream.extend(segment(1, 38, &[], &data));
    assert_eq!(decode_whole(&stream, None, 1 << 20), unsupported);
}

#[test]
fn headers_with_many_references_and_long_fields_are_read() {
    // Segment numbers above 256 take two bytes in references, a count of
    // references above four takes four bytes with a bit for each, and a
    // page number may take four bytes.
    let symbols = letters();
    let all: Vec<Image> = symbols.iter().chain(&symbols).cloned().collect();
    let mut stream = page(0, 24, 8);
    let mut referred = Vec::new();
    for (index, symbol) in all.iter().enumerate() {
        let number = 300 + index as u32;
        let made = plain(std::slice::from_ref(symbol));
        let data = Dictionary::of(&made).data(None).0;
        stream.extend(number.to_be_bytes());
        stream.extend([0x40, 0, 0, 0, 0, 1]);
        stream.extend((data.len() as u32).to_be_bytes());
        stream.extend(data);
        referred.push(number);
    }
    let coding = TextCoding::plain(&all);
    let strips = vec![(
        1,
        vec![placed(5, 1), placed(0, 2), placed(4, 2), placed(3, 2)],
    )];
    let data = text_data(&coding, (24, 8, 0, 0, 0), 0, &strips);
    stream.extend(400_u32.to_be_bytes());
    stream.push(6);
    stream.extend((7_u32 << 29 | 6).to_be_bytes());
    stream.push(0);
    for number in referred {
        stream.extend((number as u16).to_be_bytes());
    }
    stream.push(1);
    stream.extend((data.len() as u32).to_be_bytes());
    stream.extend(data);
    let expected = lay_out(&coding, (24, 8), 0, &strips);
    check("header_long", &stream, None, &expected);
}

#[test]
fn the_page_is_fitted_to_the_size_the_image_gives() {
    let image = noise(19, 7, 97);
    let stream = generic_stream(&image, 0, &usual(0), false);
    let fitted = |width: usize, height: usize| {
        let rows = jbig2_decode(&stream, None, Some((width, height)), 1 << 20).unwrap();
        assert_eq!(rows.len(), width.div_ceil(8) * height);
        unpack(&rows, width)
    };
    assert_eq!(show(&fitted(19, 7)), show(&image));
    // Narrower and shorter: the page is cut at its right and bottom.
    let cut: Image = image[..5].iter().map(|row| row[..11].to_vec()).collect();
    assert_eq!(show(&fitted(11, 5)), show(&cut));
    // Wider and taller: the rest is white.
    let mut padded = blank(30, 9);
    paint(&mut padded, &image, 0, 0, 0);
    assert_eq!(show(&fitted(30, 9)), show(&padded));
    // A size the caller has no room for, or past the limits, is refused.
    let huge = jbig2_decode(&stream, None, Some((1 << 20, 1 << 20)), usize::MAX);
    assert_eq!(huge, Err(TOO_LARGE));
    let roomless = jbig2_decode(&stream, None, Some((4000, 4000)), 1_999_999);
    assert_eq!(roomless, Err(TOO_LARGE));
}
