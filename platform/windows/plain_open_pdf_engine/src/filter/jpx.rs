//! `JPXDecode`: images coded as JPEG 2000 (ITU-T T.800, which is ISO/IEC
//! 15444-1), decoded to one byte for each sample (ISO 32000-2 section
//! 7.4.9). Written from the standard.
//!
//! A PDF stores either a JP2 file, whose boxes say how the channels stand
//! for colors, or the codestream alone. The codestream is read in the
//! standard's own order: marker segments, packets, code-blocks, the
//! inverse wavelet transform, the inverse color transform.
//!
//! Left out: packet headers moved into `PPM` and `PPT` marker segments,
//! the high-throughput block coder of part 15, samples of more than 16
//! bits, and opacity channels, which are dropped.
//!
//! PDFs are untrusted. The picture is checked against the caller's size
//! limit before anything is made, the number of code-blocks and precincts
//! is capped, and packets are read only while data remains, so no loop
//! runs for longer than the data and the picture's size pay for.

use super::FilterError;
use super::jbig2::Arithmetic;

type Decoded<T> = Result<T, FilterError>;
const CORRUPT: FilterError = FilterError::Corrupt;
const TOO_LARGE: FilterError = FilterError::LimitExceeded;
const UNSUPPORTED: FilterError = FilterError::Unsupported;

/// Most components a codestream may have.
const MAX_COMPONENTS: usize = 64;
/// Most code-blocks and precincts in one tile.
const MAX_PARTS: usize = 1 << 22;
/// Most bit-planes a coefficient may have: magnitudes are kept doubled in
/// 32 bits.
const MAX_PLANES: u32 = 31;
/// Most decomposition levels (T.800 table A.15).
const MAX_LEVELS: u32 = 32;
/// Most entries in a palette (T.800 I.5.3.4).
const MAX_PALETTE: usize = 1024;

const SOC: u32 = 0xFF4F;
const SIZ: u32 = 0xFF51;
const COD: u32 = 0xFF52;
const COC: u32 = 0xFF53;
const QCD: u32 = 0xFF5C;
const QCC: u32 = 0xFF5D;
const RGN: u32 = 0xFF5E;
const POC: u32 = 0xFF5F;
const PPM: u32 = 0xFF60;
const PPT: u32 = 0xFF61;
const SOT: u32 = 0xFF90;
const SOD: u32 = 0xFF93;

/// Code-block style bits (T.800 table A.19).
const STYLE_BYPASS: u8 = 0x01;
const STYLE_RESET: u8 = 0x02;
const STYLE_TERMINATE: u8 = 0x04;
const STYLE_CAUSAL: u8 = 0x08;
const STYLE_SEGMENTATION: u8 = 0x20;

/// Decode the JPEG 2000 data of an image to rows of samples, one byte for
/// each color channel of each pixel.
///
/// Samples of fewer or more than eight bits are spread over 0 to 255. A
/// palette in the file is applied, channels are put in the order of the
/// colors they stand for, opacity channels are left out, and sYCC is
/// turned into RGB.
///
/// `size` is the width and height the image's dictionary gives, when it
/// gives them. A picture of another size is resampled to it, so that the
/// rows returned are of the length the dictionary's reader expects.
pub(crate) fn jpx_decode(
    data: &[u8],
    size: Option<(usize, usize)>,
    limit: usize,
) -> Decoded<Vec<u8>> {
    let container = Container::parse(data)?;
    let mut picture = decode_codestream(container.codestream, limit)?;
    container.finish(&mut picture, limit)?;
    if let Some((width, height)) = size
        && (width, height) != (picture.width, picture.height)
    {
        picture = picture.resized(width, height, limit)?;
    }
    Ok(picture.samples)
}

/// Reads big-endian numbers from marker segments and boxes.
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

    fn u8(&mut self) -> Decoded<u32> {
        Ok(u32::from(self.take(1)?[0]))
    }

    fn u16(&mut self) -> Decoded<u32> {
        let bytes = self.take(2)?;
        Ok(u32::from(bytes[0]) << 8 | u32::from(bytes[1]))
    }

    fn u32(&mut self) -> Decoded<u32> {
        Ok(self.u16()? << 16 | self.u16()?)
    }

    fn at_end(&self) -> bool {
        self.position >= self.data.len()
    }

    /// The body of the marker segment whose length comes next.
    fn segment(&mut self) -> Decoded<&'a [u8]> {
        let length = self.u16()? as usize;
        self.take(length.checked_sub(2).ok_or(CORRUPT)?)
    }
}

// ---------------------------------------------------------------------
// The JP2 file around the codestream (T.800 annex I).
// ---------------------------------------------------------------------

/// A palette: for each entry, the value of each of its columns, spread
/// over 0 to 255.
struct Palette {
    columns: usize,
    entries: Vec<u8>,
}

/// What the boxes of a JP2 file say about the codestream's components.
struct Container<'a> {
    codestream: &'a [u8],
    palette: Option<Palette>,
    /// For each channel: the component it comes from, and the palette
    /// column it is looked up in, if any (`cmap`).
    mapping: Vec<(usize, Option<usize>)>,
    /// For each described channel: its number, its kind, and the color it
    /// belongs to (`cdef`).
    definitions: Vec<(usize, u32, u32)>,
    /// The enumerated color space (`colr`).
    color: Option<u32>,
}

/// The boxes in a run of bytes: each one's type and contents.
fn boxes(data: &[u8]) -> Vec<([u8; 4], &[u8])> {
    let mut found = Vec::new();
    let mut bytes = Bytes::new(data);
    while !bytes.at_end() {
        let start = bytes.position;
        let (Ok(length), Ok(kind)) = (bytes.u32(), bytes.take(4)) else {
            break;
        };
        let end = match length {
            // The box runs to the end of the data.
            0 => data.len(),
            1 => {
                let (Ok(high), Ok(low)) = (bytes.u32(), bytes.u32()) else {
                    break;
                };
                if high != 0 {
                    break;
                }
                start.saturating_add(low as usize)
            }
            length => start.saturating_add(length as usize),
        };
        let Some(contents) = data.get(bytes.position..end.min(data.len())) else {
            break;
        };
        found.push(([kind[0], kind[1], kind[2], kind[3]], contents));
        bytes.position = end.min(data.len());
    }
    found
}

impl<'a> Container<'a> {
    fn parse(data: &'a [u8]) -> Decoded<Self> {
        let mut container = Self {
            codestream: data,
            palette: None,
            mapping: Vec::new(),
            definitions: Vec::new(),
            color: None,
        };
        // A codestream alone starts with its first marker.
        if data.starts_with(&[0xFF, 0x4F]) {
            return Ok(container);
        }
        let mut codestream = None;
        for (kind, contents) in boxes(data) {
            match &kind {
                b"jp2h" => {
                    for (kind, contents) in boxes(contents) {
                        // A box that cannot be read is passed over: the
                        // picture is then drawn as its components stand.
                        let _ = container.header_box(&kind, contents);
                    }
                }
                b"jp2c" if codestream.is_none() => codestream = Some(contents),
                _ => {}
            }
        }
        container.codestream = codestream.ok_or(CORRUPT)?;
        Ok(container)
    }

    fn header_box(&mut self, kind: &[u8; 4], contents: &[u8]) -> Decoded<()> {
        let mut bytes = Bytes::new(contents);
        match kind {
            b"colr" if self.color.is_none() => {
                let method = bytes.u8()?;
                bytes.take(2)?;
                if method == 1 {
                    self.color = Some(bytes.u32()?);
                }
            }
            b"pclr" => {
                let count = bytes.u16()? as usize;
                let columns = bytes.u8()? as usize;
                if count == 0 || count > MAX_PALETTE || columns == 0 {
                    return Err(CORRUPT);
                }
                let mut depths = Vec::with_capacity(columns);
                for _ in 0..columns {
                    depths.push((bytes.u8()? & 0x7F) + 1);
                }
                let mut entries = Vec::with_capacity(count * columns);
                for _ in 0..count {
                    for &depth in &depths {
                        let mut value = 0_u64;
                        for _ in 0..depth.div_ceil(8) {
                            value = value << 8 | u64::from(bytes.u8()?);
                        }
                        let highest = (1_u64 << depth.min(32)) - 1;
                        entries.push(((value.min(highest) * 255 + highest / 2) / highest) as u8);
                    }
                }
                self.palette = Some(Palette { columns, entries });
            }
            b"cmap" => {
                let mut mapping = Vec::new();
                while !bytes.at_end() {
                    let component = bytes.u16()? as usize;
                    let kind = bytes.u8()?;
                    let column = bytes.u8()? as usize;
                    mapping.push((component, (kind == 1).then_some(column)));
                }
                self.mapping = mapping;
            }
            b"cdef" => {
                let count = bytes.u16()?;
                let mut definitions = Vec::new();
                for _ in 0..count {
                    definitions.push((bytes.u16()? as usize, bytes.u16()?, bytes.u16()?));
                }
                self.definitions = definitions;
            }
            _ => {}
        }
        Ok(())
    }

