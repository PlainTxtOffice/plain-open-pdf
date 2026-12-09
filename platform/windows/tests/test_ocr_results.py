"""Tests for the OCR result collaborator."""

import pytest
from plain_open_pdf.application.document.text.ocr import recognize_page

from plain_open_pdf.domains.document.models import PdfOcrPageResult
from plain_open_pdf.domains.document.pages.text.ocr import OcrResults


def _result(page_index: int) -> PdfOcrPageResult:
    return PdfOcrPageResult(
        page_index=page_index,
        text="hello",
        words=(),
        engine_name="test",
    )


def test_store_rejects_out_of_range_page():
    ocr = OcrResults()
    with pytest.raises(ValueError, match="out of range"):
        ocr.store(_result(5), page_count=2)


def test_all_returns_results_ordered_by_page():
    ocr = OcrResults()
    ocr.store(_result(2), page_count=3)
    ocr.store(_result(0), page_count=3)
    assert [result.page_index for result in ocr.all()] == [0, 2]


def test_clear_drops_every_result():
    ocr = OcrResults()
    ocr.store(_result(0), page_count=1)
    ocr.clear()
    assert not ocr.has_any()


def test_run_without_backend_raises():
    ocr = OcrResults()
    with pytest.raises(RuntimeError, match="not configured"):
        recognize_page(None, ocr, document=None, page_index=0)


def test_wrong_page_backend_result_is_not_stored():
    from types import SimpleNamespace

    class Backend:
        def recognize_page(self, document, page_index, *, language_codes):
            return _result(page_index + 1)

    ocr = OcrResults()
    with pytest.raises(RuntimeError, match="wrong page"):
        recognize_page(Backend(), ocr, SimpleNamespace(page_count=3), 0)
    assert not ocr.has_any()


def test_a_damaged_ocr_cache_entry_loads_as_no_results(tmp_path) -> None:
    import json

    from plain_open_pdf.adapters.ocr.cache import OcrCache

    source_path = tmp_path / "scanned.pdf"
    source_path.write_bytes(b"%PDF-1.7")
    cache = OcrCache(cache_dir=tmp_path / "ocr-cache")
    cache.save_results(source_path, ())
    entry = next((tmp_path / "ocr-cache").iterdir())
    record = json.loads(entry.read_text(encoding="utf-8"))
    record["pages"] = {
        "0": {"text": "x", "words": [["left", 0, 1, 1, "word", 0, 0, 0]]},
    }
    entry.write_text(json.dumps(record), encoding="utf-8")

    assert cache.load_results(source_path) == ()


def test_cache_loads_only_what_its_own_engine_read(tmp_path) -> None:
    from plain_open_pdf.adapters.ocr.cache import OcrCache
    from plain_open_pdf.adapters.ocr.engine import engine_name
    from plain_open_pdf.adapters.ocr.results import local_ocr_result_store
    from plain_open_pdf.domains.document.models import PdfOcrPageResult

    source_path = tmp_path / "scanned.pdf"
    source_path.write_bytes(b"%PDF-1.7")

    def result(page_index: int, engine: str) -> PdfOcrPageResult:
        word = (1.0, 2.0, 3.0, 4.0, "word", 0, 0, 0)
        return PdfOcrPageResult(
            page_index=page_index,
            text="word",
            words=(word,),
            engine_name=engine,
        )

    # Results left by Tesseract and by an older model of the built-in
    # engine, beside one the current model read.
    writer = OcrCache(cache_dir=tmp_path / "ocr-cache")
    writer.save_results(
        source_path,
        (
            result(0, "tesseract"),
            result(1, "plain-ocr/older-model"),
            result(2, engine_name()),
        ),
    )

    store = local_ocr_result_store(tmp_path / "ocr-cache")
    assert [r.page_index for r in store.load_results(source_path)] == [2]
    # A cache that names no engine loads everything, as before.
    assert len(writer.load_results(source_path)) == 3
