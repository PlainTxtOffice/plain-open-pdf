"""Grouped mutable state owned by the main viewer window."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import TYPE_CHECKING, Literal, get_args

if TYPE_CHECKING:
    from plain_open_pdf.domains.document.models import PdfSearchMatch, Rectangle

#: How the app is colored; ``system`` follows the Windows app mode.
Appearance = Literal["system", "light", "dark"]
APPEARANCES: tuple[Appearance, ...] = get_args(Appearance)
MAX_THUMBNAIL_SPACING = 48


def valid_appearance(value: object) -> Appearance:
    """Return ``value`` as an appearance, or ``system`` when it isn't one."""
    return next((item for item in APPEARANCES if item == value), "system")


@dataclass(slots=True)
class SearchState:
    """Live search results for the active document."""

    matches: list[PdfSearchMatch] = field(default_factory=list)
    match_index: int = -1
    rectangles_by_page: dict[int, tuple[Rectangle, ...]] = field(
        default_factory=dict,
    )
    last_query: str = ""


@dataclass(slots=True)
class OcrState:
    """Live OCR progress for the active document tab."""

    active: bool = False
    completed_pages: int = 0
    total_pages: int = 0
    #: The document's render revision when the request started. A page
    #: edit raises it, after which the request's page numbers are stale.
    render_revision: int = 0


@dataclass(slots=True)
class SyncGuards:
    """Reentrancy guards that suppress widget feedback loops."""

    switching_document_tabs: bool = False
    page_selector: bool = False
    thumbnail_list: bool = False
    scroll_position: bool = False
    notes_text: bool = False


@dataclass(slots=True)
class RenderGenerations:
    """Tokens used to discard stale asynchronous results."""

    render: int = 0
    thumbnail: int = 0
    search: int = 0
    ocr: int = 0
    counter: int = 0


@dataclass(slots=True)
class PaneSettings:
    """Persisted layout choices, options, and appearance."""

    bookmarks_visible: bool = True
    thumbnails_visible: bool = True
    text_visible: bool = True
    notes_visible: bool = True
    text_selection_mode: bool = True
    thumbnails_on_left: bool = False
    #: Window layout saved by Qt. Older versions knew only the side swap.
    pane_layout: str | None = None
    #: Missing values use the platform's normal vertical layout spacing.
    thumbnail_spacing: int | None = None
    #: Whether a password typed for a protected PDF is saved for next time.
    remember_passwords: bool = False
    #: Whether the mouse wheel over the document tabs switches tabs.
    switch_tabs_with_wheel: bool = False
    appearance: Appearance = "system"

    @classmethod
    def from_dict(cls, raw: object) -> PaneSettings:
        """Build settings from JSON, ignoring unknown or invalid keys."""
        settings = cls()
        if not isinstance(raw, dict):
            return settings

        for setting in fields(cls):
            value = raw.get(setting.name)
            if isinstance(setting.default, bool) and isinstance(value, bool):
                setattr(settings, setting.name, value)
        layout = raw.get("pane_layout")
        if isinstance(layout, str):
            settings.pane_layout = layout
        spacing = raw.get("thumbnail_spacing")
        if (
            isinstance(spacing, int)
            and not isinstance(spacing, bool)
            and 0 <= spacing <= MAX_THUMBNAIL_SPACING
        ):
            settings.thumbnail_spacing = spacing
        settings.appearance = valid_appearance(raw.get("appearance"))
        return settings

    def as_dict(self) -> dict[str, bool | int | str]:
        """Return settings as a JSON-serializable mapping."""
        return {
            setting.name: value
            for setting in fields(self)
            if (value := getattr(self, setting.name)) is not None
        }
