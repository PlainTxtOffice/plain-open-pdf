//! `JBIG2Decode`: black and white images coded as JBIG2 (ITU-T T.88, which
//! is ISO/IEC 14492), decoded to one bit for each pixel (ISO 32000-2
//! section 7.4.7).
//!
//! A PDF stores the embedded organisation: segments one after another,
//! each a header followed by its data, with no file header. An optional
//! second stream, `/JBIG2Globals`, holds segments shared by several
//! images, which are read first.
//!
//! PDFs are untrusted, so every loop here is paid for from a work
//! allowance, every bitmap is checked against a size limit before it is
//! made, and data that ends early is refused instead of being read as
//! the one bits the arithmetic coder would otherwise supply for ever.

use super::{FaxParameters, FilterError, ccitt_decode_measured};
use std::collections::HashMap;
use std::rc::Rc;

/// Most pixels in the page, in a region, or in any other bitmap.
const MAX_BITMAP_PIXELS: u64 = 1 << 28;
/// Most work one image may take. Making a bitmap costs one unit for each
/// of its pixels, combining one bitmap into another costs one for each
/// pixel combined, and each step of a loop costs `STEP_WORK`.
const MAX_WORK: u64 = 1 << 30;
/// What one step of a loop costs: a symbol placed, a number read where
/// the count of them is not known beforehand.
const STEP_WORK: u64 = 32;
/// Most symbols and patterns kept by all the dictionaries of one image
/// together, and so also by any one of them.
const MAX_SYMBOLS: usize = 1 << 21;
/// Most lines in a Huffman table that a segment defines.
const MAX_TABLE_LINES: usize = 1 << 16;
/// Largest distance from the origin a symbol may be placed at.
const MAX_COORDINATE: i64 = 1 << 40;
/// Longest prefix code of a Huffman table.
const MAX_PREFIX_BITS: usize = 32;
/// How many bytes the arithmetic decoder may read past the end of its
/// data. Past the end it reads one bits, as the standard says, and a
/// stream that ends properly needs only a few of them; without a limit,
/// data cut short would decode for as long as its headers ask.
const MAX_BYTES_PAST_END: u32 = 16;
/// The bytes of the shortest segment header.
const SHORTEST_HEADER: usize = 11;

type Decoded<T> = Result<T, FilterError>;
const CORRUPT: FilterError = FilterError::Corrupt;
const TOO_LARGE: FilterError = FilterError::LimitExceeded;

/// Decode the JBIG2 data of an image to rows of one bit for each pixel,
/// padded to whole bytes. `globals` is the decoded `/JBIG2Globals` stream,
/// when the image has one.
///
/// `size` is the width and height the image's dictionary gives, when it
/// gives them. The rows returned are of that size, whatever the size of
/// the page the data holds: a larger page is cut at its right and bottom
/// edges, and a smaller one is filled out with white. Without this, an
/// image whose dictionary and data disagree would be read with rows of
/// the wrong length.
///
/// JBIG2 calls a pixel that is 1 black. The rows returned hold 0 for those
/// pixels, so that they are black as `DeviceGray` samples and painted by
/// an image mask without a `/Decode` array.
pub(crate) fn jbig2_decode(
    data: &[u8],
    globals: Option<&[u8]>,
    size: Option<(usize, usize)>,
    max_output: usize,
) -> Result<Vec<u8>, FilterError> {
    decode_with_work(data, globals, size, max_output, MAX_WORK)
}

/// Decode as `jbig2_decode` does, with a work allowance the caller names.
fn decode_with_work(
    data: &[u8],
    globals: Option<&[u8]>,
    size: Option<(usize, usize)>,
    max_output: usize,
    work: u64,
) -> Decoded<Vec<u8>> {
    let mut decoder = Decoder {
        kept: HashMap::new(),
        page: None,
        work: Work { left: work },
        symbols: 0,
        max_output,
        ended: false,
    };
    if let Some(globals) = globals {
        decoder.read(globals)?;
    }
    decoder.ended = false;
    decoder.read(data)?;
    let mut bitmap = decoder.page.ok_or(CORRUPT)?.bitmap;
    if let Some((width, height)) = size
        && (width, height) != (bitmap.width, bitmap.height)
    {
        let width = u32::try_from(width).map_err(|_| TOO_LARGE)?;
        let height = u32::try_from(height).map_err(|_| TOO_LARGE)?;
        if u64::from(width).div_ceil(8) * u64::from(height) > max_output as u64 {
            return Err(TOO_LARGE);
        }
        let mut fitted = Bitmap::new(width, height, &mut decoder.work)?;
        compose(
            &mut fitted,
            &bitmap,
            0,
            0,
            Operator::Replace,
            &mut decoder.work,
        )?;
        bitmap = fitted;
    }
    Ok(bitmap.data.iter().map(|byte| !byte).collect())
}

/// The work an image may still take.
struct Work {
    left: u64,
}

impl Work {
    fn spend(&mut self, amount: u64) -> Decoded<()> {
        self.left = self.left.checked_sub(amount).ok_or(TOO_LARGE)?;
        Ok(())
    }
}

/// A coordinate, refused when it is too far away to add to safely.
fn bounded(value: i64) -> Decoded<i64> {
    if (-MAX_COORDINATE..=MAX_COORDINATE).contains(&value) {
        Ok(value)
    } else {
        Err(CORRUPT)
    }
}

/// The bits needed to tell `count` things apart.
fn bits_for(count: usize) -> u32 {
    if count <= 1 {
        0
    } else {
        usize::BITS - (count - 1).leading_zeros()
    }
}

/// Whole bytes read from the head of a segment.
struct Bytes<'a> {
    data: &'a [u8],
    position: usize,
}

impl<'a> Bytes<'a> {
    fn new(data: &'a [u8]) -> Self {
        Self { data, position: 0 }
    }

    fn take(&mut self, count: usize) -> Decoded<&'a [u8]> {
        let end = self.position.checked_add(count).ok_or(CORRUPT)?;
        let taken = self.data.get(self.position..end).ok_or(CORRUPT)?;
        self.position = end;
        Ok(taken)
    }

    fn u8(&mut self) -> Decoded<u8> {
        Ok(self.take(1)?[0])
    }

    fn u16(&mut self) -> Decoded<u16> {
        let bytes = self.take(2)?;
        Ok(u16::from_be_bytes([bytes[0], bytes[1]]))
    }

    fn u32(&mut self) -> Decoded<u32> {
        let bytes = self.take(4)?;
        Ok(u32::from_be_bytes([bytes[0], bytes[1], bytes[2], bytes[3]]))
    }

    fn i32(&mut self) -> Decoded<i32> {
        Ok(self.u32()? as i32)
    }

    /// The place of an adaptive template pixel: two signed bytes.
    fn offset(&mut self) -> Decoded<(i32, i32)> {
        let bytes = self.take(2)?;
        Ok((i32::from(bytes[0] as i8), i32::from(bytes[1] as i8)))
    }

    fn rest(&self) -> &'a [u8] {
        self.data.get(self.position..).unwrap_or_default()
    }
}

/// A bitmap of one bit for each pixel, in rows padded to whole bytes,
/// with 1 for black.
#[derive(Debug, Clone)]
struct Bitmap {
    width: usize,
    height: usize,
    /// The bytes of one row.
    stride: usize,
    data: Vec<u8>,
}

impl Bitmap {
    /// A bitmap of zeros, paid for from the work allowance.
    fn new(width: u32, height: u32, work: &mut Work) -> Decoded<Self> {
        let pixels = u64::from(width) * u64::from(height);
        if pixels > MAX_BITMAP_PIXELS {
            return Err(TOO_LARGE);
        }
        work.spend(pixels + 1)?;
        let (width, height) = (width as usize, height as usize);
        let stride = width.div_ceil(8);
        Ok(Self {
            width,
            height,
            stride,
            data: vec![0; stride * height],
        })
    }

    /// The pixel at a place; places outside the bitmap hold 0.
    fn get(&self, x: i64, y: i64) -> u32 {
        if x < 0 || y < 0 || x >= self.width as i64 || y >= self.height as i64 {
            return 0;
        }
        let (x, y) = (x as usize, y as usize);
        let byte = self.data.get(y * self.stride + x / 8).copied();
        u32::from(byte.unwrap_or(0) >> (7 - x % 8) & 1)
    }

    /// Make the pixel at a place inside the bitmap 1.
    fn set(&mut self, x: usize, y: usize) {
        if let Some(byte) = self.data.get_mut(y * self.stride + x / 8) {
            *byte |= 0x80 >> (x % 8);
        }
    }
}

/// How the pixels of one bitmap are combined into another (T.88 table 3).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Operator {
    Or,
    And,
    Xor,
    Xnor,
    Replace,
}

impl Operator {
    fn from_code(code: u8) -> Decoded<Self> {
        Ok(match code {
            0 => Self::Or,
            1 => Self::And,
            2 => Self::Xor,
            3 => Self::Xnor,
            4 => Self::Replace,
            _ => return Err(CORRUPT),
        })
    }

    /// Combine bits held in the same positions of two bytes.
    fn apply(self, target: u8, source: u8) -> u8 {
        match self {
            Self::Or => target | source,
            Self::And => target & source,
            Self::Xor => target ^ source,
            Self::Xnor => !(target ^ source),
            Self::Replace => source,
        }
    }
}

/// Combine `source` into `target` with its top left corner at (`x`, `y`);
/// what falls outside `target` is dropped.
fn compose(
    target: &mut Bitmap,
    source: &Bitmap,
    x: i64,
    y: i64,
    operator: Operator,
    work: &mut Work,
) -> Decoded<()> {
    work.spend(1)?;
    let left = x.max(0);
    let top = y.max(0);
    let right = x
        .saturating_add(source.width as i64)
        .min(target.width as i64);
    let bottom = y
        .saturating_add(source.height as i64)
        .min(target.height as i64);
    if left >= right || top >= bottom {
        return Ok(());
    }
    work.spend(((right - left) * (bottom - top)) as u64)?;
    for target_y in top..bottom {
        let source_y = (target_y - y) as usize;
        let source_row = &source.data[source_y * source.stride..][..source.stride];
        let target_row = &mut target.data[target_y as usize * target.stride..][..target.stride];
        let mut from = left;
        // Where the bytes of both rows line up, whole bytes are combined.
        if x >= 0 && x % 8 == 0 {
            let whole = ((right - left) / 8) as usize;
            let start = (left / 8) as usize;
            let pairs = target_row[start..start + whole].iter_mut().zip(source_row);
            for (target_byte, &source_byte) in pairs {
                *target_byte = operator.apply(*target_byte, source_byte);
            }
            from += whole as i64 * 8;
        }
        for target_x in from..right {
            let source_x = (target_x - x) as usize;
            let source_bit = source_row[source_x / 8] >> (7 - source_x % 8) & 1;
            let mask = 0x80_u8 >> (target_x % 8);
            let byte = &mut target_row[target_x as usize / 8];
            let target_bit = u8::from(*byte & mask != 0);
            if operator.apply(target_bit, source_bit) & 1 == 1 {
                *byte |= mask;
            } else {
                *byte &= !mask;
            }
        }
    }
    Ok(())
}

