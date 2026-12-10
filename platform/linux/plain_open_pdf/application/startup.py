"""Prepare Linux user storage before loading desktop consumers."""

import shutil
from pathlib import Path

from plain_open_pdf.config.path_handler import (
    CACHE_DIR,
    CONFIG_DIR,
    LEGACY_CACHE_DIR,
    LEGACY_CONFIG_DIR,
    LEGACY_ROOT_DIR,
    LOGS_DIR,
    ROOT_DIR,
)


def adopt_legacy_directory(legacy: Path, current: Path) -> None:
    """Carry a pre-rename "open-pdf" folder over to its current name.

    - Runs only while the current folder is missing or empty, so data
      written under the new name is never replaced.
    - Moves the folder when possible and copies it otherwise; a failed
      copy leaves the old folder untouched for the next start.
    """
    if not legacy.is_dir() or legacy.is_symlink():
        return
    try:
        if current.exists():
            if not current.is_dir() or any(current.iterdir()):
                return
            current.rmdir()
        current.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError:
        return
    try:
        legacy.rename(current)
    except OSError:
        try:
            shutil.copytree(legacy, current)
        except OSError:
            shutil.rmtree(current, ignore_errors=True)


def prepare_storage() -> None:
    """Create the app's XDG directories without migrating other platforms."""
    for legacy, current in (
        (LEGACY_CONFIG_DIR, CONFIG_DIR),
        (LEGACY_CACHE_DIR, CACHE_DIR),
        (LEGACY_ROOT_DIR, ROOT_DIR),
    ):
        adopt_legacy_directory(legacy, current)
    for directory in (CONFIG_DIR, CACHE_DIR, LOGS_DIR):
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
