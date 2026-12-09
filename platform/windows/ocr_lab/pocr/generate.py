"""Make the line images the recognizer is trained and checked on.

Run from `ocr_lab/` as `python -m pocr.generate NAME`. It sets lines of text
in the fetched fonts, renders the pages with the project's PDF engine, cuts
each line out with the OCR engine's own line cutter, and writes the lines
with their text to `lines/NAME-train-*.lines` and
`lines/NAME-validation-*.lines` under the lab's data folder.

- Font families are split: about one in eight is kept out of training and
  used only for validation, so that validation measures fonts never seen.
  The last three books are kept for validation in the same way.
- With `--scan-share`, that share of the lines is made to look scanned:
  turned a little, blurred, coarse, faint, grainy. See `pocr/augment.py`.

A `.lines` file is a run of records, little-endian: a u16 width, a u16
count of UTF-8 bytes, 32 rows of that many gray bytes, then the text.
"""

# ruff: noqa: S311 - random here lays out training pages, not secrets

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import random
import struct
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
from fontTools.ttLib import TTFont

import plain_open_pdf_engine as engine
from pocr import augment, texts
from pocr.model import LINE_HEIGHT, WIDTH_STRIDE
from pocr.paths import SOURCES_DIR, data_dir
from pocr.pdf import Face, Line, load_face, page_pdf

if TYPE_CHECKING:
    from pathlib import Path

SPLITS = ("train", "validation")
#: One font family in this many is kept for validation.
_VALIDATION_FAMILIES = 8
#: How many books, from the end of the list, are kept for validation.
_VALIDATION_BOOKS = 3
_BOLD = 700.0
_LINES_PER_PAGE = 24
_PAGE_MARGIN = 20.0
#: The widest a line of text may be set, in points: a wide page's column.
_MAX_TEXT_WIDTH = 520.0
_DPI = (150, 200, 300, 300, 300, 400)
#: Gray levels below this count as ink when finding a line's box.
_INK_LEVEL = 160
#: The same for a line made to look scanned, whose thin strokes are paler.
_SCANNED_INK_LEVEL = 205
_MAX_LINE_PIXELS = 2000
_MIN_LINE_PIXELS = 8
_RECORDS_PER_FILE = 20_000
#: How many times the jobs left over by a dead worker are tried.
_ATTEMPTS = 4
#: Every font must at least have these to be used.
REQUIRED = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.,"


@dataclass(frozen=True, slots=True)
class Job:
    """One font at one weight, and how many pages to set in it."""

    path: Path
    weight: float | None
    split: str
    pages: int
    seed: int
    scan_share: float = 0.0


def split_of(family: str) -> str:
    """Return which split a font family belongs to, always the same one."""
    digest = hashlib.sha256(family.encode()).digest()
    return SPLITS[1] if digest[0] % _VALIDATION_FAMILIES == 0 else SPLITS[0]


def _weights(path: Path) -> list[float | None]:
    """Return the weights to set a font file in."""
    font = TTFont(path, lazy=True)
    if "fvar" not in font:
        return [None]
    axes = {axis.axisTag: axis for axis in font["fvar"].axes}
    weight = axes.get("wght")
    if weight is None or weight.maxValue < _BOLD:
        return [None]
    return [None, _BOLD]


def jobs(pages: int, seed: int, scan_share: float = 0.0) -> list[Job]:
    """Return a job for every fetched font file and weight."""
    listing = json.loads((SOURCES_DIR / "fonts.json").read_text("utf-8"))
    found = []
    for family in listing["families"]:
        folder = data_dir() / "fonts" / family["licence"] / family["family"]
        for file in family["files"]:
            path = folder / file["name"]
            if not path.exists():
                continue
            found += [
                Job(path, weight, split_of(family["family"]), pages, 0)
                for weight in _weights(path)
            ]
    return [
        Job(
            job.path,
            job.weight,
            job.split,
            job.pages,
            seed * 100_000 + number,
            scan_share,
        )
        for number, job in enumerate(found)
    ]


_WORDS: dict[str, list[str]] = {}


def words_for(split: str) -> list[str]:
    """Return the words of the books that belong to a split."""
    if split not in _WORDS:
        listing = json.loads((SOURCES_DIR / "texts.json").read_text("utf-8"))
        books = [
            data_dir() / "texts" / f"pg{b['id']}.txt" for b in listing["books"]
        ]
        chosen = (
            books[-_VALIDATION_BOOKS:]
            if split == SPLITS[1]
            else books[:-_VALIDATION_BOOKS]
        )
        _WORDS[split] = [
            word
            for path in chosen
            if path.exists()
            for word in texts.book_words(path)
        ]
    return _WORDS[split]