/// The probability estimates of the arithmetic coder (T.88 table E.1):
/// the chance of the less probable symbol, the next row after a more
/// probable symbol, the next row after a less probable one, and whether
/// the two then change places.
const ESTIMATES: [(u32, u8, u8, bool); 47] = [
    (0x5601, 1, 1, true),
    (0x3401, 2, 6, false),
    (0x1801, 3, 9, false),
    (0x0AC1, 4, 12, false),
    (0x0521, 5, 29, false),
    (0x0221, 38, 33, false),
    (0x5601, 7, 6, true),
    (0x5401, 8, 14, false),
    (0x4801, 9, 14, false),
    (0x3801, 10, 14, false),
    (0x3001, 11, 17, false),
    (0x2401, 12, 18, false),
    (0x1C01, 13, 20, false),
    (0x1601, 29, 21, false),
    (0x5601, 15, 14, true),
    (0x5401, 16, 14, false),
    (0x5101, 17, 15, false),
    (0x4801, 18, 16, false),
    (0x3801, 19, 17, false),
    (0x3401, 20, 18, false),
    (0x3001, 21, 19, false),
    (0x2801, 22, 19, false),
    (0x2401, 23, 20, false),
    (0x2201, 24, 21, false),
    (0x1C01, 25, 22, false),
    (0x1801, 26, 23, false),
    (0x1601, 27, 24, false),
    (0x1401, 28, 25, false),
    (0x1201, 29, 26, false),
    (0x1101, 30, 27, false),
    (0x0AC1, 31, 28, false),
    (0x09C1, 32, 29, false),
    (0x08A1, 33, 30, false),
    (0x0521, 34, 31, false),
    (0x0441, 35, 32, false),
    (0x02A1, 36, 33, false),
    (0x0221, 37, 34, false),
    (0x0141, 38, 35, false),
    (0x0111, 39, 36, false),
    (0x0085, 40, 37, false),
    (0x0049, 41, 38, false),
    (0x0025, 42, 39, false),
    (0x0015, 43, 40, false),
    (0x0009, 44, 41, false),
    (0x0005, 45, 42, false),
    (0x0001, 45, 43, false),
    (0x5601, 46, 46, false),
];

/// The MQ arithmetic decoder (T.88 annex E).
///
/// Each context is one byte: the row of `ESTIMATES` it is at, shifted
/// left once, with the more probable symbol in the lowest bit.
pub(super) struct Arithmetic<'a> {
    data: &'a [u8],
    position: usize,
    /// The code register, C.
    code: u32,
    /// The interval register, A.
    interval: u32,
    /// The bits left before another byte is needed, CT.
    count: u32,
    /// How many times a byte was wanted where the data had ended, or
    /// had reached the marker that ends it.
    past_end: u32,
}

impl<'a> Arithmetic<'a> {
    pub(super) fn new(data: &'a [u8]) -> Self {
        let mut decoder = Self {
            data,
            position: 0,
            code: 0,
            interval: 0x8000,
            count: 0,
            past_end: 0,
        };
        decoder.code = decoder.byte(0) << 16;
        decoder.read_byte();
        decoder.code <<= 7;
        decoder.count -= 7;
        decoder
    }

    /// The byte at a position; past the end the data reads as 0xFF, which
    /// the decoder takes for a marker and turns into one bits.
    fn byte(&self, position: usize) -> u32 {
        u32::from(self.data.get(position).copied().unwrap_or(0xFF))
    }

    /// Bring the next byte into the code register (BYTEIN).
    fn read_byte(&mut self) {
        if self.byte(self.position) == 0xFF {
            if self.byte(self.position + 1) > 0x8F {
                self.code = self.code.wrapping_add(0xFF00);
                self.count = 8;
                self.past_end = self.past_end.saturating_add(1);
            } else {
                self.position += 1;
                self.code = self.code.wrapping_add(self.byte(self.position) << 9);
                self.count = 7;
            }
        } else {
            self.position += 1;
            self.code = self.code.wrapping_add(self.byte(self.position) << 8);
            self.count = 8;
        }
    }

    /// Refuse data that ended long before what was decoded from it.
    fn check(&self) -> Decoded<()> {
        if self.past_end > MAX_BYTES_PAST_END {
            return Err(CORRUPT);
        }
        Ok(())
    }

    /// Whether bytes were wanted well past the end of the data.
    pub(super) fn ran_out(&self) -> bool {
        self.past_end > MAX_BYTES_PAST_END
    }

    /// Decode one bit in a context (DECODE).
    pub(super) fn decode(&mut self, context: &mut u8) -> u32 {
        let row = usize::from(*context >> 1).min(ESTIMATES.len() - 1);
        let likely = u32::from(*context & 1);
        let (estimate, after_likely, after_unlikely, switch) = ESTIMATES[row];
        self.interval -= estimate;
        let take_likely = if self.code >> 16 < estimate {
            // The lower part of the interval, which belongs to the less
            // probable symbol unless it is the larger part.
            let larger = self.interval < estimate;
            self.interval = estimate;
            larger
        } else {
            self.code -= estimate << 16;
            if self.interval & 0x8000 != 0 {
                return likely;
            }
            self.interval >= estimate
        };
        let bit = if take_likely {
            *context = after_likely << 1 | likely as u8;
            likely
        } else {
            let likely_next = if switch { 1 - likely } else { likely };
            *context = after_unlikely << 1 | likely_next as u8;
            1 - likely
        };
        // Renormalize (RENORMD).
        loop {
            if self.count == 0 {
                self.read_byte();
            }
            self.interval <<= 1;
            self.code <<= 1;
            self.count -= 1;
            if self.interval & 0x8000 != 0 {
                return bit;
            }
        }
    }
}

/// Contexts for decoding one kind of integer (T.88 annex A.2).
fn integer_contexts() -> Vec<u8> {
    vec![0; 512]
}

/// Decode an integer (T.88 annex A.2); `None` is the out-of-band value.
fn decode_integer(decoder: &mut Arithmetic<'_>, contexts: &mut [u8]) -> Option<i64> {
    let mut previous = 1_usize;
    let mut bit = |decoder: &mut Arithmetic<'_>| -> i64 {
        let Some(context) = contexts.get_mut(previous) else {
            return 0;
        };
        let bit = decoder.decode(context) as usize;
        previous = if previous < 256 {
            previous << 1 | bit
        } else {
            ((previous << 1 | bit) & 511) | 256
        };
        bit as i64
    };
    let negative = bit(decoder) == 1;
    // A run of one bits says how many bits the value has and where its
    // range starts.
    let ranges = [(2, 0), (4, 4), (6, 20), (8, 84), (12, 340)];
    let mut range = (32, 4436);
    for candidate in ranges {
        if bit(decoder) == 0 {
            range = candidate;
            break;
        }
    }
    let mut value = 0;
    for _ in 0..range.0 {
        value = value << 1 | bit(decoder);
    }
    value += range.1;
    match (negative, value) {
        (false, value) => Some(value),
        (true, 0) => None,
        (true, value) => Some(-value),
    }
}

/// Decode a symbol number of `length` bits (T.88 annex A.3). The
/// contexts number two to the power of `length` plus one.
fn decode_id(decoder: &mut Arithmetic<'_>, contexts: &mut [u8], length: u32) -> usize {
    let mut previous = 1_usize;
    for _ in 0..length {
        let Some(context) = contexts.get_mut(previous) else {
            return usize::MAX;
        };
        previous = previous << 1 | decoder.decode(context) as usize;
    }
    previous - (1 << length)
}

/// Pixels of a generic region template that lie side by side in one row.
struct Run {
    /// How many rows above the pixel being decoded.
    above: usize,
    /// Where the last pixel of the run is, across from that pixel.
    last: i64,
    length: u32,
    /// The context bit of the last pixel of the run.
    shift: u32,
}

/// A generic region template (T.88 figures 3 to 6): the fixed pixels as
/// runs, the context bit of each adaptive pixel, and the context that
/// codes whether a row is the same as the one above (figures 8 to 11).
struct Template {
    runs: [Run; 3],
    adaptive_shifts: &'static [u32],
    same_row_context: usize,
}

const fn run(above: usize, last: i64, length: u32, shift: u32) -> Run {
    Run {
        above,
        last,
        length,
        shift,
    }
}

const TEMPLATES: [Template; 4] = [
    Template {
        runs: [run(2, 1, 3, 12), run(1, 2, 5, 5), run(0, -1, 4, 0)],
        adaptive_shifts: &[4, 10, 11, 15],
        same_row_context: 0x9B25,
    },
    Template {
        runs: [run(2, 2, 4, 9), run(1, 2, 5, 4), run(0, -1, 3, 0)],
        adaptive_shifts: &[3],
        same_row_context: 0x0795,
    },
    Template {
        runs: [run(2, 1, 3, 7), run(1, 1, 4, 3), run(0, -1, 2, 0)],
        adaptive_shifts: &[2],
        same_row_context: 0x00E5,
    },
    Template {
        runs: [run(1, 1, 5, 5), run(0, -1, 4, 0), run(1, -1, 0, 0)],
        adaptive_shifts: &[4],
        same_row_context: 0x0195,
    },
];

/// How a generic region is coded (T.88 6.2.2).
struct Generic<'a> {
    template: u8,
    /// Whether each row starts with a bit that says it repeats the row
    /// above (TPGDON).
    typical: bool,
    /// The places of the adaptive template pixels.
    adaptive: [(i32, i32); 4],
    /// Pixels that are not coded and stay 0.
    skip: Option<&'a Bitmap>,
}

/// Fresh contexts for a generic region template.
fn generic_contexts(template: u8) -> Vec<u8> {
    let bits = match template {
        0 => 16,
        1 => 13,
        _ => 10,
    };
    vec![0; 1 << bits]
}

/// The pixel at a place in a row; outside the row it is 0.
fn row_bit(row: &[u8], x: i64, width: usize) -> u32 {
    if x < 0 || x >= width as i64 {
        return 0;
    }
    let x = x as usize;
    u32::from(row.get(x / 8).copied().unwrap_or(0) >> (7 - x % 8) & 1)
}

