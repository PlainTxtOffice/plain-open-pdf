"""Measure a model file as the app will run it: with the Rust engine.

Run from `ocr_lab/` as `python -m pocr.evaluate MODEL --lines NAME`. It reads
`models/MODEL.pocr`, has the engine read every validation line of the set
`NAME`, and reports the share of characters and of lines wrong, the lines
read worst, and the time a line takes.

Training measures the network in PyTorch with full-precision weights. This
measures what ships: the weights as the file stores them, run by the
engine's own arithmetic.
"""

from __future__ import annotations

import argparse
import time
from collections import Counter

import plain_open_pdf_engine as engine
from pocr.paths import data_dir
from pocr.train import edits, load

_WORST_SHOWN = 12


def main() -> None:
    """Measure a model on a set's validation lines."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("model", help="the model's name, such as english-1")
    parser.add_argument("--lines", required=True, help="the generated set")
    parser.add_argument("--limit", type=int, default=0, help="read this many")
    arguments = parser.parse_args()

    path = data_dir() / "models" / f"{arguments.model}.pocr"
    recognizer = engine.OcrRecognizer(path.read_bytes())
    samples = load(arguments.lines, "validation")
    if arguments.limit:
        samples = samples[:: max(1, len(samples) // arguments.limit)]
    wrong = characters = missed = 0
    confused: Counter[tuple[str, str]] = Counter()
    worst: list[tuple[int, str, str]] = []
    start = time.monotonic()
    for sample in samples:
        width = sample.image.shape[1]
        read, _ = recognizer.recognize_line(width, sample.image.tobytes())
        distance = edits(read, sample.text)
        wrong += distance
        characters += len(sample.text)
        missed += read != sample.text
        if distance:
            worst.append((distance, sample.text, read))
            if len(read) == len(sample.text):
                confused.update(
                    (truth, got)
                    for truth, got in zip(sample.text, read, strict=True)
                    if truth != got
                )
    seconds = time.monotonic() - start
    print(  # noqa: T201
        f"{path.name} ({path.stat().st_size // 1024} KB) on {len(samples)} "
        f"lines: characters wrong {wrong / max(characters, 1):.2%}, lines "
        f"missed {missed / max(len(samples), 1):.1%}, "
        f"{1000 * seconds / max(len(samples), 1):.1f} ms a line",
    )
    pairs = ", ".join(
        f"{truth!r} read as {got!r} ({count})"
        for (truth, got), count in confused.most_common(_WORST_SHOWN)
    )
    print(f"most confused: {pairs}")  # noqa: T201
    worst.sort(reverse=True)
    for distance, truth, read in worst[:_WORST_SHOWN]:
        print(f"  {distance} wrong: {truth!r}\n        read: {read!r}")  # noqa: T201


if __name__ == "__main__":
    main()