    /// Turn the codestream's components into the picture's color
    /// channels, each eight bits.
    fn finish(&self, picture: &mut Picture, limit: usize) -> Decoded<()> {
        // Where each channel comes from.
        let palette = self.palette.as_ref().filter(|_| !self.mapping.is_empty());
        let mut channels: Vec<(usize, Option<usize>)> = match palette {
            Some(palette) => self
                .mapping
                .iter()
                .map(|&(component, column)| (component, column.filter(|&c| c < palette.columns)))
                .collect(),
            None => (0..picture.count)
                .map(|component| (component, None))
                .collect(),
        };
        if channels
            .iter()
            .any(|&(component, _)| component >= picture.count)
        {
            channels = (0..picture.count)
                .map(|component| (component, None))
                .collect();
        }
        // Which of them are colors, in the order of the colors.
        let mut colors: Vec<(u32, usize)> = self
            .definitions
            .iter()
            .filter(|&&(channel, kind, _)| kind == 0 && channel < channels.len())
            .map(|&(channel, _, color)| (color, channel))
            .collect();
        colors.sort_unstable();
        let order: Vec<usize> = if colors.is_empty() {
            // With no description of the channels, a known color space
            // says how many of them are colors; any more are opacity.
            let expected = match self.color {
                Some(16 | 18) => 3,
                Some(17) => 1,
                Some(12) => 4,
                _ => channels.len(),
            };
            (0..channels.len().min(expected)).collect()
        } else {
            colors.into_iter().map(|(_, channel)| channel).collect()
        };
        let sources: Vec<(usize, Option<usize>)> =
            order.iter().map(|&channel| channels[channel]).collect();

        // What each source's byte becomes.
        let tables: Vec<[u8; 256]> = sources
            .iter()
            .map(|&(component, column)| {
                std::array::from_fn(|value| match (column, palette) {
                    (Some(column), Some(palette)) => {
                        let last = palette.entries.len() / palette.columns - 1;
                        palette.entries[value.min(last) * palette.columns + column]
                    }
                    _ => {
                        let depth = picture.depths[component];
                        let highest = (1_usize << depth) - 1;
                        ((value.min(highest) * 255 + highest / 2) / highest) as u8
                    }
                })
            })
            .collect();
        let unchanged = sources.len() == picture.count
            && sources
                .iter()
                .enumerate()
                .all(|(index, &(component, column))| {
                    component == index && column.is_none() && picture.depths[component] == 8
                });
        if !unchanged {
            let pixels = picture.width * picture.height;
            let total = pixels.checked_mul(sources.len()).ok_or(TOO_LARGE)?;
            if total > limit {
                return Err(TOO_LARGE);
            }
            let mut samples = Vec::with_capacity(total);
            for pixel in picture.samples.chunks_exact(picture.count) {
                for (&(component, _), table) in sources.iter().zip(&tables) {
                    samples.push(table[usize::from(pixel[component])]);
                }
            }
            picture.samples = samples;
            picture.count = sources.len();
            picture.depths = vec![8; picture.count];
        }
        // sYCC: luminance and two color differences, over the full range.
        if self.color == Some(18) && picture.count == 3 {
            for pixel in picture.samples.as_chunks_mut::<3>().0 {
                let y = f32::from(pixel[0]);
                let cb = f32::from(pixel[1]) - 128.0;
                let cr = f32::from(pixel[2]) - 128.0;
                pixel[0] = (y + 1.402 * cr).round().clamp(0.0, 255.0) as u8;
                pixel[1] = (y - 0.344_136 * cb - 0.714_136 * cr)
                    .round()
                    .clamp(0.0, 255.0) as u8;
                pixel[2] = (y + 1.772 * cb).round().clamp(0.0, 255.0) as u8;
            }
        }
        Ok(())
    }
}

/// A decoded picture: rows from the top, `count` bytes for each pixel.
struct Picture {
    width: usize,
    height: usize,
    count: usize,
    /// How many bits each component's bytes use: eight, or fewer for a
    /// component of fewer bits, whose values are kept as they are until
    /// a palette has been applied.
    depths: Vec<u32>,
    samples: Vec<u8>,
}

impl Picture {
    /// The picture at another size, each pixel taken from the nearest one.
    fn resized(&self, width: usize, height: usize, limit: usize) -> Decoded<Self> {
        let total = width
            .checked_mul(height)
            .and_then(|pixels| pixels.checked_mul(self.count))
            .ok_or(TOO_LARGE)?;
        if total > limit {
            return Err(TOO_LARGE);
        }
        let mut samples = Vec::with_capacity(total);
        if width > 0 && height > 0 {
            let columns: Vec<usize> = (0..width)
                .map(|x| x * self.width / width * self.count)
                .collect();
            for y in 0..height {
                let row = y * self.height / height * self.width * self.count;
                for &column in &columns {
                    let start = row + column;
                    samples.extend_from_slice(&self.samples[start..start + self.count]);
                }
            }
        }
        Ok(Self {
            width,
            height,
            count: self.count,
            depths: self.depths.clone(),
            samples,
        })
    }
}

// ---------------------------------------------------------------------
// Marker segments (T.800 annex A).
// ---------------------------------------------------------------------

/// One component's sample format and spacing on the reference grid.
struct Component {
    depth: u32,
    dx: u64,
    dy: u64,
}

/// The image and tile grid (`SIZ`).
struct Header {
    x0: u64,
    y0: u64,
    x1: u64,
    y1: u64,
    tile_width: u64,
    tile_height: u64,
    tile_x0: u64,
    tile_y0: u64,
    tiles_across: usize,
    tiles_down: usize,
    components: Vec<Component>,
}

impl Header {
    fn parse(segment: &[u8]) -> Decoded<Self> {
        let mut bytes = Bytes::new(segment);
        bytes.u16()?;
        let mut number = || bytes.u32().map(u64::from);
        let (x1, y1, x0, y0) = (number()?, number()?, number()?, number()?);
        let (tile_width, tile_height) = (number()?, number()?);
        let (tile_x0, tile_y0) = (number()?, number()?);
        let count = bytes.u16()? as usize;
        if x1 <= x0
            || y1 <= y0
            || tile_width == 0
            || tile_height == 0
            || tile_x0 > x0
            || tile_y0 > y0
            || tile_x0 + tile_width <= x0
            || tile_y0 + tile_height <= y0
            || count == 0
        {
            return Err(CORRUPT);
        }
        if count > MAX_COMPONENTS {
            return Err(UNSUPPORTED);
        }
        let mut components = Vec::with_capacity(count);
        for _ in 0..count {
            let format = bytes.u8()?;
            let depth = (format & 0x7F) + 1;
            let (dx, dy) = (u64::from(bytes.u8()?), u64::from(bytes.u8()?));
            if dx == 0 || dy == 0 {
                return Err(CORRUPT);
            }
            if depth > 16 {
                return Err(UNSUPPORTED);
            }
            components.push(Component { depth, dx, dy });
        }
        let tiles_across = (x1 - tile_x0).div_ceil(tile_width);
        let tiles_down = (y1 - tile_y0).div_ceil(tile_height);
        if tiles_across * tiles_down > 65535 {
            return Err(CORRUPT);
        }
        Ok(Self {
            x0,
            y0,
            x1,
            y1,
            tile_width,
            tile_height,
            tile_x0,
            tile_y0,
            tiles_across: tiles_across as usize,
            tiles_down: tiles_down as usize,
            components,
        })
    }
}

/// How one component's coefficients are coded (`COD`, `COC`).
#[derive(Clone)]
struct Coding {
    levels: u32,
    /// The exponents of the code-block width and height.
    block_width: u32,
    block_height: u32,
    style: u8,
    /// Whether the 5-3 wavelet, which loses nothing, is used; otherwise
    /// the 9-7 wavelet.
    reversible: bool,
    /// For each resolution, the exponents of the precinct width and height.
    precincts: Vec<(u32, u32)>,
}

impl Coding {
    fn parse(bytes: &mut Bytes<'_>, precincts_given: bool) -> Decoded<Self> {
        let levels = bytes.u8()?;
        let block_width = bytes.u8()? + 2;
        let block_height = bytes.u8()? + 2;
        let style = bytes.u8()? as u8;
        let transform = bytes.u8()?;
        if levels > MAX_LEVELS || block_width > 10 || block_height > 10 {
            return Err(CORRUPT);
        }
        if block_width + block_height > 12 {
            return Err(CORRUPT);
        }
        // The bits above the six of part 1 choose other block coders.
        if style & 0xC0 != 0 || transform > 1 {
            return Err(UNSUPPORTED);
        }
        let mut precincts = Vec::with_capacity(levels as usize + 1);
        for _ in 0..=levels {
            precincts.push(if precincts_given {
                let sizes = bytes.u8()?;
                (sizes & 15, sizes >> 4)
            } else {
                (15, 15)
            });
        }
        Ok(Self {
            levels,
            block_width,
            block_height,
            style,
            reversible: transform == 1,
            precincts,
        })
    }
}

/// How one component's coefficients were quantized (`QCD`, `QCC`).
#[derive(Clone)]
struct Quantization {
    /// 0 for none, 1 for one step size the others derive from, 2 for a
    /// step size for each sub-band.
    style: u32,
    guard: u32,
    /// The exponent and mantissa of each step size.
    steps: Vec<(u32, u32)>,
}

impl Quantization {
    fn parse(bytes: &mut Bytes<'_>) -> Decoded<Self> {
        let kind = bytes.u8()?;
        let (style, guard) = (kind & 31, kind >> 5);
        let mut steps = Vec::new();
        match style {
            0 => {
                while !bytes.at_end() {
                    steps.push((bytes.u8()? >> 3, 0));
                }
            }
            1 | 2 => {
                while !bytes.at_end() {
                    let step = bytes.u16()?;
                    steps.push((step >> 11, step & 0x7FF));
                }
            }
            _ => return Err(CORRUPT),
        }
        if steps.is_empty() {
            return Err(CORRUPT);
        }
        Ok(Self {
            style,
            guard,
            steps,
        })
    }

