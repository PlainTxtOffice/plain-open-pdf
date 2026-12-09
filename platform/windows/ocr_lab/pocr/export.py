"""Write a trained recognizer as a model file for the Rust engine.

The file format is described byte by byte in
`plain_ocr_engine/src/model/format.rs`.

- Batch normalization is folded into the convolution before it, so the
  engine needs no such layer.
- Weights are stored as 8-bit integers with one scale for each output
  channel or unit; biases stay as floats.
- `reference_scores` runs the network from the tensors as the file holds
  them, which is what the engine's output is compared with.
"""

from __future__ import annotations

import struct
from typing import TYPE_CHECKING

import torch
from torch import nn
from torch.nn import functional

from pocr.model import LINE_HEIGHT, POOLS, WIDTH_STRIDE, LineRecognizer

if TYPE_CHECKING:
    from pathlib import Path

FORMAT_VERSION = 1
_QUANTIZED_LEVELS = 127


def _folded(
    convolution: nn.Conv2d,
    norm: nn.BatchNorm2d,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Return the weight and bias of a convolution with its norm folded in."""
    scale = norm.weight / torch.sqrt(norm.running_var + norm.eps)
    weight = convolution.weight * scale.reshape(-1, 1, 1, 1)
    bias = norm.bias - norm.running_mean * scale
    return weight, bias


def named_tensors(model: LineRecognizer) -> dict[str, torch.Tensor]:
    """Return the model's tensors under the names the engine reads."""
    tensors: dict[str, torch.Tensor] = {}
    blocks = list(model.convolutions)
    for number in range(len(POOLS)):
        convolution, norm = blocks[4 * number], blocks[4 * number + 1]
        weight, bias = _folded(convolution, norm)
        tensors[f"conv{number + 1}.weight"] = weight
        tensors[f"conv{number + 1}.bias"] = bias
    weight, bias = _folded(model.collapse[0], model.collapse[1])
    tensors["collapse.weight"] = weight
    tensors["collapse.bias"] = bias
    for number, layer in enumerate(model.recurrent, start=1):
        for way, suffix in (("fwd", ""), ("bwd", "_reverse")):
            name = f"lstm{number}.{way}"
            tensors[f"{name}.w_ih"] = getattr(layer, f"weight_ih_l0{suffix}")
            tensors[f"{name}.w_hh"] = getattr(layer, f"weight_hh_l0{suffix}")
            # The engine adds one bias; PyTorch keeps two and adds both.
            tensors[f"{name}.bias"] = getattr(
                layer,
                f"bias_ih_l0{suffix}",
            ) + getattr(layer, f"bias_hh_l0{suffix}")
    tensors["out.weight"] = model.out.weight
    tensors["out.bias"] = model.out.bias
    return {name: value.detach().cpu() for name, value in tensors.items()}


def quantize(tensor: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """Return 8-bit values and the scale of each first-dimension slice."""
    flat = tensor.reshape(tensor.shape[0], -1)
    scales = flat.abs().amax(dim=1) / _QUANTIZED_LEVELS
    scales = torch.where(scales > 0, scales, torch.ones_like(scales))
    levels = torch.round(flat / scales.unsqueeze(1))
    levels = levels.clamp(-_QUANTIZED_LEVELS, _QUANTIZED_LEVELS)
    return levels.to(torch.int8).reshape(tensor.shape), scales


def stored_tensors(model: LineRecognizer) -> dict[str, torch.Tensor]:
    """Return the tensors as the engine sees them after reading the file."""
    stored: dict[str, torch.Tensor] = {}
    for name, value in named_tensors(model).items():
        if value.dim() == 1:
            stored[name] = value.to(torch.float32)
            continue
        levels, scales = quantize(value)
        shape = [-1] + [1] * (value.dim() - 1)
        stored[name] = levels.to(torch.float32) * scales.reshape(shape)
    return stored


def model_bytes(model: LineRecognizer, model_id: str, characters: str) -> bytes:
    """Return the model file's bytes."""
    out = bytearray(b"POCR")
    out += struct.pack("<H", FORMAT_VERSION)
    identifier = model_id.encode()
    out += struct.pack("<H", len(identifier)) + identifier
    out += struct.pack("<H", len(characters))
    for character in characters:
        out += struct.pack("<I", ord(character))
    tensors = named_tensors(model)
    out += struct.pack("<HH", LINE_HEIGHT, len(tensors))
    for name, value in tensors.items():
        out += struct.pack("<B", len(name)) + name.encode("ascii")
        out += struct.pack("<B", value.dim())
        out += struct.pack(f"<{value.dim()}I", *value.shape)
        if value.dim() == 1:
            out += b"\x00" + value.to(torch.float32).numpy().tobytes()
            continue
        levels, scales = quantize(value)
        out += b"\x01" + scales.to(torch.float32).numpy().tobytes()
        out += levels.numpy().tobytes()
    out += struct.pack("<I", checksum(bytes(out)))
    return bytes(out)


def checksum(data: bytes) -> int:
    """Return the FNV-1a hash that ends a model file."""
    value = 0x811C9DC5
    for byte in data:
        value = ((value ^ byte) * 0x01000193) & 0xFFFFFFFF
    return value


def write_model(
    model: LineRecognizer,
    path: Path,
    *,
    model_id: str,
    characters: str,
) -> None:
    """Write the model file to `path`."""
    path.write_bytes(model_bytes(model, model_id, characters))


def reference_scores(
    tensors: dict[str, torch.Tensor],
    gray: torch.Tensor,
) -> torch.Tensor:
    """Score one line from stored tensors, as the engine does.

    `gray` is shaped (32, width) with 8-bit levels. Returns scores shaped
    (steps, classes); a line narrower than one step gives no steps.
    """
    classes = tensors["out.bias"].shape[0]
    if gray.shape[1] < WIDTH_STRIDE:
        return torch.zeros(0, classes)
    features = (1.0 - gray.to(torch.float32) / 255.0).reshape(1, 1, *gray.shape)
    for number, pool in enumerate(POOLS, start=1):
        features = functional.conv2d(
            features,
            tensors[f"conv{number}.weight"],
            tensors[f"conv{number}.bias"],
            padding=1,
        )
        features = functional.max_pool2d(functional.relu(features), pool)
    features = functional.relu(
        functional.conv2d(
            features,
            tensors["collapse.weight"],
            tensors["collapse.bias"],
        ),
    )
    sequence = features.squeeze(2).permute(2, 0, 1).squeeze(1)
    number = 1
    while f"lstm{number}.fwd.w_ih" in tensors:
        ahead = _lstm(tensors, f"lstm{number}.fwd", sequence)
        behind = _lstm(tensors, f"lstm{number}.bwd", sequence.flip(0)).flip(0)
        sequence = torch.cat([ahead, behind], dim=1)
        number += 1
    return sequence @ tensors["out.weight"].T + tensors["out.bias"]


def _lstm(
    tensors: dict[str, torch.Tensor],
    name: str,
    sequence: torch.Tensor,
) -> torch.Tensor:
    """Run one direction of an LSTM layer over (steps, size) vectors."""
    w_ih, w_hh = tensors[f"{name}.w_ih"], tensors[f"{name}.w_hh"]
    bias = tensors[f"{name}.bias"]
    units = w_hh.shape[1]
    hidden = torch.zeros(units)
    cell = torch.zeros(units)
    outputs = []
    for vector in sequence:
        gates = w_ih @ vector + w_hh @ hidden + bias
        enter, forget, candidate, leave = gates.split(units)
        cell = torch.sigmoid(forget) * cell + torch.sigmoid(enter) * torch.tanh(
            candidate,
        )
        hidden = torch.sigmoid(leave) * torch.tanh(cell)
        outputs.append(hidden)
    return torch.stack(outputs)
