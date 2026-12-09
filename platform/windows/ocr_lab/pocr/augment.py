"""Make a clean rendered line look like a scan of printed paper.

A scanner or a fax does not give the crisp, upright, evenly lit image that
rendering a PDF does. A network trained only on rendered text reads scans
badly, so most training lines are passed through this first.

The changes come in two steps, because the line's box is found between
them, as layout would find it on a real scan:

1. `reshape` changes where the ink is: a slight turn, thicker or thinner
   strokes, blur, and loss of resolution.
2. `relight` changes how it is lit: faint ink, gray paper, uneven
   lighting, grain, and specks.

Only gray images are handled, as 8-bit arrays with rows from the top.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import numpy as np
import torch
from torch.nn import functional

if TYPE_CHECKING:
    import random

# Pages are made in many processes at once; each uses one thread.
torch.set_num_threads(1)

_PAPER = 255.0
#: The most a line is turned, in degrees: what is left after a page has
#: been straightened, or a page fed a little askew.
_MAX_TURN = 1.2
_MAX_BLUR = 1.6
_MAX_SHRINK = 2.4


def _tensor(image: np.ndarray) -> torch.Tensor:
    return torch.from_numpy(image.astype(np.float32)).reshape(
        1, 1, *image.shape
    )


def _array(image: torch.Tensor) -> np.ndarray:
    return image.reshape(image.shape[2:]).clamp(0.0, _PAPER).numpy()


def _turn(image: torch.Tensor, degrees: float) -> torch.Tensor:
    """Turn the image about its middle, with paper where nothing was."""
    angle = math.radians(degrees)
    height, width = image.shape[2:]
    # The sampling grid works in a square from -1 to 1, so a turn must
    # allow for the image's shape.
    cos, sin = math.cos(angle), math.sin(angle)
    matrix = torch.tensor(
        [[[cos, sin * height / width, 0.0], [-sin * width / height, cos, 0.0]]],
    )
    grid = functional.affine_grid(
        matrix, list(image.shape), align_corners=False
    )
    turned = functional.grid_sample(
        image - _PAPER,
        grid,
        mode="bilinear",
        padding_mode="zeros",
        align_corners=False,
    )
    return turned + _PAPER


def _weigh(image: torch.Tensor, rng: random.Random) -> torch.Tensor:
    """Thicken or thin the strokes, by part of a pixel."""
    share = rng.uniform(0.2, 0.9)
    if rng.randrange(2):
        # Thicker: each pixel takes on some of its darkest neighbour.
        darkest = -functional.max_pool2d(-image, 3, stride=1, padding=1)
        return image * (1 - share) + darkest * share
    lightest = functional.max_pool2d(image, 3, stride=1, padding=1)
    return image * (1 - share * 0.6) + lightest * share * 0.6


def _blur(image: torch.Tensor, sigma: float) -> torch.Tensor:
    reach = max(1, math.ceil(sigma * 2.5))
    offsets = torch.arange(-reach, reach + 1, dtype=torch.float32)
    kernel = torch.exp(-(offsets**2) / (2 * sigma * sigma))
    kernel /= kernel.sum()
    padded = functional.pad(
        image, (reach, reach, reach, reach), mode="replicate"
    )
    across = functional.conv2d(padded, kernel.reshape(1, 1, 1, -1))
    return functional.conv2d(across, kernel.reshape(1, 1, -1, 1))


def _coarsen(image: torch.Tensor, factor: float) -> torch.Tensor:
    """Lose resolution: shrink the image and bring it back to size."""
    size = image.shape[2:]
    small = [max(4, round(side / factor)) for side in size]
    shrunk = functional.interpolate(image, size=small, mode="area")
    return functional.interpolate(
        shrunk,
        size=list(size),
        mode="bilinear",
        align_corners=False,
    )


def reshape(image: np.ndarray, rng: random.Random) -> np.ndarray:
    """Change where a line's ink lies, as scanning does.

    Returns:
        The changed image as floating-point gray levels, the same size.

    """
    work = _tensor(image)
    if rng.random() < 0.5:  # noqa: PLR2004 - half the lines are turned
        work = _turn(work, rng.uniform(-_MAX_TURN, _MAX_TURN))
    if rng.random() < 0.4:  # noqa: PLR2004
        work = _weigh(work, rng)
    coarse = rng.random() < 0.5  # noqa: PLR2004
    if coarse:
        work = _coarsen(work, rng.uniform(1.2, _MAX_SHRINK))
    if rng.random() < 0.6:  # noqa: PLR2004
        # A coarse image is soft already; much more blur would leave
        # nothing to read.
        limit = _MAX_BLUR / 2 if coarse else _MAX_BLUR
        work = _blur(work, rng.uniform(0.4, limit))
    return _array(work)


def relight(image: np.ndarray, rng: random.Random) -> np.ndarray:
    """Change how a line is lit, as paper, ink, and a scanner's lamp do.

    Returns:
        The changed image as 8-bit gray levels, the same size.

    """
    height, width = image.shape
    seed = rng.getrandbits(32)
    noise = np.random.default_rng(seed)
    # Ink that is not quite black on paper that is not quite white.
    ink = rng.uniform(0.0, 95.0) if rng.random() < 0.7 else 0.0  # noqa: PLR2004
    paper = rng.uniform(190.0, 255.0) if rng.random() < 0.7 else _PAPER  # noqa: PLR2004
    work = ink + image / _PAPER * (paper - ink)
    if rng.random() < 0.4:  # noqa: PLR2004 - some lamps light one side more
        across = np.linspace(-1.0, 1.0, width, dtype=np.float32)
        down = np.linspace(-1.0, 1.0, height, dtype=np.float32)[:, None]
        work = work + across * rng.uniform(-22.0, 22.0)
        work = work + down * rng.uniform(-10.0, 10.0)
    if rng.random() < 0.7:  # noqa: PLR2004
        grain = rng.uniform(1.5, 13.0)
        work = work + noise.normal(0.0, grain, size=work.shape)
    if rng.random() < 0.15:  # noqa: PLR2004 - a few dark and light specks
        specks = noise.random(work.shape)
        share = rng.uniform(0.0005, 0.004)
        work = np.where(specks < share, rng.uniform(0.0, 90.0), work)
        work = np.where(specks > 1 - share, _PAPER, work)
    return np.clip(np.rint(work), 0, 255).astype(np.uint8)


#: The most a whole page is turned, in degrees: a sheet fed askew.
_MAX_PAGE_TURN = 3.0


def scan_page(image: np.ndarray, rng: random.Random) -> np.ndarray:
    """Make a whole rendered page look scanned, turned a few degrees.

    Returns:
        The changed page as 8-bit gray levels, the same size.

    """
    work = _tensor(image)
    work = _turn(work, rng.uniform(-_MAX_PAGE_TURN, _MAX_PAGE_TURN))
    if rng.random() < 0.5:  # noqa: PLR2004 - half the pages lose resolution
        work = _coarsen(work, rng.uniform(1.2, 2.0))
    work = _blur(work, rng.uniform(0.4, 1.0))
    return relight(_array(work), rng)
