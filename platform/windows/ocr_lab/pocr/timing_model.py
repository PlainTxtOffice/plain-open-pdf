"""Write a full-size model with random weights, for timing the engine.

Run from `ocr_lab/` as `python -m pocr.timing_model PATH`. The weights mean
nothing; the file has the size and layers of the model that will ship, so
`cargo run --release --example time_line -- PATH` in `plain_ocr_engine/`
shows how long a line takes.
"""

from __future__ import annotations

import sys
from pathlib import Path

import torch

from pocr.charset import CHARACTERS
from pocr.export import write_model
from pocr.model import LineRecognizer


def main() -> None:
    """Write the model file to the path given on the command line."""
    if len(sys.argv) != 2:  # noqa: PLR2004 - the script name and one path
        raise SystemExit(__doc__)
    torch.manual_seed(1)
    model = LineRecognizer(len(CHARACTERS) + 1).eval()
    path = Path(sys.argv[1])
    path.parent.mkdir(parents=True, exist_ok=True)
    write_model(model, path, model_id="timing-1", characters=CHARACTERS)


if __name__ == "__main__":
    main()
