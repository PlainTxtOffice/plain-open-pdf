"""The line recognizer network, as PyTorch trains it.

The Rust crate `plain_ocr_engine` runs the same layers by hand; see
`src/model/network.rs` there. Change the two together.
"""

from __future__ import annotations

import torch
from torch import nn

#: The height in pixels of a line image.
LINE_HEIGHT = 32
#: How many pixels of line width one step of the output covers.
WIDTH_STRIDE = 4
#: How each of the four convolutions pools: rows, then columns.
POOLS = ((2, 2), (2, 2), (2, 1), (2, 1))


class LineRecognizer(nn.Module):
    """Score every class at every step along the image of a text line.

    - Four 3x3 convolutions with batch normalization, each followed by a
      rectifier and pooling, leave a 32-pixel line 2 rows high and a quarter
      as wide.
    - A 2x1 convolution joins the two rows, giving one feature vector for
      every four pixels of width.
    - Bidirectional LSTM layers read the vectors in both directions, and a
      linear layer scores each class: the blank, then each character.
    """

    def __init__(
        self,
        classes: int,
        *,
        channels: tuple[int, int, int, int] = (16, 32, 64, 96),
        collapse: int = 128,
        units: int = 96,
        layers: int = 2,
    ) -> None:
        """Build the layers for `classes` outputs, the blank included."""
        super().__init__()
        blocks: list[nn.Module] = []
        inputs = 1
        for outputs, pool in zip(channels, POOLS, strict=True):
            blocks += [
                nn.Conv2d(inputs, outputs, 3, padding=1, bias=False),
                nn.BatchNorm2d(outputs),
                nn.ReLU(),
                nn.MaxPool2d(pool),
            ]
            inputs = outputs
        self.convolutions = nn.Sequential(*blocks)
        self.collapse = nn.Sequential(
            nn.Conv2d(inputs, collapse, (2, 1), bias=False),
            nn.BatchNorm2d(collapse),
            nn.ReLU(),
        )
        sizes = [collapse] + [2 * units] * (layers - 1)
        self.recurrent = nn.ModuleList(
            nn.LSTM(size, units, bidirectional=True) for size in sizes
        )
        self.out = nn.Linear(2 * units, classes)

    def forward(self, lines: torch.Tensor) -> torch.Tensor:
        """Return scores shaped (steps, lines, classes).

        `lines` is shaped (lines, 1, 32, width), with ink as 1 and paper as 0.
        """
        features = self.collapse(self.convolutions(lines))
        sequence = features.squeeze(2).permute(2, 0, 1)
        for layer in self.recurrent:
            sequence, _ = layer(sequence)
        return self.out(sequence)


def ink(gray: torch.Tensor) -> torch.Tensor:
    """Turn 8-bit gray levels into the network's input: ink 1, paper 0."""
    return 1.0 - gray.to(torch.float32) / 255.0
