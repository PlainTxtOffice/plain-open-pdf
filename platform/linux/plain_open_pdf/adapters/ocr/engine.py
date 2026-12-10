"""OCR with the project's own engine, which ships inside the app.

The engine and its model are part of the compiled `plain_open_pdf_engine`
module, so there is nothing to install and nothing to find at run time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import plain_open_pdf_engine

from plain_open_pdf.domains.document.models import PdfOcrPageResult, PdfPageWord

if TYPE_CHECKING:
    from plain_open_pdf.adapters.document.engine.document import (
        EngineDocument,
    )
    from plain_open_pdf.adapters.ocr.backend import PdfOcrBackend

#: The pixels per inch a page is rendered at for reading. Ordinary print
#: is read best at about this; the engine lowers it for very large pages.
_RENDER_DPI = 300.0
_PERCENT = 100.0


def engine_name() -> str:
    """Return the name stored with results: the engine and its model.

    - Results from another engine or an older model are not reused, so the
      name changes whenever the model does.
    """
    return f"plain-ocr/{plain_open_pdf_engine.ocr_model_id()}"


class EngineOcrBackend:
    """Recognize page text with the built-in OCR engine."""

    def __init__(self, *, render_dpi: float = _RENDER_DPI) -> None:
        """Store the resolution pages are rendered at for reading."""
        self._render_dpi = render_dpi

    def recognize_page(
        self,
        document: EngineDocument,
        page_index: int,
        *,
        language_codes: tuple[str, ...],
    ) -> PdfOcrPageResult:
        """Return the words the engine reads on one page's image.

        - Word boxes are in the app's page space, the same as the words of
          a page that has text of its own, whichever way the page is
          turned. The engine reads the page as displayed and turns each
          box back.
        - The model reads English; `language_codes` is recorded with the
          result and does not change what is read.
        """
        words: list[PdfPageWord] = []
        confidences: list[float] = []
        native = document.native
        for read in native.recognize_page(page_index, self._render_dpi):
            left, bottom, right, top, text, block, line, number, sure = read
            x0, y0, x1, y1 = document.box_to_page_space(
                page_index,
                (left, bottom, right, top),
            )
            words.append((x0, y0, x1, y1, text, block, line, number))
            confidences.append(sure)
        confidence = None
        if confidences:
            confidence = _PERCENT * sum(confidences) / len(confidences)
        return PdfOcrPageResult(
            page_index=page_index,
            text=_text_from_words(words),
            words=tuple(words),
            engine_name=engine_name(),
            language_codes=language_codes,
            confidence=confidence,
        )


def create_engine_ocr_backend() -> PdfOcrBackend:
    """Return the built-in OCR backend, which is always available."""
    return EngineOcrBackend()


def _text_from_words(words: list[PdfPageWord]) -> str:
    """Join words with spaces, starting a new line where the line changes."""
    parts: list[str] = []
    previous: tuple[int, int] | None = None
    for word in words:
        place = (word[5], word[6])
        if previous is not None:
            parts.append(" " if place == previous else "\n")
        parts.append(word[4])
        previous = place
    return "".join(parts)