    /// The exponent and mantissa for the sub-band with the given place in
    /// the list, at the given decomposition level.
    fn step(&self, index: usize, levels: u32, level: u32) -> Decoded<(u32, u32)> {
        if self.style == 1 {
            let (exponent, mantissa) = self.steps[0];
            let exponent = (exponent + level).checked_sub(levels).ok_or(CORRUPT)?;
            return Ok((exponent, mantissa));
        }
        self.steps.get(index).copied().ok_or(CORRUPT)
    }
}

/// One run of packets in a progression order (`POC`, or the whole tile).
#[derive(Clone)]
struct Progression {
    order: u32,
    layers: u32,
    resolutions: (u32, u32),
    components: (usize, usize),
}

/// The coding parameters in force: those of the main header, then as a
/// tile's own header changes them.
#[derive(Clone)]
struct Settings {
    order: u32,
    layers: u32,
    color_transform: bool,
    /// Whether packets may start with a marker, and whether their headers
    /// end with one.
    packet_markers: (bool, bool),
    coding: Vec<Option<Coding>>,
    /// Whether a component's coding came from a segment for it alone,
    /// which one for all components does not replace.
    coding_own: Vec<bool>,
    quantization: Vec<Option<Quantization>>,
    quantization_own: Vec<bool>,
    region_shift: Vec<u32>,
    progressions: Vec<Progression>,
    progressions_own: bool,
}

impl Settings {
    fn new(count: usize) -> Self {
        Self {
            order: 0,
            layers: 1,
            color_transform: false,
            packet_markers: (false, false),
            coding: vec![None; count],
            coding_own: vec![false; count],
            quantization: vec![None; count],
            quantization_own: vec![false; count],
            region_shift: vec![0; count],
            progressions: Vec::new(),
            progressions_own: false,
        }
    }

    /// These settings as a tile starts with them: what its own header
    /// says replaces anything here.
    fn for_tile(&self) -> Self {
        let mut settings = self.clone();
        settings.coding_own.fill(false);
        settings.quantization_own.fill(false);
        settings.progressions_own = false;
        settings
    }

    /// Take in one marker segment of a main or tile-part header.
    fn read(&mut self, marker: u32, segment: &[u8]) -> Decoded<()> {
        let count = self.coding.len();
        let mut bytes = Bytes::new(segment);
        let component = |bytes: &mut Bytes<'_>| -> Decoded<usize> {
            let index = if count < 257 {
                bytes.u8()?
            } else {
                bytes.u16()?
            } as usize;
            if index >= count {
                return Err(CORRUPT);
            }
            Ok(index)
        };
        match marker {
            COD => {
                let style = bytes.u8()?;
                self.order = bytes.u8()?;
                self.layers = bytes.u16()?;
                self.color_transform = bytes.u8()? != 0;
                self.packet_markers = (style & 2 != 0, style & 4 != 0);
                if self.order > 4 || self.layers == 0 {
                    return Err(CORRUPT);
                }
                let coding = Coding::parse(&mut bytes, style & 1 != 0)?;
                for (slot, own) in self.coding.iter_mut().zip(&self.coding_own) {
                    if !own {
                        *slot = Some(coding.clone());
                    }
                }
            }
            COC => {
                let index = component(&mut bytes)?;
                let style = bytes.u8()?;
                self.coding[index] = Some(Coding::parse(&mut bytes, style & 1 != 0)?);
                self.coding_own[index] = true;
            }
            QCD => {
                let quantization = Quantization::parse(&mut bytes)?;
                for (slot, own) in self.quantization.iter_mut().zip(&self.quantization_own) {
                    if !own {
                        *slot = Some(quantization.clone());
                    }
                }
            }
            QCC => {
                let index = component(&mut bytes)?;
                self.quantization[index] = Some(Quantization::parse(&mut bytes)?);
                self.quantization_own[index] = true;
            }
            RGN => {
                let index = component(&mut bytes)?;
                if bytes.u8()? != 0 {
                    return Err(UNSUPPORTED);
                }
                self.region_shift[index] = bytes.u8()?;
            }
            POC => {
                if !self.progressions_own {
                    self.progressions.clear();
                    self.progressions_own = true;
                }
                while !bytes.at_end() {
                    let first_resolution = bytes.u8()?;
                    let wide = count >= 257;
                    let first_component = if wide { bytes.u16()? } else { bytes.u8()? };
                    let layers = bytes.u16()?;
                    let end_resolution = bytes.u8()?;
                    let end_component = match (wide, if wide { bytes.u16()? } else { bytes.u8()? })
                    {
                        // One byte cannot hold 256.
                        (false, 0) => 256,
                        (_, end) => end,
                    };
                    let order = bytes.u8()?;
                    if order > 4 {
                        return Err(CORRUPT);
                    }
                    self.progressions.push(Progression {
                        order,
                        layers,
                        resolutions: (first_resolution, end_resolution),
                        components: (first_component as usize, end_component as usize),
                    });
                }
            }
            PPM | PPT => return Err(UNSUPPORTED),
            _ => {}
        }
        Ok(())
    }
}

/// Decode a codestream to its components, one byte for each sample.
fn decode_codestream(data: &[u8], limit: usize) -> Decoded<Picture> {
    let mut bytes = Bytes::new(data);
    if bytes.u16()? != SOC || bytes.u16()? != SIZ {
        return Err(CORRUPT);
    }
    let header = Header::parse(bytes.segment()?)?;
    let count = header.components.len();
    let width = usize::try_from(header.x1 - header.x0).map_err(|_| TOO_LARGE)?;
    let height = usize::try_from(header.y1 - header.y0).map_err(|_| TOO_LARGE)?;
    let total = width
        .checked_mul(height)
        .and_then(|pixels| pixels.checked_mul(count))
        .ok_or(TOO_LARGE)?;
    if total > limit {
        return Err(TOO_LARGE);
    }

    let mut main = Settings::new(count);
    let mut marker = bytes.u16()?;
    while marker != SOT {
        if marker & 0xFF00 != 0xFF00 {
            return Err(CORRUPT);
        }
        main.read(marker, bytes.segment()?)?;
        marker = bytes.u16()?;
    }

    // Each tile's settings and the packets of all its tile-parts.
    let mut tiles: Vec<Option<(Settings, Vec<u8>)>> = Vec::new();
    tiles.resize_with(header.tiles_across * header.tiles_down, || None);
    loop {
        let start = bytes.position - 2;
        let mut part = Bytes::new(bytes.segment()?);
        let index = part.u16()? as usize;
        let length = part.u32()? as usize;
        let (settings, body) = tiles
            .get_mut(index)
            .ok_or(CORRUPT)?
            .get_or_insert_with(|| (main.for_tile(), Vec::new()));
        loop {
            let marker = bytes.u16()?;
            if marker == SOD {
                break;
            }
            if marker & 0xFF00 != 0xFF00 {
                return Err(CORRUPT);
            }
            settings.read(marker, bytes.segment()?)?;
        }
        // A length of zero means the tile-part runs to the end.
        let end = match length {
            0 => data.len(),
            length => start.saturating_add(length).min(data.len()),
        }
        .max(bytes.position);
        body.extend_from_slice(&data[bytes.position..end]);
        bytes.position = end;
        if !matches!(bytes.u16(), Ok(SOT)) {
            break;
        }
    }

    let mut picture = Picture {
        width,
        height,
        count,
        depths: header
            .components
            .iter()
            .map(|component| component.depth.min(8))
            .collect(),
        samples: vec![0; total],
    };
    for (index, tile) in tiles.iter().enumerate() {
        if let Some((settings, body)) = tile
            && !body.is_empty()
        {
            decode_tile(&header, index, settings, body, &mut picture)?;
        }
    }
    Ok(picture)
}

// ---------------------------------------------------------------------
// A tile's parts: components, resolutions, sub-bands, precincts,
// code-blocks (T.800 annex B).
// ---------------------------------------------------------------------

/// `value` divided by two to the power `shift`, rounded up.
fn ceil_shift(value: u64, shift: u32) -> u64 {
    if shift >= 64 {
        return u64::from(value != 0);
    }
    (value >> shift) + u64::from(value & ((1 << shift) - 1) != 0)
}

/// One run of coding passes that the arithmetic coder was restarted for.
struct Segment {
    passes: u32,
    /// How many passes it may hold.
    room: u32,
    length: usize,
}

/// A rectangle of one sub-band's coefficients, coded on its own.
struct Block {
    /// Its corner and size, in coefficients from the sub-band's corner.
    x: usize,
    y: usize,
    width: usize,
    height: usize,
    included: bool,
    /// How many of the sub-band's bit-planes are all zero in this block.
    zero_planes: u32,
    /// How many bits a length of this block is written in, less what the
    /// number of passes adds.
    length_bits: u32,
    passes: u32,
    data: Vec<u8>,
    segments: Vec<Segment>,
}

