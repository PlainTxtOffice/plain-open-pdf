"""Side-effect-free Linux paths for source and packaged launches."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

APP_DATA_DIR_NAME = "plain-open-pdf"
# Pre-rename name: builds called "Open PDF" stored user data in these folders.
LEGACY_APP_DATA_DIR_NAME = "open-pdf"
ASSETS_DIR = Path(__file__).resolve().parents[1] / "assets"
STORAGE_MODE = "xdg"


def xdg_directory(
    environ: Mapping[str, str],
    name: str,
    fallback: Path,
    directory_name: str = APP_DATA_DIR_NAME,
) -> Path:
    """Use an absolute XDG override, otherwise the home-relative default."""
    value = environ.get(name, "")
    root = Path(value) if value and Path(value).is_absolute() else fallback
    return root / directory_name


_CONFIG_HOME = ("XDG_CONFIG_HOME", Path.home() / ".config")
_CACHE_HOME = ("XDG_CACHE_HOME", Path.home() / ".cache")
_STATE_HOME = ("XDG_STATE_HOME", Path.home() / ".local" / "state")

CONFIG_DIR = xdg_directory(os.environ, *_CONFIG_HOME)
CACHE_DIR = xdg_directory(os.environ, *_CACHE_HOME)
ROOT_DIR = xdg_directory(os.environ, *_STATE_HOME)
LOGS_DIR = ROOT_DIR / "logs"

# Pre-rename folders, moved to the current ones on first start.
LEGACY_CONFIG_DIR = xdg_directory(
    os.environ, *_CONFIG_HOME, LEGACY_APP_DATA_DIR_NAME,
)
LEGACY_CACHE_DIR = xdg_directory(
    os.environ, *_CACHE_HOME, LEGACY_APP_DATA_DIR_NAME,
)
LEGACY_ROOT_DIR = xdg_directory(
    os.environ, *_STATE_HOME, LEGACY_APP_DATA_DIR_NAME,
)
