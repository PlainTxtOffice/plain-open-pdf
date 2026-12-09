//! Reading a model file: the recognizer's character set and its weights.
//!
//! The file is this project's own format, written by the training lab's
//! exporter. All numbers are little-endian:
//!
//! ```text
//! "POCR"                      magic
//! u16                         format version, 1
//! u16 length, UTF-8 bytes     model identifier, such as "english-1"
//! u16 count, u32 each         the characters, as Unicode scalar values;
//!                             class 0 is the blank and class n the nth
//! u16                         the height of a line image in pixels
//! u16                         the number of tensors
//! per tensor:
//!   u8 length, ASCII bytes    name
//!   u8                        rank, then a u32 for each dimension
//!   u8                        kind: 0 holds f32 values; 1 holds an f32
//!                             scale for each first-dimension slice, then
//!                             an i8 for each value, which is its value
//!                             divided by that scale
//! u32                         FNV-1a hash of every byte before it
//! ```
//!
//! A model may come from anywhere, so the reader checks every length
//! against what the file still holds and against fixed limits.

use crate::OcrError;
use std::collections::BTreeMap;

const MAGIC: &[u8; 4] = b"POCR";
/// The format version this crate reads.
pub(crate) const FORMAT_VERSION: u16 = 1;
/// The largest model file read.
const MAX_FILE_BYTES: usize = 64 << 20;
/// The most characters a model may know.
const MAX_CHARACTERS: usize = 4096;
/// The most tensors in a model.
const MAX_TENSORS: usize = 64;
/// The most dimensions a tensor may have.
const MAX_RANK: usize = 4;
/// The most values in one tensor.
const MAX_VALUES: usize = 1 << 24;

/// A block of numbers with a shape, such as a layer's weights.
#[derive(Debug, Clone, PartialEq)]
pub(crate) struct Tensor {
    pub dims: Vec<usize>,
    pub data: Vec<f32>,
}

/// What a model file holds.
#[derive(Debug, Clone, PartialEq)]
pub(crate) struct ModelFile {
    pub id: String,
    pub characters: Vec<char>,
    pub input_height: usize,
    pub tensors: BTreeMap<String, Tensor>,
}

/// The FNV-1a hash of some bytes, which guards a file against damage.
pub(crate) fn checksum(bytes: &[u8]) -> u32 {
    bytes.iter().fold(0x811c_9dc5_u32, |hash, &byte| {
        (hash ^ u32::from(byte)).wrapping_mul(0x0100_0193)
    })
}

/// Reads values from the front of what is left of a file.
struct Cursor<'a> {
    rest: &'a [u8],
}

impl<'a> Cursor<'a> {
    fn take(&mut self, count: usize) -> Result<&'a [u8], OcrError> {
        let (taken, rest) = self
            .rest
            .split_at_checked(count)
            .ok_or(OcrError::Model("the file ends early"))?;
        self.rest = rest;
        Ok(taken)
    }

    fn array<const N: usize>(&mut self) -> Result<[u8; N], OcrError> {
        let bytes = self.take(N)?;
        <[u8; N]>::try_from(bytes).map_err(|_| OcrError::Model("the file ends early"))
    }

    fn byte(&mut self) -> Result<u8, OcrError> {
        Ok(self.array::<1>()?[0])
    }

    fn short(&mut self) -> Result<usize, OcrError> {
        Ok(usize::from(u16::from_le_bytes(self.array()?)))
    }

    fn long(&mut self) -> Result<u32, OcrError> {
        Ok(u32::from_le_bytes(self.array()?))
    }

    fn real(&mut self) -> Result<f32, OcrError> {
        let value = f32::from_le_bytes(self.array()?);
        if value.is_finite() {
            Ok(value)
        } else {
            Err(OcrError::Model("a weight is not a finite number"))
        }
    }
}

