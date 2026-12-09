"""Where the lab keeps what is not in the repository."""

from __future__ import annotations

import os
from pathlib import Path

#: The lab's own folder in the repository.
LAB_DIR = Path(__file__).resolve().parents[1]
#: Lists of the fonts and texts to fetch, with their licences.
SOURCES_DIR = LAB_DIR / "sources"


def data_dir() -> Path:
    """Return the folder for fonts, texts, pages, and checkpoints.

    - It is outside the repository and outside the app's data folders.
      Set `PLAIN_OPEN_OCR_LAB` to put it somewhere else.
    """
    override = os.environ.get("PLAIN_OPEN_OCR_LAB")
    if override:
        return Path(override)
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / ".local" / "share"
    return base / "plain-open-ocr-lab"
