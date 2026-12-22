"""Infer the visual lines and column breaks of a page for text selection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from plain_open_pdf.domains.document.models import PdfPageWord

type Row = list[PdfPageWord]


@dataclass(frozen=True, slots=True)
class TextBand:
    """Consecutive lines read down the left, then down the right if present."""

    rows: list[Row]
    gap: tuple[float, float] | None = None
    split: int = 0


def _middle(word: PdfPageWord) -> float:
    return (word[1] + word[3]) / 2


def _height(word: PdfPageWord) -> float:
    return max(0.01, word[3] - word[1])


def _staggered(first: Row, second: Row) -> bool:
    height = min(_height(first[0]), _height(second[0]))
    if _middle(second[0]) - _middle(first[0]) >= height:
        return False
    gap = max(
        first[0][0] - second[-1][2],
        second[0][0] - first[-1][2],
    )
    return gap > height


def _visual_rows(words: Sequence[PdfPageWord]) -> list[Row]:
    """Keep one copy of overprinted words and group by vertical position."""
    unique = {word[:5]: word for word in words if word[4].strip()}
    rows: list[Row] = []
    for word in sorted(unique.values(), key=_middle):
        if not rows or (
            _middle(word) - _middle(rows[-1][0])
            > 0.45 * max(_height(word), _height(rows[-1][0]))
        ):
            rows.append([])
        rows[-1].append(word)
    # Two columns can have slightly staggered baselines. Align disjoint
    # fragments only when their heights overlap, never two lines of prose.
    aligned: list[Row] = []
    for row in rows:
        row.sort(key=lambda word: word[0])
        if aligned and _staggered(aligned[-1], row):
            aligned[-1] = sorted(aligned[-1] + row, key=lambda word: word[0])
        else:
            aligned.append(row)
    return aligned


def _divider(row: Row) -> tuple[float, float] | None:
    """Require a single wide break between two stretches of text.

    - A number column or several large spaces usually indicate a table.
      Keep those cells together on their row.
    """
    height = max(map(_height, row))
    spaces = [
        index
        for index in range(1, len(row))
        if row[index][0] - row[index - 1][2] >= 1.2 * height
    ]
    if len(spaces) != 1:
        return None
    split = spaces[0]
    for side in (row[:split], row[split:]):
        content = "".join(word[4] for word in side)
        letters = sum(char.isalpha() for char in content)
        if not letters or sum(char.isdecimal() for char in content) > letters:
            return None
    return row[split - 1][2], row[split][0]


def _next_gap(
    row: Row,
    gutter: tuple[float, float],
    height: float,
) -> tuple[float, float] | None:
    """Allow a short line or a paragraph break on one side of the gutter."""
    left, right = gutter
    if row[-1][2] <= left or row[0][0] >= right:
        return gutter
    space = _divider(row)
    if space is None or abs(space[1] - right) > 1.5 * height:
        return None
    overlap = max(left, space[0]), min(right, space[1])
    return overlap if overlap[1] - overlap[0] >= height else None


def _split_band(rows: list[Row], divider: tuple[float, float]) -> TextBand:
    """Keep the two reading sequences separate even for unequal columns."""
    middle = sum(divider) / 2
    left_rows, right_rows = [], []
    for row in rows:
        if left := [word for word in row if word[0] < middle]:
            left_rows.append(left)
        if right := [word for word in row if word[0] >= middle]:
            right_rows.append(right)
    return TextBand(left_rows + right_rows, divider, len(left_rows))


def _columns(rows: list[Row], start: int) -> tuple[int, TextBand]:
    """Follow a recurring gutter only until the text spans it again."""
    first = rows[start]
    divider = _divider(first)
    if divider is None:
        return start + 1, TextBand([first])

    stop = start + 1
    pairs = 1
    while stop < len(rows):
        row = rows[stop]
        scale = max(_height(row[0]), _height(first[0]))
        spacing = _middle(row[0]) - _middle(rows[stop - 1][0])
        if spacing > 2.5 * scale:
            break
        gap = _next_gap(row, divider, scale)
        if gap is None:
            break
        if row[0][0] < gap[1] and row[-1][2] > gap[0]:
            pairs += 1
        elif spacing > 1.9 * scale:
            break
        divider = gap
        stop += 1

    if pairs == 1:
        return start + 1, TextBand([first])
    return stop, _split_band(rows[start:stop], divider)


def reading_order(words: Sequence[PdfPageWord]) -> Iterator[TextBand]:
    """Read each full-width line or group of columns from top to bottom."""
    rows = _visual_rows(words)
    start = 0
    while start < len(rows):
        start, band = _columns(rows, start)
        yield band
