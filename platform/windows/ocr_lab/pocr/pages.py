"""Measure the engine on whole pages: finding lines, reading order, words.

Run from `ocr_lab/` as `python -m pocr.pages MODEL`. It sets pages of text
in the fonts kept out of training, in one column and in two columns under a
heading, renders each at 300 pixels per inch, and has the engine read the
page image. The PDF's own text is the truth, so nothing is labelled by hand.

It reports, over all pages:

- the share of characters wrong, comparing the whole page's text in
  reading order;
- how many lines were found against how many there are;
- how far the sides of the words the engine placed are from the PDF's.
"""

# ruff: noqa: S311 - random here lays out test pages, not secrets

from __future__ import annotations

import argparse
import random
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

import plain_open_pdf_engine as engine
from pocr import augment, texts
from pocr.generate import REQUIRED, SPLITS, fitted, jobs, words_for
from pocr.paths import data_dir
from pocr.pdf import Face, Line, load_face, page_pdf
from pocr.train import edits

_PAGE = (612.0, 792.0)
_MARGIN = 64.0
_GUTTER = 30.0
_DPI = 300
_SCALE = _DPI / 72
_LEADING = 1.3
_TESSERACT_SECONDS = 180


@dataclass(frozen=True, slots=True)
class Layout:
    """A page's lines in reading order, and the page itself."""

    pdf: bytes
    lines: list[str]


def _column(  # noqa: PLR0913 - a column's place and what fills it
    face: Face,
    rng: random.Random,
    words: list[str],
    *,
    left: float,
    top: float,
    width: float,
    bottom: float,
    size: float,
) -> list[Line]:
    """Fill a column with lines of text from `top` down to `bottom`."""
    lines = []
    baseline = top - size
    while baseline > bottom:
        text = fitted(face, texts.line(rng, words), size, width)
        if text:
            lines.append(Line(text, left, baseline, size))
        baseline -= size * _LEADING
        # A blank line now and then, as between paragraphs.
        if rng.randrange(12) == 0:
            baseline -= size * _LEADING
    return lines


def compose(face: Face, rng: random.Random, words: list[str]) -> Layout:
    """Set a page in one column, or in two columns under a heading."""
    size = rng.uniform(9.0, 12.5)
    width, height = _PAGE
    inner = width - 2 * _MARGIN
    if rng.randrange(2):
        lines = _column(
            face,
            rng,
            words,
            left=_MARGIN,
            top=height - _MARGIN,
            width=inner,
            bottom=_MARGIN,
            size=size,
        )
    else:
        heading = fitted(face, texts.book_line(rng, words), size * 1.6, inner)
        lines = [
            Line(heading, _MARGIN, height - _MARGIN - size * 1.6, size * 1.6)
        ]
        column = (inner - _GUTTER) / 2
        for left in (_MARGIN, _MARGIN + column + _GUTTER):
            lines += _column(
                face,
                rng,
                words,
                left=left,
                top=height - _MARGIN - size * 4,
                width=column,
                bottom=_MARGIN,
                size=size,
            )
    return Layout(
        page_pdf(face, width, height, lines), [line.text for line in lines]
    )


def _side_errors(
    document: engine.Document,
    read: list[tuple[str, tuple[int, int, int, int]]],
) -> list[float]:
    """Return how far each matching word's sides are from the PDF's.

    Words are matched in order while their texts agree; the distance is in
    pixels of the page image.
    """
    page_height = _PAGE[1]
    truth = [
        (
            word[4],
            word[0] * _SCALE,
            word[2] * _SCALE,
            (page_height - word[3]) * _SCALE,
        )
        for word in document.page_words(0)
    ]
    by_text: dict[str, list[tuple[float, float, float]]] = {}
    for text, left, right, top in truth:
        by_text.setdefault(text, []).append((left, right, top))
    errors = []
    for text, (left, top, right, _) in read:
        candidates = by_text.get(text)
        if not candidates:
            continue
        # The same word may be on the page many times; take the nearest.
        nearest = min(
            candidates,
            key=lambda place: abs(place[0] - left) + abs(place[2] - top),
        )
        errors += [abs(nearest[0] - left), abs(nearest[1] - right)]
    return errors


def _tesseract_text(program: Path, page: np.ndarray) -> str:
    """Return what Tesseract reads on a page image, as a yardstick.

    Tesseract is run as a program on a temporary image file; it is never
    part of the engine or the app.
    """
    folder = data_dir() / "scratch"
    folder.mkdir(parents=True, exist_ok=True)
    image = folder / "page.pgm"
    header = f"P5 {page.shape[1]} {page.shape[0]} 255\n".encode("ascii")
    image.write_bytes(header + page.tobytes())
    done = subprocess.run(  # noqa: S603 - a fixed program and its options
        [
            str(program),
            str(image),
            "stdout",
            "--psm",
            "3",
            "-l",
            "eng",
            "--dpi",
            str(_DPI),
        ],
        capture_output=True,
        check=False,
        # Without an input of its own it can wait on ours and never end.
        stdin=subprocess.DEVNULL,
        timeout=_TESSERACT_SECONDS,
    )
    read = done.stdout.decode("utf-8", errors="replace")
    lines = [texts.fold(line) for line in read.splitlines()]
    return "\n".join(line for line in lines if line)


