"""Rectangle redaction for a single page."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from plain_open_pdf.domains.document.pages.reordering import validate_page_index

if TYPE_CHECKING:
    from collections.abc import Sequence

    from plain_open_pdf.adapters.document.engine.document import (
        EngineDocument,
    )
    from plain_open_pdf.domains.document.models import PdfRedactionReport


class RedactionApplier(Protocol):
    """Apply PDF-space rectangles to one page as opaque redactions."""

    def __call__(
        self,
        document: EngineDocument,
        page_index: int,
        rectangles: Sequence[tuple[float, float, float, float]],
    ) -> PdfRedactionReport | None:
        """Return the redaction's report, or None when nothing was applied."""
        ...


def redact_rectangles(
    document: EngineDocument,
    page_index: int,
    rectangles: Sequence[tuple[float, float, float, float]],
    *,
    apply_redactions: RedactionApplier,
) -> PdfRedactionReport | None:
    """Redact rectangles on one page and report what was removed.

    Returns:
        The redaction's report, or None when no non-empty rectangle was
        applied.

    Raises:
        ValueError: The page index is outside the document.

    """
    validate_page_index(page_index, page_count=document.page_count)

    if not rectangles:
        return None

    return apply_redactions(document, page_index, rectangles)