/// Decode an arithmetic-coded generic region (T.88 6.2.5).
fn decode_generic(
    decoder: &mut Arithmetic<'_>,
    contexts: &mut [u8],
    width: u32,
    height: u32,
    parameters: &Generic<'_>,
    work: &mut Work,
) -> Decoded<Bitmap> {
    let template = TEMPLATES
        .get(usize::from(parameters.template))
        .ok_or(CORRUPT)?;
    if contexts.len() != generic_contexts(parameters.template).len() {
        return Err(CORRUPT);
    }
    let adaptive = &parameters.adaptive[..template.adaptive_shifts.len()];
    // An adaptive pixel must already be decoded: above, or to the left.
    if adaptive.iter().any(|&(x, y)| y > 0 || (y == 0 && x >= 0)) {
        return Err(CORRUPT);
    }
    let mut bitmap = Bitmap::new(width, height, work)?;
    let (width, stride) = (bitmap.width, bitmap.stride);
    let mut same = false;
    for y in 0..bitmap.height {
        decoder.check()?;
        if parameters.typical {
            same ^= decoder.decode(&mut contexts[template.same_row_context]) == 1;
            if same {
                if y > 0 {
                    bitmap
                        .data
                        .copy_within((y - 1) * stride..y * stride, y * stride);
                }
                continue;
            }
        }
        let (before, rest) = bitmap.data.split_at_mut(y * stride);
        let current = &mut rest[..stride];
        // The row a number of rows above this one; rows above the bitmap
        // are empty and read as zeros.
        let row_above = |above: usize| -> &[u8] {
            if above <= y {
                &before[(y - above) * stride..][..stride]
            } else {
                &[]
            }
        };
        // Each run slides along its row one pixel at a time.
        let mut windows = [0_u32; 3];
        for (window, run) in windows.iter_mut().zip(&template.runs) {
            if run.above > 0 && run.length > 0 {
                for x in 0..=run.last {
                    *window = *window << 1 | row_bit(row_above(run.above), x, width);
                }
            }
        }
        for x in 0..width {
            let skipped = parameters
                .skip
                .is_some_and(|skip| skip.get(x as i64, y as i64) == 1);
            let pixel = if skipped {
                0
            } else {
                let mut context = 0;
                for (window, run) in windows.iter().zip(&template.runs) {
                    context |= window << run.shift;
                }
                for (&(dx, dy), shift) in adaptive.iter().zip(template.adaptive_shifts) {
                    let at = x as i64 + i64::from(dx);
                    let value = if dy == 0 {
                        row_bit(current, at, width)
                    } else {
                        row_bit(row_above(dy.unsigned_abs() as usize), at, width)
                    };
                    context |= value << shift;
                }
                decoder.decode(&mut contexts[context as usize])
            };
            if pixel == 1 {
                current[x / 8] |= 0x80 >> (x % 8);
            }
            for (window, run) in windows.iter_mut().zip(&template.runs) {
                let next = if run.above == 0 {
                    pixel
                } else {
                    row_bit(row_above(run.above), x as i64 + 1 + run.last, width)
                };
                *window = (*window << 1 | next) & ((1 << run.length) - 1);
            }
        }
    }
    Ok(bitmap)
}

/// Decode a generic region coded as Group 4 fax data (T.88 6.2.6), and
/// give how many bytes it took.
fn decode_fax(data: &[u8], width: u32, height: u32, work: &mut Work) -> Decoded<(Bitmap, usize)> {
    let mut bitmap = Bitmap::new(width, height, work)?;
    if bitmap.data.is_empty() {
        return Ok((bitmap, 0));
    }
    let parameters = FaxParameters {
        k: -1,
        byte_align: false,
        columns: bitmap.width,
        rows: bitmap.height,
        end_of_block: true,
        black_is_1: true,
    };
    let (rows, used) = ccitt_decode_measured(data, parameters, bitmap.data.len())?;
    if rows.len() != bitmap.data.len() {
        return Err(CORRUPT);
    }
    bitmap.data = rows;
    Ok((bitmap, used))
}

/// How a generic refinement region is coded (T.88 6.3.2).
struct Refinement<'a> {
    template: u8,
    /// The bitmap being refined.
    reference: &'a Bitmap,
    /// Where the reference lies in the region: its pixel for the region's
    /// pixel (x, y) is at (x - `dx`, y - `dy`).
    dx: i64,
    dy: i64,
    /// Whether each row starts with a bit that says its pixels follow the
    /// reference where that is one color all around (TPGRON).
    typical: bool,
    /// The places of the two adaptive pixels: in the region, and in the
    /// reference.
    adaptive: [(i32, i32); 2],
}

/// Fresh contexts for a generic refinement region template.
fn refinement_contexts(template: u8) -> Vec<u8> {
    vec![0; if template == 0 { 1 << 13 } else { 1 << 10 }]
}

/// Decode a generic refinement region (T.88 6.3.5).
///
/// A context takes its low bits from pixels of the region and the rest
/// from the reference (figures 12 and 13). The context that codes the
/// start of a row is the one in which only the reference pixel under the
/// pixel being decoded is 1 (figures 14 and 15).
fn decode_refinement(
    decoder: &mut Arithmetic<'_>,
    contexts: &mut [u8],
    width: u32,
    height: u32,
    parameters: &Refinement<'_>,
    work: &mut Work,
) -> Decoded<Bitmap> {
    let detailed = parameters.template == 0;
    if contexts.len() != refinement_contexts(parameters.template).len() {
        return Err(CORRUPT);
    }
    let reference = parameters.reference;
    let [region_adaptive, reference_adaptive] = parameters
        .adaptive
        .map(|(x, y)| (i64::from(x), i64::from(y)));
    let row_context = if detailed { 1 << 8 } else { 1 << 7 };
    let mut bitmap = Bitmap::new(width, height, work)?;
    let mut typical = false;
    for y in 0..bitmap.height as i64 {
        decoder.check()?;
        if parameters.typical {
            typical ^= decoder.decode(&mut contexts[row_context]) == 1;
        }
        for x in 0..bitmap.width as i64 {
            let (rx, ry) = (x - parameters.dx, y - parameters.dy);
            if typical {
                // Where the reference is one color all around, the pixel
                // takes that color and is not coded.
                let middle = reference.get(rx, ry);
                let uniform =
                    (-1..=1).all(|dy| (-1..=1).all(|dx| reference.get(rx + dx, ry + dy) == middle));
                if uniform {
                    if middle == 1 {
                        bitmap.set(x as usize, y as usize);
                    }
                    continue;
                }
            }
            let mut context =
                bitmap.get(x - 1, y) | bitmap.get(x + 1, y - 1) << 1 | bitmap.get(x, y - 1) << 2;
            if detailed {
                context |= bitmap.get(x + region_adaptive.0, y + region_adaptive.1) << 3
                    | reference.get(rx + 1, ry + 1) << 4
                    | reference.get(rx, ry + 1) << 5
                    | reference.get(rx - 1, ry + 1) << 6
                    | reference.get(rx + 1, ry) << 7
                    | reference.get(rx, ry) << 8
                    | reference.get(rx - 1, ry) << 9
                    | reference.get(rx + 1, ry - 1) << 10
                    | reference.get(rx, ry - 1) << 11
                    | reference.get(rx + reference_adaptive.0, ry + reference_adaptive.1) << 12;
            } else {
                context |= bitmap.get(x - 1, y - 1) << 3
                    | reference.get(rx + 1, ry + 1) << 4
                    | reference.get(rx, ry + 1) << 5
                    | reference.get(rx + 1, ry) << 6
                    | reference.get(rx, ry) << 7
                    | reference.get(rx - 1, ry) << 8
                    | reference.get(rx, ry - 1) << 9;
            }
            if decoder.decode(&mut contexts[context as usize]) == 1 {
                bitmap.set(x as usize, y as usize);
            }
        }
    }
    Ok(bitmap)
}

/// Bits read from Huffman-coded data, most significant first. Reading
/// past the end is an error, which bounds every loop that reads.
struct Bits<'a> {
    data: &'a [u8],
    /// The position of the next bit.
    position: usize,
}

impl<'a> Bits<'a> {
    fn new(data: &'a [u8]) -> Self {
        Self { data, position: 0 }
    }

    fn bit(&mut self) -> Decoded<u64> {
        let byte = self.data.get(self.position / 8).ok_or(CORRUPT)?;
        let bit = byte >> (7 - self.position % 8) & 1;
        self.position += 1;
        Ok(u64::from(bit))
    }

    /// The next `count` bits as a number; `count` is at most 32.
    fn read(&mut self, count: u32) -> Decoded<u64> {
        let mut value = 0;
        for _ in 0..count {
            value = value << 1 | self.bit()?;
        }
        Ok(value)
    }

    /// Move to the start of the next whole byte.
    fn align(&mut self) {
        self.position = self.position.div_ceil(8) * 8;
    }

    /// Take whole bytes, starting at the next whole byte.
    fn bytes(&mut self, count: usize) -> Decoded<&'a [u8]> {
        self.align();
        let start = self.position / 8;
        let end = start.checked_add(count).ok_or(CORRUPT)?;
        let taken = self.data.get(start..end).ok_or(CORRUPT)?;
        self.position = end * 8;
        Ok(taken)
    }
}

/// What the bits after a prefix code stand for (T.88 B.1).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Range {
    /// A value counted up from the line's lowest.
    Normal,
    /// A value counted down from the line's highest, over 32 bits.
    Lower,
    /// A value counted up from the line's lowest, over 32 bits.
    Upper,
    /// The out-of-band value.
    OutOfBand,
}

/// One line of a Huffman table: the length of its prefix code, the bits
/// that follow the code, and the value they count from.
#[derive(Debug, Clone, Copy)]
struct Line {
    prefix: u32,
    range: u32,
    low: i64,
    kind: Range,
}

const fn line(prefix: u32, range: u32, low: i64) -> Line {
    Line {
        prefix,
        range,
        low,
        kind: Range::Normal,
    }
}

const fn lower(prefix: u32, low: i64) -> Line {
    Line {
        prefix,
        range: 32,
        low,
        kind: Range::Lower,
    }
}

const fn upper(prefix: u32, low: i64) -> Line {
    Line {
        prefix,
        range: 32,
        low,
        kind: Range::Upper,
    }
}

const fn out_of_band(prefix: u32) -> Line {
    Line {
        prefix,
        range: 0,
        low: 0,
        kind: Range::OutOfBand,
    }
}

