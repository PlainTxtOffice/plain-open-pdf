//! Images stored with `JBIG2Decode`, at the public library boundary.
//!
//! The JBIG2 streams here were made by the encoders in the crate's own
//! tests (`src/filter/jbig2_tests.rs`), and Ghostscript and Xpdf decode
//! them to the same pictures.

mod common;

use plain_open_pdf_engine::Document;

/// A 20 by 12 page with one generic region, arithmetic coded, whose rows
/// partly repeat the rows above them.
const GENERIC: &str = "0000000030000100000013000000140000000c00000000000000000000000000000126000100000030000000140000000c0000000000000000000803fffdff02fefefebff6fb24a02f4175dff95593bffc38ff2e5be3cfffac";

/// What `GENERIC` holds, with `#` for the pixels JBIG2 calls black.
const GENERIC_PICTURE: [&str; 12] = [
    "....................",
    "....................",
    "...........#....####",
    "....####......#####.",
    "...................#",
    "...................#",
    "...................#",
    "............########",
    "......###..........#",
    "..##################",
    ".....#########....##",
    "...##########.......",
];

/// A symbol dictionary of three symbols, for a `/JBIG2Globals` stream.
const SYMBOLS: &str =
    "0000000100000100000020000003fffdff02fefefe000000030000000355565d30bfbfd60b80b6980bffac";

/// A 30 by 20 page with one text region, which places symbols of the
/// dictionary in `SYMBOLS` six times.
const TEXT: &str = "00000000300001000000130000001e0000001400000000000000000000000000000206200101000000220000001e00000014000000000000000000001000000006a2c537ef7343454c3fffac";

/// What `TEXT` holds when it is decoded with `SYMBOLS`.
const TEXT_PICTURE: [&str; 20] = [
    "..............................",
    "..............................",
    ".###.#.......##...............",
    ".#.#.#......#..#..............",
    ".###.#......#.................",
    ".#.#.####...#..#..............",
    ".............##...............",
    "..............................",
    "..............................",
    "..............................",
    "..............................",
    ".....###...........###........",
    ".....#.##..........#.#........",
    ".....###...........###........",
    ".....#.##..........#.#........",
    "......##......................",
    "..............................",
    "..............................",
    "..............................",
    "..............................",
];

fn unhex(text: &str) -> Vec<u8> {
    let digit = |byte: u8| (byte as char).to_digit(16).expect("hex digit") as u8;
    let pairs = text.as_bytes().chunks(2);
    pairs
        .map(|pair| digit(pair[0]) << 4 | digit(pair[1]))
        .collect()
}

/// An object that is a stream: its dictionary's entries and its data.
fn stream(entries: &str, data: &[u8]) -> Vec<u8> {
    let head = format!("<< {entries} /Length {} >>\nstream\n", data.len());
    [head.as_bytes(), data, b"\nendstream"].concat()
}

/// A one-page document that draws an image over the whole page, one
/// point for each pixel. The image is object 5, given as the entries of
/// its dictionary after its size and as its data; `others` are the
/// objects from 6 up.
fn document(
    (width, height): (usize, usize),
    before: &str,
    image: (&str, &[u8]),
    others: &[Vec<u8>],
) -> Document {
    let content = format!("{before} q {width} 0 0 {height} 0 0 cm /Im0 Do Q");
    let mut objects: Vec<Vec<u8>> = vec![
        b"<< /Type /Catalog /Pages 2 0 R >>".to_vec(),
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>".to_vec(),
        format!(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] /Contents 4 0 R \
             /Resources << /XObject << /Im0 5 0 R >> >> >>"
        )
        .into_bytes(),
        stream("", content.as_bytes()),
        stream(
            &format!(
                "/Subtype /Image /Width {width} /Height {height} {}",
                image.0
            ),
            image.1,
        ),
    ];
    objects.extend(others.iter().cloned());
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

/// The entries of a JBIG2 image in black and white.
const GRAY: &str = "/Filter /JBIG2Decode /ColorSpace /DeviceGray /BitsPerComponent 1";

