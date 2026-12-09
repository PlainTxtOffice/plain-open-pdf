"""Download the fonts and texts that training pages are made from.

Run from `ocr_lab/` as `python -m pocr.fetch`. It reads `sources/fonts.json`
and `sources/texts.json`, which name every file and its licence, and saves
them under the lab's data folder. A file already there is not fetched again.
"""

from __future__ import annotations

import json
import time
import urllib.request
from typing import TYPE_CHECKING

from pocr.paths import SOURCES_DIR, data_dir

if TYPE_CHECKING:
    from pathlib import Path

_USER_AGENT = "plain-open-ocr-lab/1"
#: Seconds between requests to Project Gutenberg, which asks for patience.
_TEXT_PAUSE = 2.0
_TIMEOUT = 60


def _download(address: str, path: Path) -> None:
    """Save what an https address serves to `path`."""
    if not address.startswith("https://"):
        message = f"refusing an address that is not https: {address}"
        raise SystemExit(message)
    request = urllib.request.Request(  # noqa: S310 - https checked above
        address,
        headers={"User-Agent": _USER_AGENT},
    )
    with urllib.request.urlopen(request, timeout=_TIMEOUT) as reply:  # noqa: S310
        data = reply.read()
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    partial.write_bytes(data)
    partial.replace(path)


def fetch_fonts() -> int:
    """Fetch every listed font file and return how many were downloaded."""
    listing = json.loads((SOURCES_DIR / "fonts.json").read_text("utf-8"))
    fetched = 0
    for family in listing["families"]:
        folder = data_dir() / "fonts" / family["licence"] / family["family"]
        for file in family["files"]:
            path = folder / file["name"]
            if path.exists() and path.stat().st_size == file["size"]:
                continue
            _download(file["url"], path)
            fetched += 1
    return fetched


def fetch_texts() -> int:
    """Fetch every listed book and return how many were downloaded."""
    listing = json.loads((SOURCES_DIR / "texts.json").read_text("utf-8"))
    fetched = 0
    for book in listing["books"]:
        path = data_dir() / "texts" / f"pg{book['id']}.txt"
        if path.exists():
            continue
        _download(listing["address"].format(id=book["id"]), path)
        fetched += 1
        time.sleep(_TEXT_PAUSE)
    return fetched


def main() -> None:
    """Fetch what is missing and say how much that was."""
    fonts = fetch_fonts()
    texts = fetch_texts()
    print(f"Fetched {fonts} font files and {texts} texts into {data_dir()}.")  # noqa: T201


if __name__ == "__main__":
    main()
