"""Tests for rectangle redaction."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from plain_open_pdf.adapters.document.engine.content.editing import (
    redact_page_rectangles,
    replace_text_span,
)
from plain_open_pdf.adapters.document.engine.document import EngineDocument
from plain_open_pdf.application.document import redaction
from plain_open_pdf.domains.document.models import (
    PdfRedactionReport,
    PdfTextSpan,
)
from plain_open_pdf.gui.views.workflows.text_editing import redaction_warning


class _FakeDocument:
    """Minimal stand-in exposing only what redact_rectangles reads."""

    def __init__(self, page_count: int) -> None:
        self.page_count = page_count


class _RecordingApplier:
    """Record whether the redaction operation was reached."""

    def __init__(self) -> None:
        self.called = False

    def __call__(
        self,
        document: object,
        page_index: int,
        rectangles: Sequence[tuple[float, float, float, float]],
    ) -> PdfRedactionReport | None:
        self.called = True
        return PdfRedactionReport(kept_images=1)


def test_out_of_range_page_index_raises() -> None:
    with pytest.raises(ValueError, match="out of range"):
        redaction.redact_rectangles(
            _FakeDocument(2),
            5,
            [(0, 0, 1, 1)],
            apply_redactions=_RecordingApplier(),
        )


def test_empty_rectangles_return_none_without_invoking_adapter() -> None:
    applier = _RecordingApplier()

    result = redaction.redact_rectangles(
        _FakeDocument(2),
        0,
        [],
        apply_redactions=applier,
    )

    assert result is None
    assert applier.called is False


def test_non_empty_rectangles_delegate_to_the_applier() -> None:
    applier = _RecordingApplier()

    result = redaction.redact_rectangles(
        _FakeDocument(2),
        0,
        [(0, 0, 1, 1)],
        apply_redactions=applier,
    )

    assert result == PdfRedactionReport(kept_images=1)
    assert applier.called is True


def _pdf(objects: dict[int, bytes]) -> bytes:
    """Assemble a PDF file from numbered object bodies; object 1 is the root."""
    data = bytearray(b"%PDF-1.7\n")
    offsets = {}
    for number, body in objects.items():
        offsets[number] = len(data)
        data += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(data)
    data += b"xref\n"
    for number, offset in offsets.items():
        data += b"%d 1\n%010d 00000 n \n" % (number, offset)
    size = max(objects) + 1
    data += b"trailer\n<< /Root 1 0 R /Size %d >>\n" % size
    data += b"startxref\n%d\n%%%%EOF\n" % start
    return bytes(data)


def _stream(entries: bytes, content: bytes) -> bytes:
    head = b"<< %s /Length %d >>\nstream\n" % (entries, len(content))
    return head + content + b"\nendstream"


_IMAGE = _stream(
    b"/Type /XObject /Subtype /Image /Width 12 /Height 1"
    b" /ColorSpace /DeviceGray /BitsPerComponent 8",
    b"SECRETPIXELS",
)


def _shared_image_pdf(second_page_content: bytes) -> bytes:
    """Two 400-point pages whose shared resources name one image.

    The first page draws the image in its bottom left 100 points.
    """
    return _pdf(
        {
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Count 2 /Kids [3 0 R 4 0 R]"
            b" /MediaBox [0 0 400 400]"
            b" /Resources << /XObject << /Im 7 0 R >> >> >>",
            3: b"<< /Type /Page /Parent 2 0 R /Contents 5 0 R >>",
            4: b"<< /Type /Page /Parent 2 0 R /Contents 6 0 R >>",
            5: _stream(b"", b"q 100 0 0 100 0 0 cm /Im Do Q"),
            6: _stream(b"", second_page_content),
            7: _IMAGE,
        },
    )


#: The first page's image in app page space, whose y grows downward.
_IMAGE_BOX = (-1.0, 299.0, 101.0, 401.0)


def test_redaction_removes_an_image_shared_resources_still_name() -> None:
    document = EngineDocument.from_bytes(_shared_image_pdf(b"0 0 9 9 re f"))

    report = redact_page_rectangles(document, 0, [_IMAGE_BOX])

    assert report == PdfRedactionReport()
    assert b"SECRETPIXELS" not in document.native.save()


def test_redaction_reports_an_image_another_page_still_shows() -> None:
    document = EngineDocument.from_bytes(
        _shared_image_pdf(b"q 50 0 0 50 0 0 cm /Im Do Q"),
    )

    report = redact_page_rectangles(document, 0, [_IMAGE_BOX])

    assert report == PdfRedactionReport(still_used=1)
    assert report is not None
    assert report.left_in_file == 1
    assert b"SECRETPIXELS" in document.native.save()


def _annotated_pdf() -> bytes:
    """One page with a note annotation over its bottom left corner."""
    return _pdf(
        {
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 400]"
            b" /Annots [4 0 R] >>",
            4: b"<< /Type /Annot /Subtype /FreeText /Rect [10 10 90 40]"
            b" /Contents (NOTESECRET) >>",
        },
    )


def test_redaction_removes_an_annotation_over_the_selection() -> None:
    document = EngineDocument.from_bytes(_annotated_pdf())

    report = redact_page_rectangles(document, 0, [(0.0, 350.0, 50.0, 400.0)])

    assert report == PdfRedactionReport(annotations=1)
    assert b"NOTESECRET" not in document.native.save()


def test_replacing_text_keeps_an_annotation_over_it() -> None:
    document = EngineDocument.from_bytes(_annotated_pdf())
    span = PdfTextSpan(
        page_index=0,
        span_index=0,
        text="old",
        bounds=(0.0, 350.0, 50.0, 400.0),
        origin=(0.0, 390.0),
        font_name="Helvetica",
        font_size=10.0,
        color=0,
    )

    assert replace_text_span(document, span=span, text="new") is True
    assert b"NOTESECRET" in document.native.save()


def test_redaction_warning_names_what_stays_in_the_file() -> None:
    assert redaction_warning(PdfRedactionReport(annotations=2)) == ""

    warning = redaction_warning(
        PdfRedactionReport(kept_images=1, still_used=2),
    )

    assert "1 image(s) partly inside the selection" in warning
    assert "2 image(s) or graphic(s)" in warning
    assert "nested too deeply" in redaction_warning(
        PdfRedactionReport(kept_forms=3),
    )
    assert "still in the file" in warning