/// The page as rows of text: `#` for black, `.` for white, `r` for red,
/// and `?` for anything else.
fn rendered(document: &mut Document) -> Vec<String> {
    common::assert_regions_match(document, 0, 1.0);
    let image = document.render_page(0, 1.0).unwrap();
    (0..image.height())
        .map(|y| {
            (0..image.width())
                .map(|x| match image.pixel(x, y).unwrap() {
                    [0, 0, 0, 255] => '#',
                    [255, 255, 255, 255] => '.',
                    [255, 0, 0, 255] => 'r',
                    _ => '?',
                })
                .collect()
        })
        .collect()
}

/// A page of the given size with nothing drawn on it.
fn white(width: usize, height: usize) -> Vec<String> {
    vec![".".repeat(width); height]
}

#[test]
fn draws_a_jbig2_image_without_globals() {
    let data = unhex(GENERIC);
    let mut drawn = document((20, 12), "", (GRAY, &data), &[]);
    assert_eq!(rendered(&mut drawn), GENERIC_PICTURE);
    // Larger, each pixel of the image covers a square of the page.
    let image = drawn.render_page(0, 3.0).unwrap();
    assert_eq!(image.pixel(11 * 3 + 1, 2 * 3 + 1), Some([0, 0, 0, 255]));
    assert_eq!(image.pixel(12 * 3 + 1, 2 * 3 + 1), Some([255; 4]));
}

#[test]
fn draws_a_jbig2_image_with_its_globals() {
    let (data, globals) = (unhex(TEXT), unhex(SYMBOLS));
    let entries = format!("{GRAY} /DecodeParms << /JBIG2Globals 6 0 R >>");
    let mut drawn = document((30, 20), "", (&entries, &data), &[stream("", &globals)]);
    assert_eq!(rendered(&mut drawn), TEXT_PICTURE);

    // The filters and their parameters in arrays, the parameters through
    // a reference, and the globals stream itself filtered.
    let hex = |data: &[u8]| -> Vec<u8> {
        let digits: String = data.iter().map(|byte| format!("{byte:02x}")).collect();
        digits.into_bytes()
    };
    let entries = "/ColorSpace /DeviceGray /BitsPerComponent 1 \
                   /Filter [/ASCIIHexDecode /JBIG2Decode] /DecodeParms [null 7 0 R]";
    let others = [
        stream("/Filter /ASCIIHexDecode", &hex(&globals)),
        b"<< /JBIG2Globals 6 0 R >>".to_vec(),
    ];
    let mut drawn = document((30, 20), "", (entries, &hex(&data)), &others);
    assert_eq!(rendered(&mut drawn), TEXT_PICTURE);
}

#[test]
fn a_jbig2_image_mask_paints_its_black_pixels() {
    let data = unhex(GENERIC);
    let mut drawn = document(
        (20, 12),
        "1 0 0 rg",
        ("/Filter /JBIG2Decode /ImageMask true", &data),
        &[],
    );
    let expected: Vec<String> = GENERIC_PICTURE
        .iter()
        .map(|row| row.replace('#', "r"))
        .collect();
    assert_eq!(rendered(&mut drawn), expected);
}