def _size(rng: random.Random) -> float:
    """Return a font size in points: mostly body text, some small or large."""
    kind = rng.randrange(10)
    if kind == 0:
        return rng.uniform(5.0, 7.0)
    if kind <= 7:  # noqa: PLR2004 - seven lines in ten are body text
        return rng.uniform(7.0, 13.0)
    return rng.uniform(13.0, 26.0)


def fitted(
    face: Face,
    text: str,
    size: float,
    limit: float = _MAX_TEXT_WIDTH,
) -> str:
    """Return the text the face can show, cut to at most `limit` points."""
    shown = "".join(c for c in text if c in face.glyphs)
    while shown and face.width(shown, size) > limit:
        shown = shown.rsplit(" ", 1)[0] if " " in shown else shown[:-1]
    return shown.strip()


def compose(
    face: Face,
    rng: random.Random,
    words: list[str],
) -> tuple[float, float, list[Line]]:
    """Lay lines of text down a page; return its width, height, and lines."""
    lines: list[tuple[str, float]] = []
    for _ in range(_LINES_PER_PAGE):
        size = _size(rng)
        text = fitted(face, texts.line(rng, words), size)
        if text:
            lines.append((text, size))
    height = _PAGE_MARGIN * 2 + sum(size * 1.9 + 6 for _, size in lines)
    width = _PAGE_MARGIN * 2 + max(
        (face.width(text, size) for text, size in lines),
        default=0.0,
    )
    placed = []
    top = height - _PAGE_MARGIN
    for text, size in lines:
        baseline = top - size * 1.3
        placed.append(Line(text, _PAGE_MARGIN, baseline, size))
        top -= size * 1.9 + 6
    return width, height, placed


def _needed_steps(text: str) -> int:
    """Return how many output steps the text needs at the least.

    The network gives one character a step, and two equal characters in a
    row need a blank step between them.
    """
    repeats = sum(1 for a, b in itertools.pairwise(text) if a == b)
    return len(text) + repeats


def cut_line(  # noqa: PLR0913 - a page, its scale, and one line on it
    page: np.ndarray,
    *,
    scale: float,
    page_height: float,
    face: Face,
    line: Line,
    rng: random.Random,
    scan_share: float,
) -> bytes | None:
    """Cut one line out of a rendered page as a `.lines` record.

    One line in `scan_share` is first made to look scanned.

    Returns:
        The record, or None when the line shows no ink or is too narrow
        for its text.

    """
    pad = line.size * 0.3
    left = max(0, math.floor((line.x - pad) * scale))
    right = min(
        page.shape[1],
        math.ceil((line.x + face.width(line.text, line.size) + pad) * scale),
    )
    rise = line.size * face.ascent / 1000 + pad
    drop = line.size * face.descent / 1000 - pad
    top = max(0, math.floor((page_height - line.y - rise) * scale))
    bottom = min(
        page.shape[0], math.ceil((page_height - line.y - drop) * scale)
    )
    band = page[top:bottom, left:right]
    scanned = rng.random() < scan_share
    if scanned:
        # The box is found after the ink has moved, as layout would find
        # it on a real scan, and before the lighting changes.
        band = augment.reshape(band, rng)
    ink = band < (_SCANNED_INK_LEVEL if scanned else _INK_LEVEL)
    rows = np.flatnonzero(ink.any(axis=1))
    columns = np.flatnonzero(ink.any(axis=0))
    if rows.size == 0:
        return None
    # Layout will not find a line's box to the pixel, so neither does this.
    box = [
        int(columns[0]) + rng.randint(-1, 1),
        int(rows[0]) + rng.randint(-1, 1),
        int(columns[-1]) + 1 + rng.randint(-1, 1),
        int(rows[-1]) + 1 + rng.randint(-1, 1),
    ]
    box[0], box[1] = max(0, box[0]), max(0, box[1])
    box[2], box[3] = min(band.shape[1], box[2]), min(band.shape[0], box[3])
    if box[2] <= box[0] or box[3] <= box[1]:
        return None
    if scanned:
        band = augment.relight(band, rng)
    band = np.ascontiguousarray(band, dtype=np.uint8)
    width, pixels = engine.ocr_normalized_line(
        band.shape[1],
        band.shape[0],
        band.tobytes(),
        *box,
    )
    steps = width // WIDTH_STRIDE
    if not _MIN_LINE_PIXELS <= width <= _MAX_LINE_PIXELS:
        return None
    if steps < _needed_steps(line.text):
        return None
    label = line.text.encode()
    return struct.pack("<HH", width, len(label)) + pixels + label


