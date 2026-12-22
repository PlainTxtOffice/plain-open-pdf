"""Map a page drag to a contiguous range in visual reading order."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from plain_open_pdf.domains.document.pages.text.columns import reading_order

if TYPE_CHECKING:
    from collections.abc import Sequence

    from plain_open_pdf.domains.document.models import PdfPageWord, Rectangle
    from plain_open_pdf.domains.document.pages.text.columns import Row


def _has_other_direction(words: Sequence[PdfPageWord]) -> bool:
    """Keep the engine's order on predominantly vertical or reversed pages."""
    score = 0
    for index in range(1, len(words)):
        before, after = words[index - 1], words[index]
        if before[5:7] != after[5:7] or before[7] >= after[7]:
            continue
        across = after[0] + after[2] - before[0] - before[2]
        down = after[1] + after[3] - before[1] - before[3]
        score += 1 if across < abs(down) else -1
    return score > 0


@dataclass(frozen=True, slots=True)
class SelectionWord:
    """One selectable word, with its original page box and visual line."""

    page_rect: Rectangle
    text: str
    line_index: int


@dataclass(frozen=True, slots=True)
class _Line:
    top: float
    bottom: float
    start: int
    stop: int

    def distance(self, down: float) -> float:
        return max(self.top - down, down - self.bottom, 0.0)


@dataclass(frozen=True, slots=True)
class _Section:
    top: float
    bottom: float
    lines: list[_Line]
    gap: tuple[float, float] | None
    split: int

    def distance(self, down: float) -> float:
        return max(self.top - down, down - self.bottom, 0.0)

    def focus_in_gap(self, previous: int) -> int:
        """Hold a drag inside the columns, or stop at an outside paragraph."""
        start = self.lines[0].start
        stop = self.lines[-1].stop
        if previous < start:
            return start - 1
        if previous >= stop:
            return stop
        return previous


class SelectionLayout:
    """Keep one order for hit testing, painting, copying and restoring zoom."""

    def __init__(self, words: Sequence[PdfPageWord]) -> None:
        """Lay out unscaled page words when the text layer changes."""
        self.words: list[SelectionWord] = []
        self._sections: list[_Section] = []
        if _has_other_direction(words):
            previous = None
            line = 0
            for word in words:
                if not word[4].strip():
                    continue
                if word[5:7] != previous:
                    line = len(self.words)
                    previous = word[5:7]
                self.words.append(SelectionWord(word[:4], word[4], line))
            return
        for band in reading_order(words):
            lines = [self._append_line(row) for row in band.rows]
            self._sections.append(
                _Section(
                    min(line.top for line in lines),
                    max(line.bottom for line in lines),
                    lines,
                    band.gap,
                    band.split,
                ),
            )

    def _append_line(self, row: Row) -> _Line:
        start = len(self.words)
        self.words.extend(
            SelectionWord(word[:4], word[4], start) for word in row
        )
        return _Line(
            min(word[1] for word in row),
            max(word[3] for word in row),
            start,
            len(self.words),
        )

    def word_at(
        self,
        across: float,
        down: float,
        *,
        padding: float = 0.0,
    ) -> int | None:
        """Prefer a direct word hit over the margin of any nearby word."""
        nearby = None
        for index, word in enumerate(self.words):
            left, top, right, bottom = word.page_rect
            if top <= down <= bottom and left <= across <= right:
                return index
            if (
                padding
                and nearby is None
                and top - padding <= down <= bottom + padding
                and left - padding <= across <= right + padding
            ):
                nearby = index
        return nearby

    def drag_index(self, across: float, down: float, previous: int) -> int:
        """Use the word under the pointer before inferring a row in a margin."""
        # A tall glyph can extend a line's bounds into the next line.
        hit = self.word_at(across, down)
        if hit is not None:
            return hit
        if not self._sections:
            return self._nearest_box(across, down, previous)
        section = min(self._sections, key=lambda part: part.distance(down))
        lines = section.lines
        if section.gap:
            left, right = section.gap
            if left < across < right:
                return section.focus_in_gap(previous)
            split = section.split
            lines = lines[:split] if across <= left else lines[split:]
        line = min(lines, key=lambda row: row.distance(down))

        def distance(index: int) -> float:
            left, _, right, _ = self.words[index].page_rect
            return max(left - across, across - right, 0.0)

        return min(range(line.start, line.stop), key=distance)

    def _nearest_box(self, across: float, down: float, previous: int) -> int:
        def distance(index: int) -> float:
            left, top, right, bottom = self.words[index].page_rect
            return max(left - across, across - right, 0.0) + max(
                top - down,
                down - bottom,
                0.0,
            )

        return min(range(len(self.words)), key=distance, default=previous)