def measure(
    recognizer: engine.OcrRecognizer,
    layout: Layout,
    *,
    scan: random.Random | None = None,
    tesseract: Path | None = None,
) -> dict[str, float]:
    """Have the engine read one page and compare it with the PDF.

    With `scan`, the page image is first made to look scanned, and turned
    by up to a few degrees. With `tesseract`, that program reads the same
    image, for comparison.
    """
    document = engine.Document(layout.pdf)
    width, height, gray = document.render_page(0, _SCALE, mode="L")
    page = np.frombuffer(gray, dtype=np.uint8).reshape(height, width)
    if scan is not None:
        page = augment.scan_page(page, scan)
    start = time.monotonic()
    lines = recognizer.recognize_page(width, height, page.tobytes())
    seconds = time.monotonic() - start
    read_text = "\n".join(
        " ".join(word[0] for word in line[2]) for line in lines
    )
    truth_text = "\n".join(layout.lines)
    # A turned page's words are no longer where the PDF has them.
    sides = (
        _side_errors(
            document,
            [(word[0], word[1]) for line in lines for word in line[2]],
        )
        if scan is None
        else []
    )
    result = {
        "wrong": edits(read_text, truth_text),
        "characters": len(truth_text),
        "found": len(lines),
        "lines": len(layout.lines),
        "seconds": seconds,
        "side_sum": sum(sides),
        "sides": len(sides),
        "side_worst": max(sides, default=0.0),
    }
    if tesseract is not None:
        start = time.monotonic()
        theirs = _tesseract_text(tesseract, page)
        result["tesseract_seconds"] = time.monotonic() - start
        result["tesseract_wrong"] = edits(theirs, truth_text)
    return result


def _faces(count: int, rng: random.Random) -> list[tuple[Path, Face]]:
    """Return `count` faces from the families kept out of training."""
    held_out = [job for job in jobs(1, 0) if job.split == SPLITS[1]]
    rng.shuffle(held_out)
    faces = []
    for job in held_out:
        face = load_face(job.path, weight=job.weight)
        if face is not None and face.has(REQUIRED):
            faces.append((job.path, face))
        if len(faces) == count:
            break
    return faces


def main() -> None:
    """Measure a model on generated pages."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("model", help="the model's name, such as english-1")
    parser.add_argument("--pages", type=int, default=40)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument(
        "--scan",
        action="store_true",
        help="make each page look scanned, and turn it a little",
    )
    parser.add_argument(
        "--tesseract",
        type=Path,
        help="the Tesseract program, to read the same pages for comparison",
    )
    arguments = parser.parse_args()
    path = data_dir() / "models" / f"{arguments.model}.pocr"
    recognizer = engine.OcrRecognizer(path.read_bytes())
    rng = random.Random(arguments.seed)
    words = words_for(SPLITS[1])
    totals: dict[str, float] = {}
    worst: list[tuple[float, str]] = []
    faces = _faces(arguments.pages, rng)
    for font, face in faces:
        result = measure(
            recognizer,
            compose(face, rng, words),
            scan=rng if arguments.scan else None,
            tesseract=arguments.tesseract,
        )
        for key, value in result.items():
            totals[key] = (
                max(totals.get(key, 0.0), value)
                if key == "side_worst"
                else (totals.get(key, 0.0) + value)
            )
        share = result["wrong"] / max(result["characters"], 1)
        found = f"{result['found']:.0f} of {result['lines']:.0f} lines"
        worst.append((share, f"{font.name}: {found}"))
    pages = max(len(faces), 1)
    wrong = totals["wrong"] / max(totals["characters"], 1)
    side = totals["side_sum"] / max(totals["sides"], 1)
    print(  # noqa: T201
        f"{path.name} on {len(faces)} pages at {_DPI} pixels per inch: "
        f"characters wrong {wrong:.2%}, "
        f"lines found {totals['found']:.0f} of {totals['lines']:.0f}, "
        f"{totals['seconds'] / pages:.2f} s a page",
    )
    if totals["sides"]:
        print(  # noqa: T201
            f"word sides: {side:.1f} pixels off on average over "
            f"{totals['sides']:.0f} sides, "
            f"{totals['side_worst']:.0f} at worst",
        )
    if "tesseract_wrong" in totals:
        theirs = totals["tesseract_wrong"] / max(totals["characters"], 1)
        print(  # noqa: T201
            f"Tesseract on the same pages: characters wrong {theirs:.2%}, "
            f"{totals['tesseract_seconds'] / pages:.2f} s a page",
        )
    worst.sort(reverse=True)
    for share, note in worst[:6]:
        print(f"  {share:.2%} wrong in {note}")  # noqa: T201


if __name__ == "__main__":
    main()
