"""Side-by-side Windows startup and per-user PDF registration."""

import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest

from packaging_support import POWERSHELL, PROJECT
from plain_open_pdf import main
from plain_open_pdf.config import edition


def test_dev_identity_survives_updates_but_never_matches_release(monkeypatch):
    release = main._single_instance_server_name()
    assert release.startswith("plainopenpdf.viewer.primary.")
    assert edition.current.app_id == "plainopenpdf.viewer.0"
    first = edition.development("123456789a")
    second = edition.development("abcdef0123")
    assert first.app_id == second.app_id != edition.current.app_id
    monkeypatch.setattr(edition, "current", first)
    endpoint = main._single_instance_server_name()
    assert endpoint == release.replace(".primary.", ".dev.")
    monkeypatch.setattr(edition, "current", second)
    assert main._single_instance_server_name() == endpoint


def test_dev_entry_point_opens_its_own_window_and_profile(tmp_path):
    # Start with fresh module imports just as the standalone executable does.
    # The offscreen event loop closes itself after checking the live window.
    probe = r"""
import os, sys
from pathlib import Path
from PySide6.QtWidgets import QApplication
from plain_open_pdf import dev
from plain_open_pdf.config import path_handler as paths

dev.ASSETS_DIR = Path(os.environ["LOCALAPPDATA"])
stamp = "123456789a | 2026-12-20 14:00 UTC | 851"
(dev.ASSETS_DIR / "dev-build.txt").write_text(stamp + "\n")
sys.argv = ["plain-open-pdf-dev.exe"]

def check_window():
    from plain_open_pdf.gui.app import MainWindow
    from plain_open_pdf.gui.views.menus.help import about_plain_open_pdf as about
    from plain_open_pdf.gui.views.root_window import window

    app = QApplication.instance()
    viewer = next(item for item in app.topLevelWidgets() if isinstance(item, MainWindow))
    assert app.platformName() == "offscreen"
    assert app.applicationName() == about.APP_NAME == "PlainOpenPDF Dev"
    assert app.property("developmentBuild") == stamp
    assert about.version_text().splitlines()[1:] == ["Build 851"]
    assert viewer.windowTitle() == "PlainOpenPDF Dev [851]"
    assert paths.ROOT_DIR == dev.ASSETS_DIR / "plain-open-pdf-dev"
    for file in (window._PANE_SETTINGS_PATH, window._DOCUMENT_PASSWORDS_PATH,
                 window._OCR_CACHE_DIRECTORY):
        assert file.is_relative_to(paths.ROOT_DIR)
    viewer.close()
    app.processEvents()
    return 0

QApplication.exec = staticmethod(check_window)
raise SystemExit(dev.run())
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", probe],
        cwd=PROJECT,
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", LOGNAME=str(uuid4()),
                 LOCALAPPDATA=str(tmp_path)),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        # A cold import of Qt from a shared drive can take over 30 seconds.
        # This probe checks the Dev identity and data paths, not launch speed.
        capture_output=True, text=True, timeout=90,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "plain-open-pdf-dev/logs/PlainOpenPDF_Dev.log").is_file()
    assert not (tmp_path / "plain-open-pdf").exists()


@pytest.mark.skipif(not POWERSHELL or sys.platform != "win32", reason="Windows Shell")
def test_registration_offers_dev_without_taking_the_pdf_default():
    preview = subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command",
         "& ./scripts/dev/register.ps1 -Preview | ConvertTo-Json -Depth 6 -Compress"],
        cwd=PROJECT, capture_output=True, text=True, encoding="utf-8", timeout=25,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    assert preview.returncode == 0, preview.stderr
    plan = json.loads(preview.stdout)
    dev = edition.development("123456789a")
    target = Path(plan["Executable"])
    assert target.name == "plain-open-pdf-dev.exe"
    assert target.parent.name == dev.name
    assert Path(plan["Shortcut"]).name == dev.name + ".lnk"
    keys = plan["Registry"]
    program = "PlainOpenPDF.Dev.Document"
    classes = "Software\\Classes\\"
    capabilities = keys[r"Software\RegisteredApplications"][dev.name]
    assert keys[capabilities + r"\FileAssociations"] == {".pdf": program}
    assert keys[classes + r".pdf\OpenWithProgids"] == {program: ""}
    assert classes + ".pdf" not in keys
    assert not any("UserChoice" in key or "PlainOpenPDF.Document" in key for key in keys)
    for registration in (program, "Applications\\" + target.name):
        key = classes + registration
        assert keys[key]["AppUserModelID"] == dev.app_id
        assert keys[key]["FriendlyAppName"] == dev.name
        assert keys[key + r"\shell\open\command"][""] == f'"{target}" "%1"'
