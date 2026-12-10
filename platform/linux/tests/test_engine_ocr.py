"""Tests for the built-in OCR backend on real page images."""

from __future__ import annotations

import pytest

from plain_open_pdf.adapters.document.engine.content.text import (
    extract_page_words,
)
from plain_open_pdf.adapters.document.engine.document import (
    EngineDocument,
    fallback_font_candidates,
)
from plain_open_pdf.adapters.ocr.engine import (
    EngineOcrBackend,
    create_engine_ocr_backend,
    engine_name,
)
from test_page_redaction import _pdf, _stream

_LINES = (
    (40, 60, 14, "alpha beta gamma 2026"),
    (40, 100, 12, "The quick brown fox jumps over"),
    (40, 140, 12, "the lazy dog. Invoice #4417"),
)
#: The sample page's text uses a font that is not embedded, so it is drawn
#: with the fallback font. That comes from the system's DejaVu package, so
#: a machine without it has a blank sample page and nothing to recognize.
_needs_fallback_font = pytest.mark.skipif(
    not any(path.is_file() for path in fallback_font_candidates()),
    reason="the fallback font that draws the sample page is not installed",
)
#: A page 400 points wide and 300 high as it is displayed.
_VIEW = (400, 300)


def _page_pdf(rotation: int) -> bytes:
    """Return a page that displays `_LINES` upright at a given rotation.

    The page's content is drawn turned the other way, so that the rotation
    brings it upright: as a scanner's software does for a sheet fed
    sideways. Each line starts at (x, y) from the displayed page's top left.
    """
    width, height = _VIEW
    box = (width, height) if rotation in (0, 180) else (height, width)
    content = []
    for x, y, size, text in _LINES:
        # The text matrix that shows the line upright after the rotation,
        # and where the line's start lies on the unrotated page.
        matrix, start = {
            0: ("1 0 0 1", (x, height - y)),
            90: ("0 1 -1 0", (y, x)),
            180: ("-1 0 0 -1", (width - x, y)),
            270: ("0 -1 1 0", (height - y, width - x)),
        }[rotation]
        content.append(
            f"BT /F1 {size} Tf {matrix} {start[0]} {start[1]} Tm ({text}) Tj ET",
        )
    return _pdf(
        {
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
            3: (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {box[0]} {box[1]}] "
                f"/Rotate {rotation} /Contents 4 0 R /Resources << /Font << "
                "/F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> "
                ">> >> >>"
            ).encode(),
            4: _stream(b"", "\n".join(content).encode()),
        },
    )


@_needs_fallback_font
@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_words_are_read_and_placed_whichever_way_the_page_is_turned(
    rotation: int,
) -> None:
    document = EngineDocument.from_bytes(_page_pdf(rotation))
    page = document.load_page(0)
    assert (page.rect.width, page.rect.height) == _VIEW

    result = EngineOcrBackend().recognize_page(document, 0, language_codes=())

    assert result.page_index == 0
    assert result.engine_name == engine_name() == "plain-ocr/english-1"
    assert result.text == "\n".join(line[3] for line in _LINES)
    assert result.confidence is not None
    assert result.confidence > 90
    # The page has text of its own, so its words say where each one is, in
    # the same page space. The read words lie where they do.
    native = extract_page_words(page)
    assert [word[4] for word in result.words] == [word[4] for word in native]
    for read, truth in zip(result.words, native, strict=True):
        for mine, theirs in zip(read[:4], truth[:4], strict=True):
            assert mine == pytest.approx(theirs, abs=4.0), (read, truth)
    # Lines and words are numbered in reading order.
    assert [word[6] for word in result.words] == [0] * 4 + [1] * 6 + [2] * 5
    assert [word[7] for word in result.words[:4]] == [0, 1, 2, 3]


def test_a_blank_page_reads_as_nothing() -> None:
    document = EngineDocument.from_bytes(
        _pdf(
            {
                1: b"<< /Type /Catalog /Pages 2 0 R >>",
                2: b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
                3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
            },
        ),
    )

    result = create_engine_ocr_backend().recognize_page(
        document,
        0,
        language_codes=("eng",),
    )

    assert result.text == ""
    assert result.words == ()
    assert result.confidence is None
    assert result.language_codes == ("eng",)


def _scanned_pdf() -> bytes:
    """Return a page that is only a picture of `_LINES`, as a scan is."""
    source = EngineDocument.from_bytes(_page_pdf(0))
    scale = 200 / 72
    width, height, gray = source.native.render_page(0, scale, mode="L")
    image = _stream(
        (
            f"/Type /XObject /Subtype /Image /Width {width} /Height {height} "
            "/ColorSpace /DeviceGray /BitsPerComponent 8"
        ).encode(),
        gray,
    )
    draw = f"q {_VIEW[0]} 0 0 {_VIEW[1]} 0 0 cm /Scan Do Q".encode()
    return _pdf(
        {
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
            3: (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_VIEW[0]} "
                f"{_VIEW[1]}] /Contents 4 0 R "
                "/Resources << /XObject << /Scan 5 0 R >> >> >>"
            ).encode(),
            4: _stream(b"", draw),
            5: image,
        },
    )


@_needs_fallback_font
def test_a_scanned_page_becomes_searchable(tmp_path) -> None:
    from plain_open_pdf.application.document.session import PdfDocument

    pdf_path = tmp_path / "scan.pdf"
    pdf_path.write_bytes(_scanned_pdf())
    service = PdfDocument(ocr_backend=create_engine_ocr_backend())
    service.open_document(pdf_path)
    # The page is a picture: it has no text until it is read.
    assert service.page_text(0) == ""
    assert service.search("fox") == []

    service.run_ocr(0)

    assert service.page_text(0) == "\n".join(line[3] for line in _LINES)
    matches = service.search("fox")
    assert [match.page_index for match in matches] == [0]
    # "fox" is the fourth word of the line whose baseline is 100 points
    # down the page, set at 12 points.
    (left, top, right, bottom) = matches[0].rectangles[0]
    assert 125 < left < right < 165
    assert 85 < top < 100 < bottom + 3 < 110