/// The standard Huffman tables B.1 to B.15 (T.88 annex B.5).
const STANDARD_TABLES: [&[Line]; 15] = [
    &[
        line(1, 4, 0),
        line(2, 8, 16),
        line(3, 16, 272),
        upper(3, 65808),
    ],
    &[
        line(1, 0, 0),
        line(2, 0, 1),
        line(3, 0, 2),
        line(4, 3, 3),
        line(5, 6, 11),
        upper(6, 75),
        out_of_band(6),
    ],
    &[
        line(8, 8, -256),
        line(1, 0, 0),
        line(2, 0, 1),
        line(3, 0, 2),
        line(4, 3, 3),
        line(5, 6, 11),
        lower(8, -257),
        upper(7, 75),
        out_of_band(6),
    ],
    &[
        line(1, 0, 1),
        line(2, 0, 2),
        line(3, 0, 3),
        line(4, 3, 4),
        line(5, 6, 12),
        upper(5, 76),
    ],
    &[
        line(7, 8, -255),
        line(1, 0, 1),
        line(2, 0, 2),
        line(3, 0, 3),
        line(4, 3, 4),
        line(5, 6, 12),
        lower(7, -256),
        upper(6, 76),
    ],
    &[
        line(5, 10, -2048),
        line(4, 9, -1024),
        line(4, 8, -512),
        line(4, 7, -256),
        line(5, 6, -128),
        line(5, 5, -64),
        line(4, 5, -32),
        line(2, 7, 0),
        line(3, 7, 128),
        line(3, 8, 256),
        line(4, 9, 512),
        line(4, 10, 1024),
        lower(6, -2049),
        upper(6, 2048),
    ],
    &[
        line(4, 9, -1024),
        line(3, 8, -512),
        line(4, 7, -256),
        line(5, 6, -128),
        line(5, 5, -64),
        line(4, 5, -32),
        line(4, 5, 0),
        line(5, 5, 32),
        line(5, 6, 64),
        line(4, 7, 128),
        line(3, 8, 256),
        line(3, 9, 512),
        line(3, 10, 1024),
        lower(5, -1025),
        upper(5, 2048),
    ],
    &[
        line(8, 3, -15),
        line(9, 1, -7),
        line(8, 1, -5),
        line(9, 0, -3),
        line(7, 0, -2),
        line(4, 0, -1),
        line(2, 1, 0),
        line(5, 0, 2),
        line(6, 0, 3),
        line(3, 4, 4),
        line(6, 1, 20),
        line(4, 4, 22),
        line(4, 5, 38),
        line(5, 6, 70),
        line(5, 7, 134),
        line(6, 7, 262),
        line(7, 8, 390),
        line(6, 10, 646),
        lower(9, -16),
        upper(9, 1670),
        out_of_band(2),
    ],
    &[
        line(8, 4, -31),
        line(9, 2, -15),
        line(8, 2, -11),
        line(9, 1, -7),
        line(7, 1, -5),
        line(4, 1, -3),
        // In this table the out-of-band value has the first of the
        // two-bit codes, so its line comes before the other's.
        out_of_band(2),
        line(2, 2, -1),
        line(5, 1, 3),
        line(6, 1, 5),
        line(3, 5, 7),
        line(6, 2, 39),
        line(4, 5, 43),
        line(4, 6, 75),
        line(5, 7, 139),
        line(5, 8, 267),
        line(6, 8, 523),
        line(7, 9, 779),
        line(6, 11, 1291),
        lower(9, -32),
        upper(9, 3339),
    ],
    &[
        line(7, 4, -21),
        line(8, 0, -5),
        line(7, 0, -4),
        line(5, 0, -3),
        line(2, 2, -2),
        line(5, 0, 2),
        line(6, 0, 3),
        line(7, 0, 4),
        line(8, 0, 5),
        line(2, 6, 6),
        line(5, 5, 70),
        line(6, 5, 102),
        line(6, 6, 134),
        line(6, 7, 198),
        line(6, 8, 326),
        line(6, 9, 582),
        line(6, 10, 1094),
        line(7, 11, 2118),
        lower(8, -22),
        upper(8, 4166),
        out_of_band(2),
    ],
    &[
        line(1, 0, 1),
        line(2, 1, 2),
        line(4, 0, 4),
        line(4, 1, 5),
        line(5, 1, 7),
        line(5, 2, 9),
        line(6, 2, 13),
        line(7, 2, 17),
        line(7, 3, 21),
        line(7, 4, 29),
        line(7, 5, 45),
        line(7, 6, 77),
        upper(7, 141),
    ],
    &[
        line(1, 0, 1),
        line(2, 0, 2),
        line(3, 1, 3),
        line(5, 0, 5),
        line(5, 1, 6),
        line(6, 1, 8),
        line(7, 0, 10),
        line(7, 1, 11),
        line(7, 2, 13),
        line(7, 3, 17),
        line(7, 4, 25),
        line(8, 5, 41),
        upper(8, 73),
    ],
    &[
        line(1, 0, 1),
        line(3, 0, 2),
        line(4, 0, 3),
        line(5, 0, 4),
        line(4, 1, 5),
        line(3, 3, 7),
        line(6, 1, 15),
        line(6, 2, 17),
        line(6, 3, 21),
        line(6, 4, 29),
        line(6, 5, 45),
        line(7, 6, 77),
        upper(7, 141),
    ],
    &[
        line(3, 0, -2),
        line(3, 0, -1),
        line(1, 0, 0),
        line(3, 0, 1),
        line(3, 0, 2),
    ],
    &[
        line(7, 4, -24),
        line(6, 2, -8),
        line(5, 1, -4),
        line(4, 0, -2),
        line(3, 0, -1),
        line(1, 0, 0),
        line(3, 0, 1),
        line(4, 0, 2),
        line(5, 1, 3),
        line(6, 2, 5),
        line(7, 4, 9),
        lower(7, -25),
        upper(7, 25),
    ],
];

/// A Huffman table with its prefix codes assigned (T.88 B.3): codes of
/// one length are consecutive numbers, given out in the order of the
/// table's lines, and each length starts where the shorter codes end.
#[derive(Debug)]
struct HuffmanTable {
    /// The lines that have a code, ordered by the length of their code.
    lines: Vec<Line>,
    /// For each code length: its first code, how many codes it has, and
    /// the index in `lines` of the first.
    lengths: [(u64, usize, usize); MAX_PREFIX_BITS + 1],
}

impl HuffmanTable {
    fn new(lines: &[Line]) -> Decoded<Self> {
        if lines
            .iter()
            .any(|line| line.prefix as usize > MAX_PREFIX_BITS)
        {
            return Err(CORRUPT);
        }
        let mut ordered: Vec<Line> = lines
            .iter()
            .filter(|line| line.prefix > 0)
            .copied()
            .collect();
        ordered.sort_by_key(|line| line.prefix);
        let mut lengths = [(0, 0, 0); MAX_PREFIX_BITS + 1];
        for line in &ordered {
            lengths[line.prefix as usize].1 += 1;
        }
        let mut code = 0_u64;
        let mut index = 0;
        for length in 1..=MAX_PREFIX_BITS {
            code = (code + lengths[length - 1].1 as u64) << 1;
            lengths[length].0 = code;
            lengths[length].2 = index;
            index += lengths[length].1;
        }
        Ok(Self {
            lines: ordered,
            lengths,
        })
    }

    /// One of the standard tables, B.1 to B.15, by its number.
    fn standard(number: usize) -> Decoded<Rc<Self>> {
        let lines = STANDARD_TABLES.get(number.wrapping_sub(1)).ok_or(CORRUPT)?;
        Ok(Rc::new(Self::new(lines)?))
    }

    /// A table in which each value from 0 up has a code of a given
    /// length; values with length 0 have no code.
    fn from_lengths(lengths: &[u32]) -> Decoded<Self> {
        let lines: Vec<Line> = lengths
            .iter()
            .enumerate()
            .map(|(value, &length)| line(length, 0, value as i64))
            .collect();
        Self::new(&lines)
    }

    /// Read one value; `None` is the out-of-band value.
    fn decode(&self, bits: &mut Bits<'_>) -> Decoded<Option<i64>> {
        let mut code = 0;
        for length in 1..=MAX_PREFIX_BITS {
            code = code << 1 | bits.bit()?;
            let (first, count, index) = self.lengths[length];
            if code < first || code - first >= count as u64 {
                continue;
            }
            let line = self
                .lines
                .get(index + (code - first) as usize)
                .ok_or(CORRUPT)?;
            let offset = bits.read(line.range)? as i64;
            return Ok(match line.kind {
                Range::Normal | Range::Upper => Some(line.low + offset),
                Range::Lower => Some(line.low - offset),
                Range::OutOfBand => None,
            });
        }
        Err(CORRUPT)
    }
}

/// Read a Huffman table that a segment defines (T.88 B.2).
fn decode_table(data: &[u8]) -> Decoded<HuffmanTable> {
    let mut input = Bytes::new(data);
    let flags = input.u8()?;
    let prefix_bits = u32::from(flags >> 1 & 7) + 1;
    let range_bits = u32::from(flags >> 4 & 7) + 1;
    let low = i64::from(input.i32()?);
    let high = i64::from(input.i32()?);
    let mut bits = Bits::new(input.rest());
    let mut lines = Vec::new();
    let mut current = low;
    while current < high {
        if lines.len() >= MAX_TABLE_LINES {
            return Err(TOO_LARGE);
        }
        let prefix = bits.read(prefix_bits)? as u32;
        let range = bits.read(range_bits)? as u32;
        if range > 32 {
            return Err(CORRUPT);
        }
        lines.push(line(prefix, range, current));
        current += 1 << range;
    }
    lines.push(lower(bits.read(prefix_bits)? as u32, low - 1));
    lines.push(upper(bits.read(prefix_bits)? as u32, high));
    if flags & 1 != 0 {
        lines.push(out_of_band(bits.read(prefix_bits)? as u32));
    }
    HuffmanTable::new(&lines)
}

/// Pick a Huffman table from a selection field: `choices` gives the
/// standard table for each value of the field, 0 where the value means
/// the next table the segment refers to, and anything else where the
/// value is not allowed.
fn choose_table(
    selection: u16,
    choices: &[usize],
    custom: &mut std::slice::Iter<'_, Rc<HuffmanTable>>,
) -> Decoded<Rc<HuffmanTable>> {
    match choices.get(usize::from(selection)) {
        Some(0) => custom.next().cloned().ok_or(CORRUPT),
        Some(&number) => HuffmanTable::standard(number),
        None => Err(CORRUPT),
    }
}

/// A selection value that is not allowed, for `choose_table`.
const NO_TABLE: usize = usize::MAX;

/// The integers of a text region, each with its own contexts or table.
#[derive(Clone, Copy)]
enum Field {
    /// The step down to a strip (DT).
    StripStep,
    /// The step across to the first symbol of a strip (DFS).
    FirstStep,
    /// The step across to the next symbol (IDS).
    NextStep,
    /// How much wider a refined symbol is (RDW).
    WidthChange,
    /// How much taller a refined symbol is (RDH).
    HeightChange,
    /// How far across a refined symbol is moved (RDX).
    ShiftAcross,
    /// How far down a refined symbol is moved (RDY).
    ShiftDown,
}

/// The arithmetic coding contexts of a text region (T.88 6.4).
struct TextContexts {
    /// Contexts for each `Field`.
    integers: [Vec<u8>; 7],
    /// For the row of a symbol within its strip (IAIT).
    row: Vec<u8>,
    /// For whether a symbol is refined (IARI).
    refined: Vec<u8>,
    /// For symbol numbers (IAID).
    id: Vec<u8>,
    /// For the pixels of refined symbols.
    refinement: Vec<u8>,
}