/// A tag tree: a number for each cell of a grid, coded so that knowing a
/// number is at least some threshold is cheap (T.800 B.10.2).
struct TagTree {
    /// For each level, from the cells up to the single root: how many
    /// cells across, and where the level starts in the lists.
    levels: Vec<(usize, usize)>,
    /// What each node's number is known to be at least.
    low: Vec<u32>,
    /// Each node's number, once it is known.
    value: Vec<u32>,
}

impl TagTree {
    fn new(across: usize, down: usize) -> Self {
        let mut levels = Vec::new();
        let (mut across, mut down, mut total) = (across, down, 0);
        loop {
            levels.push((across, total));
            total += across * down;
            if across <= 1 && down <= 1 {
                break;
            }
            across = across.div_ceil(2);
            down = down.div_ceil(2);
        }
        Self {
            levels,
            low: vec![0; total],
            value: vec![u32::MAX; total],
        }
    }

    /// Read whether the number of the cell at (x, y) is below `threshold`.
    fn below(
        &mut self,
        bits: &mut PacketBits<'_>,
        x: usize,
        y: usize,
        threshold: u32,
    ) -> Option<bool> {
        let mut low = 0;
        let mut node = 0;
        for level in (0..self.levels.len()).rev() {
            let (across, start) = self.levels[level];
            node = start + (y >> level) * across + (x >> level);
            low = low.max(self.low[node]);
            while low < threshold && low < self.value[node] {
                if bits.bit()? == 1 {
                    self.value[node] = low;
                } else {
                    low += 1;
                }
            }
            self.low[node] = low;
        }
        Some(self.value[node] < threshold)
    }

    fn value(&self, x: usize, y: usize) -> u32 {
        self.value[y * self.levels[0].0 + x]
    }
}

/// The code-blocks of one sub-band that lie in one precinct.
struct PrecinctBand {
    across: usize,
    blocks: Vec<Block>,
    inclusion: TagTree,
    zero_planes: TagTree,
}

/// The part of one resolution whose code-blocks share packets.
struct Precinct {
    /// How many layers of it have been read.
    layers: u32,
    /// Where it starts on the reference grid, for the orders that go by
    /// position.
    x: u64,
    y: u64,
    bands: Vec<PrecinctBand>,
}

/// One sub-band of one resolution.
struct Band {
    /// Which context table its coefficients use: 0 for the bands that are
    /// low-pass across, 1 for high-pass across only, 2 for high-pass both
    /// ways.
    table: usize,
    /// Where its coefficients go in the component's plane.
    offset_x: usize,
    offset_y: usize,
    /// How many magnitude bit-planes its coefficients have.
    planes: u32,
    /// What a coefficient's whole number is multiplied by.
    step: f32,
}

struct Resolution {
    x0: u64,
    y0: u64,
    width: usize,
    height: usize,
    bands: Vec<Band>,
    precincts: Vec<Precinct>,
}

/// One component of one tile.
struct TileComponent {
    width: usize,
    height: usize,
    style: u8,
    reversible: bool,
    region_shift: u32,
    resolutions: Vec<Resolution>,
}

impl TileComponent {
    fn new(
        tile: [u64; 4],
        size: &Component,
        coding: &Coding,
        quantization: &Quantization,
        region_shift: u32,
        budget: &mut usize,
    ) -> Decoded<Self> {
        let [tile_x0, tile_y0, tile_x1, tile_y1] = tile;
        let (x0, x1) = (tile_x0.div_ceil(size.dx), tile_x1.div_ceil(size.dx));
        let (y0, y1) = (tile_y0.div_ceil(size.dy), tile_y1.div_ceil(size.dy));
        let mut spend = |count: u64| -> Decoded<()> {
            let count = usize::try_from(count).map_err(|_| TOO_LARGE)?;
            *budget = budget.checked_sub(count).ok_or(TOO_LARGE)?;
            Ok(())
        };
        let levels = coding.levels;
        let mut resolutions = Vec::with_capacity(levels as usize + 1);
        let mut below = (0, 0);
        for resolution in 0..=levels {
            let shift = levels - resolution;
            let (rx0, rx1) = (ceil_shift(x0, shift), ceil_shift(x1, shift));
            let (ry0, ry1) = (ceil_shift(y0, shift), ceil_shift(y1, shift));
            let (width, height) = ((rx1 - rx0) as usize, (ry1 - ry0) as usize);
            let (precinct_width, precinct_height) = coding.precincts[resolution as usize];
            // The decomposition level of this resolution's sub-bands.
            let level = if resolution == 0 { levels } else { shift + 1 };
            let kinds: &[(u64, u64)] = if resolution == 0 {
                &[(0, 0)]
            } else {
                &[(1, 0), (0, 1), (1, 1)]
            };
            let mut bands = Vec::with_capacity(kinds.len());
            let mut bounds = Vec::with_capacity(kinds.len());
            for (index, &(high_x, high_y)) in kinds.iter().enumerate() {
                // An edge of the sub-band, from an edge of the component.
                let edge = |edge: u64, high: u64| -> u64 {
                    if resolution == 0 {
                        ceil_shift(edge, level)
                    } else if level > 62 {
                        0
                    } else {
                        (edge + (1 << level) - 1 - (high << (level - 1))) >> level
                    }
                };
                let place = match resolution {
                    0 => 0,
                    resolution => 3 * (resolution as usize - 1) + index + 1,
                };
                let (exponent, mantissa) = quantization.step(place, levels, level)?;
                let planes = (quantization.guard + exponent)
                    .checked_sub(1)
                    .ok_or(CORRUPT)?
                    + region_shift;
                if planes > MAX_PLANES {
                    return Err(UNSUPPORTED);
                }
                let step = if coding.reversible {
                    1.0
                } else {
                    let gain = (high_x + high_y) as i32;
                    2.0_f32.powi(size.depth as i32 + gain - exponent as i32)
                        * (1.0 + mantissa as f32 / 2048.0)
                };
                bands.push(Band {
                    table: match (high_x, high_y) {
                        (1, 0) => 1,
                        (1, 1) => 2,
                        _ => 0,
                    },
                    offset_x: if high_x == 1 { below.0 } else { 0 },
                    offset_y: if high_y == 1 { below.1 } else { 0 },
                    planes,
                    step,
                });
                bounds.push([
                    edge(x0, high_x),
                    edge(y0, high_y),
                    edge(x1, high_x),
                    edge(y1, high_y),
                ]);
            }

            let across = match width {
                0 => 0,
                _ => ceil_shift(rx1, precinct_width) - (rx0 >> precinct_width),
            };
            let down = match height {
                0 => 0,
                _ => ceil_shift(ry1, precinct_height) - (ry0 >> precinct_height),
            };
            spend(across.checked_mul(down).ok_or(TOO_LARGE)?)?;
            // In the sub-bands of a higher resolution a precinct is half
            // as large each way.
            let halved = u32::from(resolution > 0);
            let block_width = coding
                .block_width
                .min(precinct_width.saturating_sub(halved));
            let block_height = coding
                .block_height
                .min(precinct_height.saturating_sub(halved));
            let mut precincts = Vec::with_capacity((across * down) as usize);
            for row in 0..down {
                for column in 0..across {
                    let left = ((rx0 >> precinct_width) + column) << precinct_width;
                    let top = ((ry0 >> precinct_height) + row) << precinct_height;
                    let mut parts = Vec::with_capacity(bands.len());
                    for bound in &bounds {
                        let [bx0, by0, bx1, by1] = *bound;
                        let px0 = (left >> halved).max(bx0);
                        let py0 = (top >> halved).max(by0);
                        let px1 = ((left + (1 << precinct_width)) >> halved).min(bx1);
                        let py1 = ((top + (1 << precinct_height)) >> halved).min(by1);
                        let mut blocks = Vec::new();
                        let mut blocks_across = 0;
                        let mut blocks_down = 0;
                        if px1 > px0 && py1 > py0 {
                            let (gx0, gx1) = (px0 >> block_width, ceil_shift(px1, block_width));
                            let (gy0, gy1) = (py0 >> block_height, ceil_shift(py1, block_height));
                            blocks_across = (gx1 - gx0) as usize;
                            blocks_down = (gy1 - gy0) as usize;
                            spend((gx1 - gx0).checked_mul(gy1 - gy0).ok_or(TOO_LARGE)?)?;
                            for gy in gy0..gy1 {
                                for gx in gx0..gx1 {
                                    let x_start = (gx << block_width).max(px0);
                                    let y_start = (gy << block_height).max(py0);
                                    let x_end = ((gx + 1) << block_width).min(px1);
                                    let y_end = ((gy + 1) << block_height).min(py1);
                                    blocks.push(Block {
                                        x: (x_start - bx0) as usize,
                                        y: (y_start - by0) as usize,
                                        width: (x_end - x_start) as usize,
                                        height: (y_end - y_start) as usize,
                                        included: false,
                                        zero_planes: 0,
                                        length_bits: 3,
                                        passes: 0,
                                        data: Vec::new(),
                                        segments: Vec::new(),
                                    });
                                }
                            }
                        }
                        parts.push(PrecinctBand {
                            across: blocks_across,
                            blocks,
                            inclusion: TagTree::new(blocks_across, blocks_down),
                            zero_planes: TagTree::new(blocks_across, blocks_down),
                        });
                    }
                    precincts.push(Precinct {
                        layers: 0,
                        x: if left < rx0 {
                            tile_x0
                        } else {
                            (left << shift) * size.dx
                        },
                        y: if top < ry0 {
                            tile_y0
                        } else {
                            (top << shift) * size.dy
                        },
                        bands: parts,
                    });
                }
            }
            resolutions.push(Resolution {
                x0: rx0,
                y0: ry0,
                width,
                height,
                bands,
                precincts,
            });
            below = (width, height);
        }
        Ok(Self {
            width: (x1 - x0) as usize,
            height: (y1 - y0) as usize,
            style: coding.style,
            reversible: coding.reversible,
            region_shift,
            resolutions,
        })
    }
}

