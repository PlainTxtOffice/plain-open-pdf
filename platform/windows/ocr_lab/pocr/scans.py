"""Measure the engine on real scanned pages that come with their text.

Run from `ocr_lab/` as `python -m pocr.scans MODEL --pages DIR --truth DIR`.
`DIR` for the pages holds one image for each page, in any format ImageMagick
reads; `DIR` for the truth holds a text file of the same name for each page,
with the page's words in reading order. The Old Books Dataset is laid out
this way.

It reports, for every group of pages and over all of them:

- the share of characters wrong and the share of words wrong, comparing the
  whole page's text in reading order;
- the time a page takes.

Line ends are not compared, because the text files do not keep the lines of
the page: a word divided at the end of a line is joined before comparing.
Pages are measured only; nothing here is used for training.
"""

from __future__ import annotations

import argparse
import subprocess
import time
from pathlib import Path

import numpy as np

import plain_open_pdf_engine as engine
from pocr import texts
from pocr.pages import tesseract_text
from pocr.paths import data_dir

_MAGICK_SECONDS = 120


def load_gray(image: Path) -> np.ndarray:
    """Return a page image as rows of gray levels, read by ImageMagick.

    ImageMagick is run as a program; it is never part of the engine or the
    app. Only the first image of a file with several is read.
    """
    done = subprocess.run(  # noqa: S603 - a fixed program and its options
        [  # noqa: S607 - ImageMagick is found on the path
            "magick",
            f"{image}[0]",
            "-alpha",
            "off",
            "-colorspace",
            "Gray",
            "-depth",
            "8",
            "pgm:-",
        ],
        capture_output=True,
        check=True,
        stdin=subprocess.DEVNULL,
        timeout=_MAGICK_SECONDS,
    )
    data = done.stdout
    # A binary PGM: "P5", the width, the height and the highest level, each
    # followed by white space, then one byte for each pixel.
    fields = data.split(maxsplit=4)
    width, height = int(fields[1]), int(fields[2])
    pixels = data[len(data) - width * height :]
    return np.frombuffer(pixels, dtype=np.uint8).reshape(height, width)


def joined(lines: list[str]) -> str:
    """Return a page's lines as one line of text.

    A line that ends in a hyphen is joined to the next without a space, as
    the text files give a divided word whole.
    """
    parts: list[str] = []
    for line in lines:
        text = texts.fold(line)
        if not text:
            continue
        if parts and parts[-1].endswith("-"):
            parts[-1] = parts[-1][:-1] + text
        else:
            parts.append(text)
    return " ".join(parts)


def distance(read: list[int], truth: list[int]) -> int:
    """Return how many items must change to turn `read` into `truth`.

    The same count as `pocr.train.edits`, worked out a row at a time with
    NumPy so that whole pages take a moment instead of seconds.
    """
    theirs = np.asarray(truth, dtype=np.int64)
    places = np.arange(len(theirs) + 1, dtype=np.int64)
    row = places.copy()
    for at, mine in enumerate(read, start=1):
        # Leaving an item out of `read`, or changing it for one of `truth`.
        step = np.empty_like(row)
        step[0] = at
        step[1:] = np.minimum(row[1:] + 1, row[:-1] + (theirs != mine))
        # Adding items of `truth`: each place may come from any place to
        # its left at one more for each step.
        row = np.minimum.accumulate(step - places) + places
    return int(row[-1])


def _codes(text: str) -> list[int]:
    return [ord(character) for character in text]


def _word_codes(read: str, truth: str) -> tuple[list[int], list[int]]:
    """Return both texts as lists of numbers, one number for each word."""
    numbers: dict[str, int] = {}
    return (
        [numbers.setdefault(word, len(numbers)) for word in read.split()],
        [numbers.setdefault(word, len(numbers)) for word in truth.split()],
    )


def compare(read: str, truth: str) -> dict[str, float]:
    """Return the characters and words wrong in `read`, and their totals."""
    read_words, truth_words = _word_codes(read, truth)
    return {
        "wrong": distance(_codes(read), _codes(truth)),
        "characters": len(truth),
        "words_wrong": distance(read_words, truth_words),
        "words": len(truth_words),
    }