impl TextContexts {
    fn new(code_length: u32, refinement: Vec<u8>) -> Self {
        Self {
            integers: std::array::from_fn(|_| integer_contexts()),
            row: integer_contexts(),
            refined: integer_contexts(),
            id: vec![0; 1 << (code_length + 1)],
            refinement,
        }
    }
}

/// The Huffman tables of a text region.
struct TextTables {
    /// A table for each `Field`.
    integers: [Rc<HuffmanTable>; 7],
    /// For the byte count of a refined symbol's data.
    size: Rc<HuffmanTable>,
}

/// How a Huffman-coded text region codes its symbol numbers.
enum SymbolCodes {
    /// Every number in the same count of bits.
    Fixed(u32),
    /// A prefix code for each symbol.
    Table(Box<HuffmanTable>),
}

/// Where the values of a text region are read from.
enum Source<'a, 'd> {
    Arithmetic {
        decoder: &'a mut Arithmetic<'d>,
        contexts: &'a mut TextContexts,
    },
    Huffman {
        bits: &'a mut Bits<'d>,
        tables: &'a TextTables,
        codes: &'a SymbolCodes,
        /// Contexts for the pixels of refined symbols, which are
        /// arithmetic coded even here.
        refinement: &'a mut Vec<u8>,
    },
}

impl Source<'_, '_> {
    /// Refuse arithmetic-coded data that has long since ended.
    fn check(&self) -> Decoded<()> {
        match self {
            Self::Arithmetic { decoder, .. } => decoder.check(),
            Self::Huffman { .. } => Ok(()),
        }
    }

    /// Read an integer that must not be the out-of-band value.
    fn integer(&mut self, field: Field) -> Decoded<i64> {
        self.optional(field)?.ok_or(CORRUPT)
    }

    fn optional(&mut self, field: Field) -> Decoded<Option<i64>> {
        match self {
            Self::Arithmetic { decoder, contexts } => Ok(decode_integer(
                decoder,
                &mut contexts.integers[field as usize],
            )),
            Self::Huffman { bits, tables, .. } => tables.integers[field as usize].decode(bits),
        }
    }

    /// The row of a symbol within its strip of two to the power of
    /// `log_strips` rows.
    fn row(&mut self, log_strips: u32) -> Decoded<i64> {
        match self {
            Self::Arithmetic { decoder, contexts } => {
                decode_integer(decoder, &mut contexts.row).ok_or(CORRUPT)
            }
            Self::Huffman { bits, .. } => Ok(bits.read(log_strips)? as i64),
        }
    }

    fn symbol(&mut self, code_length: u32) -> Decoded<usize> {
        match self {
            Self::Arithmetic { decoder, contexts } => {
                Ok(decode_id(decoder, &mut contexts.id, code_length))
            }
            Self::Huffman { bits, codes, .. } => match codes {
                SymbolCodes::Fixed(length) => Ok(bits.read(*length)? as usize),
                SymbolCodes::Table(table) => {
                    let value = table.decode(bits)?.ok_or(CORRUPT)?;
                    usize::try_from(value).map_err(|_| CORRUPT)
                }
            },
        }
    }

    /// Whether the next symbol is refined.
    fn is_refined(&mut self) -> Decoded<bool> {
        match self {
            Self::Arithmetic { decoder, contexts } => {
                Ok(decode_integer(decoder, &mut contexts.refined) == Some(1))
            }
            Self::Huffman { bits, .. } => Ok(bits.bit()? == 1),
        }
    }

    /// Read a symbol as a refinement of one from the dictionary (T.88
    /// 6.4.11).
    fn refine(&mut self, symbol: &Bitmap, text: &Text<'_>, work: &mut Work) -> Decoded<Bitmap> {
        let width_change = self.integer(Field::WidthChange)?;
        let height_change = self.integer(Field::HeightChange)?;
        let across = self.integer(Field::ShiftAcross)?;
        let down = self.integer(Field::ShiftDown)?;
        let size =
            |size: usize, change: i64| u32::try_from(size as i64 + change).map_err(|_| CORRUPT);
        let width = size(symbol.width, width_change)?;
        let height = size(symbol.height, height_change)?;
        let parameters = Refinement {
            template: text.refinement_template,
            reference: symbol,
            dx: width_change.div_euclid(2) + across,
            dy: height_change.div_euclid(2) + down,
            typical: false,
            adaptive: text.refinement_adaptive,
        };
        match self {
            Self::Arithmetic { decoder, contexts } => decode_refinement(
                decoder,
                &mut contexts.refinement,
                width,
                height,
                &parameters,
                work,
            ),
            Self::Huffman {
                bits,
                tables,
                refinement,
                ..
            } => {
                // The pixels are in whole bytes of their own.
                let length = tables.size.decode(bits)?.ok_or(CORRUPT)?;
                let coded = bits.bytes(usize::try_from(length).map_err(|_| CORRUPT)?)?;
                let mut decoder = Arithmetic::new(coded);
                decode_refinement(&mut decoder, refinement, width, height, &parameters, work)
            }
        }
    }
}

/// How a text region is coded (T.88 6.4.2).
struct Text<'a> {
    symbols: &'a [Rc<Bitmap>],
    /// How many symbols the region places.
    instances: u32,
    /// Whether symbols may be refined as they are placed.
    refine: bool,
    /// Strips are two to this power rows high.
    log_strips: u32,
    /// The corner of a symbol that its place names: bit 1 is set for a
    /// right corner, and bit 0 for a top one.
    corner: u8,
    /// Whether strips run down the region instead of across it.
    transposed: bool,
    operator: Operator,
    default_pixel: bool,
    /// Added to every step from one symbol to the next (SBDSOFFSET).
    offset: i64,
    refinement_template: u8,
    refinement_adaptive: [(i32, i32); 2],
    /// The bits of a symbol number.
    code_length: u32,
}

/// Decode a text region: symbols placed in strips (T.88 6.4.5).
fn decode_text(
    source: &mut Source<'_, '_>,
    text: &Text<'_>,
    width: u32,
    height: u32,
    work: &mut Work,
) -> Decoded<Bitmap> {
    let mut region = Bitmap::new(width, height, work)?;
    if text.default_pixel {
        region.data.fill(0xFF);
    }
    let strips = 1_i64 << text.log_strips;
    let (right, top) = (text.corner & 2 != 0, text.corner & 1 != 0);
    let mut strip = -(source.integer(Field::StripStep)? * strips);
    let mut first = 0;
    let mut placed = 0;
    while placed < text.instances {
        strip = bounded(strip + source.integer(Field::StripStep)? * strips)?;
        first = bounded(first + source.integer(Field::FirstStep)?)?;
        // `along` runs across the region, or down it when transposed.
        let mut along = first;
        loop {
            work.spend(STEP_WORK)?;
            source.check()?;
            let row = if text.log_strips == 0 {
                0
            } else {
                source.row(text.log_strips)?
            };
            let id = source.symbol(text.code_length)?;
            let symbol = text.symbols.get(id).ok_or(CORRUPT)?;
            let refined;
            let bitmap: &Bitmap = if text.refine && source.is_refined()? {
                refined = source.refine(symbol, text, work)?;
                &refined
            } else {
                symbol
            };
            let (symbol_width, symbol_height) = (bitmap.width as i64, bitmap.height as i64);
            if !text.transposed && right {
                along += symbol_width - 1;
            } else if text.transposed && !top {
                along += symbol_height - 1;
            }
            let across = bounded(strip + row)?;
            let (x, y) = if text.transposed {
                (across, along)
            } else {
                (along, across)
            };
            let x = if right { x - symbol_width + 1 } else { x };
            let y = if top { y } else { y - symbol_height + 1 };
            compose(&mut region, bitmap, x, y, text.operator, work)?;
            if !text.transposed && !right {
                along += symbol_width - 1;
            } else if text.transposed && top {
                along += symbol_height - 1;
            }
            placed += 1;
            // An out-of-band step ends the strip. One follows the last
            // symbol too; a step read there instead is ignored.
            match source.optional(Field::NextStep)? {
                Some(step) if placed < text.instances => {
                    along = bounded(along + step + text.offset)?;
                }
                _ => break,
            }
        }
    }
    Ok(region)
}

/// Read the prefix codes of the symbols of a Huffman-coded text region
/// (T.88 7.4.3.1.7): code lengths, themselves coded with run lengths.
fn decode_symbol_codes(bits: &mut Bits<'_>, symbols: usize) -> Decoded<HuffmanTable> {
    let mut run_lengths = [0; 35];
    for length in &mut run_lengths {
        *length = bits.read(4)? as u32;
    }
    let run_codes = HuffmanTable::from_lengths(&run_lengths)?;
    let mut lengths: Vec<u32> = Vec::new();
    while lengths.len() < symbols {
        let code = run_codes.decode(bits)?.ok_or(CORRUPT)?;
        let (length, repeats) = match code {
            0..=31 => (code as u32, 1),
            32 => (*lengths.last().ok_or(CORRUPT)?, 3 + bits.read(2)? as usize),
            33 => (0, 3 + bits.read(3)? as usize),
            _ => (0, 11 + bits.read(7)? as usize),
        };
        if repeats > symbols - lengths.len() {
            return Err(CORRUPT);
        }
        lengths.extend(std::iter::repeat_n(length, repeats));
    }
    bits.align();
    HuffmanTable::from_lengths(&lengths)
}

