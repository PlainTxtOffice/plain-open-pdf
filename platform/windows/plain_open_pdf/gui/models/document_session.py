"""Per-document GUI session state."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from plain_open_pdf.gui.models.window_state import SearchState

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import (
        QLabel,
        QListWidget,
        QScrollArea,
        QVBoxLayout,
        QWidget,
    )

    from plain_open_pdf.application.document.session import PdfDocument
    from plain_open_pdf.domains.document.models import PdfOutlineItem
    from plain_open_pdf.gui.views.rendering.document_selection import (
        DocumentSelection,
    )


@dataclass(slots=True)
class TabView:
    """Keep a tab's layout and completed renders until the tab closes.

    Pending requests belong to the active window generation. A returning
    tab requests only the images still missing from its viewport.
    """

    area: QScrollArea
    container: QWidget
    layout: QVBoxLayout
    thumbnails: QListWidget
    pixel_ratio: float
    selection: DocumentSelection = field(init=False, repr=False)
    labels: list[QLabel] = field(default_factory=list)
    page_indexes: list[int] = field(default_factory=list)
    rendered_pages: set[int] = field(default_factory=set)
    region_pages: set[int] = field(default_factory=set)
    sharp_regions: dict[int, QRect] = field(default_factory=dict)
    words_loaded: set[int] = field(default_factory=set)
    rendered_thumbnails: set[int] = field(default_factory=set)
    outline: list[PdfOutlineItem] = field(default_factory=list)
    #: None keeps the original two-level view until a bulk action is chosen.
    bookmarks_expanded: bool | None = None
    highlighted_page: int | None = None
    edit_mode: bool = False

    def invalidate_page_images(self) -> None:
        """Keep the previews visible until renders at the new scale arrive."""
        self.rendered_pages.clear()
        self.sharp_regions.clear()


@dataclass(slots=True)
class DocumentSession:
    """Store the document, view and search state of one desktop tab."""

    view: TabView
    document: PdfDocument
    search: SearchState = field(default_factory=SearchState)
    search_bar_visible: bool = False
    search_text: str = ""
    search_pending: bool = False
    single_page_view_enabled: bool = False