// ---------------------------------------------------------------------
// Packets (T.800 annex B.10 and B.12).
// ---------------------------------------------------------------------

/// Reads the bits of a packet header: after a byte of 0xFF, the next
/// byte holds only seven.
struct PacketBits<'a> {
    data: &'a [u8],
    position: usize,
    current: u32,
    left: u32,
}

impl<'a> PacketBits<'a> {
    fn new(data: &'a [u8], position: usize) -> Self {
        Self {
            data,
            position,
            current: 0,
            left: 0,
        }
    }

    fn bit(&mut self) -> Option<u32> {
        if self.left == 0 {
            let stuffed = self.current == 0xFF;
            self.current = u32::from(*self.data.get(self.position)?);
            self.position += 1;
            self.left = if stuffed { 7 } else { 8 };
        }
        self.left -= 1;
        Some(self.current >> self.left & 1)
    }

    fn bits(&mut self, count: u32) -> Option<u32> {
        let mut value = 0;
        for _ in 0..count {
            value = value << 1 | self.bit()?;
        }
        Some(value)
    }

    /// Where the bytes after the header start.
    fn finish(self) -> usize {
        // A last byte of 0xFF is followed by a byte that only pads.
        self.position + usize::from(self.current == 0xFF)
    }
}

/// How many coding passes a code-block adds (T.800 table B.4).
fn pass_count(bits: &mut PacketBits<'_>) -> Option<u32> {
    if bits.bit()? == 0 {
        return Some(1);
    }
    if bits.bit()? == 0 {
        return Some(2);
    }
    match bits.bits(2)? {
        3 => match bits.bits(5)? {
            31 => Some(37 + bits.bits(7)?),
            more => Some(6 + more),
        },
        more => Some(3 + more),
    }
}

/// How many passes the run that starts with the given pass may hold.
fn segment_room(style: u8, pass: u32) -> u32 {
    if style & STYLE_TERMINATE != 0 {
        1
    } else if style & STYLE_BYPASS != 0 {
        // The first ten passes are coded together; after them the two
        // passes read as plain bits are one run and each cleanup pass
        // another.
        match pass {
            0..10 => 10 - pass,
            pass if (pass - 10) % 3 == 0 => 2,
            _ => 1,
        }
    } else {
        u32::MAX
    }
}

/// Reads a tile's packets in order, giving each code-block its data.
struct PacketReader<'a> {
    body: &'a [u8],
    position: usize,
    markers: (bool, bool),
}

impl PacketReader<'_> {
    /// Read the packet of one layer of one precinct. `None` means the
    /// data has run out.
    fn packet(&mut self, precinct: &mut Precinct, layer: u32, style: u8) -> Option<()> {
        if layer != precinct.layers {
            return Some(());
        }
        if self.position >= self.body.len() {
            return None;
        }
        precinct.layers += 1;
        if self.markers.0 && self.body[self.position..].starts_with(&[0xFF, 0x91]) {
            self.position += 6;
        }
        let mut bits = PacketBits::new(self.body, self.position);
        // The lengths to copy: the band, the block, its run of passes,
        // and how many bytes.
        let mut lengths: Vec<(usize, usize, usize, usize)> = Vec::new();
        if bits.bit()? == 1 {
            for (band_index, band) in precinct.bands.iter_mut().enumerate() {
                for index in 0..band.blocks.len() {
                    let (x, y) = (index % band.across, index / band.across);
                    let block = &mut band.blocks[index];
                    let included = if block.included {
                        bits.bit()? == 1
                    } else {
                        band.inclusion.below(&mut bits, x, y, layer + 1)?
                    };
                    if !included {
                        continue;
                    }
                    if !block.included {
                        block.included = true;
                        let mut threshold = 1;
                        while !band.zero_planes.below(&mut bits, x, y, threshold)? {
                            threshold += 1;
                            if threshold > 64 {
                                return None;
                            }
                        }
                        block.zero_planes = band.zero_planes.value(x, y);
                    }
                    let mut passes = pass_count(&mut bits)?;
                    while bits.bit()? == 1 {
                        block.length_bits += 1;
                        if block.length_bits > 24 {
                            return None;
                        }
                    }
                    while passes > 0 {
                        if block
                            .segments
                            .last()
                            .is_none_or(|segment| segment.passes == segment.room)
                        {
                            block.segments.push(Segment {
                                passes: 0,
                                room: segment_room(style, block.passes),
                                length: 0,
                            });
                        }
                        let run = block.segments.len() - 1;
                        let segment = &mut block.segments[run];
                        let taken = passes.min(segment.room - segment.passes);
                        let length = bits.bits(block.length_bits + taken.ilog2())?;
                        segment.passes += taken;
                        block.passes += taken;
                        passes -= taken;
                        lengths.push((band_index, index, run, length as usize));
                    }
                }
            }
        }
        self.position = bits.finish();
        if self.markers.1
            && self
                .body
                .get(self.position..)
                .is_some_and(|rest| rest.starts_with(&[0xFF, 0x92]))
        {
            self.position += 2;
        }
        // A new run starts only when the one before is full, so each
        // block's bytes stay in the order of its runs.
        for (band, block, run, length) in lengths {
            let block = &mut precinct.bands[band].blocks[block];
            let start = self.position.min(self.body.len());
            let end = start.saturating_add(length).min(self.body.len());
            block.data.extend_from_slice(&self.body[start..end]);
            block.segments[run].length += end - start;
            self.position = end;
            if end - start < length {
                return None;
            }
        }
        Some(())
    }
}

/// Read every packet of a tile, in the order its settings give.
fn read_packets(components: &mut [TileComponent], settings: &Settings, body: &[u8]) {
    let mut reader = PacketReader {
        body,
        position: 0,
        markers: settings.packet_markers,
    };
    let whole = [Progression {
        order: settings.order,
        layers: settings.layers,
        resolutions: (0, MAX_LEVELS + 1),
        components: (0, components.len()),
    }];
    let progressions = if settings.progressions.is_empty() {
        &whole[..]
    } else {
        &settings.progressions[..]
    };
    for progression in progressions {
        if read_progression(components, progression, settings.layers, &mut reader).is_none() {
            return;
        }
    }
}

fn read_progression(
    components: &mut [TileComponent],
    progression: &Progression,
    layers: u32,
    reader: &mut PacketReader<'_>,
) -> Option<()> {
    let layers = progression.layers.min(layers);
    let first_component = progression.components.0.min(components.len());
    let end_component = progression.components.1.min(components.len());
    let (first_resolution, end_resolution) = progression.resolutions;
    // Every packet of one resolution of one component, for one layer.
    let mut resolution_packets = |components: &mut [TileComponent],
                                  component: usize,
                                  resolution: u32,
                                  layer: u32|
     -> Option<()> {
        let style = components[component].style;
        let Some(resolution) = components[component]
            .resolutions
            .get_mut(resolution as usize)
        else {
            return Some(());
        };
        for precinct in &mut resolution.precincts {
            reader.packet(precinct, layer, style)?;
        }
        Some(())
    };
    match progression.order {
        0 => {
            for layer in 0..layers {
                for resolution in first_resolution..end_resolution.min(MAX_LEVELS + 1) {
                    for component in first_component..end_component {
                        resolution_packets(components, component, resolution, layer)?;
                    }
                }
            }
        }
        1 => {
            for resolution in first_resolution..end_resolution.min(MAX_LEVELS + 1) {
                for layer in 0..layers {
                    for component in first_component..end_component {
                        resolution_packets(components, component, resolution, layer)?;
                    }
                }
            }
        }
        order => {
            // The orders that go by position: every precinct, sorted by
            // where it starts, with the layers innermost.
            let mut places: Vec<([u64; 4], usize, usize, usize)> = Vec::new();
            let chosen = components.iter().enumerate();
            let chosen = chosen.take(end_component).skip(first_component);
            for (component, parts) in chosen {
                for (resolution, parts) in parts.resolutions.iter().enumerate() {
                    if (resolution as u32) < first_resolution || resolution as u32 >= end_resolution
                    {
                        continue;
                    }
                    for (index, precinct) in parts.precincts.iter().enumerate() {
                        let (c, r) = (component as u64, resolution as u64);
                        let key = match order {
                            2 => [r, precinct.y, precinct.x, c],
                            3 => [precinct.y, precinct.x, c, r],
                            _ => [c, precinct.y, precinct.x, r],
                        };
                        places.push((key, component, resolution, index));
                    }
                }
            }
            places.sort_unstable();
            for (_, component, resolution, index) in places {
                let style = components[component].style;
                let precinct = &mut components[component].resolutions[resolution].precincts[index];
                for layer in 0..layers {
                    reader.packet(precinct, layer, style)?;
                }
            }
        }
    }
    Some(())
}

// ---------------------------------------------------------------------
// Code-blocks: the bit-plane coder (T.800 annex D).
// ---------------------------------------------------------------------

