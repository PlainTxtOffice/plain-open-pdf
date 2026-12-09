"""Write the files the Rust engine's golden test compares itself with.

Run from `ocr_lab/` as `python -m pocr.golden`. It writes, into
`plain_ocr_engine/tests/golden/`:

- `random-1.pocr`: a small model with random weights.
- `random-1.golden`: line images and the scores PyTorch gives them, from the
  tensors as the model file stores them.

The golden file is little-endian: `POCG`, a u16 count, then for each case a
u32 width, 32 rows of that many gray bytes, a u32 step count, a u32 class
count, and an f32 for each score.
"""

from __future__ import annotations

import struct
from pathlib import Path

import torch

from pocr.charset import CHARACTERS
from pocr.export import model_bytes, reference_scores, stored_tensors
from pocr.model import LINE_HEIGHT, LineRecognizer, ink

_ENGINE_DIR = Path(__file__).resolve().parents[2] / "plain_ocr_engine"
_GOLDEN_DIR = _ENGINE_DIR / "tests" / "golden"
_WIDTHS = (3, 4, 37, 128, 301)
#: How far the folded, quantized tensors may move the scores from the
#: network PyTorch trained, on these random weights.
_FOLDING_TOLERANCE = 0.5
#: Of every 23 pixels along a stroke pattern's diagonal, how many are ink.
_STROKE_WIDTH = 6


def random_model() -> LineRecognizer:
    """Return a small model whose every tensor holds varied values."""
    torch.manual_seed(20261208)
    model = LineRecognizer(
        len(CHARACTERS) + 1,
        channels=(4, 6, 8, 10),
        collapse=12,
        units=8,
        layers=2,
    )
    # Fresh batch-norm layers would fold away to nothing; give them
    # statistics and weights of their own, as training would.
    with torch.no_grad():
        for module in model.modules():
            if isinstance(module, torch.nn.BatchNorm2d):
                module.running_mean.uniform_(-0.5, 0.5)
                module.running_var.uniform_(0.5, 2.0)
                module.weight.uniform_(0.5, 1.5)
                module.bias.uniform_(-0.5, 0.5)
    return model.eval()


def cases() -> list[torch.Tensor]:
    """Return line images of several widths: noise, then smooth strokes."""
    generator = torch.Generator().manual_seed(7)
    images = []
    for index, width in enumerate(_WIDTHS):
        noise = torch.randint(
            0,
            256,
            (LINE_HEIGHT, width),
            generator=generator,
            dtype=torch.uint8,
        )
        if index % 2:
            columns = torch.arange(width).repeat(LINE_HEIGHT, 1)
            rows = torch.arange(LINE_HEIGHT).unsqueeze(1)
            strokes = ((columns * 3 + rows * 5) % 23 < _STROKE_WIDTH).to(
                torch.uint8
            )
            noise = 255 - strokes * (200 + noise // 8)
        images.append(noise)
    return images


def main() -> None:
    """Write the model and golden files, checking the export on the way."""
    model = random_model()
    tensors = stored_tensors(model)
    golden = bytearray(b"POCG") + struct.pack("<H", len(_WIDTHS))
    with torch.no_grad():
        for gray in cases():
            scores = reference_scores(tensors, gray)
            if scores.shape[0]:
                trained = model(ink(gray).reshape(1, 1, *gray.shape))[:, 0]
                drift = (trained - scores).abs().max().item()
                if drift > _FOLDING_TOLERANCE:
                    message = f"exported scores differ by {drift}"
                    raise SystemExit(message)
            golden += struct.pack("<I", gray.shape[1]) + gray.numpy().tobytes()
            golden += struct.pack("<II", *scores.shape)
            golden += scores.to(torch.float32).numpy().tobytes()
    _GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    data = model_bytes(model, "random-1", CHARACTERS)
    (_GOLDEN_DIR / "random-1.pocr").write_bytes(data)
    (_GOLDEN_DIR / "random-1.golden").write_bytes(bytes(golden))


if __name__ == "__main__":
    main()