/// Decode the data of a text region segment after its region information
/// (T.88 7.4.3).
fn decode_text_segment(
    data: &[u8],
    width: u32,
    height: u32,
    symbols: &[Rc<Bitmap>],
    tables: &[Rc<HuffmanTable>],
    work: &mut Work,
) -> Decoded<Bitmap> {
    let mut input = Bytes::new(data);
    let flags = input.u16()?;
    let huffman = flags & 1 != 0;
    let refine = flags & 2 != 0;
    let refinement_template = (flags >> 15) as u8;
    let offset = i64::from(flags >> 10 & 31);
    let huffman_flags = if huffman { input.u16()? } else { 0 };
    let mut refinement_adaptive = [(0, 0); 2];
    if refine && refinement_template == 0 {
        for place in &mut refinement_adaptive {
            *place = input.offset()?;
        }
    }
    let mut text = Text {
        symbols,
        instances: input.u32()?,
        refine,
        log_strips: u32::from(flags >> 2 & 3),
        // The field counts bottom left, top left, bottom right, top right.
        corner: (flags >> 4 & 3) as u8,
        transposed: flags & 0x40 != 0,
        operator: Operator::from_code((flags >> 7 & 3) as u8)?,
        default_pixel: flags & 0x200 != 0,
        offset: if offset > 15 { offset - 32 } else { offset },
        refinement_template,
        refinement_adaptive,
        code_length: bits_for(symbols.len()),
    };
    let mut refinement = refinement_contexts(refinement_template);
    if !huffman {
        let mut decoder = Arithmetic::new(input.rest());
        let mut contexts = TextContexts::new(text.code_length, refinement);
        let mut source = Source::Arithmetic {
            decoder: &mut decoder,
            contexts: &mut contexts,
        };
        return decode_text(&mut source, &text, width, height, work);
    }
    let mut custom = tables.iter();
    let mut choose = |shift: u32, choices: &[usize]| {
        choose_table(huffman_flags >> shift & 3, choices, &mut custom)
    };
    // The segment's own tables are referred to in the order of these
    // fields (T.88 7.4.3.1.6).
    let first_step = choose(0, &[6, 7, NO_TABLE, 0])?;
    let next_step = choose(2, &[8, 9, 10, 0])?;
    let strip_step = choose(4, &[11, 12, 13, 0])?;
    let changes = [14, 15, NO_TABLE, 0];
    let tables = TextTables {
        // In the order of `Field`.
        integers: [
            strip_step,
            first_step,
            next_step,
            choose(6, &changes)?,
            choose(8, &changes)?,
            choose(10, &changes)?,
            choose(12, &changes)?,
        ],
        size: choose_table(huffman_flags >> 14 & 1, &[1, 0], &mut custom)?,
    };
    let mut bits = Bits::new(input.rest());
    let codes = SymbolCodes::Table(Box::new(decode_symbol_codes(&mut bits, symbols.len())?));
    text.code_length = 0;
    let mut source = Source::Huffman {
        bits: &mut bits,
        tables: &tables,
        codes: &codes,
        refinement: &mut refinement,
    };
    decode_text(&mut source, &text, width, height, work)
}

/// The symbols a dictionary gives to the segments that refer to it, and
/// the pixel contexts it leaves for a later dictionary; those are empty
/// when it does not keep them.
struct Symbols {
    exported: Vec<Rc<Bitmap>>,
    generic: Vec<u8>,
    refinement: Vec<u8>,
}

/// Where the values of a symbol dictionary are read from.
enum Coder<'d> {
    Arithmetic(Arithmetic<'d>),
    Huffman(Bits<'d>),
}

impl Coder<'_> {
    /// Refuse arithmetic-coded data that has long since ended.
    fn check(&self) -> Decoded<()> {
        match self {
            Self::Arithmetic(decoder) => decoder.check(),
            Self::Huffman(_) => Ok(()),
        }
    }

    /// Read an integer with the contexts or the table for its kind.
    fn integer(&mut self, contexts: &mut [u8], table: &HuffmanTable) -> Decoded<Option<i64>> {
        match self {
            Self::Arithmetic(decoder) => Ok(decode_integer(decoder, contexts)),
            Self::Huffman(bits) => table.decode(bits),
        }
    }
}

/// Decode the data of a symbol dictionary segment (T.88 6.5 and 7.4.2).
///
/// `inputs` are the symbols of the dictionaries it refers to, `tables`
/// the Huffman tables it refers to, and `earlier` the last dictionary it
/// refers to, whose pixel contexts it may carry on from.
fn decode_symbols(
    data: &[u8],
    inputs: Vec<Rc<Bitmap>>,
    tables: &[Rc<HuffmanTable>],
    earlier: Option<&Symbols>,
    work: &mut Work,
) -> Decoded<Symbols> {
    let mut input = Bytes::new(data);
    let flags = input.u16()?;
    let huffman = flags & 1 != 0;
    let aggregate = flags & 2 != 0;
    let template = (flags >> 10 & 3) as u8;
    let refinement_template = (flags >> 12 & 1) as u8;
    let mut generic = Generic {
        template,
        typical: false,
        adaptive: [(0, 0); 4],
        skip: None,
    };
    if !huffman {
        let count = if template == 0 { 4 } else { 1 };
        for place in generic.adaptive.iter_mut().take(count) {
            *place = input.offset()?;
        }
    }
    let mut refinement_adaptive = [(0, 0); 2];
    if aggregate && refinement_template == 0 {
        for place in &mut refinement_adaptive {
            *place = input.offset()?;
        }
    }
    let exported_count = input.u32()? as usize;
    let new_count = input.u32()? as usize;
    let total = inputs
        .len()
        .checked_add(new_count)
        .filter(|&total| total <= MAX_SYMBOLS)
        .ok_or(TOO_LARGE)?;
    if exported_count > total {
        return Err(CORRUPT);
    }
    // Symbol numbers take at least one bit when they are Huffman coded.
    let code_length = bits_for(total).max(u32::from(huffman));

    let mut custom = tables.iter();
    let mut choose = |huffman_only: bool, selection: u16, choices: &[usize]| {
        if huffman_only && !huffman {
            HuffmanTable::standard(1)
        } else {
            choose_table(selection, choices, &mut custom)
        }
    };
    let height_table = choose(true, flags >> 2 & 3, &[4, 5, NO_TABLE, 0])?;
    let width_table = choose(true, flags >> 4 & 3, &[2, 3, NO_TABLE, 0])?;
    let size_table = choose(true, flags >> 6 & 1, &[1, 0])?;
    let count_table = choose(true, flags >> 7 & 1, &[1, 0])?;
    let plain_sizes = HuffmanTable::standard(1)?;
    let shifts = HuffmanTable::standard(15)?;
    let text_tables = TextTables {
        integers: [
            HuffmanTable::standard(11)?,
            HuffmanTable::standard(6)?,
            HuffmanTable::standard(8)?,
            Rc::clone(&shifts),
            Rc::clone(&shifts),
            Rc::clone(&shifts),
            Rc::clone(&shifts),
        ],
        size: Rc::clone(&plain_sizes),
    };
    let symbol_codes = SymbolCodes::Fixed(code_length);

    let (mut generic_states, refinement_states) = if flags & 0x100 != 0 {
        let earlier = earlier.ok_or(CORRUPT)?;
        work.spend((earlier.generic.len() + earlier.refinement.len()) as u64)?;
        (earlier.generic.clone(), earlier.refinement.clone())
    } else {
        (
            generic_contexts(template),
            refinement_contexts(refinement_template),
        )
    };
    let mut height_contexts = integer_contexts();
    let mut width_contexts = integer_contexts();
    let mut count_contexts = integer_contexts();
    let mut export_contexts = integer_contexts();
    let id_bits = if aggregate && !huffman {
        code_length
    } else {
        0
    };
    let mut text_contexts = TextContexts::new(id_bits, refinement_states);

    let mut coder = if huffman {
        Coder::Huffman(Bits::new(input.rest()))
    } else {
        Coder::Arithmetic(Arithmetic::new(input.rest()))
    };
    // The symbols referred to, then the new ones as they are decoded.
    let mut all = inputs;
    let first_new = all.len();
    let mut height = 0;
    while all.len() < total {
        work.spend(STEP_WORK)?;
        coder.check()?;
        let step = coder.integer(&mut height_contexts, &height_table)?;
        height = bounded(height + step.ok_or(CORRUPT)?)?;
        let class_height = u32::try_from(height).map_err(|_| CORRUPT)?;
        let mut width = 0;
        let mut total_width = 0;
        // The widths of the symbols of this height, where their pixels
        // come together after the last of them.
        let mut widths: Vec<u32> = Vec::new();
        loop {
            work.spend(STEP_WORK)?;
            coder.check()?;
            let Some(step) = coder.integer(&mut width_contexts, &width_table)? else {
                break;
            };
            if all.len() + widths.len() >= total {
                return Err(CORRUPT);
            }
            width = bounded(width + step)?;
            let symbol_width = u32::try_from(width).map_err(|_| CORRUPT)?;
            total_width = bounded(total_width + width)?;
            if huffman && !aggregate {
                widths.push(symbol_width);
                continue;
            }
            let bitmap = if !aggregate {
                let Coder::Arithmetic(decoder) = &mut coder else {
                    return Err(CORRUPT);
                };
                decode_generic(
                    decoder,
                    &mut generic_states,
                    symbol_width,
                    class_height,
                    &generic,
                    work,
                )?
            } else {
                // The symbol is made from symbols already known: one of
                // them refined, or several placed as in a text region.
                let count = coder
                    .integer(&mut count_contexts, &count_table)?
                    .ok_or(CORRUPT)?;
                let text = Text {
                    symbols: &all,
                    instances: u32::try_from(count).map_err(|_| CORRUPT)?,
                    refine: true,
                    log_strips: 0,
                    corner: 1,
                    transposed: false,
                    operator: Operator::Or,
                    default_pixel: false,
                    offset: 0,
                    refinement_template,
                    refinement_adaptive,
                    code_length,
                };
                let mut source = match &mut coder {
                    Coder::Arithmetic(decoder) => Source::Arithmetic {
                        decoder,
                        contexts: &mut text_contexts,
                    },
                    Coder::Huffman(bits) => Source::Huffman {
                        bits,
                        tables: &text_tables,
                        codes: &symbol_codes,
                        refinement: &mut text_contexts.refinement,
                    },
                };
                match count {
                    2.. => decode_text(&mut source, &text, symbol_width, class_height, work)?,
                    1 => {
                        let id = source.symbol(code_length)?;
                        let reference = all.get(id).ok_or(CORRUPT)?;
                        let parameters = Refinement {
                            template: refinement_template,
                            reference,
                            dx: source.integer(Field::ShiftAcross)?,
                            dy: source.integer(Field::ShiftDown)?,
                            typical: false,
                            adaptive: refinement_adaptive,
                        };
                        match source {
                            Source::Arithmetic { decoder, contexts } => decode_refinement(
                                decoder,
                                &mut contexts.refinement,
                                symbol_width,
                                class_height,
                                &parameters,
                                work,
                            )?,
                            Source::Huffman {
                                bits, refinement, ..
                            } => {
                                let length = plain_sizes.decode(bits)?.ok_or(CORRUPT)?;
                                let length = usize::try_from(length).map_err(|_| CORRUPT)?;
                                let mut decoder = Arithmetic::new(bits.bytes(length)?);
                                decode_refinement(
                                    &mut decoder,
                                    refinement,
                                    symbol_width,
                                    class_height,
                                    &parameters,
                                    work,
                                )?
                            }
                        }
                    }
                    _ => return Err(CORRUPT),
                }
            };
            all.push(Rc::new(bitmap));
        }
        if huffman && !aggregate {
            // One bitmap holds every symbol of this height side by side:
            // fax coded, or as plain rows when its length is given as 0.
            let Coder::Huffman(bits) = &mut coder else {
                return Err(CORRUPT);
            };
            let length = size_table.decode(bits)?.ok_or(CORRUPT)?;
            let length = usize::try_from(length).map_err(|_| CORRUPT)?;
            let total_width = u32::try_from(total_width).map_err(|_| CORRUPT)?;
            let together = if length == 0 {
                let mut bitmap = Bitmap::new(total_width, class_height, work)?;
                let rows = bits.bytes(bitmap.data.len())?;
                bitmap.data.copy_from_slice(rows);
                bitmap
            } else {
                decode_fax(bits.bytes(length)?, total_width, class_height, work)?.0
            };
            let mut left = 0;
            for symbol_width in widths {
                let mut symbol = Bitmap::new(symbol_width, class_height, work)?;
                compose(&mut symbol, &together, -left, 0, Operator::Replace, work)?;
                left += i64::from(symbol_width);
                all.push(Rc::new(symbol));
            }
        }
    }

    // Runs of symbols that are left out and kept, in turn (T.88 6.5.10).
    let mut exported = Vec::new();
    let mut index = 0;
    let mut keep = false;
    while index < total {
        work.spend(STEP_WORK)?;
        coder.check()?;
        let run = coder.integer(&mut export_contexts, &plain_sizes)?;
        let run = usize::try_from(run.ok_or(CORRUPT)?)
            .ok()
            .filter(|&run| run <= total - index)
            .ok_or(CORRUPT)?;
        if keep {
            exported.extend(all[index..index + run].iter().cloned());
        }
        index += run;
        keep = !keep;
    }
    if exported.len() != exported_count || all.len() - first_new != new_count {
        return Err(CORRUPT);
    }
    let keeps_contexts = flags & 0x200 != 0;
    Ok(Symbols {
        exported,
        generic: if keeps_contexts {
            generic_states
        } else {
            Vec::new()
        },
        refinement: if keeps_contexts {
            text_contexts.refinement
        } else {
            Vec::new()
        },
    })
}