// What a coefficient's flags say about its eight neighbors and itself.
const NORTH: u16 = 1;
const SOUTH: u16 = 1 << 1;
const WEST: u16 = 1 << 2;
const EAST: u16 = 1 << 3;
const NORTH_WEST: u16 = 1 << 4;
const NORTH_EAST: u16 = 1 << 5;
const SOUTH_WEST: u16 = 1 << 6;
const SOUTH_EAST: u16 = 1 << 7;
const NEIGHBORS: u16 = 0xFF;
const NORTH_NEGATIVE: u16 = 1 << 8;
const SOUTH_NEGATIVE: u16 = 1 << 9;
const WEST_NEGATIVE: u16 = 1 << 10;
const EAST_NEGATIVE: u16 = 1 << 11;
const SIGNIFICANT: u16 = 1 << 12;
/// Coded already in this bit-plane, by the significance pass.
const VISITED: u16 = 1 << 13;
const REFINED: u16 = 1 << 14;
const NEGATIVE: u16 = 1 << 15;
/// What a coefficient in the last row of a stripe does not see when the
/// contexts are vertically causal.
const BELOW: u16 = SOUTH | SOUTH_WEST | SOUTH_EAST | SOUTH_NEGATIVE;

const RUN_CONTEXT: usize = 17;
const UNIFORM_CONTEXT: usize = 18;
/// The contexts as each code-block starts with them (T.800 table D.7):
/// a state shifted left once, with the likelier bit, zero, below it.
const START_CONTEXTS: [u8; 19] = {
    let mut contexts = [0; 19];
    contexts[0] = 4 << 1;
    contexts[RUN_CONTEXT] = 3 << 1;
    contexts[UNIFORM_CONTEXT] = 46 << 1;
    contexts
};

/// The context for coding whether a coefficient becomes significant, by
/// which of its neighbors are (T.800 table D.1): one table for each kind
/// of sub-band.
static ZERO_CONTEXTS: [[u8; 256]; 3] = {
    const fn straight(across: usize, down: usize, diagonal: usize) -> u8 {
        match (across, down, diagonal) {
            (2, _, _) => 8,
            (1, 1.., _) => 7,
            (1, 0, 1..) => 6,
            (1, 0, 0) => 5,
            (0, 2, _) => 4,
            (0, 1, _) => 3,
            (0, 0, 2..) => 2,
            (0, 0, 1) => 1,
            _ => 0,
        }
    }
    const fn slanted(straight: usize, diagonal: usize) -> u8 {
        match (diagonal, straight) {
            (3.., _) => 8,
            (2, 1..) => 7,
            (2, 0) => 6,
            (1, 2..) => 5,
            (1, 1) => 4,
            (1, 0) => 3,
            (0, 2..) => 2,
            (0, 1) => 1,
            _ => 0,
        }
    }
    let mut tables = [[0; 256]; 3];
    let mut mask = 0;
    while mask < 256 {
        let down = (mask & 1) + (mask >> 1 & 1);
        let across = (mask >> 2 & 1) + (mask >> 3 & 1);
        let diagonal = (mask >> 4 & 1) + (mask >> 5 & 1) + (mask >> 6 & 1) + (mask >> 7 & 1);
        tables[0][mask] = straight(across, down, diagonal);
        tables[1][mask] = straight(down, across, diagonal);
        tables[2][mask] = slanted(across + down, diagonal);
        mask += 1;
    }
    tables
};

/// Reads the bits of a pass that was not arithmetic coded: after a byte
/// of 0xFF, the next byte holds only seven.
struct RawBits<'a> {
    data: &'a [u8],
    position: usize,
    current: u32,
    left: u32,
}

impl RawBits<'_> {
    fn bit(&mut self) -> u32 {
        if self.left == 0 {
            let stuffed = self.current == 0xFF;
            self.current = u32::from(self.data.get(self.position).copied().unwrap_or(0xFF));
            self.position += 1;
            self.left = if stuffed { 7 } else { 8 };
        }
        self.left -= 1;
        self.current >> self.left & 1
    }
}