def run(job: Job) -> tuple[str, list[bytes]]:
    """Set a job's pages and return its split and its line records."""
    face = load_face(job.path, weight=job.weight)
    if face is None or not face.has(REQUIRED):
        return job.split, []
    rng = random.Random(job.seed)
    words = words_for(job.split)
    records = []
    for _ in range(job.pages):
        width, height, lines = compose(face, rng, words)
        if not lines:
            continue
        scale = rng.choice(_DPI) / 72
        document = engine.Document(page_pdf(face, width, height, lines))
        columns, rows, pixels = document.render_page(0, scale, mode="L")
        page = np.frombuffer(pixels, dtype=np.uint8).reshape(rows, columns)
        for line in lines:
            record = cut_line(
                page,
                scale=scale,
                page_height=height,
                face=face,
                line=line,
                rng=rng,
                scan_share=job.scan_share,
            )
            if record is not None:
                records.append(record)
    return job.split, records


class _Writer:
    """Write records into numbered files of a fixed size."""

    def __init__(self, folder: Path, name: str, split: str) -> None:
        self._stem = folder / f"{name}-{split}"
        self._records: list[bytes] = []
        self._files = 0
        self.count = 0

    def add(self, records: list[bytes]) -> None:
        self._records += records
        self.count += len(records)
        while len(self._records) >= _RECORDS_PER_FILE:
            self._flush(self._records[:_RECORDS_PER_FILE])
            self._records = self._records[_RECORDS_PER_FILE:]

    def close(self) -> None:
        if self._records:
            self._flush(self._records)
            self._records = []

    def _flush(self, records: list[bytes]) -> None:
        path = self._stem.with_name(
            f"{self._stem.name}-{self._files:03d}.lines"
        )
        path.write_bytes(b"".join(records))
        self._files += 1


def read_lines(path: Path) -> list[tuple[np.ndarray, str]]:
    """Read a `.lines` file as gray images, 32 rows high, with their text."""
    data = path.read_bytes()
    lines = []
    at = 0
    while at < len(data):
        width, length = struct.unpack_from("<HH", data, at)
        at += 4
        size = width * LINE_HEIGHT
        image = np.frombuffer(data, dtype=np.uint8, count=size, offset=at)
        at += size
        lines.append(
            (
                image.reshape(LINE_HEIGHT, width),
                data[at : at + length].decode(),
            ),
        )
        at += length
    return lines


def run_all(
    work: list[Job],
    workers: int,
    writers: dict[str, _Writer],
) -> list[Job]:
    """Run every job in worker processes and return those given up on.

    - A worker process can die outright, from a fault in native code or
      from running out of memory. The jobs it and the others had not
      finished are then run again with fresh workers, a few times over;
      a pool that simply waited for a dead worker's result would wait for
      ever.
    - A job that raises is given up on at once, and the rest carry on.
    """
    pending = list(work)
    skipped: list[Job] = []
    for _ in range(_ATTEMPTS):
        if not pending:
            break
        unfinished: list[Job] = []
        with ProcessPoolExecutor(workers) as pool:
            futures = {pool.submit(run, job): job for job in pending}
            for future in as_completed(futures):
                job = futures[future]
                try:
                    split, records = future.result()
                except BrokenProcessPool:
                    unfinished.append(job)
                except BaseException as error:  # noqa: BLE001 - engine faults too
                    print(f"{job.path.name}: {error!r}")  # noqa: T201
                    skipped.append(job)
                else:
                    writers[split].add(records)
        pending = unfinished
    return skipped + pending


def main() -> None:
    """Generate a named set of lines."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("name", help="a name for the set, such as clean-1")
    parser.add_argument("--pages", type=int, default=6, help="pages per font")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument(
        "--scan-share",
        type=float,
        default=0.0,
        help="the share of lines made to look scanned, from 0 to 1",
    )
    arguments = parser.parse_args()
    folder = data_dir() / "lines"
    folder.mkdir(parents=True, exist_ok=True)
    writers = {
        split: _Writer(folder, arguments.name, split) for split in SPLITS
    }
    work = jobs(arguments.pages, arguments.seed, arguments.scan_share)
    skipped = run_all(work, arguments.workers, writers)
    for split, writer in writers.items():
        writer.close()
        print(f"{split}: {writer.count} lines")  # noqa: T201
    print(f"from {len(work)} fonts and weights, in {folder}")  # noqa: T201
    for job in skipped:
        print(f"skipped {job.path.name} at weight {job.weight}")  # noqa: T201


if __name__ == "__main__":
    main()
