"""Exercise pane gestures, keyboard alternatives and layout recovery."""

# ruff: noqa: E402

import os
import sys
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from engine_pdfs import create_pdf
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QListView,
    QToolButton,
)

from plain_open_pdf.gui.views.root_window import window as viewer

Area = Qt.DockWidgetArea


@pytest.fixture
def open_window(tmp_path, monkeypatch):
    """Keep each layout and every document in the test directory."""
    app = QApplication.instance() or QApplication(sys.argv)
    monkeypatch.setattr(viewer, "_PANE_SETTINGS_PATH", tmp_path / "ui.json")
    monkeypatch.setattr(
        viewer, "_DOCUMENT_PASSWORDS_PATH", tmp_path / "passwords.json",
    )
    monkeypatch.setattr(viewer, "_OCR_CACHE_DIRECTORY", tmp_path / "ocr")
    windows = []

    def create():
        window = viewer.MainWindow()
        window._thread_pool = SimpleNamespace(start=lambda _task: None)
        window.resize(1100, 740)
        window.show()
        app.processEvents()
        windows.append(window)
        return window

    yield create
    for window in windows:
        window.hide()
        window.deleteLater()
    app.processEvents()


def _dock(window, name):
    return window.findChild(QDockWidget, f"{name}-dock")


def _button(dock, verb):
    name = f"{verb} {dock.windowTitle()}"
    return next(
        button
        for button in dock.titleBarWidget().findChildren(QToolButton)
        if button.accessibleName() == name
    )


def _move(dock, destination):
    menu = _button(dock, "Move").menu()
    menu.aboutToShow.emit()
    assert sum(item.isChecked() for item in menu.actions()) == 1
    action = next(item for item in menu.actions() if item.text() == destination)
    action.trigger()
    QApplication.processEvents()