#[test]
fn a_jbig2_image_that_cannot_be_decoded_is_left_out() {
    let (data, globals) = (unhex(TEXT), unhex(SYMBOLS));
    // Without its globals the text region has no symbols.
    let mut drawn = document((30, 20), "", (GRAY, &data), &[]);
    assert_eq!(rendered(&mut drawn), white(30, 20));
    // Globals that are missing, that are not a stream, and that are
    // the image itself.
    for globals in ["9 0 R", "(text)", "5 0 R", "1 0 R"] {
        let entries = format!("{GRAY} /DecodeParms << /JBIG2Globals {globals} >>");
        let mut drawn = document((30, 20), "", (&entries, &data), &[]);
        assert_eq!(rendered(&mut drawn), white(30, 20), "{globals}");
    }
    // Globals streams that name each other as their own globals.
    let entries = format!("{GRAY} /DecodeParms << /JBIG2Globals 6 0 R >>");
    let first = "/Filter /JBIG2Decode /DecodeParms << /JBIG2Globals 7 0 R >>";
    let second = "/Filter /JBIG2Decode /DecodeParms << /JBIG2Globals 6 0 R >>";
    let others = [stream(first, &globals), stream(second, &globals)];
    let mut drawn = document((30, 20), "", (&entries, &data), &others);
    assert_eq!(rendered(&mut drawn), white(30, 20));
    // Data cut short at every length, with and without the globals.
    for length in 0..data.len() {
        let others = [stream("", &globals)];
        let mut drawn = document((30, 20), "", (&entries, &data[..length]), &others);
        assert!(drawn.render_page(0, 1.0).is_ok(), "{length}");
    }
    for length in 0..globals.len() {
        let others = [stream("", &globals[..length])];
        let mut drawn = document((30, 20), "", (&entries, &data), &others);
        assert!(drawn.render_page(0, 1.0).is_ok(), "{length}");
    }
}

#[test]
fn hostile_jbig2_sizes_and_references_return_at_once() {
    let started = std::time::Instant::now();
    let generic = unhex(GENERIC);
    // A page of four thousand million pixels each way, and a region of
    // that size on the small page.
    let mut huge_page = generic.clone();
    huge_page[11..19].copy_from_slice(&[0xFF, 0xFF, 0xFF, 0xFE, 0xFF, 0xFF, 0xFF, 0xFE]);
    let mut huge_region = generic.clone();
    huge_region[41..49].copy_from_slice(&[0x7F, 0xFF, 0xFF, 0xFF, 0x7F, 0xFF, 0xFF, 0xFF]);
    // A text region that refers to itself, to a later segment, and to
    // a segment that is not there, in place of its dictionary.
    let text = unhex(TEXT);
    let references = [2, 3, 200].map(|number| {
        let mut changed = text.clone();
        changed[36] = number;
        changed
    });
    // A dictionary that says it holds four thousand million symbols, and
    // a text region that says it places as many.
    let mut many_symbols = unhex(SYMBOLS);
    many_symbols[25..29].copy_from_slice(&[0xFF; 4]);
    let mut many_placed = text.clone();
    many_placed[61..65].copy_from_slice(&[0xFF; 4]);
    let globals = unhex(SYMBOLS);
    let entries = format!("{GRAY} /DecodeParms << /JBIG2Globals 6 0 R >>");
    let mut cases: Vec<(Vec<u8>, Vec<u8>)> = vec![
        (huge_page, Vec::new()),
        (huge_region, Vec::new()),
        (text.clone(), many_symbols),
        (many_placed, globals.clone()),
    ];
    cases.extend(references.map(|data| (data, globals.clone())));
    for (index, (data, globals)) in cases.iter().enumerate() {
        let mut drawn = document((30, 20), "", (&entries, data), &[stream("", globals)]);
        assert_eq!(rendered(&mut drawn), white(30, 20), "case {index}");
    }
    assert!(started.elapsed().as_secs() < 60);
}

#[test]
fn a_jbig2_image_whose_size_differs_from_its_data_keeps_its_rows_straight() {
    let data = unhex(GENERIC);
    // The dictionary says 24 by 15 where the data holds 20 by 12: the
    // picture stays at the top left, and the rest of the image is white.
    let mut drawn = document((24, 15), "", (GRAY, &data), &[]);
    let mut expected: Vec<String> = GENERIC_PICTURE
        .iter()
        .map(|row| format!("{row}...."))
        .collect();
    expected.extend(white(24, 3));
    assert_eq!(rendered(&mut drawn), expected);
    // The dictionary says 13 by 9: the picture is cut to that.
    let mut drawn = document((13, 9), "", (GRAY, &data), &[]);
    let expected: Vec<String> = GENERIC_PICTURE[..9]
        .iter()
        .map(|row| row[..13].to_string())
        .collect();
    assert_eq!(rendered(&mut drawn), expected);
}
