"""Train the line recognizer on generated lines.

Run from `ocr_lab/` as `python -m pocr.train MODEL --lines NAME`. It reads
the `NAME-train-*.lines` and `NAME-validation-*.lines` files that
`pocr.generate` wrote, trains on the graphics card when there is one, and
after every pass over the lines measures the share of characters wrong on
the validation lines, whose fonts and books training never sees. The best
network so far is kept as `models/MODEL.pt` and written for the engine as
`models/MODEL.pocr`, under the lab's data folder.
"""

# ruff: noqa: S311 - random here orders training batches, not secrets

from __future__ import annotations

import argparse
import random
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

import torch
from torch import nn

from pocr.charset import CHARACTERS
from pocr.export import write_model
from pocr.generate import read_lines
from pocr.model import LINE_HEIGHT, WIDTH_STRIDE, LineRecognizer, ink
from pocr.paths import data_dir

if TYPE_CHECKING:
    import numpy as np

_CLASS_OF = {
    character: number for number, character in enumerate(CHARACTERS, 1)
}
_PAPER = 255


@dataclass(frozen=True, slots=True)
class Sample:
    """One line image and its text."""

    image: np.ndarray
    text: str


def load(name: str, split: str) -> list[Sample]:
    """Read every line of one split of a generated set."""
    folder = data_dir() / "lines"
    samples = []
    for path in sorted(folder.glob(f"{name}-{split}-*.lines")):
        samples += [Sample(image, text) for image, text in read_lines(path)]
    if not samples:
        message = f"no {split} lines named {name} in {folder}"
        raise SystemExit(message)
    return samples


def batches(
    samples: list[Sample],
    size: int,
    rng: random.Random | None,
) -> list[list[Sample]]:
    """Group lines of like width, so that little of a batch is padding.

    With `rng`, lines are shuffled among near neighbours in width and the
    batches come in random order; without it the order is always the same.
    """
    ordered = sorted(
        samples,
        key=lambda sample: (
            sample.image.shape[1] + (rng.random() * 40 if rng else 0)
        ),
    )
    groups = [ordered[at : at + size] for at in range(0, len(ordered), size)]
    if rng:
        rng.shuffle(groups)
    return groups


def collate(
    group: list[Sample],
    device: torch.device,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Return a batch's images, padded with paper, and each one's steps."""
    width = max(sample.image.shape[1] for sample in group)
    images = torch.full(
        (len(group), 1, LINE_HEIGHT, width),
        _PAPER,
        dtype=torch.uint8,
    )
    for row, sample in enumerate(group):
        images[row, 0, :, : sample.image.shape[1]] = torch.from_numpy(
            sample.image.copy(),
        )
    steps = torch.tensor([s.image.shape[1] // WIDTH_STRIDE for s in group])
    return ink(images.to(device)), steps


def greedy(scores: torch.Tensor, steps: torch.Tensor) -> list[str]:
    """Read the text of each line from scores shaped (steps, lines, classes)."""
    best = scores.argmax(dim=2).T.tolist()
    read = []
    for classes, count in zip(best, steps.tolist(), strict=True):
        text = []
        previous = 0
        for value in classes[:count]:
            if value not in (0, previous):
                text.append(CHARACTERS[value - 1])
            previous = value
        read.append("".join(text))
    return read


def edits(read: str, truth: str) -> int:
    """Return how many characters must change to turn `read` into `truth`."""
    row = list(range(len(truth) + 1))
    for at, mine in enumerate(read, start=1):
        diagonal, row[0] = row[0], at
        for column, theirs in enumerate(truth, start=1):
            diagonal, row[column] = (
                row[column],
                min(
                    row[column] + 1,
                    row[column - 1] + 1,
                    diagonal + (mine != theirs),
                ),
            )
    return row[-1]


@torch.no_grad()
def evaluate(
    model: LineRecognizer,
    samples: list[Sample],
    device: torch.device,
) -> tuple[float, float]:
    """Return the share of characters wrong and of lines not read exactly."""
    model.eval()
    wrong = characters = missed = 0
    for group in batches(samples, 128, None):
        images, steps = collate(group, device)
        for sample, read in zip(
            group, greedy(model(images), steps), strict=True
        ):
            wrong += edits(read, sample.text)
            characters += len(sample.text)
            missed += read != sample.text
    return wrong / max(characters, 1), missed / max(len(samples), 1)


def train_pass(  # noqa: PLR0913 - one pass's model, data, and optimizer
    model: LineRecognizer,
    samples: list[Sample],
    *,
    optimizer: torch.optim.Optimizer,
    schedule: torch.optim.lr_scheduler.LRScheduler,
    device: torch.device,
    rng: random.Random,
    batch: int,
) -> float:
    """Train once over every line and return the mean loss."""
    model.train()
    loss_of = nn.CTCLoss(blank=0, zero_infinity=True)
    total = 0.0
    groups = batches(samples, batch, rng)
    for group in groups:
        images, steps = collate(group, device)
        targets = torch.tensor(
            [_CLASS_OF[c] for sample in group for c in sample.text],
        )
        lengths = torch.tensor([len(sample.text) for sample in group])
        with torch.autocast(device.type, enabled=device.type == "cuda"):
            scores = model(images)
        loss = loss_of(scores.float().log_softmax(2), targets, steps, lengths)
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), 5.0)
        optimizer.step()
        schedule.step()
        total += loss.item()
    return total / max(len(groups), 1)


def main() -> None:
    """Train a model and keep the best one."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("model", help="a name for the model, such as english-1")
    parser.add_argument("--lines", required=True, help="the generated set")
    parser.add_argument("--passes", type=int, default=20)
    parser.add_argument("--batch", type=int, default=64)
    parser.add_argument("--rate", type=float, default=2e-3)
    parser.add_argument("--seed", type=int, default=1)
    arguments = parser.parse_args()

    torch.manual_seed(arguments.seed)
    rng = random.Random(arguments.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    training = load(arguments.lines, "train")
    validation = load(arguments.lines, "validation")
    print(f"{len(training)} training and {len(validation)} validation lines")  # noqa: T201
    model = LineRecognizer(len(CHARACTERS) + 1).to(device)
    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=arguments.rate,
        weight_decay=1e-4,
    )
    per_pass = (len(training) + arguments.batch - 1) // arguments.batch
    schedule = torch.optim.lr_scheduler.OneCycleLR(
        optimizer,
        max_lr=arguments.rate,
        total_steps=per_pass * arguments.passes,
        pct_start=0.1,
    )
    folder = data_dir() / "models"
    folder.mkdir(parents=True, exist_ok=True)
    best = 1.0
    for number in range(1, arguments.passes + 1):
        start = time.monotonic()
        loss = train_pass(
            model,
            training,
            optimizer=optimizer,
            schedule=schedule,
            device=device,
            rng=rng,
            batch=arguments.batch,
        )
        wrong, missed = evaluate(model, validation, device)
        if wrong < best:
            best = wrong
            torch.save(model.state_dict(), folder / f"{arguments.model}.pt")
            write_model(
                model.eval().cpu(),
                folder / f"{arguments.model}.pocr",
                model_id=arguments.model,
                characters=CHARACTERS,
            )
            model.to(device)
        print(  # noqa: T201
            f"pass {number}: loss {loss:.3f}, characters wrong {wrong:.2%}, "
            f"lines missed {missed:.1%}, {time.monotonic() - start:.0f} s",
            flush=True,
        )
    print(f"best: characters wrong {best:.2%}")  # noqa: T201


if __name__ == "__main__":
    main()
