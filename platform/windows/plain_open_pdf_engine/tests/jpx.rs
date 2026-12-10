//! Images stored with `JPXDecode`, at the public library boundary.
//!
//! The JPEG 2000 files are those of `tests/fixtures/jpx`, whose README says
//! how they were made.

mod common;

use plain_open_pdf_engine::{Document, ObjectReference};

const GRAY: &[u8] = include_bytes!("fixtures/jpx/gray.jp2");
const RGB: &[u8] = include_bytes!("fixtures/jpx/rgb.jp2");
const OPACITY: &[u8] = include_bytes!("fixtures/jpx/opacity.jp2");
const PALETTE: &[u8] = include_bytes!("fixtures/jpx/palette.jp2");
const PALETTE_PICTURE: &[u8] = include_bytes!("fixtures/jpx/palette.rgb");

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

/// An object that is a stream: its dictionary's entries and its data.
fn stream(entries: &str, data: &[u8]) -> Vec<u8> {
    let head = format!("<< {entries} /Length {} >>\nstream\n", data.len());
    [head.as_bytes(), data, b"\nendstream"].concat()
}

/// A one-page document that draws an image over the whole page, one
/// point for each pixel. The image is object 5, given as the entries of
/// its dictionary after its size and as its data.
fn document((width, height): (usize, usize), entries: &str, data: &[u8]) -> Document {
    let content = format!("q {width} 0 0 {height} 0 0 cm /Im0 Do Q");
    let objects: Vec<Vec<u8>> = vec![
        b"<< /Type /Catalog /Pages 2 0 R >>".to_vec(),
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>".to_vec(),
        format!(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] /Contents 4 0 R \
             /Resources << /XObject << /Im0 5 0 R >> >> >>"
        )
        .into_bytes(),
        stream("", content.as_bytes()),
        stream(
            &format!("/Subtype /Image /Width {width} /Height {height} {entries}"),
            data,
        ),
    ];
    let mut file = b"%PDF-1.7\n".to_vec();
    let mut offsets = Vec::new();
    for (index, object) in objects.iter().enumerate() {
        offsets.push(file.len());
        file.extend(format!("{} 0 obj\n", index + 1).as_bytes());
        file.extend(object);
        file.extend(b"\nendobj\n");
    }
    let table = file.len();
    file.extend(format!("xref\n0 {}\n0000000000 65535 f \n", objects.len() + 1).as_bytes());
    for offset in offsets {
        file.extend(format!("{offset:010} 00000 n \n").as_bytes());
    }
    let size = objects.len() + 1;
    file.extend(
        format!("trailer\n<< /Root 1 0 R /Size {size} >>\nstartxref\n{table}\n%%EOF\n").as_bytes(),
    );
    Document::open(file).unwrap()
}

/// Check that the page shows the picture `color` gives for each pixel.
fn assert_page_shows(document: &mut Document, color: impl Fn(usize, usize) -> [u8; 3]) {
    common::assert_regions_match(document, 0, 1.0);
    let image = document.render_page(0, 1.0).unwrap();
    for y in 0..image.height() {
        for x in 0..image.width() {
            let [red, green, blue] = color(x, y);
            assert_eq!(
                image.pixel(x, y),
                Some([red, green, blue, 255]),
                "at {x}, {y}"
            );
        }
    }
}

fn source_color(x: usize, y: usize) -> [u8; 3] {
    [0, 1, 2].map(|channel| sample(x, y, channel))
}

#[test]
fn draws_a_jpeg_2000_image_whose_dictionary_names_only_the_filter() {
    // The color space and the depth come from the data.
    let mut drawn = document((40, 30), "/Filter /JPXDecode", RGB);
    assert_page_shows(&mut drawn, source_color);
    let mut gray = document((37, 29), "/Filter /JPXDecode", GRAY);
    assert_page_shows(&mut gray, |x, y| [sample(x, y, 0); 3]);
}

#[test]
fn draws_a_jpeg_2000_image_in_the_color_space_its_dictionary_gives() {
    let entries = "/Filter /JPXDecode /ColorSpace /DeviceRGB /BitsPerComponent 8";
    let mut drawn = document((40, 30), entries, RGB);
    assert_page_shows(&mut drawn, source_color);
    let entries = "/Filter /JPXDecode /ColorSpace /DeviceGray /BitsPerComponent 8";
    let mut gray = document((37, 29), entries, GRAY);
    assert_page_shows(&mut gray, |x, y| [sample(x, y, 0); 3]);
    // Gray samples the other way round.
    let entries = "/Filter /JPXDecode /ColorSpace /DeviceGray /Decode [1 0]";
    let mut inverted = document((37, 29), entries, GRAY);
    assert_page_shows(&mut inverted, |x, y| [255 - sample(x, y, 0); 3]);
}

#[test]
fn draws_a_jpeg_2000_image_behind_another_filter() {
    let digits: String = RGB.iter().map(|byte| format!("{byte:02x}")).collect();
    let entries = "/Filter [/ASCIIHexDecode /JPXDecode]";
    let mut drawn = document((40, 30), entries, digits.as_bytes());
    assert_page_shows(&mut drawn, source_color);
}

#[test]
fn leaves_out_opacity_and_applies_a_palette() {
    let mut drawn = document(
        (40, 30),
        "/Filter /JPXDecode /ColorSpace /DeviceRGB",
        OPACITY,
    );
    assert_page_shows(&mut drawn, source_color);
    let mut palette = document((40, 30), "/Filter /JPXDecode", PALETTE);
    assert_page_shows(&mut palette, |x, y| {
        let start = (y * 40 + x) * 3;
        [0, 1, 2].map(|channel| PALETTE_PICTURE[start + channel])
    });
}

#[test]
fn an_image_of_another_size_than_its_data_is_drawn_at_its_own() {
    // The dictionary says twice the size the data holds.
    let mut drawn = document((80, 60), "/Filter /JPXDecode", RGB);
    assert_page_shows(&mut drawn, |x, y| source_color(x / 2, y / 2));
}

#[test]
fn a_damaged_jpeg_2000_image_is_passed_over() {
    let mut drawn = document((40, 30), "/Filter /JPXDecode", &RGB[..60]);
    assert_page_shows(&mut drawn, |_, _| [255; 3]);
}

#[test]
fn a_jpeg_2000_stream_yields_its_samples() {
    let mut drawn = document((37, 29), "/Filter /JPXDecode", GRAY);
    let reference = ObjectReference {
        number: 5,
        generation: 0,
    };
    let samples = drawn.stream(reference).unwrap().unwrap();
    assert_eq!(samples.len(), 37 * 29);
    assert_eq!(samples[5 * 37 + 9], sample(9, 5, 0));
}