/// Where a pass's bits come from.
enum PassBits<'a> {
    Coded(Arithmetic<'a>),
    Raw(RawBits<'a>),
}

/// Decodes code-blocks one at a time, keeping its buffers between them.
#[derive(Default)]
struct BlockDecoder {
    /// Flags for each coefficient, with a border of one all around.
    flags: Vec<u16>,
    /// Each coefficient's magnitude, doubled: the lowest bit holds the
    /// half that stands for the bit-planes not decoded.
    magnitudes: Vec<u32>,
    contexts: [u8; 19],
    width: usize,
    height: usize,
    table: usize,
    causal: bool,
}

impl BlockDecoder {
    /// Decode a code-block's passes into `magnitudes` and `flags`.
    /// Returns whether it has any coefficients to store.
    fn decode(&mut self, block: &Block, band: &Band, style: u8) -> bool {
        let Some(top) = band
            .planes
            .checked_sub(block.zero_planes + 1)
            .filter(|&top| top < MAX_PLANES)
        else {
            return false;
        };
        (self.width, self.height) = (block.width, block.height);
        self.table = band.table;
        self.causal = style & STYLE_CAUSAL != 0;
        self.flags.clear();
        self.flags.resize((block.width + 2) * (block.height + 2), 0);
        self.magnitudes.clear();
        self.magnitudes.resize(block.width * block.height, 0);
        self.contexts = START_CONTEXTS;

        let mut pass = 0;
        let mut start = 0;
        for segment in &block.segments {
            let end = (start + segment.length).min(block.data.len());
            let data = &block.data[start..end];
            start = end;
            // What kind of pass this is: 0 for significance, 1 for
            // refinement, 2 for cleanup, which also comes first.
            let kind = |pass: u32| (pass + 2) % 3;
            if data.is_empty() {
                pass += segment.passes;
                continue;
            }
            let raw = style & STYLE_BYPASS != 0 && pass >= 10 && kind(pass) != 2;
            let mut bits = if raw {
                PassBits::Raw(RawBits {
                    data,
                    position: 0,
                    current: 0,
                    left: 0,
                })
            } else {
                PassBits::Coded(Arithmetic::new(data))
            };
            for _ in 0..segment.passes {
                let Some(plane) = top.checked_sub(pass.div_ceil(3)) else {
                    return true;
                };
                match kind(pass) {
                    0 => self.significance_pass(&mut bits, plane),
                    1 => self.refinement_pass(&mut bits, plane),
                    _ => {
                        self.cleanup_pass(&mut bits, plane);
                        if style & STYLE_SEGMENTATION != 0 {
                            for _ in 0..4 {
                                self.bit(&mut bits, UNIFORM_CONTEXT);
                            }
                        }
                    }
                }
                if style & STYLE_RESET != 0 {
                    self.contexts = START_CONTEXTS;
                }
                pass += 1;
                // Data that ended long before its passes did would be
                // read as one bits for as long as the header asks.
                let ran_out = match &bits {
                    PassBits::Coded(decoder) => decoder.ran_out(),
                    PassBits::Raw(raw) => raw.position > data.len() + 2,
                };
                if ran_out {
                    return true;
                }
            }
        }
        true
    }

    fn bit(&mut self, bits: &mut PassBits<'_>, context: usize) -> u32 {
        match bits {
            PassBits::Coded(decoder) => decoder.decode(&mut self.contexts[context]),
            PassBits::Raw(raw) => raw.bit(),
        }
    }

    /// The flags of the coefficient at `place`, in row `y`, as its
    /// contexts see them.
    fn seen(&self, place: usize, y: usize) -> u16 {
        let flags = self.flags[place];
        if self.causal && y % 4 == 3 {
            flags & !BELOW
        } else {
            flags
        }
    }

    /// Read the sign of a coefficient that has become significant
    /// (T.800 table D.3). Returns whether it is negative.
    fn sign(&mut self, bits: &mut PassBits<'_>, place: usize, y: usize) -> bool {
        if let PassBits::Raw(raw) = bits {
            return raw.bit() == 1;
        }
        let flags = self.seen(place, y);
        let side = |significant: u16, negative: u16| -> i32 {
            if flags & significant == 0 {
                0
            } else if flags & negative == 0 {
                1
            } else {
                -1
            }
        };
        let across = (side(WEST, WEST_NEGATIVE) + side(EAST, EAST_NEGATIVE)).clamp(-1, 1);
        let down = (side(NORTH, NORTH_NEGATIVE) + side(SOUTH, SOUTH_NEGATIVE)).clamp(-1, 1);
        let (context, flip) = match (across, down) {
            (1, 1) => (13, 0),
            (1, 0) => (12, 0),
            (1, -1) => (11, 0),
            (0, 1) => (10, 0),
            (0, 0) => (9, 0),
            (0, -1) => (10, 1),
            (-1, 1) => (11, 1),
            (-1, 0) => (12, 1),
            _ => (13, 1),
        };
        self.bit(bits, context) ^ flip == 1
    }

    /// Record that a coefficient became significant in a bit-plane, and
    /// tell its neighbors.
    fn mark(&mut self, place: usize, index: usize, negative: bool, plane: u32) {
        let stride = self.width + 2;
        let sign = |bit: u16| if negative { bit } else { 0 };
        self.flags[place] |= SIGNIFICANT | sign(NEGATIVE);
        self.flags[place - stride] |= SOUTH | sign(SOUTH_NEGATIVE);
        self.flags[place + stride] |= NORTH | sign(NORTH_NEGATIVE);
        self.flags[place - 1] |= EAST | sign(EAST_NEGATIVE);
        self.flags[place + 1] |= WEST | sign(WEST_NEGATIVE);
        self.flags[place - stride - 1] |= SOUTH_EAST;
        self.flags[place - stride + 1] |= SOUTH_WEST;
        self.flags[place + stride - 1] |= NORTH_EAST;
        self.flags[place + stride + 1] |= NORTH_WEST;
        // The bit of this plane, and half of it for the planes below.
        self.magnitudes[index] = 3 << plane;
    }

    /// Code the coefficients that are not significant yet and have a
    /// significant neighbor (T.800 D.3.1).
    fn significance_pass(&mut self, bits: &mut PassBits<'_>, plane: u32) {
        let stride = self.width + 2;
        for stripe in (0..self.height).step_by(4) {
            for x in 0..self.width {
                for y in stripe..(stripe + 4).min(self.height) {
                    let place = (y + 1) * stride + x + 1;
                    let flags = self.seen(place, y);
                    if flags & SIGNIFICANT != 0 || flags & NEIGHBORS == 0 {
                        continue;
                    }
                    let context = ZERO_CONTEXTS[self.table][usize::from(flags & NEIGHBORS)];
                    if self.bit(bits, usize::from(context)) == 1 {
                        let negative = self.sign(bits, place, y);
                        self.mark(place, y * self.width + x, negative, plane);
                    }
                    self.flags[place] |= VISITED;
                }
            }
        }
    }

    /// Read one more bit of each coefficient that was significant before
    /// this bit-plane (T.800 D.3.3).
    fn refinement_pass(&mut self, bits: &mut PassBits<'_>, plane: u32) {
        let stride = self.width + 2;
        for stripe in (0..self.height).step_by(4) {
            for x in 0..self.width {
                for y in stripe..(stripe + 4).min(self.height) {
                    let place = (y + 1) * stride + x + 1;
                    let flags = self.seen(place, y);
                    if flags & (SIGNIFICANT | VISITED) != SIGNIFICANT {
                        continue;
                    }
                    let context = if flags & REFINED != 0 {
                        16
                    } else if flags & NEIGHBORS != 0 {
                        15
                    } else {
                        14
                    };
                    // The half kept below the last bit read moves down
                    // one plane, above or below where it was.
                    let half = 1 << plane;
                    let index = y * self.width + x;
                    self.magnitudes[index] = if self.bit(bits, context) == 1 {
                        self.magnitudes[index].wrapping_add(half)
                    } else {
                        self.magnitudes[index].wrapping_sub(half)
                    };
                    self.flags[place] |= REFINED;
                }
            }
        }
    }

    /// Code every coefficient the other two passes left (T.800 D.3.4).
    fn cleanup_pass(&mut self, bits: &mut PassBits<'_>, plane: u32) {
        let stride = self.width + 2;
        for stripe in (0..self.height).step_by(4) {
            for x in 0..self.width {
                let mut first = stripe;
                // A whole column of four with nothing significant in or
                // around it is coded as a run.
                let quiet = stripe + 4 <= self.height
                    && (stripe..stripe + 4).all(|y| {
                        let place = (y + 1) * stride + x + 1;
                        self.seen(place, y) & (SIGNIFICANT | VISITED | NEIGHBORS) == 0
                    });
                if quiet {
                    if self.bit(bits, RUN_CONTEXT) == 0 {
                        continue;
                    }
                    let skipped =
                        self.bit(bits, UNIFORM_CONTEXT) << 1 | self.bit(bits, UNIFORM_CONTEXT);
                    let y = stripe + skipped as usize;
                    let place = (y + 1) * stride + x + 1;
                    let negative = self.sign(bits, place, y);
                    self.mark(place, y * self.width + x, negative, plane);
                    first = y + 1;
                }
                for y in first..(stripe + 4).min(self.height) {
                    let place = (y + 1) * stride + x + 1;
                    let flags = self.seen(place, y);
                    if flags & (SIGNIFICANT | VISITED) != 0 {
                        self.flags[place] &= !VISITED;
                        continue;
                    }
                    let context = ZERO_CONTEXTS[self.table][usize::from(flags & NEIGHBORS)];
                    if self.bit(bits, usize::from(context)) == 1 {
                        let negative = self.sign(bits, place, y);
                        self.mark(place, y * self.width + x, negative, plane);
                    }
                }
            }
        }
    }

    /// Put the decoded coefficients where the block lies in its
    /// component's plane.
    fn store(
        &self,
        block: &Block,
        band: &Band,
        plane: &mut Plane,
        stride: usize,
        region_shift: u32,
    ) {
        let flags_stride = self.width + 2;
        for y in 0..block.height {
            let row = (band.offset_y + block.y + y) * stride + band.offset_x + block.x;
            for x in 0..block.width {
                let mut magnitude = self.magnitudes[y * block.width + x];
                if magnitude == 0 {
                    continue;
                }
                // A coefficient of a region of interest was shifted up
                // past every other one.
                if region_shift > 0 && magnitude >> 1 >= 1 << region_shift {
                    magnitude >>= region_shift;
                }
                let negative = self.flags[(y + 1) * flags_stride + x + 1] & NEGATIVE != 0;
                match plane {
                    Plane::Whole(values) => {
                        let value = (magnitude >> 1) as i32;
                        values[row + x] = if negative { -value } else { value };
                    }
                    Plane::Real(values) => {
                        let value = magnitude as f32 * 0.5 * band.step;
                        values[row + x] = if negative { -value } else { value };
                    }
                }
            }
        }
    }
}

// ---------------------------------------------------------------------
// The inverse wavelet transform (T.800 annex F).
// ---------------------------------------------------------------------

/// One component's coefficients, and after the transform its samples:
/// whole numbers for the wavelet that loses nothing, fractions otherwise.
enum Plane {
    Whole(Vec<i32>),
    Real(Vec<f32>),
}

/// The rows of one resolution while its columns are transformed: the
/// low-pass rows come first, then the high-pass rows.
struct Rows {
    stride: usize,
    width: usize,
    /// The coordinate of the first row, which decides which rows are
    /// low-pass: the even ones.
    first: usize,
    count: usize,
    lows: usize,
}

impl Rows {
    /// Where the row with a coordinate is kept.
    fn row(&self, coordinate: usize) -> usize {
        if coordinate.is_multiple_of(2) {
            coordinate / 2 - self.first.div_ceil(2)
        } else {
            self.lows + coordinate / 2 - self.first / 2
        }
    }

    /// The coordinate inside the rows that one outside them mirrors.
    fn inside(&self, coordinate: isize) -> usize {
        let (first, last) = (self.first as isize, (self.first + self.count - 1) as isize);
        (if coordinate < first {
            2 * first - coordinate
        } else if coordinate > last {
            2 * last - coordinate
        } else {
            coordinate
        }) as usize
    }

    /// Change each row of one parity from itself and the rows above and
    /// below it.
    fn step<T: Copy>(
        &self,
        plane: &mut [T],
        scratch: &mut [T],
        even: bool,
        change: impl Fn(T, T, T) -> T,
    ) {
        let width = self.width;
        for coordinate in self.first..self.first + self.count {
            if (coordinate % 2 == 0) != even {
                continue;
            }
            let target = self.row(coordinate) * self.stride;
            let above = self.row(self.inside(coordinate as isize - 1)) * self.stride;
            let below = self.row(self.inside(coordinate as isize + 1)) * self.stride;
            scratch[..width].copy_from_slice(&plane[target..target + width]);
            let sides = plane[above..above + width]
                .iter()
                .zip(&plane[below..below + width]);
            for (value, (&above, &below)) in scratch[..width].iter_mut().zip(sides) {
                *value = change(*value, above, below);
            }
            plane[target..target + width].copy_from_slice(&scratch[..width]);
        }
    }

    /// Put the rows in the order of their coordinates.
    fn interleave<T: Copy>(&self, plane: &mut [T], scratch: &mut [T]) {
        let width = self.width;
        let mut placed = vec![false; self.count];
        for start in 0..self.count {
            if placed[start] {
                continue;
            }
            scratch[..width].copy_from_slice(&plane[start * self.stride..][..width]);
            let mut current = start;
            loop {
                placed[current] = true;
                let source = self.row(self.first + current);
                if source == start {
                    plane[current * self.stride..][..width].copy_from_slice(&scratch[..width]);
                    break;
                }
                plane.copy_within(
                    source * self.stride..source * self.stride + width,
                    current * self.stride,
                );
                current = source;
            }
        }
    }
}

/// Change each sample of one parity in a line from itself and its two
/// neighbors, mirroring the line at its ends. `first` is the coordinate
/// of the line's first sample.
fn step_line<T: Copy>(line: &mut [T], first: usize, even: bool, change: impl Fn(T, T, T) -> T) {
    let count = line.len();
    let mut index = usize::from(first.is_multiple_of(2) != even);
    while index < count {
        let before = line[if index == 0 { 1 } else { index - 1 }];
        let after = line[if index + 1 == count {
            count - 2
        } else {
            index + 1
        }];
        line[index] = change(line[index], before, after);
        index += 2;
    }
}

// The lifting steps of the 9-7 wavelet (T.800 table F.4).
const ALPHA: f32 = -1.586_134_3;
const BETA: f32 = -0.052_980_12;
const GAMMA: f32 = 0.882_911_1;
const DELTA: f32 = 0.443_506_85;
const SCALE: f32 = 1.230_174_1;

/// A kind of sample the inverse wavelet transform works on.
trait Lifted: Copy + Default {
    /// A lone sample with an odd coordinate.
    fn halved(self) -> Self;
    /// Undo the transform along a line whose low-pass and high-pass
    /// samples are already in the order of their coordinates.
    fn lift_line(line: &mut [Self], first: usize);
    /// Undo the transform down the rows, which are not yet in order.
    fn lift_rows(plane: &mut [Self], rows: &Rows, scratch: &mut [Self]);
}

impl Lifted for i32 {
    fn halved(self) -> Self {
        self >> 1
    }

    fn lift_line(line: &mut [Self], first: usize) {
        step_line(line, first, true, |value, before, after| {
            value.wrapping_sub(before.wrapping_add(after).wrapping_add(2) >> 2)
        });
        step_line(line, first, false, |value, before, after| {
            value.wrapping_add(before.wrapping_add(after) >> 1)
        });
    }

    fn lift_rows(plane: &mut [Self], rows: &Rows, scratch: &mut [Self]) {
        rows.step(plane, scratch, true, |value, above, below| {
            value.wrapping_sub(above.wrapping_add(below).wrapping_add(2) >> 2)
        });
        rows.step(plane, scratch, false, |value, above, below| {
            value.wrapping_add(above.wrapping_add(below) >> 1)
        });
    }
}

impl Lifted for f32 {
    fn halved(self) -> Self {
        self * 0.5
    }

    fn lift_line(line: &mut [Self], first: usize) {
        step_line(line, first, true, |value, _, _| value * SCALE);
        step_line(line, first, false, |value, _, _| value / SCALE);
        step_line(line, first, true, |value, a, b| value - DELTA * (a + b));
        step_line(line, first, false, |value, a, b| value - GAMMA * (a + b));
        step_line(line, first, true, |value, a, b| value - BETA * (a + b));
        step_line(line, first, false, |value, a, b| value - ALPHA * (a + b));
    }

    fn lift_rows(plane: &mut [Self], rows: &Rows, scratch: &mut [Self]) {
        rows.step(plane, scratch, true, |value, _, _| value * SCALE);
        rows.step(plane, scratch, false, |value, _, _| value / SCALE);
        rows.step(plane, scratch, true, |value, a, b| value - DELTA * (a + b));
        rows.step(plane, scratch, false, |value, a, b| value - GAMMA * (a + b));
        rows.step(plane, scratch, true, |value, a, b| value - BETA * (a + b));
        rows.step(plane, scratch, false, |value, a, b| value - ALPHA * (a + b));
    }
}

/// Turn a component's coefficients into its samples, one resolution at a
/// time: each resolution's sub-bands lie beside and below the resolution
/// under it, and are combined with it in place.
fn inverse_transform<T: Lifted>(plane: &mut [T], stride: usize, resolutions: &[Resolution]) {
    let longest = resolutions
        .last()
        .map_or(0, |last| last.width.max(last.height));
    let mut scratch = vec![T::default(); longest];
    for pair in resolutions.windows(2) {
        let (low, full) = (&pair[0], &pair[1]);
        let (width, height) = (full.width, full.height);
        if width == 0 || height == 0 {
            continue;
        }
        let first = (full.x0 % 2) as usize;
        for y in 0..height {
            let row = &mut plane[y * stride..y * stride + width];
            if width == 1 {
                if first == 1 {
                    row[0] = row[0].halved();
                }
                continue;
            }
            let (mut next_low, mut next_high) = (0, low.width);
            for (index, value) in scratch[..width].iter_mut().enumerate() {
                let next = if (first + index).is_multiple_of(2) {
                    &mut next_low
                } else {
                    &mut next_high
                };
                *value = row[*next];
                *next += 1;
            }
            T::lift_line(&mut scratch[..width], first);
            row.copy_from_slice(&scratch[..width]);
        }
        let rows = Rows {
            stride,
            width,
            first: (full.y0 % 2) as usize,
            count: height,
            lows: low.height,
        };
        if height == 1 {
            if rows.first == 1 {
                for value in &mut plane[..width] {
                    *value = value.halved();
                }
            }
            continue;
        }
        T::lift_rows(plane, &rows, &mut scratch);
        rows.interleave(plane, &mut scratch);
    }
}

// ---------------------------------------------------------------------
// A tile: from packets to the picture's samples.
// ---------------------------------------------------------------------

fn decode_tile(
    header: &Header,
    index: usize,
    settings: &Settings,
    body: &[u8],
    picture: &mut Picture,
) -> Decoded<()> {
    let column = (index % header.tiles_across) as u64;
    let row = (index / header.tiles_across) as u64;
    let tile = [
        (header.tile_x0 + column * header.tile_width).max(header.x0),
        (header.tile_y0 + row * header.tile_height).max(header.y0),
        (header.tile_x0 + (column + 1) * header.tile_width).min(header.x1),
        (header.tile_y0 + (row + 1) * header.tile_height).min(header.y1),
    ];
    let mut budget = MAX_PARTS;
    let mut components = Vec::with_capacity(header.components.len());
    for (index, size) in header.components.iter().enumerate() {
        let coding = settings.coding[index].as_ref().ok_or(CORRUPT)?;
        let quantization = settings.quantization[index].as_ref().ok_or(CORRUPT)?;
        components.push(TileComponent::new(
            tile,
            size,
            coding,
            quantization,
            settings.region_shift[index],
            &mut budget,
        )?);
    }
    read_packets(&mut components, settings, body);

    // Each component's samples, and its width.
    let mut decoder = BlockDecoder::default();
    let mut planes: Vec<(Plane, usize)> = Vec::with_capacity(components.len());
    for component in components {
        let (width, height) = (component.width, component.height);
        let mut plane = if component.reversible {
            Plane::Whole(vec![0; width * height])
        } else {
            Plane::Real(vec![0.0; width * height])
        };
        for resolution in &component.resolutions {
            for precinct in &resolution.precincts {
                for (band, part) in resolution.bands.iter().zip(&precinct.bands) {
                    for block in &part.blocks {
                        if block.passes > 0 && decoder.decode(block, band, component.style) {
                            decoder.store(block, band, &mut plane, width, component.region_shift);
                        }
                    }
                }
            }
        }
        match &mut plane {
            Plane::Whole(values) => inverse_transform(values, width, &component.resolutions),
            Plane::Real(values) => inverse_transform(values, width, &component.resolutions),
        }
        planes.push((plane, width));
    }

    if settings.color_transform && planes.len() >= 3 {
        undo_color_transform(&mut planes);
    }

    for (index, ((plane, width), size)) in planes.iter().zip(&header.components).enumerate() {
        if *width == 0 {
            continue;
        }
        let (left, top) = (tile[0].div_ceil(size.dx), tile[1].div_ceil(size.dy));
        let rows = match plane {
            Plane::Whole(values) => values.len() / width,
            Plane::Real(values) => values.len() / width,
        };
        if rows == 0 {
            continue;
        }
        // A sample's byte: the middle of its range is added back, and
        // more than eight bits are spread over 0 to 255.
        let middle = 1_i32 << (size.depth - 1);
        let highest = (1_i32 << size.depth) - 1;
        let to_byte = |value: i32| -> u8 {
            let value = value.saturating_add(middle).clamp(0, highest);
            if size.depth > 8 {
                ((value * 255 + highest / 2) / highest) as u8
            } else {
                value as u8
            }
        };
        for y in tile[1]..tile[3] {
            let source = ((y / size.dy).max(top) - top).min(rows as u64 - 1) as usize * width;
            let target = (y - header.y0) as usize * picture.width;
            for x in tile[0]..tile[2] {
                let across = ((x / size.dx).max(left) - left).min(*width as u64 - 1) as usize;
                let value = match plane {
                    Plane::Whole(values) => values[source + across],
                    Plane::Real(values) => values[source + across].round() as i32,
                };
                let place = (target + (x - header.x0) as usize) * picture.count + index;
                picture.samples[place] = to_byte(value);
            }
        }
    }
    Ok(())
}

/// Turn the first three components from luminance and two color
/// differences back into red, green, and blue (T.800 annex G).
fn undo_color_transform(planes: &mut [(Plane, usize)]) {
    let [(first, _), (second, _), (third, _), ..] = planes else {
        return;
    };
    match (first, second, third) {
        (Plane::Whole(first), Plane::Whole(second), Plane::Whole(third))
            if first.len() == second.len() && first.len() == third.len() =>
        {
            for ((y, cb), cr) in first.iter_mut().zip(second).zip(third) {
                let green = y.wrapping_sub(cb.wrapping_add(*cr) >> 2);
                let red = cr.wrapping_add(green);
                let blue = cb.wrapping_add(green);
                (*y, *cb, *cr) = (red, green, blue);
            }
        }
        (Plane::Real(first), Plane::Real(second), Plane::Real(third))
            if first.len() == second.len() && first.len() == third.len() =>
        {
            for ((y, cb), cr) in first.iter_mut().zip(second).zip(third) {
                let red = *y + 1.402 * *cr;
                let green = *y - 0.344_136 * *cb - 0.714_136 * *cr;
                let blue = *y + 1.772 * *cb;
                (*y, *cb, *cr) = (red, green, blue);
            }
        }
        _ => {}
    }
}
