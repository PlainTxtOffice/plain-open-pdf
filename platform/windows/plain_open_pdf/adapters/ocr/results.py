"""Contracts and construction for persisted OCR results."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from plain_open_pdf.adapters.ocr.cache import OcrCache
from plain_open_pdf.adapters.ocr.engine import engine_name

if TYPE_CHECKING:
    from pathlib import Path

    from plain_open_pdf.domains.document.models import PdfOcrPageResult


class OcrResultStore(Protocol):
    """Describe persistence required by the desktop OCR workflow."""

    def load_results(self, source_path: Path) -> tuple[PdfOcrPageResult, ...]:
        """Return persisted OCR results for one document."""
        ...

    def save_result(
        self,
        source_path: Path,
        result: PdfOcrPageResult,
    ) -> None:
        """Persist one OCR page result for a document."""
        ...

    def save_results(
        self,
        source_path: Path,
        results: tuple[PdfOcrPageResult, ...],
    ) -> None:
        """Persist all OCR results for one document."""
        ...

    def discard_results(self, source_path: Path) -> None:
        """Delete the persisted OCR results for one document path."""
        ...


def local_ocr_result_store(cache_dir: Path) -> OcrResultStore:
    """Build the local OCR result-store implementation.

    - It loads only what the built-in engine's current model read.
    """
    return OcrCache(cache_dir=cache_dir, engine_name=engine_name())
