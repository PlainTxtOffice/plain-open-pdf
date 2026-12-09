"""File-safety tests for the engine save adapters."""

from pathlib import Path

import plain_open_pdf_engine
import pytest

from engine_pdfs import create_pdf
from plain_open_pdf.adapters.document.engine import lifecycle
from plain_open_pdf.adapters.document.engine.document import EngineDocument
from plain_open_pdf.adapters.document.engine.lifecycle import (
    open_document,
    save_document_copy,
    save_document_in_place,
)


def _install_failing_write(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make document writes simulate a mid-write failure at their target."""

    def _failing_write(document: EngineDocument, path: Path) -> None:
        del document
        path.write_bytes(b"%PDF-1.7 partial garbage")
        msg = "simulated mid-write failure"
        raise RuntimeError(msg)

    monkeypatch.setattr(lifecycle, "_write_document", _failing_write)


def test_save_document_copy_keeps_existing_target_when_write_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source_path = tmp_path / "source.pdf"
    target_path = tmp_path / "target.pdf"
    create_pdf(source_path, ["source content"])
    create_pdf(target_path, ["precious existing target"])
    original_target_bytes = target_path.read_bytes()

    document = open_document(source_path)
    _install_failing_write(monkeypatch)
    with pytest.raises(RuntimeError, match="simulated mid-write failure"):
        save_document_copy(document, target_path)

    assert target_path.read_bytes() == original_target_bytes
    assert list(tmp_path.glob("*.tmp")) == []


def test_save_document_in_place_recovers_from_non_oserror_write_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    pdf_path = tmp_path / "document.pdf"
    create_pdf(pdf_path, ["original content"])
    original_bytes = pdf_path.read_bytes()

    document = open_document(pdf_path)
    _install_failing_write(monkeypatch)
    with pytest.raises(RuntimeError, match="simulated mid-write failure"):
        save_document_in_place(document, pdf_path)

    assert document.is_closed is False
    assert pdf_path.read_bytes() == original_bytes
    assert list(tmp_path.glob("*.tmp")) == []
    assert list(tmp_path.glob("*.bak")) == []


def test_save_document_in_place_keeps_the_document_when_the_file_is_held(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    pdf_path = tmp_path / "held.pdf"
    create_pdf(pdf_path, ["original content"])
    original_bytes = pdf_path.read_bytes()
    document = open_document(pdf_path)
    document.native.set_page_rotation(0, 90)
    replace = Path.replace

    def _held_replace(self: Path, target: Path) -> Path:
        # Another program holds the opened file, so it cannot be moved.
        if self == pdf_path:
            raise PermissionError(13, "The file is in use", str(self))
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", _held_replace)
    with pytest.raises(PermissionError):
        save_document_in_place(document, pdf_path)

    assert document.is_closed is False
    assert document.load_page(0).rotation == 90
    assert pdf_path.read_bytes() == original_bytes
    assert list(tmp_path.glob("*.tmp")) == []
    assert list(tmp_path.glob("*.bak")) == []

    # Once the file is free, the same document saves with its changes.
    monkeypatch.setattr(Path, "replace", replace)
    save_document_in_place(document, pdf_path)
    assert open_document(pdf_path).load_page(0).rotation == 90


def test_save_never_writes_a_file_the_engine_cannot_read_back(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    pdf_path = tmp_path / "unreadable.pdf"
    create_pdf(pdf_path, ["original content"])
    original_bytes = pdf_path.read_bytes()
    document = open_document(pdf_path)

    class _BrokenNative:
        def save(self) -> bytes:
            return b"not a PDF"

    monkeypatch.setattr(EngineDocument, "native", _BrokenNative())
    with pytest.raises(plain_open_pdf_engine.PdfError):
        save_document_in_place(document, pdf_path)

    assert pdf_path.read_bytes() == original_bytes
    assert list(tmp_path.glob("*.tmp")) == []


def test_save_document_in_place_replaces_the_file(tmp_path: Path) -> None:
    pdf_path = tmp_path / "rotated.pdf"
    create_pdf(pdf_path, ["rotate me"])

    document = open_document(pdf_path)
    document.native.set_page_rotation(0, 90)
    save_document_in_place(document, pdf_path)

    assert document.is_closed is True
    reopened = open_document(pdf_path)
    assert reopened.load_page(0).rotation == 90
    assert list(tmp_path.glob("*.bak")) == []


def test_an_engine_fault_is_reported_like_any_other_pdf_error() -> None:
    from plain_open_pdf.adapters.document.errors import PDF_IO_ERRORS

    fault = plain_open_pdf_engine.PanicException("the engine panicked")

    assert not isinstance(fault, Exception)
    assert isinstance(fault, PDF_IO_ERRORS)