def measure(
    recognizer: engine.OcrRecognizer,
    image: Path,
    truth: str,
    tesseract: Path | None,
) -> dict[str, float]:
    """Have the engine read one page image and compare it with its text."""
    page = load_gray(image)
    height, width = page.shape
    start = time.monotonic()
    lines = recognizer.recognize_page(width, height, page.tobytes())
    seconds = time.monotonic() - start
    read = joined([" ".join(word[0] for word in line[2]) for line in lines])
    result = compare(read, truth)
    result["seconds"] = seconds
    result["pages"] = 1
    if tesseract is not None:
        start = time.monotonic()
        theirs = joined(tesseract_text(tesseract, page).splitlines())
        result["tesseract_seconds"] = time.monotonic() - start
        for key, value in compare(theirs, truth).items():
            if key.endswith("wrong"):
                result[f"tesseract_{key}"] = value
    return result


def _summary(name: str, totals: dict[str, float]) -> str:
    characters = max(totals["characters"], 1)
    words = max(totals["words"], 1)
    pages = max(totals["pages"], 1)
    text = (
        f"{name}: {totals['pages']:.0f} pages, "
        f"characters wrong {totals['wrong'] / characters:.2%}, "
        f"words wrong {totals['words_wrong'] / words:.2%}, "
        f"{totals['seconds'] / pages:.2f} s a page"
    )
    if "tesseract_wrong" in totals:
        text += (
            f"; Tesseract {totals['tesseract_wrong'] / characters:.2%} and "
            f"{totals['tesseract_words_wrong'] / words:.2%}, "
            f"{totals['tesseract_seconds'] / pages:.2f} s a page"
        )
    return text


def main() -> None:
    """Measure a model on scanned pages."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("model", help="the model's name, such as english-1")
    parser.add_argument("--pages", type=Path, required=True)
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument(
        "--limit", type=int, help="measure only this many pages, spread evenly"
    )
    parser.add_argument(
        "--group",
        type=int,
        default=1,
        help="how many letters at the start of a file name name its group",
    )
    parser.add_argument(
        "--tesseract",
        type=Path,
        help="the Tesseract program, to read the same pages for comparison",
    )
    arguments = parser.parse_args()
    path = data_dir() / "models" / f"{arguments.model}.pocr"
    recognizer = engine.OcrRecognizer(path.read_bytes())
    images = sorted(
        image
        for image in arguments.pages.iterdir()
        if (arguments.truth / f"{image.stem}.txt").is_file()
    )
    if arguments.limit and arguments.limit < len(images):
        every = len(images) / arguments.limit
        images = [images[int(at * every)] for at in range(arguments.limit)]
    groups: dict[str, dict[str, float]] = {}
    worst: list[tuple[float, str]] = []
    for image in images:
        truth_path = arguments.truth / f"{image.stem}.txt"
        truth = texts.fold(
            truth_path.read_text(encoding="utf-8", errors="replace")
        )
        result = measure(recognizer, image, truth, arguments.tesseract)
        for name in (image.stem[: arguments.group], "all"):
            totals = groups.setdefault(name, {})
            for key, value in result.items():
                totals[key] = totals.get(key, 0.0) + value
        share = result["wrong"] / max(result["characters"], 1)
        note = f"{image.name}: {result['characters']:.0f} characters"
        if "tesseract_wrong" in result:
            theirs = result["tesseract_wrong"] / max(result["characters"], 1)
            note += f", Tesseract {theirs:.2%}"
        worst.append((share, note))
        print(f"{image.name} {share:.2%}", flush=True)  # noqa: T201
    print(f"{path.name} at the pages' own size:")  # noqa: T201
    for name in sorted(groups, key=lambda name: (name == "all", name)):
        print(f"  {_summary(name, groups[name])}")  # noqa: T201
    worst.sort(reverse=True)
    for share, note in worst[:10]:
        print(f"  {share:.2%} wrong in {note}")  # noqa: T201


if __name__ == "__main__":
    main()
