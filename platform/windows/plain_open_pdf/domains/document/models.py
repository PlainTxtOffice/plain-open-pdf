"""Domain models for PDF navigation, search results, and OCR state."""

from __future__ import annotations

from dataclasses import dataclass

type Rectangle = tuple[float, float, float, float]


type PdfPageWord = tuple[float, float, float, float, str, int, int, int]


@dataclass(slots=True, frozen=True)
class PdfSearchMatch:
    """Summarizes search matches for one page."""

    page_index: int
    rectangles: tuple[Rectangle, ...]


@dataclass(slots=True, frozen=True)
class PdfOcrPageResult:
    """Stores derived OCR text and geometry for one page."""

    page_index: int
    text: str
    words: tuple[PdfPageWord, ...]
    engine_name: str
    language_codes: tuple[str, ...] = ()
    confidence: float | None = None


@dataclass(slots=True, frozen=True)
class PdfRedactionReport:
    """What one redaction removed, and what it could only cover.

    Attributes:
        annotations: Annotations removed because they reached into an area.
        kept_images: Images partly inside an area that could not be edited
            and stay whole in the file under the fill.
        still_used: Images and graphics removed from the page that stay in
            the file because another page still shows them.
        kept_forms: Groups of content the engine did not read, because the
            page nests them too deeply or draws too many, which stay whole
            in the file under the fill.

    """

    annotations: int = 0
    kept_images: int = 0
    still_used: int = 0
    kept_forms: int = 0

    @property
    def left_in_file(self) -> int:
        """Return how many covered items the saved file still holds."""
        return self.kept_images + self.still_used + self.kept_forms


@dataclass(slots=True, frozen=True)
class PdfTextSpan:
    """One run of text sharing a font, size, and colour on a page.

    - `bounds` is `(x0, y0, x1, y1)` in PDF user space.
    - `span_index` identifies the span within its page, so a caller can
      name a span again after re-extracting.
    - `origin` is the text baseline start, which replacement draws from.
    """

    page_index: int
    span_index: int
    text: str
    bounds: tuple[float, float, float, float]
    origin: tuple[float, float]
    font_name: str
    font_size: float
    color: int


@dataclass(slots=True, frozen=True)
class ContinuousPageResult:
    """What saving a PDF as one continuous page produced.

    - `pages` is how many pages the copy has: more than one only when
      the document is too long for a single page.
    - `blank_left_out` counts original pages left out for showing
      nothing.
    """

    pages: int
    joined: int
    blank_left_out: int


@dataclass(slots=True, frozen=True)
class PdfOutlineItem:
    """Represents one PDF outline entry."""

    toc_index: int
    level: int
    title: str
    page_index: int

    @property
    def is_word_hidden_bookmark(self) -> bool:
        """Return whether Microsoft Word keeps this entry for itself.

        - Some exports carry Word's own bookmarks into the PDF's outline:
          `_GoBack`, the place of the last edit, and the numbered `_Toc`,
          `_Ref`, `_Hlk` and `_Hlt` marks. They name no part of the
          document.
        """
        name = self.title.strip()
        if name == "_GoBack":
            return True
        return any(
            name.startswith(prefix) and name[len(prefix) :].isdecimal()
            for prefix in ("_Toc", "_Ref", "_Hlk", "_Hlt")
        )


@dataclass(slots=True, frozen=True)
class PdfPageLink:
    """Represents one clickable PDF link hotspot on a rendered page."""

    bounds: tuple[float, float, float, float]
    target_page_index: int | None = None
    target_point: tuple[float, float] | None = None
    target_zoom: float | None = None
    target_fit: str | None = None
    named_destination: str | None = None
    uri: str | None = None
    file_path: str | None = None


@dataclass(slots=True, frozen=True)
class PdfMetadata:
    """Represents editable PDF metadata fields used by the UI."""

    info_dict: dict[str, str]
    custom_info_dict: dict[str, str]
    xmp_xml: str

    @property
    def title(self) -> str:
        """Return the normalized document title from the Info dictionary."""
        return self.info_dict.get("title", "")

    @property
    def author(self) -> str:
        """Return the normalized document author from the Info dictionary."""
        return self.info_dict.get("author", "")