/// Decode the data of a pattern dictionary segment (T.88 6.7 and 7.4.4):
/// patterns of one size, coded side by side as one generic region.
fn decode_patterns(data: &[u8], work: &mut Work) -> Decoded<Vec<Rc<Bitmap>>> {
    let mut input = Bytes::new(data);
    let flags = input.u8()?;
    let template = flags >> 1 & 3;
    let width = u32::from(input.u8()?);
    let height = u32::from(input.u8()?);
    let count = u64::from(input.u32()?) + 1;
    if width == 0 || height == 0 {
        return Err(CORRUPT);
    }
    if count > MAX_SYMBOLS as u64 {
        return Err(TOO_LARGE);
    }
    let total_width = u32::try_from(count * u64::from(width)).map_err(|_| TOO_LARGE)?;
    let together = if flags & 1 != 0 {
        decode_fax(input.rest(), total_width, height, work)?.0
    } else {
        let parameters = Generic {
            template,
            typical: false,
            adaptive: [(-(width as i32), 0), (-3, -1), (2, -2), (-2, -2)],
            skip: None,
        };
        let mut decoder = Arithmetic::new(input.rest());
        let mut contexts = generic_contexts(template);
        decode_generic(
            &mut decoder,
            &mut contexts,
            total_width,
            height,
            &parameters,
            work,
        )?
    };
    let mut patterns = Vec::new();
    for index in 0..count as i64 {
        let mut pattern = Bitmap::new(width, height, work)?;
        let left = index * i64::from(width);
        compose(&mut pattern, &together, -left, 0, Operator::Replace, work)?;
        patterns.push(Rc::new(pattern));
    }
    Ok(patterns)
}

/// The size, place, and combination operator of a region on the page
/// (T.88 7.4.1).
struct Region {
    width: u32,
    height: u32,
    x: u32,
    y: u32,
    operator: Operator,
}

impl Region {
    fn read(input: &mut Bytes<'_>) -> Decoded<Self> {
        Ok(Self {
            width: input.u32()?,
            height: input.u32()?,
            x: input.u32()?,
            y: input.u32()?,
            operator: Operator::from_code(input.u8()? & 7)?,
        })
    }
}

/// Decode the data of a halftone region segment (T.88 6.6 and 7.4.5):
/// a grid of patterns, each chosen by a gray value.
fn decode_halftone(
    data: &[u8],
    patterns: &[Rc<Bitmap>],
    work: &mut Work,
) -> Decoded<(Region, Bitmap)> {
    let mut input = Bytes::new(data);
    let region = Region::read(&mut input)?;
    let flags = input.u8()?;
    let fax = flags & 1 != 0;
    let template = flags >> 1 & 3;
    let operator = Operator::from_code(flags >> 4 & 7)?;
    let grid_width = input.u32()?;
    let grid_height = input.u32()?;
    let grid_x = i64::from(input.i32()?);
    let grid_y = i64::from(input.i32()?);
    let step_x = i64::from(input.u16()?);
    let step_y = i64::from(input.u16()?);
    let first = patterns.first().ok_or(CORRUPT)?;
    let (pattern_width, pattern_height) = (first.width as i64, first.height as i64);
    let mut bitmap = Bitmap::new(region.width, region.height, work)?;
    if flags & 0x80 != 0 {
        bitmap.data.fill(0xFF);
    }
    // Where the pattern of a grid cell goes; the grid is in units of one
    // 256th of a pixel and may be turned.
    let place = |row: i64, column: i64| {
        (
            (grid_x + row * step_y + column * step_x) >> 8,
            (grid_y + row * step_x - column * step_y) >> 8,
        )
    };
    // Cells whose pattern falls wholly outside the region are not coded.
    let mut skip = None;
    if flags & 8 != 0 {
        let mut outside = Bitmap::new(grid_width, grid_height, work)?;
        for row in 0..outside.height {
            for column in 0..outside.width {
                let (x, y) = place(row as i64, column as i64);
                if x + pattern_width <= 0
                    || x >= bitmap.width as i64
                    || y + pattern_height <= 0
                    || y >= bitmap.height as i64
                {
                    outside.set(column, row);
                }
            }
        }
        skip = Some(outside);
    }
    // The gray values come as bit planes, highest first, each a generic
    // region of the grid's size (T.88 annex C.5).
    let depth = bits_for(patterns.len()) as usize;
    let parameters = Generic {
        template,
        typical: false,
        adaptive: [
            (if template <= 1 { 3 } else { 2 }, -1),
            (-3, -1),
            (2, -2),
            (-2, -2),
        ],
        skip: skip.as_ref(),
    };
    let mut coded = input.rest();
    let mut decoder = Arithmetic::new(coded);
    let mut contexts = generic_contexts(template);
    let mut planes: Vec<Bitmap> = Vec::new();
    for _ in 0..depth {
        let mut plane = if fax {
            let (plane, used) = decode_fax(coded, grid_width, grid_height, work)?;
            coded = coded.get(used..).unwrap_or_default();
            plane
        } else {
            decode_generic(
                &mut decoder,
                &mut contexts,
                grid_width,
                grid_height,
                &parameters,
                work,
            )?
        };
        // The planes are Gray coded: each is stored as its difference
        // from the plane above it.
        if let Some(higher) = planes.last() {
            for (byte, &above) in plane.data.iter_mut().zip(&higher.data) {
                *byte ^= above;
            }
        }
        planes.push(plane);
    }
    for row in 0..i64::from(grid_height) {
        for column in 0..i64::from(grid_width) {
            let gray = planes
                .iter()
                .fold(0, |gray, plane| gray << 1 | plane.get(column, row) as usize);
            let pattern = &patterns[gray.min(patterns.len() - 1)];
            let (x, y) = place(row, column);
            compose(&mut bitmap, pattern, x, y, operator, work)?;
        }
    }
    Ok((region, bitmap))
}

/// What an earlier segment left for the segments that refer to it.
enum Kept {
    Symbols(Symbols),
    Patterns(Vec<Rc<Bitmap>>),
    Table(Rc<HuffmanTable>),
    /// A region that is not drawn on the page itself.
    Region(Bitmap),
}

/// The head of a segment (T.88 7.2).
struct Header {
    number: u32,
    kind: u8,
    /// The numbers of the segments this one refers to.
    referred: Vec<u32>,
    /// The bytes of its data, when the header gives them.
    length: Option<usize>,
}

impl Header {
    fn read(input: &mut Bytes<'_>) -> Decoded<Self> {
        let number = input.u32()?;
        let flags = input.u8()?;
        let short_count = input.u8()? >> 5;
        let count = match short_count {
            0..=4 => usize::from(short_count),
            7 => {
                // The count takes four bytes, and a bit for each segment
                // referred to follows it, saying whether it is kept.
                input.position -= 1;
                let count = (input.u32()? & 0x1FFF_FFFF) as usize;
                input.take((count + 1).div_ceil(8))?;
                count
            }
            _ => return Err(CORRUPT),
        };
        let size = match number {
            ..=256 => 1,
            257..=65536 => 2,
            _ => 4,
        };
        let numbers = input.take(count.checked_mul(size).ok_or(CORRUPT)?)?;
        let referred: Vec<u32> = numbers
            .chunks(size)
            .map(|bytes| {
                bytes
                    .iter()
                    .fold(0, |value, &byte| value << 8 | u32::from(byte))
            })
            .collect();
        // A segment refers only to segments before it, so references
        // cannot form a cycle.
        if referred.iter().any(|&other| other >= number) {
            return Err(CORRUPT);
        }
        // The page the segment belongs to.
        input.take(if flags & 0x40 != 0 { 4 } else { 1 })?;
        let length = input.u32()?;
        Ok(Self {
            number,
            kind: flags & 63,
            referred,
            length: (length != u32::MAX).then_some(length as usize),
        })
    }
}

/// The length of the data of an immediate generic region whose header
/// does not give it (T.88 7.2.7): the data runs to an end marker, and
/// the count of its rows follows.
fn unknown_length(data: &[u8]) -> Decoded<usize> {
    let flags = *data.get(17).ok_or(CORRUPT)?;
    let (start, marker) = match (flags & 1 != 0, flags >> 1 & 3) {
        (true, _) => (18, [0x00, 0x00]),
        (false, 0) => (26, [0xFF, 0xAC]),
        (false, _) => (20, [0xFF, 0xAC]),
    };
    let coded = data.get(start..).ok_or(CORRUPT)?;
    let found = coded
        .windows(2)
        .position(|window| window == marker)
        .ok_or(CORRUPT)?;
    Ok(start + found + 2 + 4)
}

/// The page being put together.
struct Page {
    bitmap: Bitmap,
    default_pixel: bool,
    /// Whether the page's height was not given, so that it grows to hold
    /// what is drawn on it.
    grows: bool,
}

/// The state of decoding one image.
struct Decoder {
    kept: HashMap<u32, Kept>,
    page: Option<Page>,
    work: Work,
    /// How many symbols and patterns the kept dictionaries hold.
    symbols: usize,
    max_output: usize,
    /// Whether the page has ended.
    ended: bool,
}

