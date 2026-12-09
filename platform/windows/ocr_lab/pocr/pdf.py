"""Write small PDFs whose text is set in an embedded TrueType font.

The PDF engine's own `insert_text` draws only the standard 14 fonts, which
all come out in one typeface. Training pages need hundreds, so this writes
the PDF directly: the font file goes in whole, and each character is shown
by its glyph number.

Only what the lab needs is written: one page, lines of text at given
places, no kerning or ligatures.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import TYPE_CHECKING

from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

if TYPE_CHECKING:
    from pathlib import Path

_PDF_UNITS = 1000


@dataclass(frozen=True, slots=True)
class Face:
    """One font, ready to embed.

    Attributes:
        name: A PostScript-style name for the font.
        data: The bytes of the TrueType file.
        glyphs: The glyph number of each character the font has.
        widths: The advance of each glyph, in thousandths of the font size.
        ascent: How far the tallest letters rise above the baseline, in
            thousandths of the font size.
        descent: How far letters drop below it, as a negative number.

    """

    name: str
    data: bytes
    glyphs: dict[str, int]
    widths: dict[int, int]
    ascent: int
    descent: int

    def has(self, text: str) -> bool:
        """Return whether the font has a glyph for every character."""
        return all(character in self.glyphs for character in text)

    def width(self, text: str, size: float) -> float:
        """Return the width of `text` in points at `size`."""
        units = sum(self.widths[self.glyphs[character]] for character in text)
        return units * size / _PDF_UNITS


def load_face(path: Path, *, weight: float | None = None) -> Face | None:
    """Read a TrueType file, at one weight when it is a variable font.

    Returns:
        The face, or None when the file has no TrueType outlines or no
        Unicode character map.

    """
    font = TTFont(path)
    if "glyf" not in font:
        return None
    if "fvar" in font:
        # A variable font holds a range of designs; fix every axis so that
        # the file holds one, as an ordinary font does.
        place = {axis.axisTag: axis.defaultValue for axis in font["fvar"].axes}
        if weight is not None and "wght" in place:
            axis = next(a for a in font["fvar"].axes if a.axisTag == "wght")
            place["wght"] = min(max(weight, axis.minValue), axis.maxValue)
        font = instancer.instantiateVariableFont(font, place)
    character_map = font.getBestCmap()
    if not character_map:
        return None
    order = {name: number for number, name in enumerate(font.getGlyphOrder())}
    scale = _PDF_UNITS / font["head"].unitsPerEm
    metrics = font["hmtx"].metrics
    glyphs = {chr(code): order[name] for code, name in character_map.items()}
    widths = {
        order[name]: round(advance * scale)
        for name, (advance, _) in metrics.items()
    }
    buffer = io.BytesIO()
    font.save(buffer)
    suffix = "" if weight is None else f"-{round(weight)}"
    return Face(
        name=path.stem.replace("[", "-").replace("]", "").replace(",", "-")
        + suffix,
        data=buffer.getvalue(),
        glyphs=glyphs,
        widths=widths,
        ascent=round(font["hhea"].ascent * scale),
        descent=round(font["hhea"].descent * scale),
    )


@dataclass(frozen=True, slots=True)
class Line:
    """One line of text on a page: where its baseline starts, and its size."""

    text: str
    x: float
    y: float
    size: float


def page_pdf(
    face: Face, width: float, height: float, lines: list[Line]
) -> bytes:
    """Return a one-page PDF showing `lines` in `face`.

    Coordinates are points from the page's bottom left, as PDF has them.
    """
    content = bytearray(b"BT\n")
    for line in lines:
        codes = "".join(f"{face.glyphs[c]:04X}" for c in line.text)
        content += (
            f"/F1 {line.size:.3f} Tf 1 0 0 1 {line.x:.3f} {line.y:.3f} Tm "
            f"<{codes}> Tj\n"
        ).encode("ascii")
    content += b"ET\n"
    used = sorted({face.glyphs[c] for line in lines for c in line.text})
    glyph_widths = " ".join(f"{glyph} [{face.widths[glyph]}]" for glyph in used)
    name = face.name
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width:.3f} "
            f"{height:.3f}] /Contents 4 0 R "
            "/Resources << /Font << /F1 5 0 R >> >> >>"
        ).encode("ascii"),
        _stream(b"", bytes(content)),
        (
            f"<< /Type /Font /Subtype /Type0 /BaseFont /{name} "
            "/Encoding /Identity-H /DescendantFonts [6 0 R] "
            "/ToUnicode 9 0 R >>"
        ).encode("ascii"),
        (
            f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /{name} "
            "/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) "
            "/Supplement 0 >> /FontDescriptor 7 0 R /CIDToGIDMap /Identity "
            f"/DW 500 /W [{glyph_widths}] >>"
        ).encode("ascii"),
        (
            f"<< /Type /FontDescriptor /FontName /{name} /Flags 4 "
            f"/FontBBox [-1000 {face.descent} 2000 {face.ascent}] "
            f"/ItalicAngle 0 /Ascent {face.ascent} /Descent {face.descent} "
            f"/CapHeight {face.ascent} /StemV 80 /FontFile2 8 0 R >>"
        ).encode("ascii"),
        _stream(f"/Length1 {len(face.data)}".encode("ascii"), face.data),
        _stream(b"", _to_unicode(face, lines)),
    ]
    out = bytearray(b"%PDF-1.7\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii")
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode("ascii")
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{start}\n%%EOF\n"
    ).encode("ascii")
    return bytes(out)


def _to_unicode(face: Face, lines: list[Line]) -> bytes:
    """Return a character map from glyph numbers back to the text.

    With it, the PDF engine reads the page's text and word boxes, which
    gives the truth a recognized page is compared with.
    """
    pairs = sorted(
        {(face.glyphs[c], ord(c)) for line in lines for c in line.text},
    )
    rows = [f"<{glyph:04X}> <{code:04X}>" for glyph, code in pairs]
    chunks = [rows[at : at + 100] for at in range(0, len(rows), 100)]
    parts = [
        "/CIDInit /ProcSet findresource begin",
        "12 dict begin",
        "begincmap",
        "/CMapName /Adobe-Identity-UCS def",
        "/CMapType 2 def",
        "1 begincodespacerange",
        "<0000> <FFFF>",
        "endcodespacerange",
    ]
    for chunk in chunks:
        parts += [f"{len(chunk)} beginbfchar", *chunk, "endbfchar"]
    parts += [
        "endcmap",
        "CMapName currentdict /CMap defineresource pop",
        "end",
        "end",
        "",
    ]
    return "\n".join(parts).encode("ascii")


def _stream(entries: bytes, data: bytes) -> bytes:
    """Return a stream object's body."""
    head = (
        b"<< " + entries + f" /Length {len(data)} >>\nstream\n".encode("ascii")
    )
    return head + data + b"\nendstream"