fn tensor(cursor: &mut Cursor<'_>) -> Result<(String, Tensor), OcrError> {
    let length = usize::from(cursor.byte()?);
    let name = cursor.take(length)?;
    if !name.is_ascii() {
        return Err(OcrError::Model("a tensor name is not ASCII"));
    }
    let name = String::from_utf8_lossy(name).into_owned();
    let rank = usize::from(cursor.byte()?);
    if rank == 0 || rank > MAX_RANK {
        return Err(OcrError::Model("a tensor has an unsupported rank"));
    }
    let mut dims = Vec::with_capacity(rank);
    let mut values = 1_usize;
    for _ in 0..rank {
        let dim = usize::try_from(cursor.long()?).unwrap_or(usize::MAX);
        values = values
            .checked_mul(dim)
            .filter(|&values| values <= MAX_VALUES)
            .ok_or(OcrError::Limit("a tensor is too large"))?;
        dims.push(dim);
    }
    if values == 0 {
        return Err(OcrError::Model("a tensor is empty"));
    }
    let data = match cursor.byte()? {
        0 => {
            let mut data = Vec::with_capacity(values);
            for _ in 0..values {
                data.push(cursor.real()?);
            }
            data
        }
        1 => {
            // One scale for each slice along the first dimension, which is
            // a layer's output channel or unit.
            let slices = dims[0];
            let per_slice = values / slices;
            let mut scales = Vec::with_capacity(slices);
            for _ in 0..slices {
                scales.push(cursor.real()?);
            }
            let quantized = cursor.take(values)?;
            let mut data = Vec::with_capacity(values);
            for (slice, &scale) in quantized.chunks_exact(per_slice).zip(&scales) {
                data.extend(slice.iter().map(|&byte| f32::from(byte as i8) * scale));
            }
            data
        }
        _ => return Err(OcrError::Model("a tensor has an unknown kind")),
    };
    Ok((name, Tensor { dims, data }))
}

/// Read a model file.
pub(crate) fn parse(bytes: &[u8]) -> Result<ModelFile, OcrError> {
    if bytes.len() > MAX_FILE_BYTES {
        return Err(OcrError::Limit("the model file is too large"));
    }
    let (body, stored) = bytes
        .split_last_chunk::<4>()
        .ok_or(OcrError::Model("the file ends early"))?;
    let mut cursor = Cursor { rest: body };
    if cursor.take(4)? != MAGIC {
        return Err(OcrError::Model("the file is not an OCR model"));
    }
    if cursor.short()? != usize::from(FORMAT_VERSION) {
        return Err(OcrError::Model("the model's format version is not known"));
    }
    if u32::from_le_bytes(*stored) != checksum(body) {
        return Err(OcrError::Model("the file is damaged"));
    }
    let length = cursor.short()?;
    let id = std::str::from_utf8(cursor.take(length)?)
        .map_err(|_| OcrError::Model("the model identifier is not text"))?
        .to_owned();
    let count = cursor.short()?;
    if count == 0 || count > MAX_CHARACTERS {
        return Err(OcrError::Limit("the model has too many or no characters"));
    }
    let mut characters = Vec::with_capacity(count);
    for _ in 0..count {
        let character = char::from_u32(cursor.long()?)
            .ok_or(OcrError::Model("a character is not a Unicode scalar value"))?;
        characters.push(character);
    }
    let input_height = cursor.short()?;
    let count = cursor.short()?;
    if count > MAX_TENSORS {
        return Err(OcrError::Limit("the model has too many tensors"));
    }
    let mut tensors = BTreeMap::new();
    for _ in 0..count {
        let (name, tensor) = tensor(&mut cursor)?;
        if tensors.insert(name, tensor).is_some() {
            return Err(OcrError::Model("a tensor name is used twice"));
        }
    }
    if !cursor.rest.is_empty() {
        return Err(OcrError::Model("the file has bytes after its tensors"));
    }
    Ok(ModelFile {
        id,
        characters,
        input_height,
        tensors,
    })
}

/// Write a model file, for tests: each tensor is stored as f32 values.
#[cfg(test)]
pub(crate) fn write(model: &ModelFile) -> Vec<u8> {
    let mut out = MAGIC.to_vec();
    out.extend(FORMAT_VERSION.to_le_bytes());
    out.extend((model.id.len() as u16).to_le_bytes());
    out.extend(model.id.as_bytes());
    out.extend((model.characters.len() as u16).to_le_bytes());
    for &character in &model.characters {
        out.extend(u32::from(character).to_le_bytes());
    }
    out.extend((model.input_height as u16).to_le_bytes());
    out.extend((model.tensors.len() as u16).to_le_bytes());
    for (name, tensor) in &model.tensors {
        out.push(name.len() as u8);
        out.extend(name.as_bytes());
        out.push(tensor.dims.len() as u8);
        for &dim in &tensor.dims {
            out.extend((dim as u32).to_le_bytes());
        }
        out.push(0);
        for value in &tensor.data {
            out.extend(value.to_le_bytes());
        }
    }
    let hash = checksum(&out);
    out.extend(hash.to_le_bytes());
    out
}