impl Decoder {
    /// Read the segments of one stream.
    fn read(&mut self, data: &[u8]) -> Decoded<()> {
        let mut input = Bytes::new(data);
        while !self.ended && input.position < data.len() {
            // A few stray bytes after the page's segments are let pass.
            if self.page.is_some() && data.len() - input.position < SHORTEST_HEADER {
                break;
            }
            let header = Header::read(&mut input)?;
            let unknown = header.length.is_none();
            let length = match header.length {
                Some(length) => length,
                None if header.kind == 38 => unknown_length(input.rest())?,
                None => return Err(CORRUPT),
            };
            self.segment(&header, input.take(length)?, unknown)?;
        }
        Ok(())
    }

    /// Act on one segment. `counted` says the data of a generic region
    /// ends with the count of its rows.
    fn segment(&mut self, header: &Header, data: &[u8], counted: bool) -> Decoded<()> {
        self.work.spend(STEP_WORK)?;
        match header.kind {
            0 => {
                let inputs = self.symbols(header)?;
                let tables = self.tables(header);
                let earlier =
                    header
                        .referred
                        .iter()
                        .rev()
                        .find_map(|number| match self.kept.get(number) {
                            Some(Kept::Symbols(symbols)) => Some(symbols),
                            _ => None,
                        });
                let symbols = decode_symbols(data, inputs, &tables, earlier, &mut self.work)?;
                self.keep_symbols(symbols.exported.len())?;
                self.kept.insert(header.number, Kept::Symbols(symbols));
            }
            4 | 6 | 7 => {
                let mut input = Bytes::new(data);
                let region = Region::read(&mut input)?;
                let symbols = self.symbols(header)?;
                let tables = self.tables(header);
                let bitmap = decode_text_segment(
                    input.rest(),
                    region.width,
                    region.height,
                    &symbols,
                    &tables,
                    &mut self.work,
                )?;
                self.place(header, &region, bitmap)?;
            }
            16 => {
                let patterns = decode_patterns(data, &mut self.work)?;
                self.keep_symbols(patterns.len())?;
                self.kept.insert(header.number, Kept::Patterns(patterns));
            }
            20 | 22 | 23 => {
                let patterns = header
                    .referred
                    .iter()
                    .find_map(|number| match self.kept.get(number) {
                        Some(Kept::Patterns(patterns)) => Some(patterns),
                        _ => None,
                    })
                    .ok_or(CORRUPT)?;
                let (region, bitmap) = decode_halftone(data, patterns, &mut self.work)?;
                self.place(header, &region, bitmap)?;
            }
            36 | 38 | 39 => {
                let (region, bitmap) = self.generic(data, counted)?;
                self.place(header, &region, bitmap)?;
            }
            40 | 42 | 43 => {
                let (region, bitmap) = self.refinement(header, data)?;
                self.place(header, &region, bitmap)?;
            }
            48 => self.start_page(data)?,
            // The end of the page, and the end of the file.
            49 | 51 => self.ended = true,
            50 => {
                // The end of a stripe names the last row it holds.
                let last_row = Bytes::new(data).u32()?;
                self.grow(u64::from(last_row) + 1)?;
            }
            // Profiles and extensions, which say nothing a decoder needs.
            52 | 62 => {}
            53 => {
                let table = Rc::new(decode_table(data)?);
                self.kept.insert(header.number, Kept::Table(table));
            }
            _ => return Err(FilterError::Unsupported),
        }
        Ok(())
    }

    /// Count symbols a dictionary keeps against the limit.
    fn keep_symbols(&mut self, count: usize) -> Decoded<()> {
        self.symbols = self
            .symbols
            .checked_add(count)
            .filter(|&symbols| symbols <= MAX_SYMBOLS)
            .ok_or(TOO_LARGE)?;
        Ok(())
    }

    /// The symbols of the dictionaries a segment refers to, in order.
    fn symbols(&mut self, header: &Header) -> Decoded<Vec<Rc<Bitmap>>> {
        let mut symbols = Vec::new();
        for number in &header.referred {
            match self.kept.get(number) {
                Some(Kept::Symbols(dictionary)) => {
                    self.work.spend(dictionary.exported.len() as u64)?;
                    if symbols.len() + dictionary.exported.len() > MAX_SYMBOLS {
                        return Err(TOO_LARGE);
                    }
                    symbols.extend(dictionary.exported.iter().cloned());
                }
                Some(_) => {}
                None => return Err(CORRUPT),
            }
        }
        Ok(symbols)
    }

    /// The Huffman tables a segment refers to, in order.
    fn tables(&self, header: &Header) -> Vec<Rc<HuffmanTable>> {
        let tables = header.referred.iter();
        tables
            .filter_map(|number| match self.kept.get(number) {
                Some(Kept::Table(table)) => Some(Rc::clone(table)),
                _ => None,
            })
            .collect()
    }

    /// Start the page from its information segment (T.88 7.4.8). A second
    /// page ends the first; a PDF image holds one.
    fn start_page(&mut self, data: &[u8]) -> Decoded<()> {
        if self.page.is_some() {
            self.ended = true;
            return Ok(());
        }
        let mut input = Bytes::new(data);
        let width = input.u32()?;
        let height = input.u32()?;
        // The resolution across and down, which a PDF image does not use.
        input.take(8)?;
        let flags = input.u8()?;
        if width == 0 {
            return Err(CORRUPT);
        }
        let grows = height == u32::MAX;
        let height = if grows { 0 } else { height };
        let bytes = u64::from(width).div_ceil(8) * u64::from(height);
        if bytes > self.max_output as u64 {
            return Err(TOO_LARGE);
        }
        let default_pixel = flags & 4 != 0;
        let mut bitmap = Bitmap::new(width, height, &mut self.work)?;
        if default_pixel {
            bitmap.data.fill(0xFF);
        }
        self.page = Some(Page {
            bitmap,
            default_pixel,
            grows,
        });
        Ok(())
    }

    /// Make a page of unknown height at least `height` rows high.
    fn grow(&mut self, height: u64) -> Decoded<()> {
        let Some(page) = &mut self.page else {
            return Err(CORRUPT);
        };
        let bitmap = &mut page.bitmap;
        if !page.grows || height <= bitmap.height as u64 {
            return Ok(());
        }
        let bytes = bitmap.stride as u64 * height;
        if bitmap.width as u64 * height > MAX_BITMAP_PIXELS || bytes > self.max_output as u64 {
            return Err(TOO_LARGE);
        }
        let added = height - bitmap.height as u64;
        self.work.spend(added * bitmap.width as u64)?;
        let fill = if page.default_pixel { 0xFF } else { 0 };
        bitmap.data.resize(bytes as usize, fill);
        bitmap.height = height as usize;
        Ok(())
    }

    /// Draw a region on the page, or keep it when its segment says it is
    /// only for other segments to use.
    fn place(&mut self, header: &Header, region: &Region, bitmap: Bitmap) -> Decoded<()> {
        if matches!(header.kind, 4 | 20 | 36 | 40) {
            self.kept.insert(header.number, Kept::Region(bitmap));
            return Ok(());
        }
        self.grow(u64::from(region.y) + u64::from(region.height))?;
        let page = self.page.as_mut().ok_or(CORRUPT)?;
        compose(
            &mut page.bitmap,
            &bitmap,
            i64::from(region.x),
            i64::from(region.y),
            region.operator,
            &mut self.work,
        )
    }

    /// Decode a generic region segment (T.88 7.4.6).
    fn generic(&mut self, data: &[u8], counted: bool) -> Decoded<(Region, Bitmap)> {
        let mut input = Bytes::new(data);
        let mut region = Region::read(&mut input)?;
        let flags = input.u8()?;
        let fax = flags & 1 != 0;
        // Templates with twelve adaptive pixels (T.88 amendment 2).
        if flags & 0x10 != 0 {
            return Err(FilterError::Unsupported);
        }
        let mut parameters = Generic {
            template: flags >> 1 & 3,
            typical: flags & 8 != 0,
            adaptive: [(0, 0); 4],
            skip: None,
        };
        if !fax {
            let count = if parameters.template == 0 { 4 } else { 1 };
            for place in parameters.adaptive.iter_mut().take(count) {
                *place = input.offset()?;
            }
        }
        let mut coded = input.rest();
        if counted {
            let (rest, rows) = coded
                .split_at_checked(coded.len().saturating_sub(4))
                .ok_or(CORRUPT)?;
            let rows = Bytes::new(rows).u32()?;
            region.height = region.height.min(rows);
            coded = rest;
        }
        let bitmap = if fax {
            decode_fax(coded, region.width, region.height, &mut self.work)?.0
        } else {
            let mut decoder = Arithmetic::new(coded);
            let mut contexts = generic_contexts(parameters.template);
            decode_generic(
                &mut decoder,
                &mut contexts,
                region.width,
                region.height,
                &parameters,
                &mut self.work,
            )?
        };
        Ok((region, bitmap))
    }

    /// Decode a generic refinement region segment (T.88 7.4.7). It
    /// refines the region it refers to or, when it refers to none, what
    /// the page holds where it lies, which it then replaces.
    fn refinement(&mut self, header: &Header, data: &[u8]) -> Decoded<(Region, Bitmap)> {
        let mut input = Bytes::new(data);
        let mut region = Region::read(&mut input)?;
        let flags = input.u8()?;
        let template = flags & 1;
        let mut adaptive = [(0, 0); 2];
        if template == 0 {
            for place in &mut adaptive {
                *place = input.offset()?;
            }
        }
        let from_page;
        let reference = match header.referred.first() {
            Some(number) => match self.kept.get(number) {
                Some(Kept::Region(reference)) => reference,
                _ => return Err(CORRUPT),
            },
            None => {
                let page = self.page.as_ref().ok_or(CORRUPT)?;
                let mut copy = Bitmap::new(region.width, region.height, &mut self.work)?;
                let (x, y) = (i64::from(region.x), i64::from(region.y));
                compose(
                    &mut copy,
                    &page.bitmap,
                    -x,
                    -y,
                    Operator::Replace,
                    &mut self.work,
                )?;
                region.operator = Operator::Replace;
                from_page = copy;
                &from_page
            }
        };
        if (reference.width, reference.height) != (region.width as usize, region.height as usize) {
            return Err(CORRUPT);
        }
        let parameters = Refinement {
            template,
            reference,
            dx: 0,
            dy: 0,
            typical: flags & 2 != 0,
            adaptive,
        };
        let mut decoder = Arithmetic::new(input.rest());
        let mut contexts = refinement_contexts(template);
        let bitmap = decode_refinement(
            &mut decoder,
            &mut contexts,
            region.width,
            region.height,
            &parameters,
            &mut self.work,
        )?;
        Ok((region, bitmap))
    }
}

#[cfg(test)]
#[path = "jbig2_tests.rs"]
mod tests;
