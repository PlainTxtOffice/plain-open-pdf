"""Check how the feedback draft names the way the app was installed."""

from pathlib import Path

import pytest

from plain_open_pdf.gui.views.menus.help import feedback


def test_summary_has_an_install_line() -> None:
    summary = feedback.with_install_line("App 1.2.3\nWindows 11\nAMD64", "Portable")
    assert summary.splitlines() == [
        "App 1.2.3",
        "Install: Portable",
        "Windows 11",
        "AMD64",
    ]


def test_running_from_source_is_named() -> None:
    assert feedback.install_kind() == "Source"


@pytest.mark.parametrize(
    ("packaged", "marker", "expected"),
    [
        (True, False, "Microsoft Store"),
        (False, True, "Portable"),
        (False, False, "Installer"),
    ],
)
def test_compiled_builds_are_told_apart(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    packaged: bool,
    marker: bool,
    expected: str,
) -> None:
    module_file = tmp_path / "dist" / "package" / "gui" / "feedback.py"
    module_file.parent.mkdir(parents=True)
    if marker:
        (tmp_path / "dist" / "portable.marker").write_bytes(b"")
    monkeypatch.setitem(feedback.__dict__, "__compiled__", object())
    monkeypatch.setattr(feedback, "__file__", str(module_file))
    monkeypatch.setattr(feedback, "has_package_identity", lambda: packaged)
    assert feedback.install_kind() == expected
