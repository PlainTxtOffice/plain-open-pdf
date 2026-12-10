"""The font that draws unembedded PDF text is found the Linux way."""

import os
from pathlib import Path

from plain_open_pdf.adapters.document.engine import document


def test_bundled_copy_comes_before_system_fonts(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv(
        "XDG_DATA_DIRS",
        os.pathsep.join([str(tmp_path / "a"), str(tmp_path / "b")]),
    )

    candidates = document.fallback_font_candidates()

    assert candidates[0] == document._FALLBACK_FONT_PATH
    assert candidates[0].parts[-3:] == ("assets", "fonts", "DejaVuSans.ttf")
    assert candidates[1] == (
        tmp_path / "home/fonts/truetype/dejavu/DejaVuSans.ttf"
    )
    # Debian and Ubuntu, then Fedora, then others, under each data folder.
    assert tmp_path / "a/fonts/truetype/dejavu/DejaVuSans.ttf" in candidates
    assert tmp_path / "b/fonts/dejavu-sans-fonts/DejaVuSans.ttf" in candidates
    assert tmp_path / "b/fonts/TTF/DejaVuSans.ttf" in candidates


def test_default_data_folders_follow_the_xdg_defaults(monkeypatch) -> None:
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_DIRS", raising=False)

    candidates = document.fallback_font_candidates()

    assert Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf") in candidates
    assert (
        Path("~/.local/share").expanduser()
        / "fonts/truetype/dejavu/DejaVuSans.ttf"
    ) in candidates


def test_system_font_is_read_when_no_copy_is_bundled(
    monkeypatch,
    tmp_path,
) -> None:
    font = tmp_path / "share/fonts/truetype/dejavu/DejaVuSans.ttf"
    font.parent.mkdir(parents=True)
    font.write_bytes(b"font data")
    monkeypatch.setattr(
        document,
        "fallback_font_candidates",
        lambda: (tmp_path / "missing.ttf", font),
    )
    document._fallback_font.cache_clear()
    try:
        assert document._fallback_font() == b"font data"
    finally:
        document._fallback_font.cache_clear()
