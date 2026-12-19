"""Check that PDFs open by Open with and by dragging them onto the window."""

# ruff: noqa: E402

import os
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication, QDialog

import plain_open_pdf.gui.views.root_window.window as window_module
import plain_open_pdf.main as launcher
from engine_pdfs import create_pdf
from plain_open_pdf.gui.app import MainWindow

WINDOWS_ROOT = Path(__file__).resolve().parents[1]
AIP = WINDOWS_ROOT / "dev-docs" / "packaging" / "advanced_installer" / "plain-open-pdf.aip"
needs_installer_project = pytest.mark.skipif(
    not AIP.is_file() and not (WINDOWS_ROOT / "dev-docs").exists(),
    reason="The public source omits the Advanced Installer project",
)
CLASSES = "Software\\Classes\\"


@pytest.fixture
def application():
    return QApplication.instance() or QApplication(sys.argv)


@pytest.fixture
def window(application, monkeypatch, tmp_path):
    settings = tmp_path / "settings"
    monkeypatch.setattr(window_module, "_PANE_SETTINGS_PATH", settings / "ui-state.json")
    monkeypatch.setattr(window_module, "_DOCUMENT_PASSWORDS_PATH", settings / "passwords.json")
    monkeypatch.setattr(window_module, "_OCR_CACHE_DIRECTORY", settings / "ocr-cache")
    viewer = MainWindow()
    yield viewer
    viewer.close()


@pytest.fixture
def opened(window, monkeypatch):
    paths = []
    monkeypatch.setattr(window, "_open_path_in_tab", paths.append)
    return paths


def drag_data(*urls):
    data = QMimeData()
    data.setUrls(list(urls))
    return data


def drag_enter(application, target, data):
    """Drag over ``target`` and return whether the window takes the drag."""
    event = QDragEnterEvent(
        QPoint(5, 5),
        Qt.DropAction.CopyAction | Qt.DropAction.MoveAction,
        data,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    application.sendEvent(target, event)
    return event.isAccepted()


def drop(application, target, data):
    event = QDropEvent(
        QPointF(5, 5),
        Qt.DropAction.CopyAction | Qt.DropAction.MoveAction,
        data,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    application.sendEvent(target, event)
    application.processEvents()
    return event


def registry_rows():
    document = ElementTree.parse(AIP).getroot()
    return [
        row
        for row in document.iter("ROW")
        if row.get("Component_") == "OpenWith" and row.get("Registry")
    ]


def test_dropping_a_pdf_opens_it_in_a_tab_and_leaves_the_file(
    application, window, tmp_path
):
    path = tmp_path / "naïve file.PDF"
    create_pdf(path, ["dropped page"])
    before = path.read_bytes()
    data = drag_data(QUrl.fromLocalFile(str(path)))

    assert drag_enter(application, window, data)
    event = drop(application, window, data)

    assert event.dropAction() == Qt.DropAction.CopyAction
    assert window._document_tabs.count() == 1
    assert window._document.source_path == path.resolve()
    assert path.read_bytes() == before


def test_every_part_of_the_window_takes_a_dropped_pdf(
    application, window, opened, tmp_path
):
    path = tmp_path / "data.pdf"
    create_pdf(path, ["page"])
    data = drag_data(QUrl.fromLocalFile(str(path)))

    targets = (
        window._document_scroll_area.viewport(),
        window._page_text.viewport(),
        window._notes_text.viewport(),
        window._thumbnail_list.viewport(),
        window._bookmark_tree.viewport(),
        window._search_input,
        window._document_tabs,
    )
    for target in targets:
        assert drag_enter(application, target, data), target
    # Qt sends the drop to the widget that took the drag: the window.
    drop(application, window._notes_text.viewport(), data)

    assert opened == [path]
    assert window._notes_text.toPlainText() == ""


def test_notes_still_take_dragged_text(window):
    text = QMimeData()
    text.setText("a note")
    assert window._notes_text.canInsertFromMimeData(text)


def test_window_refuses_everything_but_one_pdf(
    application, window, opened, tmp_path
):
    pdfs = [tmp_path / "one.pdf", tmp_path / "two.pdf"]
    for path in pdfs:
        create_pdf(path, ["page"])
    other = tmp_path / "notes.txt"
    other.write_text("text", encoding="utf-8")
    folder = tmp_path / "folder.pdf"
    folder.mkdir()

    for urls in (
        [QUrl.fromLocalFile(str(path)) for path in pdfs],
        [QUrl.fromLocalFile(str(other))],
        [QUrl.fromLocalFile(str(folder))],
        [QUrl.fromLocalFile(str(tmp_path / "missing.pdf"))],
        [QUrl("https://example.com/file.pdf")],
    ):
        assert not drag_enter(application, window, drag_data(*urls)), urls
    assert opened == []


def test_window_refuses_a_drop_while_a_dialog_is_open(
    application, window, tmp_path
):
    path = tmp_path / "next.pdf"
    create_pdf(path, ["page"])
    dialog = QDialog(window)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.setModal(True)
    dialog.show()
    try:
        data = drag_data(QUrl.fromLocalFile(str(path)))
        assert not drag_enter(application, window, data)
    finally:
        dialog.close()


def test_a_path_from_windows_is_the_file_to_open(tmp_path):
    path = tmp_path / "my file.pdf"
    arguments = launcher.build_argument_parser().parse_args([str(path)])
    assert arguments.pdf_path == path


@needs_installer_project
def test_installer_offers_open_with_for_pdfs():
    rows = {row.get("Key").removeprefix(CLASSES): row for row in registry_rows()}

    assert rows[".pdf\\OpenWithProgids"].get("Name") == "PlainOpenPDF.Document"
    opening = rows["PlainOpenPDF.Document\\shell\\open"]
    assert opening.get("Name") == "FriendlyAppName"
    assert opening.get("Value") == "PlainOpenPDF"
    command = rows["PlainOpenPDF.Document\\shell\\open\\command"]
    assert command.get("Value") == '"[#OpenPDF.exe]" "%1"'


@needs_installer_project
def test_installer_open_with_rows_are_installed_with_the_app():
    document = ElementTree.parse(AIP).getroot()
    files = {row.get("File") for row in document.iter("ROW")}
    component = next(
        row for row in document.iter("ROW") if row.get("Component") == "OpenWith"
    )
    features = [
        row.get("Feature_")
        for row in document.iter("ROW")
        if row.get("Component_") == "OpenWith" and row.get("Feature_")
    ]

    assert "OpenPDF.exe" in files
    assert component.get("KeyPath") in {row.get("Registry") for row in registry_rows()}
    assert features == ["MainFeature"]


@needs_installer_project
def test_installer_never_takes_over_pdfs():
    for row in registry_rows():
        key = row.get("Key").removeprefix(CLASSES)
        assert key.startswith("PlainOpenPDF.Document") or key.endswith(
            "\\OpenWithProgids"
        )