def _drag(dock, target):
    """Deliver mouse events to the header without moving the real pointer."""
    title = dock.titleBarWidget()
    start = title.mapToGlobal(QPoint(20, title.height() // 2))
    _drag_mouse(title, start, target)


def _drag_mouse(widget, start, target):
    """Exercise Qt's own dock and divider handling at global coordinates."""
    left = Qt.MouseButton.LeftButton
    none = Qt.MouseButton.NoButton

    def send(kind, position, button, held):
        event = QMouseEvent(
            kind,
            widget.mapFromGlobal(position).toPointF(),
            position.toPointF(),
            button,
            held,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(widget, event)
        QApplication.processEvents()

    send(QEvent.Type.MouseMove, start, none, none)
    send(QEvent.Type.MouseButtonPress, start, left, left)
    for step in range(1, 11):
        position = start + (target - start) * (step / 10)
        send(QEvent.Type.MouseMove, position, none, left)
    send(QEvent.Type.MouseButtonRelease, target, left, none)
    QTest.qWait(30)


def _resize_columns(window, left, right, distance):
    """Drag the divider between two columns, keeping the PDF edge fixed."""
    assert left.geometry().right() < right.x()
    across = (left.geometry().right() + right.x()) // 2
    down = left.geometry().center().y()
    start = window.mapToGlobal(QPoint(across, down))
    widths = left.width(), right.width()
    document = window.centralWidget().geometry()
    _drag_mouse(window, start, start + QPoint(distance, 0))
    assert left.width() == widths[0] + distance
    assert right.width() == widths[1] - distance
    assert window.centralWidget().geometry() == document


@pytest.mark.parametrize("side", ["left", "right"])
def test_resize_side_by_side_panes(open_window, side):
    """Resize immediately in both directions and preserve the chosen split."""
    window = open_window()
    window._text_pane_action.setChecked(False)
    previews = _dock(window, "thumbnails")
    bookmarks = _dock(window, "bookmarks")
    if side == "left":
        _move(_dock(window, "notes"), "Move to Right")
        target = QPoint(8, bookmarks.height() // 2)
        _drag(previews, bookmarks.mapToGlobal(target))
    else:
        target = QPoint(previews.width() - 8, previews.height() // 2)
        _drag(bookmarks, previews.mapToGlobal(target))
    assert window.dockWidgetArea(previews) == window.dockWidgetArea(bookmarks)
    _resize_columns(window, previews, bookmarks, -25)
    _resize_columns(window, previews, bookmarks, 45)
    widths = previews.width(), bookmarks.width()
    assert window.close()

    reopened = open_window()
    previews = _dock(reopened, "thumbnails")
    bookmarks = _dock(reopened, "bookmarks")
    assert (previews.width(), bookmarks.width()) == widths
    _resize_columns(reopened, previews, bookmarks, -25)


def test_split_uses_existing_sidebar_space(open_window):
    """A wide sidebar can fit two adjustable panes without moving the PDF."""
    window = open_window()
    previews = _dock(window, "thumbnails")
    bookmarks = _dock(window, "bookmarks")
    _move(_dock(window, "notes"), "Move to Right")
    width = sum(
        dock.minimumSizeHint().width() for dock in (previews, bookmarks)
    ) + 150
    window.resizeDocks([bookmarks], [width], Qt.Orientation.Horizontal)
    QApplication.processEvents()
    edge = window.centralWidget().x()
    target = QPoint(8, bookmarks.height() // 2)
    _drag(previews, bookmarks.mapToGlobal(target))
    assert window.centralWidget().x() == edge
    _resize_columns(window, previews, bookmarks, -25)


@pytest.mark.parametrize("restore", ["reopen", "show"])
def test_recover_locked_columns(open_window, restore):
    """Recover a minimum-width split saved or revealed by the View menu."""
    window = open_window()
    previews = _dock(window, "thumbnails")
    bookmarks = _dock(window, "bookmarks")
    target = QPoint(8, bookmarks.height() // 2)
    _drag(previews, bookmarks.mapToGlobal(target))
    visible = [bookmarks, previews]
    if restore == "show":
        _button(previews, "Hide").click()
        QApplication.processEvents()
        visible = [bookmarks]
    minimums = [dock.minimumSizeHint().width() for dock in visible]
    window.resizeDocks(visible, minimums, Qt.Orientation.Horizontal)
    QApplication.processEvents()
    assert [dock.width() for dock in visible] == minimums
    if restore == "show":
        window._thumbnails_pane_action.trigger()
    else:
        assert window.close()
        window = open_window()
    QTest.qWait(30)
    previews = _dock(window, "thumbnails")
    bookmarks = _dock(window, "bookmarks")
    _resize_columns(window, previews, bookmarks, -25)
    _resize_columns(window, previews, bookmarks, 50)


def test_drop_on_occupied_side_hide_and_restore(open_window):
    """Closing only Thumbnails leaves Notes at the full right-hand height."""
    window = open_window()
    notes = _dock(window, "notes")
    previews = _dock(window, "thumbnails")
    height = previews.height()
    target = QPoint(previews.width() // 2, height - 16)
    _drag(notes, previews.mapToGlobal(target))
    assert window.dockWidgetArea(notes) == Area.RightDockWidgetArea
    assert previews.isVisible() and notes.isVisible()
    assert previews.geometry().bottom() < notes.geometry().top()
    assert not window.tabifiedDockWidgets(notes)
    across = previews.geometry().center().x()
    down = (previews.geometry().bottom() + notes.y()) // 2
    start = window.mapToGlobal(QPoint(across, down))
    initial = previews.height()
    _drag_mouse(window, start, start - QPoint(0, 40))
    assert previews.height() == initial - 40
    _button(previews, "Hide").click()
    QApplication.processEvents()
    assert not window._thumbnails_pane_action.isChecked()
    assert notes.isVisible() and notes.height() == height
    assert window.close()

    reopened = open_window()
    notes = _dock(reopened, "notes")
    previews = _dock(reopened, "thumbnails")
    assert reopened.dockWidgetArea(notes) == Area.RightDockWidgetArea
    assert not previews.isVisible()
    assert notes.isVisible() and notes.height() == height
    reopened._thumbnails_pane_action.trigger()
    QApplication.processEvents()
    assert previews.isVisible() and notes.isVisible()
    assert previews.geometry().bottom() < notes.geometry().top()


def test_drag_notes_to_empty_edges_and_reject_outside(open_window):
    """A missed drop leaves the pane attached in its last valid position."""
    window = open_window()
    notes = _dock(window, "notes")
    window._text_pane_action.setChecked(False)
    window._thumbnails_pane_action.setChecked(False)
    window._bookmarks_pane_action.setChecked(False)
    QApplication.processEvents()
    for point, edge in (
        (QPoint(1094, 350), Area.RightDockWidgetArea),
        (QPoint(6, 350), Area.LeftDockWidgetArea),
        (QPoint(550, 710), Area.BottomDockWidgetArea),
        (QPoint(1300, 350), Area.BottomDockWidgetArea),
    ):
        _drag(notes, window.mapToGlobal(point))
        assert window.dockWidgetArea(notes) == edge
        assert notes.isVisible() and not notes.isFloating()


def test_move_and_hide_preserve_unsaved_tab_notes(open_window, tmp_path):
    """The same text editor, selection and undo history survive the move."""
    first = tmp_path / "one.pdf"
    other = tmp_path / "two.pdf"
    create_pdf(first, ["first", "second"])
    create_pdf(other, ["other"])
    original = first.read_bytes()
    window = open_window()
    window.open_document_in_tab(first)
    QApplication.processEvents()
    window._handle_page_selected(2)
    notes = _dock(window, "notes")
    editor = window._notes_text
    editor.insertPlainText("Unsaved")
    editor.selectAll()
    _move(notes, "Move to Right")
    assert window.dockWidgetArea(notes) == Area.RightDockWidgetArea
    assert editor.textCursor().selectedText() == "Unsaved"
    assert editor.document().isUndoAvailable()
    _button(notes, "Hide").click()
    assert window._document.is_dirty()
    assert window._document.state.current_page_index == 1
    assert window._visible_page_index() == 1
    window.open_document_in_tab(other)
    window._notes_pane_action.trigger()
    assert editor.toPlainText() == ""
    window._activate_document_tab(0)
    assert editor.toPlainText() == "Unsaved"
    assert first.read_bytes() == original
    assert window.dockWidgetArea(notes) == Area.RightDockWidgetArea


def test_resized_panes_reopen_at_their_last_sizes(open_window):
    """Keep divider adjustments even when no further pane is moved."""
    window = open_window()
    window._text_pane_action.setChecked(False)
    notes = _dock(window, "notes")
    previews = _dock(window, "thumbnails")
    _move(notes, "Move to Right")
    _move(previews, "Move to Bottom")
    window.resizeDocks([notes], [265], Qt.Orientation.Horizontal)
    window.resizeDocks([previews], [190], Qt.Orientation.Vertical)
    QApplication.processEvents()
    width, height = notes.width(), previews.height()
    assert window.close()
    reopened = open_window()
    assert abs(_dock(reopened, "notes").width() - width) <= 1
    assert abs(_dock(reopened, "thumbnails").height() - height) <= 1
    assert reopened._thumbnail_list.flow() == QListView.Flow.LeftToRight
    assert not _dock(reopened, "extracted-text").isVisible()


def test_bottom_thumbnails_follow_page_and_tabs(open_window, tmp_path):
    """Size and scroll by height at the bottom and width at either side."""
    window = open_window()
    first = tmp_path / "first.pdf"
    other = tmp_path / "other.pdf"
    create_pdf(first, ["page"] * 80)
    create_pdf(other, ["another"] * 5)
    window.open_document_in_tab(first)
    QApplication.processEvents()
    window._handle_page_selected(55)
    window._text_pane_action.setChecked(False)
    window._notes_pane_action.setChecked(False)
    dock = _dock(window, "thumbnails")
    _move(dock, "Move to Bottom")
    view = window._thumbnail_list
    assert view.flow() == QListView.Flow.LeftToRight
    window.resizeDocks([dock], [240], Qt.Orientation.Vertical)
    QTest.qWait(50)
    assert view.gridSize().height() == view.viewport().height()
    assert view.viewport().rect().intersects(view.visualItemRect(view.item(54)))
    assert view.horizontalScrollBar().value() > 0
    assert view.verticalScrollBar().maximum() == 0
    window._thumbnail_spacing.setValue(48)
    QApplication.processEvents()
    start, end = window._visible_thumbnail_range()
    assert start <= 54 <= end
    assert end - start < 20
    assert window._document.state.current_page_index == 54
    assert window._visible_page_index() == 54
    view.scrollToItem(view.item(30), QListView.ScrollHint.PositionAtCenter)
    QApplication.processEvents()
    window._thumbnail_spacing.setValue(0)
    QApplication.processEvents()
    assert view.indexAt(view.viewport().rect().center()).row() == 30
    assert view.currentRow() == 54
    window.open_document_in_tab(other)
    assert window._thumbnail_list.flow() == QListView.Flow.LeftToRight
    _move(dock, "Move to Left")
    window._activate_document_tab(0)
    assert view.flow() == QListView.Flow.TopToBottom
    assert window._document.state.current_page_index == 54
    assert window._visible_page_index() == 54
    assert view.currentRow() == 54
    window.close()
