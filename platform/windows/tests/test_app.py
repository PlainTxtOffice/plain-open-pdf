# ruff: noqa: E402

import json
import logging
import math
import os
import sys

from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_FONT_DIRECTORY = Path(__file__).resolve().parents[1] / "assets" / "fonts"
if _FONT_DIRECTORY.exists():
    os.environ.setdefault("QT_QPA_FONTDIR", str(_FONT_DIRECTORY))
import pytest

from engine_pdfs import (
    PdfBuilder,
    create_named_destination_pdf,
    create_pdf,
    edited_pdf,
    open_pdf,
)

from PySide6.QtGui import QAction
from PySide6.QtGui import QCloseEvent
from PySide6.QtGui import QColor
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtGui import QIcon
from PySide6.QtGui import QKeyEvent
from PySide6.QtGui import QMouseEvent
from PySide6.QtGui import QPalette
from PySide6.QtGui import QTextDocument
from PySide6.QtGui import QWheelEvent
from PySide6.QtCore import QEvent
from PySide6.QtCore import QPoint
from PySide6.QtCore import QPointF
from PySide6.QtCore import QRect
from PySide6.QtCore import QRectF
from PySide6.QtCore import QUrl
from PySide6.QtCore import QSize
from PySide6.QtCore import Qt
from PySide6.QtPrintSupport import QAbstractPrintDialog
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox
from PySide6.QtWidgets import QFileDialog
from PySide6.QtWidgets import QApplication
from PySide6.QtWidgets import QDialog
from PySide6.QtWidgets import QListView
from PySide6.QtWidgets import QMenu
from PySide6.QtWidgets import QPushButton
from PySide6.QtWidgets import QDockWidget
from PySide6.QtWidgets import QStyle
from PySide6.QtWidgets import QToolBar
from PySide6.QtWidgets import QToolButton

import plain_open_pdf.gui.views.root_window.window as app_module
from plain_open_pdf.gui.views.menus.help.about_plain_open_pdf import AboutDialog
import plain_open_pdf.gui.views.root_window.navigation.bookmarks as bookmarks_module
import plain_open_pdf.gui.views.rendering.selection as selection_module
import plain_open_pdf.gui.views.root_window.navigation.page_links as page_links_module
import plain_open_pdf.gui.views.root_window.panes.thumbnails as thumbnails_module
import plain_open_pdf.gui.views.workflows.printing as printing_module
from plain_open_pdf.adapters.document.engine.qt import qimage_from_render
from plain_open_pdf.adapters.document.engine.rendering import (
    display_size_for_page_size,
)
from plain_open_pdf.adapters.ocr.cache import OcrCache
from plain_open_pdf.domains.document.models import (
    PdfOcrPageResult,
    PdfOutlineItem,
    PdfPageLink,
)
from plain_open_pdf.gui.app import MainWindow
from plain_open_pdf.gui.views.rendering.page_metrics import PAGE_CONTENT_CHROME
from plain_open_pdf.gui.views.rendering.page_surface import PageSurfaceLabel
from plain_open_pdf.gui.views.rendering.regions import (
    geometry as region_geometry,
)
from plain_open_pdf.gui.views.rendering.regions import (
    render_queue as region_queue,
)
from plain_open_pdf.gui.views.dialogs.properties_dialog import DocumentPropertiesDialog
from plain_open_pdf.gui.views.dialogs.settings_dialog import SettingsDialog


class _NoOpThreadPool:
    def start(self, _task: object) -> None:
        return None


class _ImmediateThreadPool:
    def start(self, task: object) -> None:
        task.run()


class _FailingThreadPool:
    def start(self, _task: object) -> None:
        msg = "Dirty documents should not queue source-file render tasks."
        raise AssertionError(msg)


class _CollectingThreadPool:
    def __init__(self) -> None:
        self.tasks: list[object] = []

    def start(self, task: object) -> None:
        self.tasks.append(task)


class _FakeContextMenu:
    def __init__(self, *_args, **_kwargs) -> None:
        self._actions: list[QAction] = []

    def addAction(self, text: str) -> QAction:
        action = QAction(text)
        self._actions.append(action)
        return action

    def actions(self) -> list[QAction]:
        return self._actions

    def exec(self, *_args, **_kwargs) -> QAction | None:
        return self._actions[0] if self._actions else None

    def setPalette(self, _palette: object) -> None:
        return None

    def setStyleSheet(self, _style_sheet: str) -> None:
        return None


@pytest.fixture(autouse=True)
def _isolate_ui_settings(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        app_module,
        "_PANE_SETTINGS_PATH",
        tmp_path / "ui-state.json",
    )
    monkeypatch.setattr(
        app_module,
        "_DOCUMENT_PASSWORDS_PATH",
        tmp_path / "document-passwords.json",
    )
    monkeypatch.setattr(
        app_module, "_OCR_CACHE_DIRECTORY", tmp_path / "ocr-cache",
    )


def _app() -> QApplication:
    return QApplication.instance() or QApplication(sys.argv)


def _create_sample_pdf(path: Path) -> None:
    create_pdf(path, ["first page", "second page"])


def _create_three_page_pdf(path: Path) -> None:
    create_pdf(path, [f"page {page_number}" for page_number in range(1, 4)])


def _create_single_page_pdf(
    path: Path,
    *,
    width: float,
    height: float,
) -> None:
    create_pdf(
        path,
        ["single page"],
        width=width,
        height=height,
        point=(20.0, 40.0),
    )


def _create_password_protected_pdf(path: Path) -> None:
    builder = PdfBuilder()
    builder.new_page()
    builder.insert_text(0, (72, 72), "locked")
    builder.save(path, user_password="user-pass", owner_password="owner-pass")


def _create_image_only_pdf(path: Path, *, page_count: int = 1) -> None:
    create_pdf(path, [""] * page_count)


def _create_linked_pdf(path: Path) -> None:
    builder = PdfBuilder()
    for _ in range(4):
        builder.new_page()
    builder.insert_text(1, (72, 72), "target page")
    builder.insert_text(0, (72, 72), "external link")
    builder.insert_uri_link(0, (72, 72, 152, 96), "https://example.com/spec")
    builder.insert_text(0, (72, 140), "internal link")
    builder.insert_page_link(
        0,
        (72, 140, 152, 164),
        target_page=1,
        point=(20, 250),
    )
    builder.save(path)


def _build_ocr_page_result(page_index: int, text: str) -> PdfOcrPageResult:
    words = []
    cursor_x = 72.0
    for word_index, word in enumerate(text.split()):
        word_width = max(len(word) * 8.0, 12.0)
        words.append(
            (
                cursor_x,
                72.0,
                cursor_x + word_width,
                92.0,
                word,
                0,
                0,
                word_index,
            ),
        )
        cursor_x += word_width + 8.0

    return PdfOcrPageResult(
        page_index=page_index,
        text=text,
        words=tuple(words),
        engine_name="fake-ocr",
    )


class _FakeOcrBackend:
    def __init__(self, results_by_page: dict[int, PdfOcrPageResult]) -> None:
        self._results_by_page = results_by_page
        self.calls: list[tuple[int, tuple[str, ...]]] = []

    def recognize_page(
        self,
        document: object,
        page_index: int,
        *,
        language_codes: tuple[str, ...],
    ) -> PdfOcrPageResult:
        del document
        self.calls.append((page_index, language_codes))
        return self._results_by_page[page_index]


def _mouse_press_event(*, x: float, y: float) -> QMouseEvent:
    position = QPointF(x, y)
    return QMouseEvent(
        QEvent.Type.MouseButtonPress,
        position,
        position,
        position,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )


def _ctrl_wheel_event(
    *,
    x: float,
    y: float,
    angle_delta_y: int,
    pixel_delta_y: int = 0,
) -> QWheelEvent:
    position = QPointF(x, y)
    return QWheelEvent(
        position,
        position,
        QPoint(0, pixel_delta_y),
        QPoint(0, angle_delta_y),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.ControlModifier,
        Qt.ScrollPhase.ScrollUpdate,
        False,
    )


def test_thumbnail_items_do_not_show_page_captions() -> None:
    assert MainWindow._thumbnail_item_text(0) == ""


def test_open_document_logs_page_count(tmp_path: Path, caplog) -> None:
    _app()
    source_path = tmp_path / "logging.pdf"
    _create_sample_pdf(source_path)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()

    with caplog.at_level(logging.INFO, logger=app_module.__name__):
        assert window._open_document(source_path) is True

    assert "Opened PDF with 2 pages." in caplog.messages


def test_thumbnail_list_centers_icons_in_single_column() -> None:
    _app()
    window = MainWindow()
    thumbnail_list = window._thumbnail_list

    assert thumbnail_list.viewMode() == QListView.ViewMode.IconMode
    assert thumbnail_list.flow() == QListView.Flow.TopToBottom
    assert thumbnail_list.isWrapping() is False
    assert thumbnail_list.movement() == QListView.Movement.Static
    assert thumbnail_list.verticalScrollMode() == QListView.ScrollMode.ScrollPerPixel
    assert (
        thumbnail_list.gridSize().width()
        >= window._thumbnail_item_size().width()
    )
    assert (
        thumbnail_list.gridSize().height()
        == window._thumbnail_item_size().height() + window._thumbnail_spacing.value()
    )


def test_thumbnail_grid_uses_the_full_viewport_width() -> None:
    app = _app()
    window = MainWindow()
    window.resize(1000, 700)
    window.show()
    app.processEvents()

    window._update_thumbnail_grid_size()

    assert window._thumbnail_list.gridSize().width() == (
        window._thumbnail_list.viewport().width()
    )


def test_thumbnail_items_fill_the_viewport_width(tmp_path: Path) -> None:
    app = _app()
    source_path = tmp_path / "thumbnail-item-width.pdf"
    _create_sample_pdf(source_path)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.resize(1000, 700)
    window.show()
    window._open_document(source_path)
    app.processEvents()

    item = window._thumbnail_list.item(0)

    assert item is not None
    assert window._thumbnail_list.visualItemRect(item).width() == (
        window._thumbnail_list.viewport().width()
    )
    assert window._thumbnail_pane.width() == window._thumbnail_list.width()


def test_thumbnail_items_reserve_space_before_icons_render(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "thumbnail-spacing.pdf"
    _create_three_page_pdf(source_path)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()

    window.open_document_in_tab(source_path)

    expected_height = window._thumbnail_item_size().height()
    assert expected_height > window._thumbnail_icon_size().height()
    assert all(
        window._thumbnail_list.item(row).sizeHint().height() == expected_height
        for row in range(window._thumbnail_list.count())
    )


def test_thumbnail_pane_width_is_resizable_via_the_splitter() -> None:
    app = _app()
    window = MainWindow()
    window.resize(1100, 700)
    window.show()
    app.processEvents()

    target = window._thumbnail_pane.width() + 80
    _widen_thumbnail_pane(window, 80)
    app.processEvents()

    assert abs(window._thumbnail_pane.width() - target) <= 1


def _widen_thumbnail_pane(window: MainWindow, extra_width: int) -> None:
    dock = window._panes.thumbnails
    window.resizeDocks(
        [dock], [dock.width() + extra_width], Qt.Orientation.Horizontal,
    )


def test_thumbnail_icons_scale_to_fill_a_wider_pane() -> None:
    app = _app()
    window = MainWindow()
    window.resize(1100, 700)
    window.show()
    app.processEvents()

    _widen_thumbnail_pane(window, 100)
    app.processEvents()

    viewport_width = window._thumbnail_list.viewport().width()
    icon_size = window._thumbnail_list.iconSize()
    assert icon_size.width() >= viewport_width - 16
    assert window._thumbnail_list.gridSize().width() == viewport_width
    assert window._thumbnail_list.gridSize().height() == (
        icon_size.height() + window._thumbnail_cell_padding().height()
    )


def test_gap_slider_leaves_space_before_the_scrollbar(tmp_path: Path) -> None:
    """Keep the handle clear of the scrollbar even at maximum spacing."""
    app = _app()
    path = tmp_path / "slider.pdf"
    _create_three_page_pdf(path)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.open_document_in_tab(path)
    window.resize(1100, 700)
    window.show()
    app.processEvents()
    view = window._thumbnail_list
    slider = window._thumbnail_spacing
    slider.setValue(slider.maximum())
    for extra, minimum_gap in ((0, 12), (134, 24)):
        _widen_thumbnail_pane(window, extra)
        app.processEvents()
        bar_left = view.verticalScrollBar().mapTo(window, QPoint()).x()
        slider_end = slider.mapTo(window, slider.rect().topRight()).x()
        assert bar_left - slider_end - 1 >= minimum_gap
        assert slider.width() >= 2 * slider.minimumSizeHint().width()
    window.close()


def test_thumbnail_outline_follows_page_without_focus(tmp_path: Path) -> None:
    app = _app()
    path = tmp_path / "outline.pdf"
    _create_sample_pdf(path)
    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window.resize(1000, 800)
    window.open_document_in_tab(path)
    window.show()
    view = window._thumbnail_list
    accent = QColor("#0080c8")
    palette = view.palette()
    palette.setColor(
        QPalette.ColorGroup.Active, QPalette.ColorRole.Accent, accent,
    )
    view.setPalette(palette)
    window._page_selector.setFocus()
    for page, gap in [(1, 0), (2, 48)]:
        window._thumbnail_spacing.setValue(gap)
        window._page_selector.setValue(page)
        app.processEvents()
        assert not view.hasFocus()
        image = view.viewport().grab().toImage()
        for row in range(2):
            assert not view.item(row).icon().isNull()
            rect = view.visualItemRect(view.item(row)).adjusted(1, 1, -1, -1)
            for point in (
                rect.topLeft(), rect.topRight(),
                rect.bottomLeft(), rect.bottomRight(),
            ):
                color = image.pixelColor(point * image.devicePixelRatio())
                assert (color == accent) == (row == page - 1)
    window.close()


def test_thumbnail_gap_keeps_scroll_position_and_previews(tmp_path: Path) -> None:
    """Move the slider over a long book without resizing or reloading pages."""
    app = _app()
    path = tmp_path / "book.pdf"
    create_pdf(path, ["page"] * 80)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    slider = window._thumbnail_spacing
    assert not slider.isEnabled()
    window.open_document_in_tab(path)
    window.show()
    app.processEvents()
    view = window._thumbnail_list
    assert slider.isEnabled()
    assert slider.accessibleName() == "Thumbnail spacing"
    assert slider.orientation() == Qt.Orientation.Horizontal
    assert slider.mapTo(window, QPoint()).y() < view.mapTo(window, QPoint()).y()
    assert len(window._thumbnail_pending_pages) < 12
    view.scrollToItem(view.item(50), QListView.ScrollHint.PositionAtCenter)
    app.processEvents()
    center = view.viewport().rect().center()
    size = view.iconSize()
    hint = view.item(50).sizeHint()
    generation = window._generations.thumbnail
    window._thumbnail_rendered_pages.add(50)
    for key, gap in [(Qt.Key.Key_End, 48), (Qt.Key.Key_Home, 0)]:
        QTest.keyClick(slider, key)
        app.processEvents()
        assert slider.value() == gap
        assert view.indexAt(center).row() == 50
        assert view.iconSize() == size
        assert view.currentRow() == window._document.state.current_page_index == 0
        assert view.item(50).sizeHint() == hint
        here = view.visualItemRect(view.item(50))
        following = view.visualItemRect(view.item(51))
        assert following.top() - here.bottom() - 1 == gap
        assert window._generations.thumbnail == generation
        assert 50 in window._thumbnail_rendered_pages
        assert not window._thumbnail_rerender_timer.isActive()
    assert not window._document.is_dirty()
    window.close()


def test_thumbnail_gap_in_a_scrolled_book_keeps_rendering_local(tmp_path: Path) -> None:
    """A viewport edge between thumbnails must not request the entire book."""
    app = _app()
    path = tmp_path / "book.pdf"
    create_pdf(path, ["sample"] * 100)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.show()
    window.open_document_in_tab(path)
    window._thumbnail_spacing.setValue(40)
    app.processEvents()
    view = window._thumbnail_list
    view.verticalScrollBar().setValue(60 * view.gridSize().height())
    app.processEvents()
    assert not view.indexAt(QPoint(view.viewport().width() // 2, 0)).isValid()
    first, last = window._visible_thumbnail_range()
    assert 55 < first <= 60 <= last < 70
    assert len(window._thumbnail_pending_pages) < 24
    window.close()


def test_thumbnail_gap_follows_tabs_and_persists_on_release(tmp_path: Path) -> None:
    """A drag changes spacing live and saves it only when released."""
    app = _app()
    a, b = tmp_path / "first.pdf", tmp_path / "second.pdf"
    _create_sample_pdf(a)
    _create_three_page_pdf(b)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.show()
    window.open_document_in_tab(a)
    window.open_document_in_tab(b)
    app.processEvents()
    slider = window._thumbnail_spacing
    slider.setValue(11)
    slider.setSliderDown(True)
    slider.setSliderPosition(23)
    assert json.loads(app_module._PANE_SETTINGS_PATH.read_text())["thumbnail_spacing"] == 11
    view = window._thumbnail_list
    assert view.gridSize().height() - view.item(0).sizeHint().height() == 23
    slider.setSliderDown(False)
    assert json.loads(app_module._PANE_SETTINGS_PATH.read_text())["thumbnail_spacing"] == 23
    window._document_tabs.setCurrentIndex(0)
    app.processEvents()
    view = window._thumbnail_list
    assert view.gridSize().height() - view.item(0).sizeHint().height() == 23
    window.close()
    other = MainWindow()
    assert other._thumbnail_spacing.value() == 23
    other.close()


def test_growing_thumbnail_icons_queues_a_sharper_rerender(
    tmp_path: Path,
) -> None:
    app = _app()
    source_path = tmp_path / "thumbnail-rerender.pdf"
    _create_sample_pdf(source_path)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.open_document_in_tab(source_path)
    window.resize(1100, 700)
    window.show()
    app.processEvents()
    window._thumbnail_rendered_pages.add(0)

    _widen_thumbnail_pane(window, 100)
    app.processEvents()

    assert window._thumbnail_rerender_timer.isActive()

    generation_before = window._generations.thumbnail
    window._rerender_thumbnails()

    assert window._generations.thumbnail > generation_before
    assert window._thumbnail_rendered_pages == set()
    assert window._thumbnail_render_max_dimension() == 2 * max(
        window._thumbnail_list.iconSize().width(),
        window._thumbnail_list.iconSize().height(),
    )


def test_thumbnail_icon_box_matches_the_document_page_aspect(
    tmp_path: Path,
) -> None:
    app = _app()
    source_path = tmp_path / "tall-pages.pdf"
    create_pdf(source_path, ["", ""], width=400, height=800)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.open_document_in_tab(source_path)
    window.resize(1100, 700)
    window.show()
    app.processEvents()

    icon_size = window._thumbnail_list.iconSize()
    viewport_width = window._thumbnail_list.viewport().width()
    assert icon_size.width() >= viewport_width - 16
    assert abs(icon_size.height() - icon_size.width() * 2) <= 2


def test_thumbnail_cell_padding_derives_from_style_metrics() -> None:
    _app()
    window = MainWindow()
    thumbnail_list = window._thumbnail_list
    style = thumbnail_list.style()

    focus_margin = style.pixelMetric(
        QStyle.PixelMetric.PM_FocusFrameHMargin,
        None,
        thumbnail_list,
    )
    spacing = max(
        style.pixelMetric(
            QStyle.PixelMetric.PM_LayoutVerticalSpacing,
            None,
            thumbnail_list,
        ),
        0,
    )
    padding = window._thumbnail_cell_padding()

    assert padding.width() == 2 * (focus_margin + 1)
    assert padding.height() == 2 * (focus_margin + 1) + spacing


def test_thumbnail_list_edge_chrome_is_minimal() -> None:
    _app()
    window = MainWindow()

    assert window._thumbnail_list.frameWidth() == 0
    scrollbar = window._thumbnail_list.verticalScrollBar()
    assert scrollbar.sizeHint().width() <= 10


def test_thumbnail_cells_reserve_only_a_small_margin_around_icons() -> None:
    _app()
    window = MainWindow()

    icon_size = window._thumbnail_icon_size()
    item_size = window._thumbnail_item_size()

    assert item_size.width() - icon_size.width() <= 16
    assert item_size.height() - icon_size.height() <= 16


def test_thumbnails_render_above_display_resolution_for_hidpi(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "thumbnail-resolution.pdf"
    _create_sample_pdf(source_path)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.open_document_in_tab(source_path)

    window._render_dirty_thumbnail(0)

    icon_sizes = window._thumbnail_list.item(0).icon().availableSizes()
    assert icon_sizes
    rendered = icon_sizes[0]
    icon_size = window._thumbnail_icon_size()
    assert max(rendered.width(), rendered.height()) >= 2 * max(
        icon_size.width(),
        icon_size.height(),
    )


def test_flat_bookmarks_do_not_reserve_an_expander_gutter(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "flat-bookmarks.pdf"
    _create_sample_pdf(source_path)

    with edited_pdf(source_path) as document:
        document.set_outline([(1, "Cover", 0), (1, "Copyright", 1)])

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    assert window._bookmark_tree.rootIsDecorated() is False
    assert not window._bookmark_pane.expand_button.isEnabled()
    assert not window._bookmark_pane.collapse_button.isEnabled()


def test_nested_bookmarks_retain_an_expander_gutter(tmp_path: Path) -> None:
    _app()
    source_path = tmp_path / "nested-bookmarks.pdf"
    _create_sample_pdf(source_path)

    with edited_pdf(source_path) as document:
        document.set_outline([(1, "Chapter", 0), (2, "Topic", 1)])

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    assert window._bookmark_tree.rootIsDecorated() is True
    assert window._bookmark_tree.topLevelItem(0).childCount() == 1


def test_bookmark_buttons_use_all_levels_and_preserve_reading_page(tmp_path: Path) -> None:
    """Both commands affect every branch and keep each tab's reading position."""
    app = _app()
    path = tmp_path / "nested.pdf"
    create_pdf(path, ["page"] * 6)
    with edited_pdf(path) as document:
        document.set_outline([
            (1, "First", 0), (2, "Topic", 1), (3, "Section", 2), (4, "Detail", 3),
            (1, "Last", 4), (2, "Summary", 5),
        ])
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.show()
    pane = window._bookmark_pane
    expand, collapse = pane.expand_button, pane.collapse_button
    assert not expand.isEnabled() and not collapse.isEnabled()
    window.open_document_in_tab(path)
    app.processEvents()
    for button, title in [(expand, "Expand All"), (collapse, "Collapse All")]:
        assert button.isEnabled()
        assert button.toolTip() == button.accessibleName() == title
        assert not button.icon().isNull()
    assert expand.icon().pixmap(16, 16).toImage() != collapse.icon().pixmap(16, 16).toImage()
    first = pane.tree.topLevelItem(0)
    branches = [first, first.child(0), first.child(0).child(0), pane.tree.topLevelItem(1)]
    assert not branches[2].isExpanded()
    QTest.mouseClick(expand, Qt.MouseButton.LeftButton)
    assert all(branch.isExpanded() for branch in branches)
    window._page_selector.setValue(4)
    app.processEvents()
    before = window._document_scroll_area.verticalScrollBar().value()
    QTest.mouseClick(collapse, Qt.MouseButton.LeftButton)
    app.processEvents()
    assert not any(branch.isExpanded() for branch in branches)
    assert pane.tree.currentItem() is first
    assert window._document.state.current_page_index == 3
    assert window._document_scroll_area.verticalScrollBar().value() == before
    window._page_selector.setValue(3)
    app.processEvents()
    assert not first.isExpanded()
    other = tmp_path / "plain.pdf"
    create_pdf(other, ["No outline"])
    window.open_document_in_tab(other)
    assert not expand.isEnabled() and not collapse.isEnabled()
    assert not window._thumbnail_spacing.isEnabled()
    window._document_tabs.setCurrentIndex(0)
    app.processEvents()
    assert not pane.tree.topLevelItem(0).isExpanded()
    assert window._document.state.current_page_index == 2
    QTest.keyClick(expand, Qt.Key.Key_Space)
    assert pane.tree.topLevelItem(0).child(0).child(0).isExpanded()
    assert pane.tree.currentItem().text(0) == "Section"
    assert not window._document.is_dirty()
    window.close()


def test_page_text_overlay_uses_word_boxes_for_selection() -> None:
    _app()
    page_label = PageSurfaceLabel()
    page_label.setFixedSize(210, 110)
    page_label.set_page_text_words(
        [
            (10.0, 10.0, 30.0, 20.0, "Hello", 0, 0, 0),
            (35.0, 10.0, 55.0, 20.0, "world", 0, 0, 1),
        ],
        zoom=2.0,
    )
    page_label.set_text_selection_enabled(enabled=True)

    page_label.text_layer().select_word_range(0, 1)
    menu = page_label.text_layer().createStandardContextMenu()
    action_texts = [action.text() for action in menu.actions()]

    assert page_label.selected_text() == "Hello world"
    assert page_label.text_layer().contextMenuPolicy() == (
        Qt.ContextMenuPolicy.CustomContextMenu
    )
    assert action_texts == ["Copy", "Select All"]
    assert menu.actions()[0].isEnabled() is True


def test_window_has_file_and_view_menus() -> None:
    _app()
    window = MainWindow()

    menu_titles = [action.text() for action in window.menuBar().actions()]

    assert menu_titles == ["File", "Edit", "View", "Tools", "Help"]


def test_default_pane_positions_and_allowed_edges() -> None:
    """Start with the familiar sides and offer only the three reading edges."""
    _app()
    window = MainWindow()
    area = Qt.DockWidgetArea
    for name, expected in (
        ("bookmarks", area.LeftDockWidgetArea),
        ("thumbnails", area.RightDockWidgetArea),
        ("notes", area.BottomDockWidgetArea),
        ("extracted-text", area.BottomDockWidgetArea),
    ):
        dock = window.findChild(QDockWidget, f"{name}-dock")
        assert window.dockWidgetArea(dock) == expected
        assert dock.allowedAreas() == (
            area.LeftDockWidgetArea
            | area.RightDockWidgetArea
            | area.BottomDockWidgetArea
        )
        movable = QDockWidget.DockWidgetFeature.DockWidgetMovable
        assert dock.features() == movable
    labels = {action.text() for action in window.findChildren(QAction)}
    assert "Bookmarks On Left" not in labels
    assert "Thumbnails On Left" not in labels
    assert window._bookmark_pane.tree is window._bookmark_tree
    window.close()


def test_file_menu_has_exit_and_help_menu_has_about(monkeypatch) -> None:
    _app()
    window = MainWindow()

    about_titles: list[str] = []

    monkeypatch.setattr(
        AboutDialog,
        "exec",
        lambda dialog: about_titles.append(dialog.windowTitle()),
    )

    window._about_action.trigger()

    assert about_titles == ["About PlainOpenPDF"]

    assert window._properties_action.text() == "Properties"
    assert window._rename_file_action.text() == "Rename File"
    assert window._run_ocr_page_action.text() == "Current Page"
    assert window._run_ocr_document_action.text() == "Entire Document"
    assert window._print_action.text() == "Print"
    assert window._edit_pdf_action.text() == "Edit PDF"
    assert window._remove_selected_text_action.text() == "Remove Content"
    assert window._close_tab_action.text() == "Close Tab"
    assert window._close_tab_action.shortcut().toString() == "Ctrl+W"
    assert window._exit_action.text() == "Exit"

    menus = {
        menu.title(): menu for menu in window.menuBar().findChildren(QMenu)
    }
    file_menu = menus["File"]
    edit_menu = menus["Edit"]

    assert file_menu is not None
    assert edit_menu is not None
    assert [
        action.text()
        for action in file_menu.actions()
        if not action.isSeparator()
    ] == [
        "Open",
        "Save",
        "Save As",
        "Save as One Continuous Page...",
        "Export Notes...",
        "Rename File",
        "Print",
        "Properties",
        "Close Tab",
        "Settings...",
        "Exit",
    ]
    assert [
        action.text()
        for action in edit_menu.actions()
        if not action.isSeparator()
    ] == [
        "Find",
        "Insert Blank Page Before",
        "Insert Blank Page After",
        "Remove Content",
    ]
    (recognize,) = menus["Tools"].actions()
    assert recognize.text() == "Recognize Scanned Text"
    assert recognize.menu().actions() == [
        window._run_ocr_page_action,
        window._run_ocr_document_action,
    ]


def test_toolbar_shows_edit_pdf_text_button(monkeypatch) -> None:
    _app()
    about_calls: list[tuple[str, str]] = []
    monkeypatch.setattr(
        MainWindow,
        "_show_about_dialog",
        lambda _window: about_calls.append(
            (
                "About PlainOpenPDF",
                "PlainOpenPDF\n\nA lightweight desktop PDF viewer and editor.",
            )
        ),
    )
    window = MainWindow()

    edit_pdf_button = window.findChild(QToolButton, "edit-pdf-button")

    assert edit_pdf_button is not None
    assert edit_pdf_button.defaultAction() is window._edit_pdf_action
    assert edit_pdf_button.toolButtonStyle() == (
        Qt.ToolButtonStyle.ToolButtonTextOnly
    )
    assert edit_pdf_button.text() == "Edit PDF"
    assert window._about_action.text() == "About PlainOpenPDF"

    window._about_action.trigger()

    assert about_calls == [
        (
            "About PlainOpenPDF",
            "PlainOpenPDF\n\nA lightweight desktop PDF viewer and editor.",
        ),
    ]


def test_file_menu_includes_print_action_and_triggers_handler(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "print.pdf"
    _create_sample_pdf(source_path)
    print_calls: list[bool] = []

    monkeypatch.setattr(
        MainWindow,
        "_print_document",
        lambda self: print_calls.append(self._document.has_document()),
    )

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()

    assert window._print_action.text() == "Print"
    assert window._print_action.isEnabled() is False

    window._open_document(source_path)

    assert window._print_action.isEnabled() is True

    window._print_action.trigger()

    assert print_calls == [True]


def test_ocr_page_action_updates_extracted_text_and_enables_actions(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "ocr-page.pdf"
    _create_image_only_pdf(source_path)
    backend = _FakeOcrBackend({0: _build_ocr_page_result(0, "scanned alpha")})
    cache = OcrCache(cache_dir=tmp_path / "ocr-cache")

    window = MainWindow(ocr_backend=backend, ocr_cache=cache)
    window._thread_pool = _ImmediateThreadPool()

    assert window._run_ocr_page_action.isEnabled() is False
    assert window._run_ocr_document_action.isEnabled() is False

    window._open_document(source_path)

    assert window._run_ocr_page_action.isEnabled() is True
    assert window._run_ocr_document_action.isEnabled() is True

    window._run_ocr_page_action.trigger()

    assert backend.calls == [(0, ())]
    assert window._page_text.toPlainText() == "scanned alpha"
    assert window._document.has_ocr_result(0) is True
    assert window._document.is_dirty() is False
    assert "OCR completed for 1 page." in window.statusBar().currentMessage()


def test_ocr_results_are_dropped_once_a_page_is_edited(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "ocr-edited.pdf"
    _create_image_only_pdf(source_path, page_count=2)
    cache_dir = tmp_path / "ocr-cache"
    windows: list[MainWindow] = []

    class _EditingBackend(_FakeOcrBackend):
        """Delete the first page while the request is running."""

        def recognize_page(self, document, page_index, *, language_codes):
            if page_index == 0:
                windows[0]._document.delete_page(0)
            return super().recognize_page(
                document,
                page_index,
                language_codes=language_codes,
            )

    backend = _EditingBackend(
        {
            0: _build_ocr_page_result(0, "first page text"),
            1: _build_ocr_page_result(1, "second page text"),
        },
    )
    window = MainWindow(
        ocr_backend=backend,
        ocr_cache=OcrCache(cache_dir=cache_dir),
    )
    windows.append(window)
    window._thread_pool = _ImmediateThreadPool()
    window._open_document(source_path)

    window._run_ocr_document_action.trigger()

    # The results name pages as they were before the deletion.
    assert window._document.ocr_results() == ()
    assert not cache_dir.exists() or list(cache_dir.iterdir()) == []
    assert window._ocr.active is False
    assert "OCR stopped" in window.statusBar().currentMessage()


def test_open_document_loads_cached_ocr_results_without_backend(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "ocr-cache.pdf"
    _create_image_only_pdf(source_path)
    cache = OcrCache(cache_dir=tmp_path / "ocr-cache")
    backend = _FakeOcrBackend({0: _build_ocr_page_result(0, "cached text")})

    first_window = MainWindow(ocr_backend=backend, ocr_cache=cache)
    first_window._thread_pool = _ImmediateThreadPool()
    first_window._open_document(source_path)
    first_window._run_ocr_page_action.trigger()

    assert backend.calls == [(0, ())]

    second_window = MainWindow(ocr_cache=cache)
    second_window._thread_pool = _NoOpThreadPool()
    second_window._open_document(source_path)

    assert second_window._document.has_ocr_result(0) is True
    assert second_window._document.page_text(0) == "cached text"
    assert second_window._page_text.toPlainText() == "cached text"


def test_ocr_action_shows_guidance_when_backend_missing(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "ocr-guidance.pdf"
    _create_image_only_pdf(source_path)
    shown_errors: list[str] = []

    monkeypatch.setattr(
        MainWindow,
        "_show_error",
        lambda self, message: shown_errors.append(message),
    )

    window = MainWindow(
        ocr_unavailable_message=(
            "OCR is unavailable because this build does not include it."
        ),
    )
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    assert window._run_ocr_page_action.isEnabled() is True
    assert window._run_ocr_document_action.isEnabled() is True

    window._run_ocr_page_action.trigger()

    assert shown_errors == [
        "OCR is unavailable because this build does not include it.",
    ]


def test_print_document_honors_selected_page_range(
    monkeypatch, tmp_path: Path
) -> None:
    _app()
    source_path = tmp_path / "print-range.pdf"
    _create_three_page_pdf(source_path)

    dialog_state: dict[str, object] = {}
    printer_instances: list[object] = []
    painter_instances: list[object] = []
    rendered_pages: list[int] = []

    class _FakePrinter:
        class PrinterMode:
            HighResolution = object()

        class Unit:
            DevicePixel = object()

        def __init__(self, _mode: object) -> None:
            self.new_page_calls = 0
            printer_instances.append(self)

        def resolution(self) -> int:
            return 72

        def pageRect(self, _unit: object) -> QRectF:
            return QRectF(0, 0, 600, 800)

        def printRange(self) -> QAbstractPrintDialog.PrintRange:
            return QAbstractPrintDialog.PrintRange.PageRange

        def fromPage(self) -> int:
            return 2

        def toPage(self) -> int:
            return 2

        def newPage(self) -> bool:
            self.new_page_calls += 1
            return True

    class _FakePrintDialog:
        def __init__(self, printer: object, _parent: object) -> None:
            dialog_state["printer"] = printer
            dialog_state["options"] = []

        def setMinMax(self, min_page: int, max_page: int) -> None:
            dialog_state["min_max"] = (min_page, max_page)

        def setOption(
            self,
            option: QAbstractPrintDialog.PrintDialogOption,
            on: bool = True,
        ) -> None:
            options = dialog_state["options"]
            assert isinstance(options, list)
            options.append((option, on))

        def exec(self) -> int:
            return QDialog.DialogCode.Accepted

    class _FakeImage:
        def width(self) -> int:
            return 300

        def height(self) -> int:
            return 400

    class _FakePainter:
        def __init__(self) -> None:
            self.draw_calls: list[tuple[QRectF, object]] = []
            painter_instances.append(self)

        def begin(self, _printer: object) -> bool:
            return True

        def drawImage(self, target_rect: QRectF, image: object) -> None:
            self.draw_calls.append((target_rect, image))

        def end(self) -> None:
            return None

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    def _fake_render_page_at_zoom(page_index: int, *, zoom: float) -> object:
        assert zoom == 1.0
        rendered_pages.append(page_index)
        return object()

    monkeypatch.setattr(printing_module, "QPrinter", _FakePrinter)
    monkeypatch.setattr(printing_module, "QPrintDialog", _FakePrintDialog)
    monkeypatch.setattr(printing_module, "QPainter", _FakePainter)
    monkeypatch.setattr(
        printing_module,
        "qimage_from_render",
        lambda _pixmap: _FakeImage(),
    )
    monkeypatch.setattr(
        window._document,
        "render_page_at_zoom",
        _fake_render_page_at_zoom,
    )

    window._print_document()

    assert dialog_state["min_max"] == (1, 3)
    assert dialog_state["options"] == [
        (QAbstractPrintDialog.PrintDialogOption.PrintPageRange, True),
    ]
    assert rendered_pages == [1]
    assert len(painter_instances) == 1
    painter = painter_instances[0]
    assert isinstance(painter, _FakePainter)
    assert len(painter.draw_calls) == 1
    printer = printer_instances[0]
    assert isinstance(printer, _FakePrinter)
    assert printer.new_page_calls == 0


def test_open_document_shows_specific_message_for_password_protected_pdf(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "protected.pdf"
    _create_password_protected_pdf(source_path)

    shown_errors: list[str] = []
    prompt_calls: list[bool] = []
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    monkeypatch.setattr(window, "_show_error", shown_errors.append)
    monkeypatch.setattr(
        window,
        "_prompt_for_document_password",
        lambda **kwargs: (
            prompt_calls.append(kwargs["invalid_password"]) or None
        ),
    )

    window._open_document(source_path)

    assert prompt_calls == [False]
    assert shown_errors == []
    assert window._document.has_document() is False


def test_open_document_prompts_for_password_and_retries_until_success(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "protected-open.pdf"
    _create_password_protected_pdf(source_path)

    prompt_calls: list[bool] = []
    shown_errors: list[str] = []
    entered_passwords = iter(["wrong-pass", "user-pass"])
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    monkeypatch.setattr(window, "_show_error", shown_errors.append)
    monkeypatch.setattr(
        window,
        "_prompt_for_document_password",
        lambda **kwargs: (
            prompt_calls.append(kwargs["invalid_password"])
            or next(entered_passwords)
        ),
    )

    window._open_document(source_path)

    assert prompt_calls == [False, True]
    assert shown_errors == []
    assert window._document.has_document() is True
    assert window._document.source_path == source_path


def _open_protected_pdf(
    monkeypatch,
    source_path: Path,
    *,
    remember: bool = True,
) -> MainWindow:
    """Return a window that types the password of `source_path` when asked."""
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._set_remember_passwords(checked=remember)
    monkeypatch.setattr(
        window,
        "_prompt_for_document_password",
        lambda **_kwargs: "user-pass",
    )
    return window


def test_password_is_not_saved_unless_remembering_is_turned_on(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "protected-not-remembered.pdf"
    _create_password_protected_pdf(source_path)
    passwords_path = tmp_path / "document-passwords.json"

    # Saving passwords is something the user turns on.
    assert MainWindow()._remember_passwords is False
    first_window = _open_protected_pdf(
        monkeypatch,
        source_path,
        remember=False,
    )
    first_window._open_document(source_path)

    assert first_window._document.has_document() is True
    assert not passwords_path.exists()

    # The next window asks for the password again.
    second_window = MainWindow()
    second_window._thread_pool = _NoOpThreadPool()
    prompts: list[bool] = []
    monkeypatch.setattr(
        second_window,
        "_prompt_for_document_password",
        lambda **kwargs: prompts.append(kwargs["invalid_password"]) or None,
    )
    assert second_window._remember_passwords is False
    second_window._open_document(source_path)
    assert prompts == [False]


def test_forget_saved_passwords_deletes_them_after_confirmation(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "protected-forgotten.pdf"
    _create_password_protected_pdf(source_path)
    passwords_path = tmp_path / "document-passwords.json"
    window = _open_protected_pdf(monkeypatch, source_path)
    window._open_document(source_path)
    assert passwords_path.exists()

    answers = iter(
        [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes],
    )
    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(lambda *_args, **_kwargs: next(answers)),
    )

    dialogs = []
    monkeypatch.setattr(SettingsDialog, "exec", lambda dlg: dialogs.append(dlg))
    window._settings_action.trigger()
    dialog = dialogs[0]
    forget = dialog.findChild(QPushButton, "settingsForgetPasswordsButton")
    forget.click()
    assert passwords_path.exists()

    forget.click()
    assert not passwords_path.exists()
    assert dialog._password_status.text() == "Forgot 1 saved password."
    assert window._remember_passwords is True


def test_reopening_protected_pdf_reuses_remembered_password(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "protected-remember.pdf"
    _create_password_protected_pdf(source_path)

    first_window = MainWindow()
    first_window._thread_pool = _NoOpThreadPool()
    first_window._set_remember_passwords(checked=True)
    prompt_calls: list[bool] = []
    monkeypatch.setattr(
        first_window,
        "_prompt_for_document_password",
        lambda **kwargs: (
            prompt_calls.append(kwargs["invalid_password"]) or "user-pass"
        ),
    )

    first_window._open_document(source_path)

    assert prompt_calls == [False]

    # The choice to remember passwords is kept between windows.
    second_window = MainWindow()
    second_window._thread_pool = _NoOpThreadPool()
    assert second_window._remember_passwords is True
    monkeypatch.setattr(
        second_window,
        "_prompt_for_document_password",
        lambda **_kwargs: (_ for _ in ()).throw(
            AssertionError("Remembered password should avoid a second prompt."),
        ),
    )

    second_window._open_document(source_path)

    assert second_window._document.has_document() is True
    assert second_window._document.source_path == source_path


def test_invalid_remembered_password_is_forgotten_and_replaced(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "protected-replace.pdf"
    _create_password_protected_pdf(source_path)

    seed_window = MainWindow()
    seed_window._thread_pool = _NoOpThreadPool()
    seed_window._set_remember_passwords(checked=True)
    seed_window._remember_document_password(
        path=source_path,
        password="wrong-pass",
    )

    prompt_calls: list[bool] = []
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    monkeypatch.setattr(
        window,
        "_prompt_for_document_password",
        lambda **kwargs: (
            prompt_calls.append(kwargs["invalid_password"]) or "user-pass"
        ),
    )

    window._open_document(source_path)

    assert prompt_calls == [True]

    reopened_window = MainWindow()
    reopened_window._thread_pool = _NoOpThreadPool()
    monkeypatch.setattr(
        reopened_window,
        "_prompt_for_document_password",
        lambda **_kwargs: (_ for _ in ()).throw(
            AssertionError(
                "Updated remembered password should avoid prompting."
            ),
        ),
    )

    reopened_window._open_document(source_path)

    assert reopened_window._document.has_document() is True


def test_open_document_returns_when_password_prompt_is_cancelled(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "protected-cancel.pdf"
    _create_password_protected_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    prompt_calls: list[bool] = []
    monkeypatch.setattr(
        window,
        "_prompt_for_document_password",
        lambda **kwargs: (
            prompt_calls.append(kwargs["invalid_password"]) or None
        ),
    )

    window._open_document(source_path)

    assert prompt_calls == [False]
    assert window._document.has_document() is False


def test_cancelling_password_prompt_closes_new_tab_and_restores_previous_tab(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    first_path = tmp_path / "first.pdf"
    protected_path = tmp_path / "protected.pdf"
    _create_sample_pdf(first_path)
    _create_password_protected_pdf(protected_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.open_document_in_tab(first_path)
    window._document.go_to_page(1)
    window._document.state.set_zoom(1.5)

    prompt_calls: list[bool] = []
    monkeypatch.setattr(
        window,
        "_prompt_for_document_password",
        lambda **kwargs: (
            prompt_calls.append(kwargs["invalid_password"]) or None
        ),
    )

    window.open_document_in_tab(protected_path)

    assert prompt_calls == [False]
    assert window._document_tabs.count() == 1
    assert window._document_tabs.currentIndex() == 0
    assert window._document.source_path == first_path
    assert window._document.state.current_page_index == 1
    assert window._document.state.zoom == 1.5


@pytest.mark.parametrize("edit_mode", [False, True])
def test_clicking_pdf_uri_link_opens_external_browser(
    monkeypatch,
    tmp_path: Path,
    edit_mode: bool,
) -> None:
    _app()
    source_path = tmp_path / "uri-link.pdf"
    _create_linked_pdf(source_path)

    opened_urls: list[str] = []
    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    monkeypatch.setattr(
        page_links_module.QDesktopServices,
        "openUrl",
        lambda url: opened_urls.append(url.toString()) or True,
    )

    window._open_document(source_path)
    if edit_mode:
        window._edit_pdf_action.trigger()
    page_label = window._page_labels[0]

    assert isinstance(page_label, PageSurfaceLabel)
    layer = page_label.text_layer()
    point = QPoint(90, 84)
    QTest.mouseClick(layer, Qt.MouseButton.LeftButton, pos=point)
    assert opened_urls == []
    QTest.mouseClick(
        layer,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.ControlModifier,
        point,
    )

    assert opened_urls == ["https://example.com/spec"]
    assert page_label.selected_redaction_rectangles() == []
    assert window._is_pdf_edit_mode is edit_mode
    assert window._document.state.current_page_index == 0


def test_clicking_internal_pdf_link_navigates_to_target_page(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "internal-link.pdf"
    _create_linked_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window.resize(900, 500)
    window.show()
    _app().processEvents()

    window._open_document(source_path)
    _app().processEvents()
    page_label = window._page_labels[0]

    assert isinstance(page_label, PageSurfaceLabel)
    assert window._document.state.current_page_index == 0

    QTest.mouseClick(
        page_label.text_layer(),
        Qt.MouseButton.LeftButton,
        pos=QPoint(90, 150),
    )
    _app().processEvents()

    inset = PAGE_CONTENT_CHROME / 2
    target_page_label = window._page_labels[1]
    target_content_y = target_page_label.y() + round(inset + 250)
    scroll_value = window._document_scroll_area.verticalScrollBar().value()

    assert window._document.state.current_page_index == 1
    assert target_content_y - scroll_value == 40


def test_stale_page_render_skips_rasterization_and_keeps_new_pending(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "stale-render.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    collecting_pool = _CollectingThreadPool()
    window._thread_pool = collecting_pool
    window._open_document(source_path)

    page_render_tasks = [
        task for task in collecting_pool.tasks if hasattr(task, "_request")
    ]
    stale_task = next(
        task for task in page_render_tasks if task._request.page_index == 0
    )
    stale_generation = stale_task._request.generation

    window._build_page_placeholders()
    window._refresh_visible_pages()

    page_zero_task_count = sum(
        task._request.page_index == 0
        for task in collecting_pool.tasks
        if hasattr(task, "_request")
    )
    assert page_zero_task_count == 2
    assert any(
        task._request.page_index == 0
        and task._request.generation != stale_generation
        for task in collecting_pool.tasks
        if hasattr(task, "_request")
    )

    def _unexpected_render(*_args, **_kwargs):
        msg = "Stale page renders should be discarded before rasterization."
        raise AssertionError(msg)

    monkeypatch.setattr(
        "plain_open_pdf.gui.views.rendering.page_rendering.render_page",
        _unexpected_render,
    )

    stale_task.run()
    _app().processEvents()

    window._queue_page_render(0)

    assert (
        sum(
            task._request.page_index == 0
            for task in collecting_pool.tasks
            if hasattr(task, "_request")
        )
        == page_zero_task_count
    )


def test_clicking_named_destination_pdf_link_navigates_to_target_page(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "named-internal-link.pdf"
    create_named_destination_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window.resize(900, 500)
    window.show()
    _app().processEvents()

    window._open_document(source_path)
    _app().processEvents()
    page_label = window._page_labels[0]

    assert isinstance(page_label, PageSurfaceLabel)
    assert window._document.state.current_page_index == 0

    inset = PAGE_CONTENT_CHROME / 2
    page_label.mousePressEvent(
        _mouse_press_event(x=90 + inset, y=150 + inset),
    )
    _app().processEvents()

    target_page_label = window._page_labels[1]
    target_content_y = target_page_label.y() + round(inset + 250)
    scroll_value = window._document_scroll_area.verticalScrollBar().value()

    assert window._document.state.current_page_index == 1
    assert target_content_y - scroll_value == 40


def test_pdf_link_destination_zoom_is_applied(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "zoom-link.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    applied_zooms: list[float] = []

    def _fake_apply_zoom(target_zoom: float) -> None:
        applied_zooms.append(target_zoom)
        window._document.state.set_zoom(target_zoom)

    monkeypatch.setattr(window, "_apply_zoom", _fake_apply_zoom)

    window._handle_page_link_activated(
        PdfPageLink(
            bounds=(72.0, 140.0, 152.0, 164.0),
            target_page_index=1,
            target_point=(20.0, 592.0),
            target_zoom=2.0,
        ),
    )

    assert applied_zooms == [2.0]
    assert window._document.state.zoom == 2.0
    assert window._document.state.current_page_index == 1


def test_clicking_pdf_file_link_opens_target_pdf_in_app(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "linked-source.pdf"
    target_path = tmp_path / "linked-target.pdf"
    _create_sample_pdf(source_path)
    create_named_destination_pdf(target_path)

    opened_urls: list[str] = []
    monkeypatch.setattr(
        page_links_module.QDesktopServices,
        "openUrl",
        lambda url: opened_urls.append(url.toString()) or True,
    )

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    window._handle_page_link_activated(
        PdfPageLink(
            bounds=(0.0, 0.0, 1.0, 1.0),
            named_destination="chapter-2",
            file_path=target_path.name,
        ),
    )

    assert opened_urls == []
    assert window._document.source_path == target_path.resolve(strict=False)
    assert window._document.state.current_page_index == 1
    assert window._document_tabs.count() == 2


def _window_refusing_external_opens(
    monkeypatch,
    source_path: Path,
) -> tuple[MainWindow, list[str], list[str]]:
    """Open `source_path` in a window that records opens and error messages."""
    opened_urls: list[str] = []
    errors: list[str] = []
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    monkeypatch.setattr(
        page_links_module.QDesktopServices,
        "openUrl",
        lambda url: opened_urls.append(url.toString()) or True,
    )
    window._open_document(source_path)
    monkeypatch.setattr(window, "_show_error", errors.append)
    return window, opened_urls, errors


@pytest.mark.parametrize("name", ["payload.exe", "run.bat", "open.LNK"])
def test_clicking_file_link_to_a_program_or_script_is_refused(
    monkeypatch,
    tmp_path: Path,
    name: str,
) -> None:
    _app()
    source_path = tmp_path / "source.pdf"
    _create_sample_pdf(source_path)
    (tmp_path / name).write_text("hello", encoding="utf-8")
    window, opened_urls, errors = _window_refusing_external_opens(
        monkeypatch,
        source_path,
    )
    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(
            lambda *_args, **_kwargs: (_ for _ in ()).throw(
                AssertionError("A program is refused without asking."),
            ),
        ),
    )

    window._handle_page_link_activated(
        PdfPageLink(bounds=(0.0, 0.0, 1.0, 1.0), file_path=name),
    )

    # Windows would run it.
    assert opened_urls == []
    assert len(errors) == 1
    assert "program or script" in errors[0]
    assert window._document.source_path == source_path


def test_clicking_local_non_pdf_file_link_asks_before_opening(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "source.pdf"
    notes_path = tmp_path / "notes.txt"
    _create_sample_pdf(source_path)
    notes_path.write_text("hello", encoding="utf-8")
    window, opened_urls, errors = _window_refusing_external_opens(
        monkeypatch,
        source_path,
    )
    questions: list[str] = []
    answers = iter(
        [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes],
    )

    def _ask(_parent, _title, text, *_args) -> QMessageBox.StandardButton:
        questions.append(text)
        return next(answers)

    monkeypatch.setattr(QMessageBox, "question", staticmethod(_ask))
    link = PdfPageLink(bounds=(0.0, 0.0, 1.0, 1.0), file_path="notes.txt")

    window._handle_page_link_activated(link)
    assert opened_urls == []

    window._handle_page_link_activated(link)
    assert [Path(QUrl(url).toLocalFile()) for url in opened_urls] == [
        notes_path.resolve(strict=False),
    ]
    # The question shows the whole path the link leads to.
    assert str(notes_path.resolve(strict=False)) in questions[0]
    assert errors == []


def test_clicking_file_link_to_another_computer_is_refused(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "source.pdf"
    _create_sample_pdf(source_path)
    window, opened_urls, errors = _window_refusing_external_opens(
        monkeypatch,
        source_path,
    )
    monkeypatch.setattr(
        window,
        "open_document_in_tab",
        lambda _path: (_ for _ in ()).throw(
            AssertionError("A network path should not be opened."),
        ),
    )

    window._handle_page_link_activated(
        PdfPageLink(
            bounds=(0.0, 0.0, 1.0, 1.0),
            file_path=r"\\attacker.example\share\report.pdf",
        ),
    )

    assert opened_urls == []
    assert len(errors) == 1
    assert "another computer" in errors[0]


@pytest.mark.parametrize(
    "uri",
    [
        "file:///C:/Windows/System32/calc.exe",
        r"C:\Windows\System32\calc.exe",
        r"\\attacker.example\share\payload.exe",
        "search-ms:query=secret",
        "ms-msdt:/id PCWDiagnostic",
        "javascript:alert(1)",
        "payload.exe",
    ],
)
def test_clicking_uri_link_that_is_not_web_or_email_is_refused(
    monkeypatch,
    tmp_path: Path,
    uri: str,
) -> None:
    _app()
    source_path = tmp_path / "source.pdf"
    _create_sample_pdf(source_path)
    window, opened_urls, errors = _window_refusing_external_opens(
        monkeypatch,
        source_path,
    )

    window._handle_page_link_activated(
        PdfPageLink(bounds=(0.0, 0.0, 1.0, 1.0), uri=uri),
    )

    assert opened_urls == []
    assert len(errors) == 1
    assert "not a web or email address" in errors[0]


@pytest.mark.parametrize(
    ("uri", "opened"),
    [
        ("https://example.com/spec", "https://example.com/spec"),
        ("HTTP://example.com/", "http://example.com/"),
        ("mailto:someone@example.com", "mailto:someone@example.com"),
        ("www.example.com/page", "https://www.example.com/page"),
    ],
)
def test_clicking_web_or_email_uri_link_opens_it(
    monkeypatch,
    tmp_path: Path,
    uri: str,
    opened: str,
) -> None:
    _app()
    source_path = tmp_path / "source.pdf"
    _create_sample_pdf(source_path)
    window, opened_urls, errors = _window_refusing_external_opens(
        monkeypatch,
        source_path,
    )

    window._handle_page_link_activated(
        PdfPageLink(bounds=(0.0, 0.0, 1.0, 1.0), uri=uri),
    )

    assert opened_urls == [opened]
    assert errors == []


def test_clicking_file_link_with_non_file_scheme_is_ignored(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "source.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)
    monkeypatch.setattr(
        page_links_module.QDesktopServices,
        "openUrl",
        lambda _url: (_ for _ in ()).throw(
            AssertionError("Suspicious file links should not open externally."),
        ),
    )
    monkeypatch.setattr(
        window,
        "open_document_in_tab",
        lambda _path: (_ for _ in ()).throw(
            AssertionError("Suspicious file links should not open internally."),
        ),
    )

    window._handle_page_link_activated(
        PdfPageLink(
            bounds=(0.0, 0.0, 1.0, 1.0),
            file_path="https://example.com/attack.pdf",
        ),
    )

    assert window._document.source_path == source_path


def test_toolbar_keeps_edit_button_and_read_mode_indicator() -> None:
    _app()
    window = MainWindow()

    toolbar = window.findChild(QToolBar)

    assert toolbar is not None
    assert window._rotate_right_action.text() == "Rotate Right"
    assert window._find_action.text() == "Find"
    assert window._previous_match_action.text() == "Previous Match"
    assert window._next_match_action.text() == "Next Match"
    assert isinstance(window._mouse_mode_indicator, QToolButton)
    assert window._mouse_mode_indicator.text() == "Mode: Read"
    assert window._search_bar.isHidden() is True

    fit_page_button = window.findChild(QToolButton, "fit-page-button")

    assert fit_page_button is not None
    assert fit_page_button.defaultAction() is window._fit_page_action
    assert fit_page_button.text() == "Fit Page"
    assert fit_page_button.toolButtonStyle() == (
        Qt.ToolButtonStyle.ToolButtonTextOnly
    )
    assert window._fit_page_action.icon().isNull() is True
    assert window.createPopupMenu() is None


def test_thumbnail_arrow_buttons_reorder_selected_page(tmp_path: Path) -> None:
    _app()
    source_path = tmp_path / "reorder.pdf"
    _create_three_page_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    assert window._move_page_up_button.isEnabled() is False
    assert window._move_page_down_button.isEnabled() is True

    window._thumbnail_list.setCurrentRow(1)
    assert window._move_page_up_button.isEnabled() is True
    assert window._move_page_down_button.isEnabled() is True

    window._move_page_down_button.click()

    assert window._document.state.current_page_index == 2
    assert window._thumbnail_list.currentRow() == 2
    assert window._move_page_up_button.isEnabled() is True
    assert window._move_page_down_button.isEnabled() is False
    assert window._document.is_dirty() is True
    assert "page 3" in window._document.page_text(1)
    assert "page 2" in window._document.page_text(2)


def test_only_listed_actions_have_keyboard_shortcuts() -> None:
    _app()
    window = MainWindow()

    assert window._find_action.shortcut().toString() == "Ctrl+F"

    actions_without_shortcuts = [
        window._open_action,
        window._save_action,
        window._save_as_action,
        window._previous_page_shortcut_action,
        window._next_page_shortcut_action,
        window._zoom_out_shortcut_action,
        window._zoom_in_shortcut_action,
        window._actual_size_action,
        window._fit_width_action,
        window._fit_page_action,
        window._single_page_view_action,
        window._previous_match_action,
        window._next_match_action,
    ]

    assert all(
        action.shortcut().isEmpty() for action in actions_without_shortcuts
    )
    assert window._close_tab_action.shortcut().toString() == "Ctrl+W"
    assert window._exit_action.shortcut().isEmpty() is True


def test_find_action_reveals_search_bar(tmp_path: Path) -> None:
    _app()
    source_path = tmp_path / "search-reveal.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    assert window._search_bar.isHidden() is True

    window._find_action.trigger()

    assert window._search_bar.isHidden() is False


def test_find_action_reveals_search_bar_in_a_shown_window(
    tmp_path: Path,
) -> None:
    """A tool bar hides a widget in a shown window until its action shows."""
    _app()
    source_path = tmp_path / "search-reveal-shown.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.show()
    window._open_document(source_path)

    window._find_action.trigger()
    QApplication.processEvents()

    assert window._search_bar.isHidden() is False
    assert window._search_bar_action.isVisible() is True

    window._hide_search_bar()
    QApplication.processEvents()

    assert window._search_bar.isHidden() is True
    window.close()


def test_hide_search_bar_clears_query_and_matches(tmp_path: Path) -> None:
    _app()
    source_path = tmp_path / "search-hide.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window._open_document(source_path)
    window._find_action.trigger()
    window._search_input.setText("first")

    window._run_search()

    assert window._search.matches

    window._hide_search_bar()

    assert window._search_bar.isHidden() is True
    assert window._search_input.text() == ""
    assert window._search.matches == []


def test_search_updates_as_user_types(tmp_path: Path) -> None:
    _app()
    source_path = tmp_path / "search-live.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window._open_document(source_path)
    window._find_action.trigger()

    window._search_input.setText("first")
    window._handle_search_text_changed("first")
    window._search_debounce_timer.stop()
    window._run_search()

    assert len(window._search.matches) == 1
    assert window._search.matches[0].page_index == 0
    assert window._search_status_label.text() == "1/1"


def test_escape_hides_search_bar(tmp_path: Path) -> None:
    _app()
    source_path = tmp_path / "search-escape.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)
    window._find_action.trigger()
    window._search_input.setText("first")

    escape_event = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Escape,
        Qt.KeyboardModifier.NoModifier,
    )

    handled = window.eventFilter(window._search_input, escape_event)

    assert handled is True
    assert window._search_bar.isHidden() is True
    assert window._search_input.text() == ""


def test_thumbnail_viewport_show_and_resize_events_refresh_visible_range(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "thumbnail-viewport-events.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    refresh_calls: list[QEvent.Type] = []

    def _record_refresh() -> None:
        refresh_calls.append(current_event_type)

    window._refresh_visible_thumbnails = _record_refresh  # type: ignore[method-assign]

    current_event_type = QEvent.Type.Show
    show_handled = window.eventFilter(
        window._thumbnail_list.viewport(),
        QEvent(QEvent.Type.Show),
    )

    current_event_type = QEvent.Type.Resize
    resize_handled = window.eventFilter(
        window._thumbnail_list.viewport(),
        QEvent(QEvent.Type.Resize),
    )

    assert show_handled is False
    assert resize_handled is False
    assert refresh_calls == [QEvent.Type.Show, QEvent.Type.Resize]


def test_scrolling_ignores_stale_page_geometry_cache(tmp_path: Path) -> None:
    _app()
    source_path = tmp_path / "geometry.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    window._page_top_offsets = []
    window._page_bottom_offsets = []

    window._handle_document_scrolled(0)


def test_single_page_view_shows_only_current_page(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "single-page-view.pdf"
    _create_three_page_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    assert len(window._page_labels) == 3
    assert window._visible_page_indexes == [0, 1, 2]

    window._single_page_view_action.trigger()

    assert window._single_page_view_action.isChecked() is True
    assert len(window._page_labels) == 1
    assert window._visible_page_indexes == [0]

    window._page_selector.setValue(2)

    assert window._document.state.current_page_index == 1
    assert len(window._page_labels) == 1
    assert window._visible_page_indexes == [1]

    window._single_page_view_action.trigger()

    assert window._single_page_view_action.isChecked() is False
    assert window._document.state.current_page_index == 1
    assert len(window._page_labels) == 3
    assert window._visible_page_indexes == [0, 1, 2]


def test_single_page_view_keeps_thumbnail_navigation(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "single-page-thumbnails.pdf"
    _create_three_page_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    window._single_page_view_action.trigger()
    window._thumbnail_list.setCurrentRow(2)

    assert window._document.state.current_page_index == 2
    assert len(window._page_labels) == 1
    assert window._visible_page_indexes == [2]
    assert window._thumbnail_list.currentRow() == 2


def test_single_page_view_uses_up_down_for_page_steps(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "single-page-keys.pdf"
    _create_three_page_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)
    viewport = window._document_scroll_area.viewport()

    normal_down = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Down,
        Qt.KeyboardModifier.NoModifier,
    )
    assert window.eventFilter(viewport, normal_down) is False

    window._single_page_view_action.trigger()

    down_event = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Down,
        Qt.KeyboardModifier.NoModifier,
    )
    assert window.eventFilter(viewport, down_event) is True
    assert window._document.state.current_page_index == 1
    assert window._visible_page_indexes == [1]

    up_event = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Up,
        Qt.KeyboardModifier.NoModifier,
    )
    assert window.eventFilter(viewport, up_event) is True
    assert window._document.state.current_page_index == 0
    assert window._visible_page_indexes == [0]


def test_zoom_keeps_current_page_visible_after_rerender(
    tmp_path: Path,
) -> None:
    app = _app()
    source_path = tmp_path / "zoom-rerender.pdf"
    create_pdf(source_path, [f"page {number}" for number in range(1, 5)])

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.show()
    window._open_document(source_path)
    app.processEvents()

    window._document.go_to_page(2)
    window._sync_current_page_ui(scroll_to_page=True)
    app.processEvents()

    assert window._document.state.current_page_index == 2

    window._change_zoom(zoom_in=True)
    app.processEvents()

    assert window._document.state.current_page_index == 2
    assert window._document_scroll_area.verticalScrollBar().value() > 0


def test_zoom_preserves_page_point_under_mouse_anchor(
    tmp_path: Path,
) -> None:
    app = _app()
    source_path = tmp_path / "zoom-mouse-anchor.pdf"
    create_pdf(
        source_path,
        [f"page {number}" for number in range(1, 5)],
        width=320,
        height=240,
        point=(40.0, 40.0),
    )

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.show()
    window._open_document(source_path)
    app.processEvents()

    vertical_bar = window._document_scroll_area.verticalScrollBar()
    target_page_label = window._page_labels[2]
    vertical_bar.setValue(max(target_page_label.y() - 40, 0))
    window._document.go_to_page(0, record_history=False)
    app.processEvents()

    viewport = window._document_scroll_area.viewport()
    anchor_position = QPointF(
        viewport.width() / 2,
        target_page_label.y() - vertical_bar.value() + 80,
    )

    def anchor_snapshot() -> tuple[int, float, float]:
        content_x = (
            window._document_scroll_area.horizontalScrollBar().value()
            + anchor_position.x()
        )
        content_y = vertical_bar.value() + anchor_position.y()
        for page_index, page_label in enumerate(window._page_labels):
            page_left = float(page_label.x())
            page_top = float(page_label.y())
            page_right = page_left + page_label.width()
            page_bottom = page_top + page_label.height()
            if not (
                page_left <= content_x <= page_right
                and page_top <= content_y <= page_bottom
            ):
                continue

            inset = PAGE_CONTENT_CHROME / 2
            content_width = max(page_label.width() - PAGE_CONTENT_CHROME, 1)
            content_height = max(page_label.height() - PAGE_CONTENT_CHROME, 1)
            relative_x = (
                min(
                    max(content_x - page_left - inset, 0.0),
                    content_width,
                )
                / content_width
            )
            relative_y = (
                min(
                    max(content_y - page_top - inset, 0.0),
                    content_height,
                )
                / content_height
            )
            return page_index, relative_x, relative_y

        msg = "Mouse anchor is not positioned over any page label."
        raise AssertionError(msg)

    before_page_index, before_x_ratio, before_y_ratio = anchor_snapshot()

    window._change_zoom(
        zoom_in=True,
        anchor_position=anchor_position,
    )
    app.processEvents()

    after_page_index, after_x_ratio, after_y_ratio = anchor_snapshot()

    assert before_page_index == 2
    assert after_page_index == before_page_index
    assert after_x_ratio == pytest.approx(before_x_ratio, abs=0.03)
    assert after_y_ratio == pytest.approx(before_y_ratio, abs=0.03)


def test_ctrl_wheel_zoom_uses_smaller_increment_than_shortcut_zoom(
    tmp_path: Path,
) -> None:
    app = _app()
    source_path = tmp_path / "ctrl-wheel-zoom.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.show()
    window._open_document(source_path)
    app.processEvents()

    viewport = window._document_scroll_area.viewport()
    anchor = QPointF(viewport.width() / 2, viewport.height() / 2)
    wheel_event = _ctrl_wheel_event(
        x=anchor.x(),
        y=anchor.y(),
        angle_delta_y=120,
    )

    handled = window.eventFilter(viewport, wheel_event)
    app.processEvents()

    assert handled is True
    assert window._document.state.zoom == pytest.approx(1.1, abs=0.001)


def test_ctrl_wheel_zoom_keeps_visible_page_when_mouse_is_in_margin(
    tmp_path: Path,
) -> None:
    app = _app()
    source_path = tmp_path / "ctrl-wheel-margin-anchor.pdf"
    create_pdf(
        source_path,
        [f"page {number}" for number in range(1, 5)],
        width=320,
        height=240,
        point=(40.0, 40.0),
    )

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.resize(1200, 900)
    window.show()
    window._open_document(source_path)
    app.processEvents()

    vertical_bar = window._document_scroll_area.verticalScrollBar()
    target_page_label = window._page_labels[2]
    vertical_bar.setValue(max(target_page_label.y() - 40, 0))
    window._document.go_to_page(0, record_history=False)
    app.processEvents()

    viewport = window._document_scroll_area.viewport()
    anchor_x = min(
        float(target_page_label.x() + target_page_label.width()) + 20.0,
        float(viewport.width() - 1),
    )
    anchor_y = target_page_label.y() - vertical_bar.value() + 80
    wheel_event = _ctrl_wheel_event(
        x=anchor_x,
        y=anchor_y,
        angle_delta_y=120,
    )

    handled = window.eventFilter(viewport, wheel_event)
    app.processEvents()

    assert handled is True
    assert window._document.state.current_page_index == 2
    assert window._document_scroll_area.verticalScrollBar().value() > 0


def test_ctrl_wheel_zoom_burst_keeps_current_page(tmp_path: Path) -> None:
    app = _app()
    source_path = tmp_path / "ctrl-wheel-burst.pdf"
    create_pdf(source_path, [f"page {number}" for number in range(1, 7)])

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.resize(1200, 900)
    window.show()
    window._open_document(source_path)
    app.processEvents()

    window._document.go_to_page(2)
    window._sync_current_page_ui(scroll_to_page=True)
    app.processEvents()

    viewport = window._document_scroll_area.viewport()
    anchor = QPointF(viewport.width() / 2, viewport.height() / 2)

    # Two wheel notches in the same event-loop turn: the second arrives
    # before the first zoom's deferred scroll restore has run.
    for _ in range(2):
        wheel_event = _ctrl_wheel_event(
            x=anchor.x(),
            y=anchor.y(),
            angle_delta_y=120,
        )
        window.eventFilter(viewport, wheel_event)
    app.processEvents()
    app.processEvents()

    assert window._document.state.current_page_index == 2
    assert window._document_scroll_area.verticalScrollBar().value() > 0


def test_ctrl_wheel_zoom_reuses_page_labels_until_the_gesture_settles(
    tmp_path: Path,
) -> None:
    app = _app()
    source_path = tmp_path / "ctrl-wheel-preview.pdf"
    _create_three_page_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window.resize(1200, 900)
    window.show()
    window._open_document(source_path)
    app.processEvents()

    labels_before = list(window._page_labels)
    generation_before = window._generations.render
    zoom_before = window._document.state.zoom
    viewport = window._document_scroll_area.viewport()

    for _ in range(3):
        wheel_event = _ctrl_wheel_event(
            x=viewport.width() / 2,
            y=viewport.height() / 2,
            angle_delta_y=120,
        )
        assert window.eventFilter(viewport, wheel_event) is True
    app.processEvents()

    assert window._document.state.zoom > zoom_before
    assert window._page_labels == labels_before
    assert window._generations.render == generation_before
    assert window._zoom_settle_timer.isActive() is True

    window._settle_zoom_preview()
    app.processEvents()

    assert window._generations.render > generation_before
    assert window._page_labels == labels_before
    assert window._zoom_preview_gesture is None


@pytest.mark.parametrize("delta", [120, -120])
def test_late_whole_pages_cannot_move_wheel_preview(
    tmp_path: Path,
    delta: int,
) -> None:
    """Finish renders above and under the pointer between wheel steps."""
    app = _app()
    source = tmp_path / "late-pages.pdf"
    create_pdf(source, ["page"] * 5, width=400, height=500)
    window = MainWindow()
    window._thread_pool = pool = _CollectingThreadPool()
    window.show()
    window._open_document(source)
    app.processEvents()
    area = window._document_scroll_area
    viewport = area.viewport()
    bar = area.verticalScrollBar()
    first, second = window._page_labels[:2]
    bar.setValue(second.y() - 40)
    app.processEvents()
    anchor = QPointF(viewport.width() / 2, 160)
    inset = PAGE_CONTENT_CHROME // 2
    original_y = second.mapFrom(viewport, anchor).y() - inset
    for _ in range(2):
        wheel = _ctrl_wheel_event(
            x=anchor.x(),
            y=anchor.y(),
            angle_delta_y=delta,
        )
        assert window.eventFilter(viewport, wheel)
    # Control the settle explicitly, even on slow machines.
    window._zoom_settle_timer.stop()
    app.processEvents()
    sizes = first.size(), second.size()
    page_top = second.mapTo(viewport, QPoint()).y()

    for task in pool.tasks:
        if hasattr(task, "_request") and task._request.page_index in (0, 1):
            task.run()
    app.processEvents()

    assert (first.size(), second.size()) == sizes
    assert second.mapTo(viewport, QPoint()).y() == page_top
    assert not window._rendered_page_indexes.intersection({0, 1})
    for index, label in enumerate((first, second)):
        assert index not in window._pending_page_indexes
        assert not label.pixmap().isNull()
        preview = window._zoom_preview_gesture.page_pixmaps[index]
        assert preview.deviceIndependentSize().width() == pytest.approx(
            label.width() - PAGE_CONTENT_CHROME,
        )

    # The next step and final repaint should keep the same PDF point.
    window._apply_zoom_preview(1.5, anchor_position=anchor)
    preview_y = second.mapFrom(viewport, anchor).y() - inset
    assert preview_y / 1.5 == pytest.approx(original_y, abs=3)
    window._thread_pool = _ImmediateThreadPool()
    window._settle_zoom_preview()
    app.processEvents()
    assert 1 in window._rendered_page_indexes
    assert 1 not in window._region_page_indexes
    assert second.height() == 750 + PAGE_CONTENT_CHROME
    assert second.mapFrom(viewport, anchor).y() - inset == preview_y
    window.close()


def test_new_wheel_step_supersedes_queued_scroll(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A deferred correction must not scroll back to an earlier zoom."""
    app = _app()
    source = tmp_path / "wheel-retry.pdf"
    _create_three_page_pdf(source)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.show()
    window._open_document(source)
    app.processEvents()
    area = window._document_scroll_area
    bar = area.verticalScrollBar()
    bar.setValue(window._page_labels[1].y())
    anchor = QPointF(area.viewport().width() / 2, 150)

    monkeypatch.setattr(window, "_zoom_scroll_layout_ready", lambda: False)
    window._apply_zoom_preview(1.25, anchor_position=anchor)
    earlier = bar.value()
    monkeypatch.setattr(window, "_zoom_scroll_layout_ready", lambda: True)
    window._apply_zoom_preview(1.5, anchor_position=anchor)
    latest = bar.value()
    assert latest > earlier
    window._zoom_settle_timer.stop()
    app.processEvents()
    assert bar.value() == latest
    window.close()


def test_ctrl_wheel_keeps_words_selectable_after_zoom(tmp_path: Path) -> None:
    """The sharp repaint must not leave the first zoom's word boxes behind."""
    app = _app()
    source = tmp_path / "zoom-selection.pdf"
    _create_sample_pdf(source)
    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window.show()
    window._open_document(source)
    window._apply_zoom(0.83)
    app.processEvents()
    surface = window._page_labels[0]
    layer = surface.text_layer()
    layer.selectAll()
    assert surface.selected_text() == "first page"
    rectangles = surface.selected_word_rectangles()
    viewport = window._document_scroll_area.viewport()
    for _ in range(8):
        wheel = _ctrl_wheel_event(x=130, y=100, angle_delta_y=120)
        assert window.eventFilter(viewport, wheel)
    window._settle_zoom_preview()
    app.processEvents()
    assert window._page_labels[0] is surface
    assert surface.selected_word_rectangles() == rectangles
    zoom = window._document.state.zoom
    assert zoom > 1.7
    layer.clear_selection()
    x0, y0, x1, y1 = rectangles[1]
    point = QPointF((x0 + x1) / 2, (y0 + y1) / 2) * zoom
    QTest.mouseClick(layer, Qt.MouseButton.LeftButton, pos=point.toPoint())
    assert surface.selected_text() == "page"
    window.close()


def test_zoom_commands_preserve_selected_words_only_in_this_pdf(
    tmp_path: Path,
) -> None:
    app = _app()
    source = tmp_path / "zoom-commands.pdf"
    other = tmp_path / "other.pdf"
    _create_sample_pdf(source)
    _create_sample_pdf(other)
    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window.show()
    window._open_document(source)
    app.processEvents()
    window._page_labels[0].text_layer().select_word_range(1, 1)

    for zoom in (
        window._zoom_in,
        window._zoom_out,
        window._zoom_fit_width,
        window._zoom_fit_page,
        window._zoom_to_actual_size,
    ):
        zoom()
        app.processEvents()
        assert window._page_labels[0].selected_text() == "page"
    window.open_document_in_tab(other)
    app.processEvents()
    assert not window._page_labels[0].selected_text()
    window.close()


def test_ctrl_wheel_zoom_preview_resizes_pages_like_a_rebuild(
    tmp_path: Path,
) -> None:
    app = _app()
    source_path = tmp_path / "ctrl-wheel-preview-size.pdf"
    _create_three_page_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.resize(1200, 900)
    window.show()
    window._open_document(source_path)
    app.processEvents()

    viewport = window._document_scroll_area.viewport()
    for _ in range(4):
        wheel_event = _ctrl_wheel_event(
            x=viewport.width() / 2,
            y=viewport.height() / 2,
            angle_delta_y=120,
        )
        window.eventFilter(viewport, wheel_event)
    app.processEvents()

    preview_sizes = [label.size() for label in window._page_labels]

    # A full rebuild at the same zoom is the reference layout; repeated
    # preview notches must not drift away from it.
    window._build_page_placeholders()
    app.processEvents()

    assert [label.size() for label in window._page_labels] == preview_sizes


def test_ctrl_wheel_zoom_uses_trackpad_pixel_delta(tmp_path: Path) -> None:
    app = _app()
    source_path = tmp_path / "ctrl-wheel-pixel-delta.pdf"
    _create_three_page_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.resize(1200, 900)
    window.show()
    window._open_document(source_path)
    app.processEvents()

    zoom_before = window._document.state.zoom
    viewport = window._document_scroll_area.viewport()
    wheel_event = _ctrl_wheel_event(
        x=viewport.width() / 2,
        y=viewport.height() / 2,
        angle_delta_y=0,
        pixel_delta_y=25,
    )

    assert window.eventFilter(viewport, wheel_event) is True
    app.processEvents()

    # Half a notch of travel zooms by half a notch, not a whole one.
    assert zoom_before < window._document.state.zoom < zoom_before * 1.1


def test_unchanged_zoom_keeps_the_pending_wheel_render(tmp_path: Path) -> None:
    """Choosing the current zoom must still let the preview sharpen."""
    app = _app()
    source = tmp_path / "same-zoom.pdf"
    _create_sample_pdf(source)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source)
    app.processEvents()
    anchor = QPointF(80, 90)
    window._apply_zoom_preview(1.25, anchor_position=anchor)
    window._apply_zoom_preview(1.0, anchor_position=anchor)
    window._zoom_to_actual_size()
    assert window._zoom_preview_gesture is not None
    assert window._zoom_settle_timer.isActive()
    window.close()


def test_toolbar_zoom_cancels_a_pending_wheel_zoom_settle(
    tmp_path: Path,
) -> None:
    app = _app()
    source_path = tmp_path / "ctrl-wheel-settle-cancel.pdf"
    _create_three_page_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.resize(1200, 900)
    window.show()
    window._open_document(source_path)
    app.processEvents()

    viewport = window._document_scroll_area.viewport()
    wheel_event = _ctrl_wheel_event(
        x=viewport.width() / 2,
        y=viewport.height() / 2,
        angle_delta_y=120,
    )
    window.eventFilter(viewport, wheel_event)
    app.processEvents()

    assert window._zoom_settle_timer.isActive() is True

    window._zoom_in()
    app.processEvents()

    assert window._zoom_settle_timer.isActive() is False
    assert window._zoom_preview_gesture is None


def test_ctrl_wheel_zoom_anchor_uses_document_page_in_single_page_view(
    tmp_path: Path,
) -> None:
    app = _app()
    source_path = tmp_path / "single-page-ctrl-wheel-anchor.pdf"
    _create_three_page_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.show()
    window._open_document(source_path)
    app.processEvents()

    window._single_page_view_action.trigger()
    window._document.go_to_page(2)
    window._sync_current_page_ui(scroll_to_page=True)
    app.processEvents()

    page_label = window._page_labels[0]
    anchor_position = QPointF(
        page_label.x() + page_label.width() / 2,
        page_label.y() + page_label.height() / 2,
    )

    scroll_restore = window._capture_zoom_scroll_restore(
        anchor_position=anchor_position,
        previous_zoom=window._document.state.zoom,
        updated_zoom=window._document.state.zoom * 1.1,
    )

    assert window._visible_page_indexes == [2]
    assert scroll_restore.restore_page_index == 2
    assert scroll_restore.page_anchor is not None
    assert scroll_restore.page_anchor.page_index == 2


def test_thumbnail_context_menu_can_delete_a_page(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "delete-thumbnail.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(
            lambda *_args, **_kwargs: QMessageBox.StandardButton.Yes,
        ),
    )

    assert window._thumbnail_list.contextMenuPolicy() == (
        Qt.ContextMenuPolicy.CustomContextMenu
    )
    assert window._thumbnail_list.count() == 2

    window._delete_thumbnail_page(0)

    assert window._document.state.page_count == 1
    assert window._document.state.current_page_index == 0
    assert window._thumbnail_list.count() == 1
    assert "second page" in window._document.page_text(0)
    assert window._save_action.isEnabled() is True


@pytest.mark.parametrize(
    "reply", [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes],
)
def test_thumbnail_delete_targets_right_clicked_page(
    monkeypatch,
    tmp_path: Path,
    reply: QMessageBox.StandardButton,
) -> None:
    """Right-click a partly visible page without losing the reading position."""
    app = _app()
    path = tmp_path / "right-click.pdf"
    _create_three_page_pdf(path)
    original = path.read_bytes()
    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window.open_document_in_tab(path)
    window.show()
    app.processEvents()
    view = window._thumbnail_list
    viewport = view.viewport()
    view.setFixedHeight(view.visualItemRect(view.item(1)).top() + 32)
    app.processEvents()
    point = QPoint(viewport.width() // 2, viewport.height() - 12)
    assert view.itemAt(point) is view.item(1)
    questions = []

    class DeleteMenu(_FakeContextMenu):
        def exec(self, *_args):
            return next(
                a for a in self.actions()
                if a.text() == "Delete Page" and a.isEnabled()
            )

    def confirm(_parent, _title, question, _buttons, default):
        questions.append((question, default))
        return reply

    monkeypatch.setattr(thumbnails_module, "QMenu", DeleteMenu)
    monkeypatch.setattr(QMessageBox, "question", staticmethod(confirm))
    QTest.mouseClick(viewport, Qt.MouseButton.RightButton, pos=point)
    event = QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse, point, viewport.mapToGlobal(point),
    )
    app.sendEvent(viewport, event)
    assert questions == [("Delete page 2?", QMessageBox.StandardButton.No)]
    assert view.currentRow() == window._document.state.current_page_index == 0
    assert path.read_bytes() == original
    if reply == QMessageBox.StandardButton.No:
        assert not window._document.is_dirty()
        assert view.count() == 3
        assert view.verticalScrollBar().value() == 0
        window.close()
        return

    assert view.count() == 2
    assert window._document.is_dirty()
    window._save()
    window.close()
    saved = open_pdf(path)
    assert saved.page_count == 2
    assert "page 1" in saved.page_text(0)
    assert "page 3" in saved.page_text(1)


def test_thumbnail_menu_disables_delete_for_only_page(
    monkeypatch,
    tmp_path: Path,
) -> None:
    app = _app()
    path = tmp_path / "only-page.pdf"
    create_pdf(path, ["keep this page"])
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.open_document_in_tab(path)
    window.show()
    app.processEvents()
    menu = _FakeContextMenu()
    monkeypatch.setattr(thumbnails_module, "QMenu", lambda _: menu)
    monkeypatch.setattr(menu, "exec", lambda _: None)
    view = window._thumbnail_list
    point = view.visualItemRect(view.item(0)).center()
    window._show_thumbnail_context_menu(point)
    actions = {a.text(): a.isEnabled() for a in menu.actions()}
    assert actions["Rotate Right"]
    assert not actions["Delete Page"]
    window.close()


def test_thumbnail_context_menu_can_rotate_its_page(
    monkeypatch,
    tmp_path: Path,
) -> None:
    app = _app()
    source_path = tmp_path / "rotate-thumbnail.pdf"
    _create_sample_pdf(source_path)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.show()
    window._open_document(source_path)
    app.processEvents()

    monkeypatch.setattr(thumbnails_module, "QMenu", _FakeContextMenu)
    item = window._thumbnail_list.item(1)

    window._show_thumbnail_context_menu(
        window._thumbnail_list.visualItemRect(item).center(),
    )

    assert window._document.state.current_page_index == 1
    assert window._document.current_page().rotation == 90
    assert window._save_action.isEnabled() is True


def test_page_delete_renders_both_views_from_edited_document(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "delete-last-page.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)
    window._thread_pool = _FailingThreadPool()
    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(
            lambda *_args, **_kwargs: QMessageBox.StandardButton.Yes,
        ),
    )

    window._delete_thumbnail_page(1)

    page_pixmap = window._page_labels[0].pixmap()
    thumbnail_item = window._thumbnail_list.item(0)
    assert page_pixmap is not None
    assert not page_pixmap.isNull()
    assert thumbnail_item is not None
    assert not thumbnail_item.icon().isNull()


def test_dirty_document_search_uses_in_memory_state(tmp_path: Path) -> None:
    _app()
    source_path = tmp_path / "dirty-search.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    try:
        window._thread_pool = _NoOpThreadPool()
        window._open_document(source_path)
        window._document.delete_page(0)
        window._search_input.setText("first page")
        window._thread_pool = _ImmediateThreadPool()

        window._run_search()

        assert window._search.matches == []
        assert "No matches found" in window.statusBar().currentMessage()
    finally:
        window._document.close_document()


def test_view_menu_toggles_panes() -> None:
    _app()
    window = MainWindow()

    window._bookmarks_pane_action.setChecked(False)
    window._thumbnails_pane_action.setChecked(False)
    window._text_pane_action.setChecked(False)

    assert not window._bookmark_pane.isVisibleTo(window)
    assert not window._bookmark_tree.isVisibleTo(window)
    assert not window._thumbnail_pane.isVisibleTo(window)
    assert not window._page_text.isVisibleTo(window)

    window._bookmarks_pane_action.setChecked(True)
    window._thumbnails_pane_action.setChecked(True)
    window._text_pane_action.setChecked(True)

    assert not window._bookmark_pane.isHidden()
    assert window._bookmark_tree.isVisibleTo(window)
    assert not window._thumbnail_pane.isHidden()
    assert not window._page_text.isHidden()


def test_text_selection_mode_allows_bookmark_from_selected_text(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "selection-bookmark.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    selection_flags = window._page_text.textInteractionFlags()
    assert (
        bool(
            selection_flags & Qt.TextInteractionFlag.TextSelectableByMouse,
        )
        is True
    )

    text_cursor = window._page_text.textCursor()
    text_cursor.setPosition(0)
    text_cursor.movePosition(
        text_cursor.MoveOperation.EndOfWord,
        text_cursor.MoveMode.KeepAnchor,
    )
    window._page_text.setTextCursor(text_cursor)

    window._add_bookmark_from_selected_text()

    assert window._bookmark_tree.topLevelItemCount() == 1
    assert window._bookmark_tree.topLevelItem(0).text(0) == "first"
    assert window._save_action.isEnabled() is True


def test_text_selection_mode_updates_toolbar_indicator_and_page_overlay(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "page-overlay.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    page_label = window._page_labels[0]

    assert isinstance(page_label, PageSurfaceLabel)
    assert page_label.text_layer().isHidden() is False
    assert window._mouse_mode_indicator.text() == "Mode: Read"

    window._text_selection_mouse_mode_action.trigger()

    assert page_label.text_layer().isHidden() is False
    assert window._mouse_mode_indicator.text() == "Mode: Read"


def test_lazy_text_overlay_failures_are_logged_once_per_label_generation(
    monkeypatch,
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "page-words-failure.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)
    window._text_selection_mouse_mode_action.trigger()

    page_words_calls: list[int] = []

    def _raise_page_words(page_index: int | None = None):
        page_words_calls.append(-1 if page_index is None else page_index)
        msg = "synthetic page word extraction failure"
        raise RuntimeError(msg)

    monkeypatch.setattr(window._document, "page_words", _raise_page_words)

    with caplog.at_level(
        logging.ERROR,
        logger=selection_module.__name__,
    ):
        window._ensure_page_words_loaded(0)
        window._ensure_page_words_loaded(0)

    assert page_words_calls == [0]
    assert 0 in window._words_loaded_pages
    assert "Failed to load text overlay for page 1" in caplog.text


def test_toolbar_mouse_mode_indicator_toggles_modes(tmp_path: Path) -> None:
    _app()
    source_path = tmp_path / "toggle-mode.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    assert window._is_text_selection_mode is True
    assert window._mouse_mode_indicator.text() == "Mode: Read"
    assert window._edit_mode_bar.isHidden()

    window._mouse_mode_indicator.click()

    assert window._is_pdf_edit_mode is True
    assert window._mouse_mode_indicator.text() == "Mode: Edit PDF"
    assert window._mouse_mode_indicator.toolTip() == "Switch to Read mode"
    assert not window._edit_mode_bar.isHidden()

    window._mouse_mode_indicator.click()

    assert window._is_text_selection_mode is True
    assert window._mouse_mode_indicator.text() == "Mode: Read"
    assert window._mouse_mode_indicator.toolTip() == "Switch to Edit PDF mode"
    assert window._edit_mode_bar.isHidden()


def test_edit_pdf_action_switches_to_edit_mode(tmp_path: Path) -> None:
    """Place the bar above the PDF and give the space back on exit."""
    app = _app()
    source_path = tmp_path / "edit-mode.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)
    window.show()
    app.processEvents()
    bar = window._edit_mode_bar
    stack = window._document_stack
    read_geometry = stack.geometry()
    assert bar.isHidden()

    window._edit_pdf_action.trigger()
    app.processEvents()

    assert window._is_pdf_edit_mode is True
    assert window._is_text_selection_mode is False
    assert window._mouse_mode_indicator.text() == "Mode: Edit PDF"
    assert bar.isVisible()
    assert bar.title.text() == "Edit PDF"
    assert bar.read_button.text() == "Back to Read"
    assert bar.width() == stack.width()
    assert bar.geometry().bottom() + 1 == stack.y()
    assert bar.height() + stack.height() == read_geometry.height()
    assert not bar.title.geometry().intersects(bar.read_button.geometry())

    QTest.keyClick(bar.read_button, Qt.Key.Key_Space)
    app.processEvents()

    assert bar.isHidden()
    assert stack.geometry() == read_geometry
    assert not window._is_pdf_edit_mode
    assert window._is_text_selection_mode
    assert window._mouse_mode_indicator.text() == "Mode: Read"
    window.close()


def test_edit_bar_follows_the_document_across_tabs(tmp_path: Path) -> None:
    """Keep the cue above open PDFs and off the empty home screen."""
    _app()
    first = tmp_path / "first.pdf"
    second = tmp_path / "second.pdf"
    _create_sample_pdf(first)
    _create_sample_pdf(second)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    bar = window._edit_mode_bar
    assert bar.isHidden()

    window.open_document_in_tab(first)
    window._edit_pdf_action.trigger()
    window.open_document_in_tab(second)
    assert not bar.isHidden()
    window._activate_document_tab(0)
    assert not bar.isHidden()
    window._close_tab_action.trigger()
    assert not bar.isHidden()
    window._close_tab_action.trigger()
    assert bar.isHidden()

    window.open_document_in_tab(first)
    assert not bar.isHidden()
    bar.read_button.click()
    assert bar.isHidden()


@pytest.fixture
def selection_window(tmp_path):
    """Use real scroll geometry and leave word extraction to the drag."""
    app = _app()
    source = tmp_path / "selection.pdf"
    builder = PdfBuilder()
    for width, text in [
        (440, "one two three"),
        (360, "four five six"),
        (400, ""),
        (440, "seven eight nine"),
    ]:
        page = builder.new_page(width=width, height=650)
        if text:
            builder.insert_text(page, (72, 120), text)
    builder.save(source)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.resize(1280, 900)
    window.show()
    window.activateWindow()
    window._open_document(source)
    window._apply_zoom(1.25)
    try:
        # Qt shows the new labels before the scroll area has its final size.
        for _ in range(5):
            app.processEvents()
            offsets = [label.y() for label in window._page_labels]
            if offsets == window._page_top_offsets:
                break
        assert offsets == window._page_top_offsets
        assert window._document_scroll_area.verticalScrollBar().maximum() > 0
        yield window
    finally:
        window.close()


def _word_position(window, page, word):
    left, top, right, bottom = window._document.page_words(page)[word][:4]
    center = QPointF((left + right) / 2, (top + bottom) / 2)
    return center * window._document.state.zoom


def _selection_event(layer, kind, point):
    """Qt delivers the whole gesture to the widget that got the press."""
    left = Qt.MouseButton.LeftButton
    none = Qt.MouseButton.NoButton
    event = QMouseEvent(
        kind,
        point,
        layer.mapToGlobal(point),
        none if kind == QEvent.Type.MouseMove else left,
        none if kind == QEvent.Type.MouseButtonRelease else left,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(layer, event)


def _drag_to_word(window, origin, page, word, kind=QEvent.Type.MouseMove):
    target = window._page_labels[page].text_layer()
    point = target.mapToGlobal(_word_position(window, page, word))
    _selection_event(origin, kind, origin.mapFromGlobal(point))


def _highlights(window):
    return [label.selected_text() for label in window._page_labels]


@pytest.mark.parametrize("reverse", [False, True])
def test_copy_across_pages_in_reading_order(
    selection_window, monkeypatch, reverse
):
    """Include skipped pages, omit blank sheets and keep both partial ends."""
    window = selection_window
    start, stop = (3, 0) if reverse else (0, 3)
    origin = window._page_labels[start].text_layer()
    copied = []
    clipboard = SimpleNamespace(setText=copied.append)
    monkeypatch.setattr(QApplication, "clipboard", staticmethod(lambda: clipboard))
    _drag_to_word(window, origin, start, 1, QEvent.Type.MouseButtonPress)
    _drag_to_word(window, origin, stop, 1, QEvent.Type.MouseButtonRelease)
    expected = ["two three", "four five six", "", "seven eight"]
    assert _highlights(window) == expected
    text = "two three\nfour five six\nseven eight"
    QTest.keyClick(
        window._document_scroll_area.viewport(),
        Qt.Key.Key_C,
        Qt.KeyboardModifier.ControlModifier,
    )
    assert copied == [text]

    window._zoom_in()
    QApplication.processEvents()
    assert _highlights(window) == expected
    middle = window._page_labels[1]
    monkeypatch.setattr(QMenu, "popup", lambda *_args: None)
    window._show_page_surface_context_menu(
        page_index=1, page_label=middle, position=QPoint(10, 10)
    )
    menu = window._active_page_surface_context_menu
    assert [action.text() for action in menu.actions()] == ["Copy", "Select All"]
    menu.actions()[0].trigger()
    assert copied == [text, text]
    errors = []
    monkeypatch.setattr(window, "_show_error", errors.append)
    window._remove_selected_text_action.trigger()
    assert errors and "one page" in errors[0]
    assert window._document.redaction_count == 0
    window._replace_selected_text()
    assert len(errors) == 2 and "one page" in errors[-1]
    menu.actions()[1].trigger()
    assert _highlights(window) == ["", "four five six", "", ""]


def test_cross_page_drag_reverses_and_new_click_clears(selection_window):
    """Old ranges cannot reappear when the pointer revisits another page."""
    window = selection_window
    origin = window._page_labels[1].text_layer()
    _drag_to_word(window, origin, 1, 1, QEvent.Type.MouseButtonPress)
    _drag_to_word(window, origin, 3, 0)
    assert _highlights(window) == ["", "five six", "", "seven"]
    _selection_event(origin, QEvent.Type.MouseMove, QPointF(80, -10))
    assert _highlights(window) == ["", "four five", "", ""]
    _drag_to_word(window, origin, 0, 2)
    assert _highlights(window) == ["three", "four five", "", ""]
    _drag_to_word(window, origin, 1, 2)
    assert _highlights(window) == ["", "five six", "", ""]
    _drag_to_word(window, origin, 0, 1, QEvent.Type.MouseButtonRelease)
    assert _highlights(window) == ["two three", "four five", "", ""]

    last = window._page_labels[3].text_layer()
    _drag_to_word(window, last, 3, 1, QEvent.Type.MouseButtonPress)
    assert _highlights(window) == ["", "", "", "eight"]
    _drag_to_word(window, last, 3, 1, QEvent.Type.MouseButtonRelease)
    _selection_event(origin, QEvent.Type.MouseButtonPress, QPointF(10, 10))
    _selection_event(origin, QEvent.Type.MouseButtonRelease, QPointF(10, 10))
    assert _highlights(window) == ["", "", "", ""]


def test_scroll_under_held_pointer_extends_selection(selection_window):
    """Scrolling alone changes the endpoint only while the mouse is down."""
    window = selection_window
    first = window._page_labels[0].text_layer()
    last = window._page_labels[3].text_layer()
    bar = window._document_scroll_area.verticalScrollBar()
    bar.setValue(0)
    _drag_to_word(window, first, 0, 0, QEvent.Type.MouseButtonPress)
    distance = last.mapToGlobal(QPoint()).y() - first.mapToGlobal(QPoint()).y()
    bar.setValue(distance)
    expected = ["one two three", "four five six", "", "seven"]
    assert _highlights(window) == expected
    _drag_to_word(window, first, 3, 0, QEvent.Type.MouseButtonRelease)
    bar.setValue(0)
    assert _highlights(window) == expected
    gap = QPointF(100, window._page_labels[1].y() - 10)
    _selection_event(window._document_container, QEvent.Type.MouseButtonPress, gap)
    assert _highlights(window) == ["", "", "", ""]


def test_cross_page_drag_from_link_and_tab_change(selection_window, tmp_path):
    """Link presses wait for a drag. Changing tabs ends the gesture."""
    window = selection_window
    start = _word_position(window, 0, 1)
    page = window._page_labels[0]
    page.set_page_links([
        PdfPageLink(
            bounds=(start.x() - 5, start.y() - 5, start.x() + 5, start.y() + 5),
            target_page_index=2,
        ),
    ])
    layer = page.text_layer()
    activated = []
    page.link_activated.connect(activated.append)
    _selection_event(layer, QEvent.Type.MouseButtonPress, start)
    assert not page.selected_text()
    _drag_to_word(window, layer, 1, 1)
    assert _highlights(window) == ["two three", "four five", "", ""]
    _drag_to_word(window, layer, 1, 1, QEvent.Type.MouseButtonRelease)
    assert not activated

    _selection_event(layer, QEvent.Type.MouseButtonPress, start)
    _drag_to_word(window, layer, 3, 1)
    other = tmp_path / "different.pdf"
    _create_sample_pdf(other)
    window.open_document_in_tab(other)
    assert _highlights(window) == ["", ""]
    window._activate_document_tab(0)
    window._document_scroll_area.verticalScrollBar().setValue(100)
    assert _highlights(window) == ["", "", "", ""]


def test_page_overlay_selection_can_add_bookmark(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "page-overlay-bookmark.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window._open_document(source_path)
    window._text_selection_mouse_mode_action.trigger()

    page_label = window._page_labels[0]

    assert isinstance(page_label, PageSurfaceLabel)

    page_label.text_layer().select_word_range(0, 0)

    window._add_bookmark_from_selected_text(
        page_label.selected_text(),
        page_index=0,
    )

    assert window._bookmark_tree.topLevelItemCount() == 1
    assert window._bookmark_tree.topLevelItem(0).text(0) == "first"


def test_page_overlay_context_menu_includes_selection_actions(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "page-overlay-context-menu.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window._open_document(source_path)
    window._text_selection_mouse_mode_action.trigger()

    page_label = window._page_labels[0]

    assert isinstance(page_label, PageSurfaceLabel)

    page_label.text_layer().select_word_range(0, 0)

    captured_action_texts: list[str] = []

    def _fake_popup(self, *_args, **_kwargs):
        captured_action_texts.extend(
            action.text()
            for action in self.actions()
            if not action.isSeparator()
        )
        self.close()

    monkeypatch.setattr(QMenu, "popup", _fake_popup)

    window._show_page_surface_context_menu(
        page_index=0,
        page_label=page_label,
        position=page_label.text_layer().rect().center(),
    )

    assert captured_action_texts == [
        "Copy",
        "Select All",
        "Add Bookmark From Selection",
        "Replace Text...",
        "Remove Content",
    ]


def test_edit_pdf_action_redacts_selected_rectangle(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "edit-pdf-redact-selection.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window._open_document(source_path)

    window._edit_pdf_action.trigger()

    assert window._is_pdf_edit_mode is True

    page_label = window._page_labels[0]

    assert isinstance(page_label, PageSurfaceLabel)

    page_label.select_region_rectangle((60.0, 60.0, 120.0, 90.0))

    window._remove_selected_text_action.trigger()

    updated_text = window._document.page_text(0)

    assert "first" not in updated_text
    assert "page" not in updated_text
    assert window._document.is_dirty() is True
    assert window._save_action.isEnabled() is True

    window._edit_mode_bar.read_button.click()

    assert not window._is_pdf_edit_mode
    assert window._document.page_text(0) == updated_text
    assert window._document.is_dirty() is True
    assert window._save_action.isEnabled() is True


def test_edit_pdf_drag_still_selects_after_a_zoom_change(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "edit-pdf-zoom.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window._open_document(source_path)
    window._edit_pdf_action.trigger()

    # A zoom change rebuilds the page labels.
    window._zoom_in_shortcut_action.trigger()

    assert window._mouse_mode_indicator.text() == "Mode: Edit PDF"
    page_label = window._page_labels[0]
    assert isinstance(page_label, PageSurfaceLabel)
    text_layer = page_label.text_layer()
    assert text_layer.isHidden() is False

    QTest.mousePress(
        text_layer,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(30, 30),
    )
    QTest.mouseMove(text_layer, QPoint(120, 70))
    QTest.mouseRelease(
        text_layer,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(120, 70),
    )

    assert len(page_label.selected_redaction_rectangles()) == 1

    # Leaving the mode and zooming again brings back text selection.
    window._mouse_mode_indicator.click()
    window._zoom_out_shortcut_action.trigger()

    page_label = window._page_labels[0]
    assert isinstance(page_label, PageSurfaceLabel)
    assert window._is_text_selection_mode is True
    assert page_label.selected_redaction_rectangles() == []


def test_edit_pdf_status_bar_says_what_the_drag_caught(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "edit-pdf-status.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window._open_document(source_path)

    assert "Edit PDF" not in window.statusBar().currentMessage()

    window._edit_pdf_action.trigger()

    hint = "Edit PDF: drag a rectangle over text or content"
    assert window.statusBar().currentMessage().endswith(hint)

    # The hint is part of the status line, so a page change keeps it.
    window._update_status_bar()
    assert window.statusBar().currentMessage().endswith(hint)

    page_label = window._page_labels[0]
    assert isinstance(page_label, PageSurfaceLabel)
    text_layer = page_label.text_layer()
    span = window._document.text_spans(page_index=0)[0]
    x0, y0, x1, y1 = span.bounds
    zoom = window._document.state.zoom
    start = QPoint(int(x0 * zoom) - 4, int(y0 * zoom) - 4)
    end = QPoint(int(x1 * zoom) + 4, int(y1 * zoom) + 4)

    QTest.mousePress(
        text_layer,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        start,
    )
    QTest.mouseMove(text_layer, end)
    QTest.mouseRelease(
        text_layer,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        end,
    )

    message = window.statusBar().currentMessage()
    assert f'selected "{span.text.strip()}"' in message
    assert message.endswith(
        "choose Replace Text or Remove Content "
        "(right-click to reopen the menu)",
    )
    assert text_layer._edit_highlight_rect is not None

    # The edit menu opens by itself where the drag ended.
    menu = window._active_page_surface_context_menu
    assert menu is not None
    assert [action.text() for action in menu.actions() if action.text()] == [
        "Replace Text...",
        "Remove Content",
    ]
    menu.close()

    # A drag over blank paper says so, and marks no text.
    blank = QPoint(int(x0 * zoom), int(y1 * zoom) + 200)
    QTest.mousePress(
        text_layer,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        blank,
    )
    QTest.mouseMove(text_layer, blank + QPoint(60, 40))
    QTest.mouseRelease(
        text_layer,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        blank + QPoint(60, 40),
    )

    assert "no editable text in the rectangle" in (
        window.statusBar().currentMessage()
    )
    assert text_layer._edit_highlight_rect is None
    menu = window._active_page_surface_context_menu
    assert menu is not None
    menu.close()

    # A plain click draws no rectangle and opens no menu.
    QTest.mouseClick(
        text_layer,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        blank,
    )
    assert window._active_page_surface_context_menu is None

    window._mouse_mode_indicator.click()

    assert "Edit PDF" not in window.statusBar().currentMessage()


def test_remove_content_toolbar_action_keeps_selected_page_active(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "edit-pdf-keep-page.pdf"
    _create_three_page_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window._open_document(source_path)
    window._edit_pdf_action.trigger()

    page_label = window._page_labels[1]

    assert isinstance(page_label, PageSurfaceLabel)

    page_label.select_region_rectangle((60.0, 60.0, 120.0, 90.0))

    window._remove_selected_text_action.trigger()

    assert window._document.state.current_page_index == 1
    assert window._thumbnail_list.gridSize().width() >= (
        window._thumbnail_item_size().width()
    )
    assert window._thumbnail_list.gridSize().height() == (
        window._thumbnail_item_size().height() + window._thumbnail_spacing.value()
    )
    assert all(
        window._thumbnail_list.item(row).sizeHint()
        == window._thumbnail_item_size()
        for row in range(window._thumbnail_list.count())
    )


def test_remove_content_keeps_scroll_near_selected_page_region(
    tmp_path: Path,
) -> None:
    app = _app()
    source_path = tmp_path / "edit-pdf-keep-scroll.pdf"
    _create_three_page_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window.resize(700, 400)
    window.show()
    window._open_document(source_path)
    app.processEvents()

    window._edit_pdf_action.trigger()
    page_label = window._page_labels[1]

    assert isinstance(page_label, PageSurfaceLabel)

    window._document_scroll_area.verticalScrollBar().setValue(
        max(page_label.y() - 40, 0),
    )
    app.processEvents()
    original_scroll_value = (
        window._document_scroll_area.verticalScrollBar().value()
    )

    page_label.select_region_rectangle((60.0, 60.0, 120.0, 90.0))

    window._remove_selected_text_action.trigger()
    app.processEvents()

    assert window._document.state.current_page_index == 1
    assert (
        window._document_scroll_area.verticalScrollBar().value()
        == original_scroll_value
    )


def test_outline_item_knows_the_marks_word_keeps_for_itself() -> None:
    def item(title: str) -> PdfOutlineItem:
        return PdfOutlineItem(toc_index=0, level=1, title=title, page_index=0)

    hidden = ["_GoBack", " _GoBack ", "_Toc123456", "_Ref98", "_Hlk5", "_Hlt77"]
    shown = ["Chapter 1", "_Toc", "_Tocsin", "_Notes", "GoBack", "_goback"]

    assert all(item(title).is_word_hidden_bookmark for title in hidden)
    assert not any(item(title).is_word_hidden_bookmark for title in shown)


def test_bookmark_pane_leaves_out_the_marks_word_keeps(tmp_path: Path) -> None:
    _app()
    source_path = tmp_path / "word-marks.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)
    window._document.add_bookmark("_GoBack", page_index=1)
    window._populate_bookmarks()

    assert window._bookmark_tree.topLevelItemCount() == 1
    placeholder = window._bookmark_tree.topLevelItem(0)
    assert placeholder is not None
    assert placeholder.text(0) == (
        "No bookmarks: this PDF has only marks left by Microsoft Word"
    )

    window._document.add_bookmark("Start", page_index=0)
    window._document.add_bookmark("_GoBack", page_index=0)
    window._populate_bookmarks()

    listed = [
        window._bookmark_tree.topLevelItem(index)
        for index in range(window._bookmark_tree.topLevelItemCount())
    ]
    assert [item.text(0) for item in listed if item is not None] == ["Start"]
    start = listed[0]
    assert start is not None
    toc_index = start.data(0, Qt.ItemDataRole.UserRole + 1)
    assert window._document.outline_items()[toc_index].title == "Start"
    assert len(window._document.outline_items()) == 3


def test_bookmark_context_menu_can_rename_bookmark(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "rename-bookmark-ui.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)
    window._document.add_bookmark("Original bookmark", page_index=0)
    window._populate_bookmarks()

    item = window._bookmark_tree.topLevelItem(0)

    assert item is not None

    monkeypatch.setattr(
        window,
        "_prompt_for_bookmark_title",
        lambda current_title: "Renamed bookmark",
    )

    captured_action_texts: list[str] = []

    class _CapturingContextMenu(_FakeContextMenu):
        def exec(self, *_args, **_kwargs):
            captured_action_texts.extend(
                action.text()
                for action in self.actions()
                if not action.isSeparator()
            )
            return super().exec()

    monkeypatch.setattr(bookmarks_module, "QMenu", _CapturingContextMenu)

    window._show_bookmark_context_menu(
        window._bookmark_tree.visualItemRect(item).center(),
    )

    assert captured_action_texts == ["Rename Bookmark", "Delete Bookmark"]
    assert window._bookmark_tree.topLevelItem(0).text(0) == "Renamed bookmark"


def test_bookmark_context_menu_can_delete_bookmark(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "delete-bookmark-ui.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)
    window._document.add_bookmark("Delete me", page_index=0)
    window._document.add_bookmark("Keep me", page_index=1)
    window._populate_bookmarks()

    item = window._bookmark_tree.topLevelItem(0)

    assert item is not None

    monkeypatch.setattr(
        bookmarks_module.QMessageBox,
        "question",
        lambda *_args, **_kwargs: (
            bookmarks_module.QMessageBox.StandardButton.Yes
        ),
    )

    class _DeleteBookmarkContextMenu(_FakeContextMenu):
        def exec(self, *_args, **_kwargs):
            return self.actions()[1]

    monkeypatch.setattr(bookmarks_module, "QMenu", _DeleteBookmarkContextMenu)

    window._show_bookmark_context_menu(
        window._bookmark_tree.visualItemRect(item).center(),
    )

    assert window._bookmark_tree.topLevelItemCount() == 1
    assert window._bookmark_tree.topLevelItem(0).text(0) == "Keep me"


def _wheel_over_document_tabs(
    window: MainWindow,
    *,
    delta: int,
    modifiers: Qt.KeyboardModifier,
) -> None:
    tabs = window._document_tabs
    position = QPointF(tabs.tabRect(tabs.currentIndex()).center())
    event = QWheelEvent(
        position,
        QPointF(tabs.mapToGlobal(position.toPoint())),
        QPoint(0, 0),
        QPoint(0, delta),
        Qt.MouseButton.NoButton,
        modifiers,
        Qt.ScrollPhase.NoScrollPhase,
        False,  # noqa: FBT003
    )
    QApplication.sendEvent(tabs, event)


def test_mouse_wheel_switches_tabs_only_when_the_option_is_on(
    tmp_path: Path,
) -> None:
    _app()
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    for name in ("wheel-a.pdf", "wheel-b.pdf"):
        source_path = tmp_path / name
        _create_sample_pdf(source_path)
        window.open_document_in_tab(source_path)

    tabs = window._document_tabs
    assert tabs.count() == 2
    assert tabs.currentIndex() == 1
    assert window._switch_tabs_with_wheel_action.isChecked() is False

    for modifiers in (
        Qt.KeyboardModifier.NoModifier,
        Qt.KeyboardModifier.ControlModifier,
    ):
        _wheel_over_document_tabs(window, delta=120, modifiers=modifiers)
        assert tabs.currentIndex() == 1

    window._switch_tabs_with_wheel_action.setChecked(True)

    _wheel_over_document_tabs(
        window,
        delta=120,
        modifiers=Qt.KeyboardModifier.NoModifier,
    )
    assert tabs.currentIndex() == 0

    window.close()

    second_window = MainWindow()

    assert second_window._switch_tabs_with_wheel_action.isChecked() is True
    assert second_window._document_tabs.wheel_switches_tabs is True


def test_pane_visibility_persists_between_windows() -> None:
    _app()
    first_window = MainWindow()

    first_window._bookmarks_pane_action.setChecked(False)
    first_window._text_pane_action.setChecked(False)
    first_window._notes_pane_action.setChecked(False)
    first_window.close()

    persisted_settings = json.loads(
        app_module._PANE_SETTINGS_PATH.read_text(encoding="utf-8"),
    )

    assert persisted_settings.pop("pane_layout")
    assert persisted_settings == {
        "bookmarks_visible": False,
        "thumbnails_visible": True,
        "text_visible": False,
        "notes_visible": False,
        "text_selection_mode": True,
        "thumbnails_on_left": False,
        "thumbnail_spacing": first_window._thumbnail_spacing.value(),
        "remember_passwords": False,
        "switch_tabs_with_wheel": False,
        "appearance": "system",
    }

    second_window = MainWindow()

    assert second_window._bookmarks_pane_action.isChecked() is False
    assert not second_window._bookmark_pane.isVisibleTo(second_window)
    assert not second_window._bookmark_tree.isVisibleTo(second_window)
    assert second_window._thumbnails_pane_action.isChecked() is True
    assert second_window._thumbnail_list.isHidden() is False
    assert second_window._text_pane_action.isChecked() is False
    assert not second_window._page_text.isVisibleTo(second_window)
    assert second_window._notes_pane_action.isChecked() is False
    assert not second_window._notes_text.isVisibleTo(second_window)


def test_export_notes_follows_active_tab(monkeypatch, tmp_path: Path) -> None:
    """Export current text without saving the PDF or clearing pending edits."""
    _app()
    first = tmp_path / "first.pdf"
    other = tmp_path / "other.pdf"
    target = tmp_path / "copy.txt"
    _create_sample_pdf(first)
    _create_sample_pdf(other)
    original = first.read_bytes()
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    export = window._export_notes_action
    assert not export.isEnabled()
    window.open_document_in_tab(first)
    assert not export.isEnabled()
    notes = "Café — 記録\n\nKeep the spacing.  \n"
    window._notes_text.setPlainText(notes)
    assert export.isEnabled()
    window.open_document_in_tab(other)
    assert not export.isEnabled()
    window._activate_document_tab(0)
    assert export.isEnabled()
    suggested = []

    def choose(_parent, _title, default, _filter):
        suggested.append(Path(default))
        return str(target), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(choose))
    export.trigger()
    assert suggested == [tmp_path / "first_notes.txt"]
    assert target.read_bytes() == notes.encode("utf-8")
    assert first.read_bytes() == original
    assert window._document.source_path == first
    assert window._document.is_dirty()
    assert window._save_action.isEnabled()
    assert "Exported notes" in window.statusBar().currentMessage()
    window._notes_text.clear()
    assert not export.isEnabled()


def test_export_notes_cancel_and_errors(monkeypatch, tmp_path: Path) -> None:
    """Leave both the original and its unsaved notes alone on failure."""
    _app()
    source = tmp_path / "notes.pdf"
    _create_sample_pdf(source)
    original = source.read_bytes()
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.open_document_in_tab(source)
    window._notes_text.setPlainText("In progress")
    errors = []
    monkeypatch.setattr(window, "_show_error", errors.append)
    choices = iter(["", str(source), str(tmp_path / "missing" / "out.txt")])
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *_args: (next(choices), "")),
    )
    window._export_notes_action.trigger()
    assert not errors
    window._export_notes_action.trigger()
    assert ".txt" in errors[0]
    window._export_notes_action.trigger()
    assert len(errors) == 2
    assert source.read_bytes() == original
    assert window._document.notes_text() == "In progress"
    assert window._document.is_dirty()


def test_notes_pane_edits_are_saved_inside_pdf(tmp_path: Path) -> None:
    _app()
    source_path = tmp_path / "notes-pane.pdf"
    _create_sample_pdf(source_path)
    window = MainWindow(initial_path=source_path)

    for partial_text in ("h", "he", "hel", "hell", "hello world"):
        window._notes_text.setPlainText(partial_text)

    assert window._document.is_dirty() is True
    assert window._save_action.isEnabled() is True
    assert window._document_tabs.tabText(0) == "* notes-pane.pdf"
    assert window.windowTitle() == "PlainOpenPDF - * notes-pane.pdf"

    window._save()
    window.close()

    reopened_window = MainWindow(initial_path=source_path)

    assert reopened_window._notes_text.toPlainText() == "hello world"
    assert reopened_window._document.is_dirty() is False


def test_mouse_mode_persists_between_windows() -> None:
    _app()
    first_window = MainWindow()

    first_window._browse_mouse_mode_action.trigger()
    first_window.close()

    second_window = MainWindow()

    assert second_window._is_text_selection_mode is True
    assert second_window._text_selection_mouse_mode_action.isChecked() is False
    assert second_window._browse_mouse_mode_action.isChecked() is True
    assert second_window._mouse_mode_indicator.text() == "Mode: Read"


def test_legacy_pane_layout_retains_the_chosen_sides() -> None:
    """Migrate the previous thumbnails-on-left option on first open."""
    _app()
    app_module._PANE_SETTINGS_PATH.write_text(
        '{"thumbnails_on_left": true, "pane_layout": "invalid"}',
        encoding="utf-8",
    )
    window = MainWindow()
    assert window._panes.thumbnails_on_left
    bookmarks = window.findChild(QDockWidget, "bookmarks-dock")
    right = Qt.DockWidgetArea.RightDockWidgetArea
    assert window.dockWidgetArea(bookmarks) == right
    window.close()


def test_continuous_page_copy_opens_in_a_tab_and_keeps_the_original(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "paged.pdf"
    target_path = tmp_path / "paged - continuous.pdf"
    _create_three_page_pdf(source_path)
    original_bytes = source_path.read_bytes()

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.open_document_in_tab(source_path)
    asked: list[str] = []
    monkeypatch.setattr(
        app_module,
        "ask_continuous_page_options",
        lambda _parent: False,
    )
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(
            lambda _parent, _title, default, _filter: (
                asked.append(Path(default).name) or str(target_path),
                "",
            ),
        ),
    )

    window._save_continuous_page_action.trigger()

    # The suggested name says what the copy is.
    assert asked == ["paged - continuous.pdf"]
    assert source_path.read_bytes() == original_bytes
    assert window._document_tabs.count() == 2
    assert window._document.source_path == target_path
    assert window._document.state.page_count == 1
    for number in (1, 2, 3):
        assert f"page {number}" in window._document.page_text(0)
    assert "Saved one continuous page" in window.statusBar().currentMessage()

    # The first tab still holds the three-page original, unchanged.
    window._document_tabs.setCurrentIndex(0)
    assert window._document.source_path == source_path
    assert window._document.state.page_count == 3
    assert window._document.is_dirty() is False


def test_continuous_page_copy_is_refused_over_the_original(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "paged.pdf"
    _create_three_page_pdf(source_path)
    original_bytes = source_path.read_bytes()

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.open_document_in_tab(source_path)
    errors: list[str] = []
    monkeypatch.setattr(window, "_show_error", errors.append)
    monkeypatch.setattr(
        app_module,
        "ask_continuous_page_options",
        lambda _parent: True,
    )
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *_args: (str(source_path), "")),
    )

    window._save_continuous_page_action.trigger()

    assert len(errors) == 1
    assert "The original PDF is not replaced." in errors[0]
    assert source_path.read_bytes() == original_bytes
    assert window._document.state.page_count == 3


def test_continuous_page_copy_can_be_cancelled(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "paged.pdf"
    _create_three_page_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.open_document_in_tab(source_path)
    monkeypatch.setattr(
        app_module,
        "ask_continuous_page_options",
        lambda _parent: None,
    )
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *_args: pytest.fail("asked for a file name")),
    )

    window._save_continuous_page_action.trigger()

    assert window._document_tabs.count() == 1
    assert list(tmp_path.iterdir()) == [source_path]


def test_save_as_switches_to_new_file(monkeypatch, tmp_path: Path) -> None:
    _app()
    source_path = tmp_path / "source.pdf"
    target_path = tmp_path / "saved-as.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow(initial_path=source_path)
    window._document.go_to_page(1)
    window._document.state.set_zoom(1.5)

    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(
            lambda *_args, **_kwargs: (str(target_path), "PDF Files (*.pdf)")
        ),
    )

    window._save_as()

    assert window._document.source_path == target_path
    assert window._document.state.current_page_index == 1
    assert window._document.state.zoom == 1.5
    assert target_path.exists()


def test_rename_file_replaces_old_path(monkeypatch, tmp_path: Path) -> None:
    _app()
    source_path = tmp_path / "very long original name.pdf"
    target_path = tmp_path / "wiley gaap 2026.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow(initial_path=source_path)
    window._document.go_to_page(1)
    window._document.state.set_zoom(1.5)

    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(
            lambda *_args, **_kwargs: (str(target_path), "PDF Files (*.pdf)")
        ),
    )

    window._rename_file()

    assert window._document.source_path == target_path
    assert window._document.state.current_page_index == 1
    assert window._document.state.zoom == 1.5
    assert target_path.exists()
    assert source_path.exists() is False


def test_rename_file_moves_cached_ocr_results_to_the_new_path(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "scanned.pdf"
    target_path = tmp_path / "renamed.pdf"
    _create_image_only_pdf(source_path)
    backend = _FakeOcrBackend({0: _build_ocr_page_result(0, "scanned alpha")})
    cache_dir = tmp_path / "ocr-cache"
    cache = OcrCache(cache_dir=cache_dir)
    window = MainWindow(ocr_backend=backend, ocr_cache=cache)
    window._thread_pool = _ImmediateThreadPool()
    window._open_document(source_path)
    window._run_ocr_page_action.trigger()
    old_entries = list(cache_dir.iterdir())
    assert len(old_entries) == 1
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(
            lambda *_args, **_kwargs: (str(target_path), "PDF Files (*.pdf)")
        ),
    )

    window._rename_file()

    # The old path's entry, plain text no later save would clear, is gone.
    assert old_entries[0].exists() is False
    assert len(list(cache_dir.iterdir())) == 1
    assert [result.text for result in cache.load_results(target_path)] == [
        "scanned alpha",
    ]


def test_rename_file_can_overwrite_existing_destination(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "very long original name.pdf"
    target_path = tmp_path / "wiley gaap 2026.pdf"
    _create_sample_pdf(source_path)
    _create_three_page_pdf(target_path)

    window = MainWindow(initial_path=source_path)

    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(
            lambda *_args, **_kwargs: (str(target_path), "PDF Files (*.pdf)"),
        ),
    )
    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(
            lambda *_args, **_kwargs: QMessageBox.StandardButton.Yes,
        ),
    )

    window._rename_file()

    assert window._document.source_path == target_path
    assert source_path.exists() is False
    assert target_path.exists()
    assert open_pdf(target_path).page_count == 2


def test_rename_file_leaves_existing_destination_when_overwrite_cancelled(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "very long original name.pdf"
    target_path = tmp_path / "wiley gaap 2026.pdf"
    _create_sample_pdf(source_path)
    _create_three_page_pdf(target_path)

    window = MainWindow(initial_path=source_path)

    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(
            lambda *_args, **_kwargs: (str(target_path), "PDF Files (*.pdf)"),
        ),
    )
    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(
            lambda *_args, **_kwargs: QMessageBox.StandardButton.No,
        ),
    )

    window._rename_file()

    assert window._document.source_path == source_path
    assert source_path.exists()
    assert open_pdf(target_path).page_count == 3


def test_properties_action_updates_pdf_metadata(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "properties.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)

    updated_info_dict = dict(window._document.metadata().info_dict)
    updated_info_dict["title"] = "Project Plan"
    updated_info_dict["author"] = "Alex Writer"
    updated_custom_info_dict = {"edition": "2"}
    updated_xmp_xml = (
        '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">\n'
        '  <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
        '    <rdf:Description rdf:about="" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        "      <dc:title>\n"
        "        <rdf:Alt>\n"
        '          <rdf:li xml:lang="x-default">Project Plan</rdf:li>\n'
        "        </rdf:Alt>\n"
        "      </dc:title>\n"
        "    </rdf:Description>\n"
        "  </rdf:RDF>\n"
        "</x:xmpmeta>\n"
        '<?xpacket end="w"?>'
    )

    monkeypatch.setattr(
        window,
        "_prompt_for_document_properties",
        lambda **_kwargs: (
            updated_info_dict,
            updated_custom_info_dict,
            updated_xmp_xml,
        ),
    )

    window._properties_action.trigger()

    metadata = window._document.metadata()

    assert metadata.title == "Project Plan"
    assert metadata.author == "Alex Writer"
    assert metadata.custom_info_dict == {"edition": "2"}
    assert metadata.xmp_xml == updated_xmp_xml
    assert window._save_action.isEnabled() is True


def test_properties_dialog_edits_custom_properties() -> None:
    _app()
    dialog = DocumentPropertiesDialog(
        current_info_dict={},
        current_custom_info_dict={"edition": "2"},
        current_xmp_xml="",
    )

    assert dialog._custom_table.rowCount() == 1
    assert dialog._custom_table.item(0, 0).text() == "edition"
    assert dialog._custom_table.item(0, 1).text() == "2"

    dialog._custom_table.selectRow(0)
    dialog._delete_custom_property()
    dialog._add_custom_property()
    dialog._custom_table.item(0, 0).setText("print_edition")
    dialog._custom_table.item(0, 1).setText("Second")

    _info_dict, custom_info_dict, _xmp_xml = dialog.values()

    assert custom_info_dict == {"print_edition": "Second"}


def test_rotate_rerenders_dirty_page_without_background_workers(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "rotated.pdf"
    _create_single_page_pdf(source_path, width=200, height=100)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)
    window._thread_pool = _FailingThreadPool()

    window._rotate_current_page()

    page_label = window._page_labels[0]
    page_pixmap = page_label.pixmap()
    thumbnail_item = window._thumbnail_list.item(0)

    assert page_pixmap is not None
    assert not page_pixmap.isNull()
    assert page_label.width() == 110
    assert page_label.height() == 210
    assert thumbnail_item is not None
    assert thumbnail_item.icon().isNull() is False


@pytest.mark.parametrize("foreground", ["#181818", "#ffffff"])
def test_save_disk_has_a_disabled_gray_icon(foreground: str) -> None:
    """Keep the disk visibly dimmed on both light and dark toolbars."""
    _app()
    window = MainWindow()
    button = window.findChild(QToolButton, "save-button")
    palette = button.palette()
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(foreground))
    button.setPalette(palette)
    icon = button.icon()
    assert icon.availableSizes(QIcon.Mode.Disabled)
    # Sample the middle of the disk's left stroke at its native resolution.
    size = icon.availableSizes(QIcon.Mode.Normal)[0]
    normal = icon.pixmap(size, QIcon.Mode.Normal).toImage().pixelColor(8, 36)
    gray = icon.pixmap(size, QIcon.Mode.Disabled).toImage().pixelColor(8, 36)
    assert normal == QColor(foreground)
    assert gray.red() == gray.green() == gray.blue()
    assert 128 <= gray.lightness() <= 190
    assert gray.alpha() == 255
    window.close()


def test_save_button_follows_note_undo_and_other_edits(tmp_path: Path) -> None:
    """An undone note disables Save only if no other edits remain."""
    app = _app()
    path = tmp_path / "notes.pdf"
    _create_sample_pdf(path)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.open_document_in_tab(path)
    window.show()
    app.processEvents()
    button = window.findChild(QToolButton, "save-button")
    assert not button.isEnabled()
    editor = window._notes_text
    editor.setPlainText("Saved note")
    assert button.isEnabled()
    button.click()
    assert not button.isEnabled()
    editor.insertPlainText(" changed")
    assert button.isEnabled()
    editor.undo()
    assert editor.toPlainText() == "Saved note"
    assert not button.isEnabled()
    assert not window._save_action.isEnabled()
    assert not window._document.is_dirty()
    editor.redo()
    assert button.isEnabled()
    editor.undo()
    window._rotate_current_page()
    editor.insertPlainText("new draft")
    editor.undo()
    assert editor.toPlainText() == "Saved note"
    assert button.isEnabled()
    button.click()
    assert not button.isEnabled()
    window.close()


def test_save_button_stays_enabled_after_write_error(
    tmp_path: Path, monkeypatch,
) -> None:
    """A failed write leaves the note available for another save attempt."""
    _app()
    path = tmp_path / "retry.pdf"
    _create_sample_pdf(path)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.open_document_in_tab(path)
    button = window.findChild(QToolButton, "save-button")
    window._notes_text.setPlainText("Keep me")
    errors = []

    def fail():
        raise OSError("file is busy")

    with monkeypatch.context() as patch:
        patch.setattr(window, "_show_error", errors.append)
        patch.setattr(window._document, "save", fail)
        button.click()
    assert errors and "file is busy" in errors[0]
    assert button.isEnabled()
    assert window._document.notes_text() == "Keep me"
    button.click()
    assert not button.isEnabled()
    window.close()


def test_toolbar_saves_only_active_tab(tmp_path: Path) -> None:
    """Follow the active tab and leave the other tab's edits in memory."""
    _app()
    first = tmp_path / "first.pdf"
    second = tmp_path / "second.pdf"
    _create_sample_pdf(first)
    _create_sample_pdf(second)
    original = first.read_bytes()
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    button = window.findChild(QToolButton, "save-button")
    assert button is not None
    assert button.defaultAction() is window._save_action
    assert not button.icon().isNull()
    assert not button.isEnabled()

    window.open_document_in_tab(first)
    assert not button.isEnabled()
    saves = []
    button.clicked.connect(lambda: saves.append(True))
    button.click()
    assert not saves
    window._notes_text.setPlainText("Still editing")
    assert button.isEnabled()
    window.open_document_in_tab(second)
    assert not button.isEnabled()
    window._notes_text.setPlainText("Save this note")
    button.click()
    assert not button.isEnabled()
    assert len(saves) == 1
    button.click()
    assert len(saves) == 1
    assert first.read_bytes() == original

    window._close_current_tab()
    assert window._document.source_path == first
    assert window._notes_text.toPlainText() == "Still editing"
    assert button.isEnabled()
    button.click()
    window.open_document_in_tab(second)
    assert window._notes_text.toPlainText() == "Save this note"
    assert not button.isEnabled()
    window.close()


def test_save_disables_save_action_after_success(tmp_path: Path) -> None:
    _app()
    source_path = tmp_path / "save.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window._open_document(source_path)
    window._document.rotate_clockwise()
    window._refresh_actions()

    assert window._save_action.isEnabled() is True

    window._save()

    assert window._save_action.isEnabled() is False


def test_open_document_cancel_keeps_unsaved_document(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "source.pdf"
    next_path = tmp_path / "next.pdf"
    _create_sample_pdf(source_path)
    _create_sample_pdf(next_path)

    window = MainWindow()
    try:
        window._thread_pool = _NoOpThreadPool()
        window._open_document(source_path)
        window._document.rotate_clockwise()

        monkeypatch.setattr(
            QMessageBox,
            "question",
            staticmethod(
                lambda *_args, **_kwargs: QMessageBox.StandardButton.Cancel,
            ),
        )

        window._open_document(next_path)

        assert window._document.source_path == source_path
        assert window._document.is_dirty() is True
    finally:
        window._document.close_document()


def test_unsaved_changes_save_routes_to_save_as_when_needed(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "source.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    try:
        window._thread_pool = _NoOpThreadPool()
        window._open_document(source_path)
        window._document.rotate_clockwise()

        save_calls: list[str] = []

        monkeypatch.setattr(
            QMessageBox,
            "question",
            staticmethod(
                lambda *_args, **_kwargs: QMessageBox.StandardButton.Save,
            ),
        )
        monkeypatch.setattr(window._document, "can_save", lambda: False)

        def fake_save() -> None:
            save_calls.append("save")

        def fake_save_as() -> None:
            save_calls.append("save_as")
            window._document._is_dirty = False

        monkeypatch.setattr(window, "_save", fake_save)
        monkeypatch.setattr(window, "_save_as", fake_save_as)

        assert window._confirm_unsaved_changes() is True
        assert save_calls == ["save_as"]
    finally:
        window._document.close_document()


def test_reopen_after_tab_and_window_close(tmp_path: Path) -> None:
    app = _app()
    first = tmp_path / "book.pdf"
    other = tmp_path / "other" / first.name
    other.parent.mkdir()
    for path in (first, other):
        _create_three_page_pdf(path)
    original = first.read_bytes()
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.show()
    window.open_document_in_tab(first)
    window._apply_zoom(1.5)
    window._handle_page_selected(2)
    window._document_tabs.tabCloseRequested.emit(0)
    window.open_document_in_tab(other)
    assert window._page_selector.value() == 1
    assert window._document.state.zoom == 1.0
    window._apply_zoom(1.25)
    window._handle_page_selected(3)
    window.open_document_in_tab(first)
    app.processEvents()
    assert window._document.state.zoom == 1.5
    assert window._page_selector.value() == 2
    assert window._visible_page_index() == 1
    assert not window._document.can_go_back_history()
    assert window.close()
    assert first.read_bytes() == original

    reopened = MainWindow(initial_path=other)
    reopened.show()
    app.processEvents()
    assert reopened._document.state.zoom == 1.25
    assert reopened._page_selector.value() == 3
    assert reopened._visible_page_index() == 2
    reopened.open_document_in_tab(first)
    assert reopened._document.state.zoom == 1.5
    assert reopened._page_selector.value() == 2
    reopened._handle_page_selected(1)
    assert reopened.close()
    final = MainWindow(initial_path=first)
    assert final._page_selector.value() == 1
    assert final._document.state.zoom == 1.5
    final._zoom_to_actual_size()
    final._close_current_tab()
    final.open_document_in_tab(first)
    assert final._document.state.zoom == 1.0
    final.close()


def test_invalid_zoom_keeps_saved_page(tmp_path: Path) -> None:
    """Ignore an invalid zoom without losing the last page."""
    _app()
    path = tmp_path / "book.pdf"
    _create_sample_pdf(path)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.open_document_in_tab(path)
    window._apply_zoom(1.5)
    window._handle_page_selected(2)
    window._close_current_tab()
    (zoom_path,) = (tmp_path / "reading-positions").glob("*.zoom")
    zoom_path.write_text("nan", encoding="utf-8")
    window.open_document_in_tab(path)
    assert window._document.state.zoom == 1.0
    assert window._page_selector.value() == 2
    window.close()


def test_saved_page_clamps_to_shorter_pdf(tmp_path: Path) -> None:
    _app()
    path = tmp_path / "book.pdf"
    _create_three_page_pdf(path)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.open_document_in_tab(path)
    window._handle_page_selected(3)
    window._close_current_tab()
    path.unlink()
    _create_sample_pdf(path)
    window.open_document_in_tab(path)
    assert window._page_selector.value() == 2
    window.close()


def test_opening_second_document_creates_new_tab_and_preserves_first_state(
    tmp_path: Path,
) -> None:
    _app()
    first_path = tmp_path / "first.pdf"
    second_path = tmp_path / "second.pdf"
    _create_sample_pdf(first_path)
    _create_sample_pdf(second_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()

    window.open_document_in_tab(first_path)
    window._document.go_to_page(1)
    window._document.state.set_zoom(1.5)

    window.open_document_in_tab(second_path)

    assert window._document_tabs.count() == 2
    assert window._document_tabs.tabText(0) == "first.pdf"
    assert window._document_tabs.tabText(1) == "second.pdf"
    assert window._document.source_path == second_path

    window._activate_document_tab(0)

    assert window._document.source_path == first_path
    assert window._document.state.current_page_index == 1
    assert window._document.state.zoom == 1.5


def test_returning_to_a_tab_reuses_pages_and_outline(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A warm switch should do no PDF layout, outline reads or rendering."""
    app = _app()
    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window.show()
    views = []
    for title in ("Alpha", "Beta"):
        path = tmp_path / f"{title}.pdf"
        _create_three_page_pdf(path)
        with edited_pdf(path) as document:
            document.set_outline([(1, title, 0), (2, "Details", 1)])
        window.open_document_in_tab(path)
        app.processEvents()
        views.append((title, window._page_labels[0]))

    reads = []
    original = app_module.PdfDocument.outline_items

    def read_outline(document):
        reads.append(document.source_path)
        return original(document)

    monkeypatch.setattr(app_module.PdfDocument, "outline_items", read_outline)
    window._thread_pool = pool = _CollectingThreadPool()
    for index in (0, 1, 0, 1):
        window._document_tabs.setCurrentIndex(index)
        app.processEvents()
        title, page = views[index]
        assert window._page_labels[0] is page
        assert not page.pixmap().isNull()
        assert window._bookmark_tree.topLevelItem(0).text(0) == title
        assert window._find_bookmark_item_for_page(1).text(0) == "Details"
    assert not reads
    assert not pool.tasks
    window.close()


def test_tab_switch_keeps_each_viewport_and_page(tmp_path: Path) -> None:
    """A thumbnail change in the outgoing tab must not navigate its neighbor."""
    app = _app()
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    window.show()
    offsets = []
    pages = [4, 18]
    for page in pages:
        path = tmp_path / f"book-{page}.pdf"
        create_pdf(path, [f"Page {n + 1}" for n in range(24)])
        window.open_document_in_tab(path)
        app.processEvents()
        window._page_selector.setValue(page)
        bar = window._document_scroll_area.verticalScrollBar()
        bar.setValue(bar.value() + 57)
        app.processEvents()
        offsets.append(bar.value())

    for index in (0, 1, 0, 1):
        window._document_tabs.setCurrentIndex(index)
        app.processEvents()
        page = pages[index]
        assert window._page_selector.value() == page
        assert window._thumbnail_list.currentRow() == page - 1
        assert window._visible_page_index() == page - 1
        bar = window._document_scroll_area.verticalScrollBar()
        assert bar.value() == offsets[index]
        assert window._page_text.toPlainText().strip() == f"Page {page}"
    window.close()


def test_hidden_tab_trims_icons_and_redraws_at_new_display_scale(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Keep the layout across monitors while replacing low-resolution images."""
    app = _app()
    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    monkeypatch.setattr(window, "_render_device_pixel_ratio", lambda: 1.0)
    window.show()
    book, other = tmp_path / "book.pdf", tmp_path / "other.pdf"
    create_pdf(book, ["sample"] * 30)
    _create_sample_pdf(other)
    window.open_document_in_tab(book)
    app.processEvents()
    thumbnails = window._thumbnail_list
    window._handle_page_selected(30)
    app.processEvents()
    assert not thumbnails.item(0).icon().isNull()
    page = window._page_labels[-1]
    assert not page.pixmap().isNull()
    window.open_document_in_tab(other)
    assert thumbnails.item(0).icon().isNull()
    assert not thumbnails.item(29).icon().isNull()
    window._thread_pool = pool = _CollectingThreadPool()
    monkeypatch.setattr(window, "_render_device_pixel_ratio", lambda: 1.5)
    window._activate_document_tab(0)
    app.processEvents()
    assert window._page_labels[-1] is page
    # QLabel.pixmap() scales its result to the actual offscreen display.
    request, = _page_render_requests(pool, page_index=29)
    assert request.device_pixel_ratio == 1.5
    window._thread_pool = _ImmediateThreadPool()
    for task in pool.tasks:
        task.run()
    assert 29 in window._rendered_page_indexes
    window._handle_page_selected(1)
    assert not thumbnails.item(0).icon().isNull()
    window.close()


def test_switch_while_rendering_resumes_missing_work(tmp_path: Path) -> None:
    """A late result cannot paint or retire a new tab's pending request."""
    app = _app()
    window = MainWindow()
    window._thread_pool = pool = _CollectingThreadPool()
    window.show()
    first, second = tmp_path / "a.pdf", tmp_path / "b.pdf"
    create_pdf(first, ["First"])
    create_pdf(second, ["Second"])
    window.open_document_in_tab(first)
    app.processEvents()
    old_tasks = list(pool.tasks)
    old_generation = window._generations.thumbnail
    window.open_document_in_tab(second)
    app.processEvents()
    pending = window._pending_page_indexes[0]
    for task in old_tasks:
        task.run()
    window._handle_thumbnail_render_failed(old_generation, 0, "old")
    assert window._pending_page_indexes[0] == pending
    assert window._thumbnail_pending_pages == {0}
    assert window._page_labels[0].pixmap().isNull()
    assert window._thumbnail_list.item(0).icon().isNull()

    window._thread_pool = _ImmediateThreadPool()
    for index in (0, 1):
        window._activate_document_tab(index)
        app.processEvents()
        assert not window._page_labels[0].pixmap().isNull()
        assert not window._thumbnail_list.item(0).icon().isNull()
        assert not window._pending_page_indexes
        assert not window._thumbnail_pending_pages
    window.close()


def test_switch_during_wheel_zoom_and_pending_find(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Timers and deferred scroll retries must stay with their own tab."""
    app = _app()
    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window.show()
    for title in ("First", "Second"):
        path = tmp_path / f"{title}.pdf"
        _create_three_page_pdf(path)
        window.open_document_in_tab(path)
        app.processEvents()
    window._handle_page_selected(3)
    window._focus_search_input()
    window._search_input.setText("page 3")
    monkeypatch.setattr(window, "_zoom_scroll_layout_ready", lambda: False)
    window._apply_zoom_preview(1.25, anchor_position=QPointF(90, 80))
    window._activate_document_tab(0)
    app.processEvents()
    assert not window._zoom_settle_timer.isActive()
    assert not window._search_debounce_timer.isActive()
    assert window._visible_page_index() == 0
    assert window._search_input.text() == ""
    assert window._document.state.zoom == 1.0
    window._activate_document_tab(1)
    assert window._search_debounce_timer.isActive()
    assert window._search_input.text() == "page 3"
    assert window._document.state.zoom == 1.25
    assert window._visible_page_index() == 2
    assert 2 in window._rendered_page_indexes
    window._search_debounce_timer.stop()
    window.close()


def test_edited_tab_keeps_changes_and_releases_widgets_on_close(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Retain edits, drop the transient edit rectangle and free closed views."""
    app = _app()
    window = MainWindow()
    window._thread_pool = _ImmediateThreadPool()
    window.show()
    for name in ("one", "two"):
        path = tmp_path / f"{name}.pdf"
        _create_sample_pdf(path)
        window.open_document_in_tab(path)
        app.processEvents()
    window._add_bookmark_from_selected_text("New bookmark", page_index=0)
    window._enter_pdf_edit_mode()
    page = window._page_labels[0]
    page.select_region_rectangle((15, 15, 75, 75))
    removed = []
    page.destroyed.connect(lambda: removed.append("page"))
    window._thumbnail_list.destroyed.connect(lambda: removed.append("list"))
    window._activate_document_tab(0)
    assert not window._document.is_dirty()
    assert window._find_bookmark_item_for_page(0) is None
    window._activate_document_tab(1)
    assert window._document.is_dirty()
    assert window._find_bookmark_item_for_page(0).text(0) == "New bookmark"
    assert not page.selected_redaction_rectangles()
    monkeypatch.setattr(window, "_confirm_unsaved_changes", lambda: False)
    window._close_current_tab()
    assert window._page_labels[0] is page
    monkeypatch.setattr(window, "_confirm_unsaved_changes", lambda: True)
    window._close_current_tab()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert sorted(removed) == ["list", "page"]
    assert window._document_stack.count() == 2  # Home and one PDF.
    assert window._thumbnail_stack.count() == 1
    window.close()


def test_switching_tabs_restores_each_documents_notes(tmp_path: Path) -> None:
    _app()
    first_path = tmp_path / "first-notes.pdf"
    second_path = tmp_path / "second-notes.pdf"
    _create_sample_pdf(first_path)
    _create_sample_pdf(second_path)
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()

    window.open_document_in_tab(first_path)
    window._notes_text.setPlainText("first document notes")
    window.open_document_in_tab(second_path)
    window._notes_text.setPlainText("second document notes")

    window._activate_document_tab(0)
    assert window._notes_text.toPlainText() == "first document notes"

    window._activate_document_tab(1)
    assert window._notes_text.toPlainText() == "second document notes"


def test_opening_existing_document_path_reuses_existing_tab(
    tmp_path: Path,
) -> None:
    _app()
    first_path = tmp_path / "first.pdf"
    second_path = tmp_path / "second.pdf"
    _create_sample_pdf(first_path)
    _create_sample_pdf(second_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()

    window.open_document_in_tab(first_path)
    window.open_document_in_tab(second_path)
    window.open_document_in_tab(first_path)

    assert window._document_tabs.count() == 2
    assert window._document_tabs.currentIndex() == 0
    assert window._document.source_path == first_path


def test_drag_reordering_tabs_preserves_session_state(tmp_path: Path) -> None:
    _app()
    first_path = tmp_path / "first.pdf"
    second_path = tmp_path / "second.pdf"
    _create_sample_pdf(first_path)
    _create_sample_pdf(second_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()

    window.open_document_in_tab(first_path)
    window._document.go_to_page(1)
    window._document.state.set_zoom(1.5)
    window.open_document_in_tab(second_path)
    window._document.go_to_page(1)
    window._document.state.set_zoom(2.0)

    window._document_tabs.moveTab(1, 0)

    assert window._document_tabs.tabText(0) == "second.pdf"
    assert window._document_tabs.tabText(1) == "first.pdf"
    assert window._document.source_path == second_path
    assert window._document.state.current_page_index == 1
    assert window._document.state.zoom == 2.0

    window._activate_document_tab(1)

    assert window._document.source_path == first_path
    assert window._document.state.current_page_index == 1
    assert window._document.state.zoom == 1.5


def test_close_tab_action_closes_current_document_tab(tmp_path: Path) -> None:
    _app()
    first_path = tmp_path / "first.pdf"
    second_path = tmp_path / "second.pdf"
    _create_sample_pdf(first_path)
    _create_sample_pdf(second_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()

    window.open_document_in_tab(first_path)
    window.open_document_in_tab(second_path)

    assert window._document.source_path == second_path

    window._close_tab_action.trigger()

    assert window._document_tabs.count() == 1
    assert window._document.source_path == first_path
    assert window._document_tabs.currentIndex() == 0


def test_duplicate_filenames_use_full_paths_in_tab_labels(
    tmp_path: Path,
) -> None:
    _app()
    first_directory = tmp_path / "first"
    second_directory = tmp_path / "second"
    first_directory.mkdir()
    second_directory.mkdir()
    first_path = first_directory / "shared.pdf"
    second_path = second_directory / "shared.pdf"
    _create_sample_pdf(first_path)
    _create_sample_pdf(second_path)

    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()

    window.open_document_in_tab(first_path)
    window.open_document_in_tab(second_path)

    assert window._document_tabs.tabText(0) == str(first_path)
    assert window._document_tabs.tabText(1) == str(second_path)


def test_window_close_names_edited_pdfs(monkeypatch, tmp_path: Path) -> None:
    """Name each edited file and disambiguate matching names across folders."""
    _app()
    plan = tmp_path / "Plan & budget.pdf"
    clean = tmp_path / "unchanged.pdf"
    first = tmp_path / "first" / "shared.pdf"
    second = tmp_path / "second" / "shared.pdf"
    first.parent.mkdir()
    second.parent.mkdir()
    window = MainWindow()
    window._thread_pool = _NoOpThreadPool()
    button = QMessageBox.StandardButton
    monkeypatch.setattr(
        QMessageBox, "question", staticmethod(lambda *_args: button.Yes),
    )
    for path in (plan, clean, first, second):
        _create_sample_pdf(path)
        window.open_document_in_tab(path)
        if path == second:
            window._notes_text.setPlainText("Notes to keep.")
        elif path != clean:
            window._delete_thumbnail_page(0)

    window._activate_document_tab(1)
    prompts = []
    answers = iter((button.Save, button.Discard, button.Cancel))

    def ask(_parent, _title, question, _buttons, default):
        prompts.append((window._document.source_path, question, default))
        return next(answers)

    monkeypatch.setattr(QMessageBox, "question", staticmethod(ask))
    try:
        event = QCloseEvent()
        window.closeEvent(event)
        assert prompts == [
            (plan, f"Save changes to “{plan.name}”?", button.Save),
            (first, f"Save changes to “shared.pdf”?\n\n{first}", button.Save),
            (second, f"Save changes to “shared.pdf”?\n\n{second}", button.Save),
        ]
        assert not event.isAccepted()
        assert window._document.source_path == clean
        assert window._document_tabs.count() == 4
        assert open_pdf(plan).page_count == 1
        assert window._tab_sessions[2].document.state.page_count == 1
        assert open_pdf(first).page_count == 2
        assert window._tab_sessions[3].document.notes_text() == "Notes to keep."
        assert all(s.document.is_dirty() for s in window._tab_sessions[2:])
    finally:
        for session in window._tab_sessions:
            session.document.close_document()


def test_close_event_cancel_keeps_unsaved_document_open(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "Cost &lt; estimate.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    try:
        window._thread_pool = _NoOpThreadPool()
        window._open_document(source_path)
        window._document.rotate_clockwise()

        rendered = QTextDocument()

        def cancel(_parent, _title, question, _buttons, _default):
            # Qt can interpret the literal "&lt;" in a filename as markup.
            rendered.setHtml(question)
            return QMessageBox.StandardButton.Cancel

        monkeypatch.setattr(QMessageBox, "question", staticmethod(cancel))

        event = QCloseEvent()
        window.closeEvent(event)

        assert rendered.toPlainText() == f"Save changes to “{source_path.name}”?"
        assert event.isAccepted() is False
        assert window._document.is_dirty() is True
    finally:
        window._document.close_document()


def test_save_releases_cached_render_handles_before_writing(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "save-handles.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    try:
        window._thread_pool = _NoOpThreadPool()
        window._open_document(source_path)
        window._document.rotate_clockwise()

        events: list[str] = []
        monkeypatch.setattr(
            app_module.RENDER_HANDLE_CACHE,
            "close_all",
            lambda: events.append("close_all"),
        )
        monkeypatch.setattr(
            window._document,
            "save",
            lambda: events.append("save"),
        )

        window._save()

        assert events == ["close_all", "save"]
    finally:
        window._document.close_document()


def test_rename_file_releases_cached_render_handles_before_cleanup(
    monkeypatch,
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "rename-handles.pdf"
    target_path = tmp_path / "renamed-handles.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    try:
        window._thread_pool = _NoOpThreadPool()
        window._open_document(source_path)

        calls: list[str] = []
        monkeypatch.setattr(
            app_module.RENDER_HANDLE_CACHE,
            "close_all",
            lambda: calls.append("close_all"),
        )
        monkeypatch.setattr(
            QFileDialog,
            "getSaveFileName",
            staticmethod(
                lambda *_args, **_kwargs: (
                    str(target_path),
                    "PDF Files (*.pdf)",
                ),
            ),
        )

        window._rename_file()

        assert calls == ["close_all"]
        assert source_path.exists() is False
        assert window._document.source_path == target_path
    finally:
        window._document.close_document()


class _RecordingThreadPool:
    """Run each task at once and keep it for later inspection."""

    def __init__(self) -> None:
        self.tasks: list[object] = []

    def start(self, task: object) -> None:
        self.tasks.append(task)
        task.run()


def _page_render_requests(pool: object, *, page_index: int = 0) -> list:
    return [
        task._request
        for task in pool.tasks
        if hasattr(task, "_request")
        and task._request.page_index == page_index
    ]


def _region_requests(pool: object, *, page_index: int = 0) -> list:
    return [
        request
        for request in _page_render_requests(pool, page_index=page_index)
        if request.region is not None
    ]


def _open_large_page_window(
    monkeypatch,
    tmp_path: Path,
    pool: object,
    *,
    page_count: int = 2,
) -> MainWindow:
    """Open pages of 1500 x 2500 points in a window far smaller than one.

    The pixel count that switches a page to region rendering is lowered so
    the pages count as large at zoom 1.0 on the offscreen platform.
    """
    _app()
    monkeypatch.setattr(region_geometry, "REGION_MIN_PAGE_PIXELS", 1_000_000)
    source_path = tmp_path / "large-pages.pdf"
    builder = PdfBuilder()
    for _ in range(page_count):
        page_index = builder.new_page(width=1500, height=2500)
        # Boxes give each text position ink that needs no font; the text
        # is drawn afterwards, so the boxes do not remove it.
        builder.fill_box(page_index, (70, 70, 100, 79))
        builder.fill_box(page_index, (62, 1985, 120, 1998))
        builder.insert_text(page_index, (60, 80), "alpha beta")
        builder.insert_text(page_index, (60, 2000), "gamma delta")
        builder.insert_text(page_index, (900, 2000), "omega sigma")
    builder.insert_uri_link(0, (60, 60, 200, 100), "https://example.com/a")
    builder.save(source_path)

    window = MainWindow()
    window._thread_pool = pool
    window.resize(900, 700)
    window.show()
    _app().processEvents()
    window._open_document(source_path)
    _app().processEvents()
    return window


def _search_open_document(window: MainWindow, query: str) -> None:
    """Search the open document and mark the matches on its pages."""
    window._find_action.trigger()
    window._search_input.setText(query)
    window._search_debounce_timer.stop()
    window._run_search()
    _app().processEvents()


def _pending_region_task(pool: object, window: MainWindow) -> object:
    """Return the queued region task that is page 0's pending render."""
    return next(
        task
        for task in pool.tasks
        if hasattr(task, "_request")
        and task._request.region is not None
        and task._request.page_index == 0
        and task._request.request_token == window._pending_page_indexes[0]
    )


def _visible_page_rect(window: MainWindow, page_index: int = 0) -> QRect:
    """Return the part of a page inside the viewport, in page pixels."""
    view = window._viewport_in_page(page_index)
    assert view is not None
    page_label = window._page_labels[page_index]
    return view.intersected(
        QRect(
            0,
            0,
            page_label.width() - PAGE_CONTENT_CHROME,
            page_label.height() - PAGE_CONTENT_CHROME,
        ),
    )


def _has_ink(page_label: PageSurfaceLabel, page_rect: QRect) -> bool:
    """Return whether the label paints anything dark in a page rectangle."""
    inset = PAGE_CONTENT_CHROME // 2
    image = page_label.grab(page_rect.translated(inset, inset)).toImage()
    return any(
        image.pixelColor(x, y).lightness() < 200
        for y in range(image.height())
        for x in range(image.width())
    )


def test_small_page_is_rendered_whole_without_a_base(tmp_path: Path) -> None:
    _app()
    source_path = tmp_path / "small-pages.pdf"
    _create_sample_pdf(source_path)

    window = MainWindow()
    pool = _CollectingThreadPool()
    window._thread_pool = pool
    window._open_document(source_path)

    requests = _page_render_requests(pool)
    assert len(requests) == 1
    assert requests[0].region is None
    assert requests[0].is_base is False


def test_large_page_queues_its_visible_region_then_a_base(
    monkeypatch,
    tmp_path: Path,
) -> None:
    pool = _CollectingThreadPool()
    window = _open_large_page_window(monkeypatch, tmp_path, pool)

    region_request, base_request = _page_render_requests(pool)

    assert region_request.region is not None
    assert region_request.is_base is False
    assert region_request.zoom == window._document.state.zoom
    assert QRect(*region_request.region).contains(_visible_page_rect(window))
    assert base_request.region is None
    assert base_request.is_base is True
    assert base_request.device_pixel_ratio == 1.0
    assert base_request.zoom < window._document.state.zoom
    assert base_request.request_token != region_request.request_token


def test_laying_out_large_pages_never_queues_a_whole_page(
    monkeypatch,
    tmp_path: Path,
) -> None:
    pool = _CollectingThreadPool()
    window = _open_large_page_window(monkeypatch, tmp_path, pool)

    # A discrete zoom rebuilds every label; the viewport is resized while
    # the new pages are laid out.
    window._apply_zoom(2.0)
    _app().processEvents()
    window.resize(1000, 800)
    _app().processEvents()

    requests = [
        task._request for task in pool.tasks if hasattr(task, "_request")
    ]
    assert any(request.zoom == 2.0 for request in requests)
    assert all(
        request.region is not None or request.is_base for request in requests
    )


def test_large_page_shows_a_sharp_region_over_a_base(
    monkeypatch,
    tmp_path: Path,
) -> None:
    window = _open_large_page_window(
        monkeypatch,
        tmp_path,
        _ImmediateThreadPool(),
    )
    page_label = window._page_labels[0]
    assert isinstance(page_label, PageSurfaceLabel)
    plan = window._calc_page_plan(0)
    sharp_rect = page_label.sharp_region()

    assert plan is not None
    assert sharp_rect is not None
    shown_region = window._sharp_regions[0]
    assert shown_region.contains(plan.needed)
    assert shown_region.contains(_visible_page_rect(window))
    assert shown_region != _visible_page_rect(window)
    assert sharp_rect.toRect() == shown_region
    assert not page_label.pixmap().isNull()
    assert page_label.size() == QSize(1510, 2510)
    assert 0 not in window._rendered_page_indexes
    assert 0 in window._region_page_indexes
    assert 0 in window._words_loaded_pages
    assert len(page_label._page_links) == 1

    # The region holds the same pixels as that part of the whole page.
    whole_page = qimage_from_render(window._document.render_page(0))
    sharp_image = page_label._sharp_pixmap.toImage().convertToFormat(
        whole_page.format(),
    )
    assert sharp_image == whole_page.copy(shown_region)
    assert len({sharp_image.pixel(x, 75) for x in range(60, 120)}) > 1

    # The blurry base has fewer pixels than the page and is stretched
    # over the page area of the label: text far outside the region shows
    # at its place on the page.
    assert page_label.pixmap().width() < 1500
    assert _has_ink(page_label, QRect(55, 1975, 120, 35))
    assert not _has_ink(page_label, QRect(55, 1200, 120, 35))


def test_selection_mode_loads_words_for_a_region_page(
    monkeypatch,
    tmp_path: Path,
) -> None:
    window = _open_large_page_window(
        monkeypatch,
        tmp_path,
        _ImmediateThreadPool(),
    )
    window._words_loaded_pages.clear()

    window._apply_text_selection_mode()

    assert 0 in window._words_loaded_pages


def test_scrolling_inside_the_region_queues_nothing(
    monkeypatch,
    tmp_path: Path,
) -> None:
    pool = _RecordingThreadPool()
    window = _open_large_page_window(monkeypatch, tmp_path, pool)
    vertical_bar = window._document_scroll_area.verticalScrollBar()
    requests = _page_render_requests(pool)
    request_count = len(requests)
    # The view alone first, then the view with its scroll margins, then
    # the blurry whole page.
    assert [request.is_base for request in requests] == [False, False, True]
    assert QRect(*requests[1].region).contains(QRect(*requests[0].region))
    assert requests[1].region != requests[0].region

    vertical_bar.setValue(vertical_bar.value() + 20)

    assert len(_page_render_requests(pool)) == request_count

    vertical_bar.setValue(vertical_bar.value() + 600)

    new_requests = _page_render_requests(pool)[request_count:]
    assert len(new_requests) == 1
    assert QRect(*new_requests[0].region).contains(_visible_page_rect(window))
    assert window._sharp_regions[0] == QRect(*new_requests[0].region)


def test_scrolling_while_a_region_is_pending_keeps_that_render(
    monkeypatch,
    tmp_path: Path,
) -> None:
    pool = _CollectingThreadPool()
    window = _open_large_page_window(monkeypatch, tmp_path, pool)
    vertical_bar = window._document_scroll_area.verticalScrollBar()
    pending_task = _pending_region_task(pool, window)
    assert len(_region_requests(pool)) == 1

    vertical_bar.setValue(vertical_bar.value() + 600)
    vertical_bar.setValue(vertical_bar.value() + 20)

    # The render on its way is neither replaced nor joined by another,
    # although it no longer covers the view.
    pending_region = QRect(*pending_task._request.region)
    assert not pending_region.contains(_visible_page_rect(window))
    assert len(_region_requests(pool)) == 1
    assert (
        window._pending_page_indexes[0] == pending_task._request.request_token
    )

    pending_task.run()
    _app().processEvents()

    # Its image is shown, and the view of that moment is asked for next.
    page_label = window._page_labels[0]
    assert page_label.sharp_region().toRect() == pending_region
    _, next_request = _region_requests(pool)
    assert QRect(*next_request.region).contains(_visible_page_rect(window))
    assert window._pending_page_indexes[0] == next_request.request_token
    assert sum(r.is_base for r in _page_render_requests(pool)) == 1


def test_every_region_render_is_shown_while_scrolling_continues(
    monkeypatch,
    tmp_path: Path,
) -> None:
    pool = _CollectingThreadPool()
    window = _open_large_page_window(monkeypatch, tmp_path, pool)
    vertical_bar = window._document_scroll_area.verticalScrollBar()
    page_label = window._page_labels[0]
    shown_regions = []

    # Each render takes as long as two scroll steps of 200 pixels. That
    # is more than the 256 pixels a region reaches past its view, so no
    # render still covers the view when it is done.
    for _ in range(4):
        pending_task = _pending_region_task(pool, window)
        pending_region = QRect(*pending_task._request.region)
        vertical_bar.setValue(vertical_bar.value() + 200)
        vertical_bar.setValue(vertical_bar.value() + 200)
        assert not pending_region.contains(_visible_page_rect(window))
        pending_task.run()
        _app().processEvents()
        shown_regions.append(page_label.sharp_region().toRect())
        assert shown_regions[-1] == pending_region

    # Every render reached the screen. From the second on, which has
    # scroll margins, each still overlaps the view it arrives in.
    assert len(set(map(QRect.getRect, shown_regions))) == 4
    assert shown_regions[-1].intersects(_visible_page_rect(window))
    assert len(_region_requests(pool)) == 5


def test_region_render_from_before_a_zoom_change_skips_rasterization(
    monkeypatch,
    tmp_path: Path,
) -> None:
    pool = _CollectingThreadPool()
    window = _open_large_page_window(monkeypatch, tmp_path, pool)
    stale_task = _pending_region_task(pool, window)
    window._apply_zoom(2.0)
    _app().processEvents()
    newest_request = _region_requests(pool)[-1]
    assert newest_request is not stale_task._request

    def _unexpected_render(*_args, **_kwargs):
        msg = "An outdated region render should be dropped before drawing."
        raise AssertionError(msg)

    monkeypatch.setattr(
        "plain_open_pdf.gui.views.rendering.page_rendering.render_page_region",
        _unexpected_render,
    )
    stale_task.run()
    _app().processEvents()

    page_label = window._page_labels[0]
    assert window._pending_page_indexes[0] == newest_request.request_token
    assert page_label.sharp_region() is None


def test_scrolling_sideways_renders_the_newly_visible_region(
    monkeypatch,
    tmp_path: Path,
) -> None:
    pool = _RecordingThreadPool()
    window = _open_large_page_window(monkeypatch, tmp_path, pool)
    horizontal_bar = window._document_scroll_area.horizontalScrollBar()
    region_before = QRect(window._sharp_regions[0])

    horizontal_bar.setValue(700)

    visible_rect = _visible_page_rect(window)
    assert visible_rect.left() > 600
    assert not region_before.contains(visible_rect)
    assert window._sharp_regions[0].contains(visible_rect)
    assert window._page_labels[0].sharp_region().toRect().contains(
        visible_rect,
    )


def test_growing_the_viewport_renders_the_newly_visible_region(
    monkeypatch,
    tmp_path: Path,
) -> None:
    pool = _RecordingThreadPool()
    window = _open_large_page_window(monkeypatch, tmp_path, pool)
    region_before = QRect(window._sharp_regions[0])

    window.resize(1500, 1300)
    _app().processEvents()

    visible_rect = _visible_page_rect(window)
    assert not region_before.contains(visible_rect)
    assert window._sharp_regions[0].contains(visible_rect)
    assert 0 not in window._rendered_page_indexes


def test_ctrl_wheel_zoom_keeps_the_region_until_it_settles(
    monkeypatch,
    tmp_path: Path,
) -> None:
    app = _app()
    pool = _RecordingThreadPool()
    window = _open_large_page_window(monkeypatch, tmp_path, pool)
    page_label = window._page_labels[0]
    labels_before = list(window._page_labels)
    generation_before = window._generations.render
    zoom_before = window._document.state.zoom
    region_before = page_label.sharp_region()
    request_count = len(_page_render_requests(pool))
    viewport = window._document_scroll_area.viewport()

    for _ in range(3):
        wheel_event = _ctrl_wheel_event(
            x=viewport.width() / 2,
            y=viewport.height() / 2,
            angle_delta_y=120,
        )
        assert window.eventFilter(viewport, wheel_event) is True
    app.processEvents()

    zoom_after = window._document.state.zoom
    assert zoom_after > zoom_before
    assert window._page_labels == labels_before
    assert window._generations.render == generation_before
    assert page_label.sharp_region() == region_before
    assert page_label._sharp_zoom == zoom_before
    assert page_label._page_zoom == zoom_after
    assert len(_page_render_requests(pool)) == request_count
    # Both images follow the page: the text in the region and the text
    # on the blurry base sit at their zoomed places.
    scale = zoom_after / zoom_before
    assert _has_ink(
        page_label,
        QRect(int(55 * scale), int(60 * scale), int(120 * scale), 35),
    )
    assert _has_ink(
        page_label,
        QRect(int(55 * scale), int(1975 * scale), int(120 * scale), 35),
    )
    assert not _has_ink(
        page_label,
        QRect(int(55 * scale), int(1200 * scale), int(120 * scale), 35),
    )

    window._settle_zoom_preview()
    app.processEvents()

    new_requests = _page_render_requests(pool)[request_count:]
    assert window._generations.render > generation_before
    assert window._page_labels == labels_before
    assert new_requests
    assert all(request.region is not None for request in new_requests)
    assert all(request.zoom == zoom_after for request in new_requests)
    assert page_label._sharp_zoom == zoom_after
    assert window._sharp_regions[0].contains(_visible_page_rect(window))


def test_zooming_out_replaces_the_region_with_the_whole_page(
    monkeypatch,
    tmp_path: Path,
) -> None:
    app = _app()
    window = _open_large_page_window(
        monkeypatch,
        tmp_path,
        _ImmediateThreadPool(),
    )
    page_label = window._page_labels[0]
    assert page_label.sharp_region() is not None

    # At half size the page has fewer pixels than the region threshold.
    window._apply_zoom_preview(0.5, anchor_position=QPointF(10.0, 10.0))
    window._settle_zoom_preview()
    app.processEvents()

    assert window._document.state.zoom == 0.5
    assert 0 in window._rendered_page_indexes
    assert 0 not in window._region_page_indexes
    assert 0 not in window._sharp_regions
    assert page_label.sharp_region() is None
    assert page_label.pixmap().size() == QSize(750, 1250)
    assert page_label.size() == QSize(760, 1260)


def test_far_off_region_pages_are_evicted(
    monkeypatch,
    tmp_path: Path,
) -> None:
    window = _open_large_page_window(
        monkeypatch,
        tmp_path,
        _ImmediateThreadPool(),
        page_count=8,
    )
    first_label = window._page_labels[0]
    assert first_label.sharp_region() is not None
    assert not first_label.pixmap().isNull()

    vertical_bar = window._document_scroll_area.verticalScrollBar()
    vertical_bar.setValue(vertical_bar.maximum())

    assert first_label.sharp_region() is None
    assert first_label.pixmap().isNull()
    assert first_label.text() == "Loading page 1..."
    assert 0 not in window._region_page_indexes
    assert 0 not in window._sharp_regions
    assert window._page_labels[7].sharp_region() is not None
    assert 7 in window._region_page_indexes


def test_search_match_is_marked_at_its_place_in_a_region(
    monkeypatch,
    tmp_path: Path,
) -> None:
    window = _open_large_page_window(
        monkeypatch,
        tmp_path,
        _ImmediateThreadPool(),
    )
    window._find_action.trigger()
    window._search_input.setText("alpha")
    window._search_debounce_timer.stop()
    window._run_search()
    _app().processEvents()

    page_label = window._page_labels[0]
    sharp_rect = page_label.sharp_region()
    rectangles = window._search_rectangles_for_page(0)
    assert sharp_rect is not None
    assert rectangles
    x0, y0, x1, y1 = rectangles[0]
    center = QPoint(round((x0 + x1) / 2), round((y0 + y1) / 2))
    outside = QPoint(round(x0) - 12, round(y0) - 12)
    origin = sharp_rect.topLeft().toPoint()
    assert sharp_rect.toRect().contains(center)
    assert sharp_rect.toRect().contains(outside)

    plain_page = qimage_from_render(window._document.render_page(0))
    sharp_image = page_label._sharp_pixmap.toImage()
    base_image = page_label.pixmap().toImage()
    base_scale = base_image.width() / 1500

    assert sharp_image.pixelColor(center - origin) != plain_page.pixelColor(
        center,
    )
    assert sharp_image.pixelColor(outside - origin) == plain_page.pixelColor(
        outside,
    )
    # The mark on the blurry base sits over the same part of the page.
    marked = base_image.pixelColor(
        int(center.x() * base_scale),
        int(center.y() * base_scale),
    )
    assert marked.blue() < marked.red()


def test_dirty_large_page_is_rendered_whole_without_background_work(
    monkeypatch,
    tmp_path: Path,
) -> None:
    window = _open_large_page_window(
        monkeypatch,
        tmp_path,
        _ImmediateThreadPool(),
    )
    window._thread_pool = _FailingThreadPool()

    window._rotate_current_page()

    page_label = window._page_labels[0]
    assert 0 in window._rendered_page_indexes
    assert page_label.sharp_region() is None
    assert page_label.pixmap().size() == QSize(2500, 1500)
    assert not window._region_page_indexes


def test_failed_region_render_clears_the_region(
    monkeypatch,
    tmp_path: Path,
) -> None:
    window = _open_large_page_window(
        monkeypatch,
        tmp_path,
        _ImmediateThreadPool(),
    )
    page_label = window._page_labels[0]
    assert page_label.sharp_region() is not None

    def _failing_render(*_args, **_kwargs):
        msg = "damaged page"
        raise ValueError(msg)

    monkeypatch.setattr(
        "plain_open_pdf.gui.views.rendering.page_rendering.render_page_region",
        _failing_render,
    )
    vertical_bar = window._document_scroll_area.verticalScrollBar()
    vertical_bar.setValue(vertical_bar.value() + 600)

    assert page_label.sharp_region() is None
    assert 0 not in window._sharp_regions
    assert 0 not in window._pending_page_indexes


def test_small_page_is_rendered_whole_while_pages_are_laid_out(
    tmp_path: Path,
) -> None:
    _app()
    source_path = tmp_path / "small-pages.pdf"
    _create_sample_pdf(source_path)
    window = MainWindow()
    pool = _CollectingThreadPool()
    window._thread_pool = pool
    window._open_document(source_path)
    pool.tasks.clear()
    window._pending_page_indexes.clear()
    window._page_top_offsets = []
    window._page_bottom_offsets = []

    window._handle_document_scrolled(0)

    requests = _page_render_requests(pool)
    assert len(requests) == 1
    assert requests[0].region is None
    assert requests[0].is_base is False


def test_base_arriving_during_a_zoom_gesture_follows_the_page(
    monkeypatch,
    tmp_path: Path,
) -> None:
    app = _app()
    pool = _CollectingThreadPool()
    window = _open_large_page_window(monkeypatch, tmp_path, pool)
    page_label = window._page_labels[0]
    base_task = next(
        task
        for task in pool.tasks
        if hasattr(task, "_request") and task._request.is_base
    )
    anchor = QPointF(10.0, 10.0)

    window._apply_zoom_preview(1.5, anchor_position=anchor)
    assert page_label.pixmap().isNull()
    base_task.run()
    app.processEvents()
    assert not page_label.pixmap().isNull()
    assert _has_ink(page_label, QRect(80, 2960, 190, 55))

    window._apply_zoom_preview(2.0, anchor_position=anchor)

    assert window._document.state.zoom == 2.0
    assert page_label.size() == QSize(3010, 5010)
    assert _has_ink(page_label, QRect(110, 3950, 250, 70))
    assert not _has_ink(page_label, QRect(80, 2960, 190, 55))


def test_page_that_fails_to_render_keeps_its_message_while_scrolling(
    monkeypatch,
    tmp_path: Path,
) -> None:
    def _failing_render(*_args, **_kwargs):
        msg = "a page image of this size"
        raise ValueError(msg)

    # Only the sharp region fails, as it does for a page whose whole
    # image is over the engine's size limit; the small blurry page works.
    monkeypatch.setattr(
        "plain_open_pdf.gui.views.rendering.page_rendering.render_page_region",
        _failing_render,
    )
    pool = _RecordingThreadPool()
    window = _open_large_page_window(monkeypatch, tmp_path, pool)
    page_label = window._page_labels[0]
    vertical_bar = window._document_scroll_area.verticalScrollBar()
    request_count = len(pool.tasks)
    message = page_label.text()
    assert message.startswith("Failed to render page 1")
    assert page_label.pixmap().isNull()
    assert not any(r.is_base for r in _page_render_requests(pool))

    for _ in range(5):
        vertical_bar.setValue(vertical_bar.value() + 40)

        assert len(pool.tasks) == request_count
        assert page_label.text() == message
        assert page_label.pixmap().isNull()
        assert page_label.sharp_region() is None

    # A new zoom is a new chance: the page is asked for again.
    window._apply_zoom(1.25)
    _app().processEvents()
    assert len(_region_requests(pool)) > 0
    assert len(pool.tasks) > request_count


def test_blurry_page_arriving_after_a_failure_leaves_the_message(
    monkeypatch,
    tmp_path: Path,
) -> None:
    pool = _CollectingThreadPool()
    window = _open_large_page_window(monkeypatch, tmp_path, pool)
    page_label = window._page_labels[0]
    region_task = _pending_region_task(pool, window)
    base_task = next(
        task
        for task in pool.tasks
        if hasattr(task, "_request")
        and task._request.is_base
        and task._request.page_index == 0
    )

    def _failing_render(*_args, **_kwargs):
        msg = "a page image of this size"
        raise ValueError(msg)

    monkeypatch.setattr(
        "plain_open_pdf.gui.views.rendering.page_rendering.render_page_region",
        _failing_render,
    )
    region_task.run()
    base_task.run()
    _app().processEvents()

    assert page_label.text().startswith("Failed to render page 1")
    assert page_label.pixmap().isNull()


def test_page_mostly_covered_by_the_view_is_whole_before_it_scrolls_in(
    monkeypatch,
    tmp_path: Path,
) -> None:
    # With this share a view of the test window, plus its margins, covers
    # enough of a page to render it whole.
    monkeypatch.setattr(region_geometry, "REGION_MAX_SHARE", 0.1)
    pool = _CollectingThreadPool()
    window = _open_large_page_window(monkeypatch, tmp_path, pool)

    # Page 1 is still below the view. It gets the same whole-page render
    # as page 0, not a blurry stand-in.
    assert window._visible_label_range() == (0, 0)
    assert window._is_large_page(1)
    for page_index in (0, 1):
        (request,) = _page_render_requests(pool, page_index=page_index)
        assert request.region is None
        assert request.is_base is False


def test_large_page_is_not_rendered_whole_while_pages_are_laid_out(
    monkeypatch,
    tmp_path: Path,
) -> None:
    pool = _CollectingThreadPool()
    window = _open_large_page_window(monkeypatch, tmp_path, pool)
    pool.tasks.clear()
    window._pending_page_indexes.clear()
    window._pending_base_pages.clear()
    window._page_top_offsets = []
    window._page_bottom_offsets = []

    window._handle_document_scrolled(0)

    assert window._is_large_page(0)
    assert pool.tasks == []


def test_search_match_is_marked_at_its_place_in_a_scrolled_region(
    monkeypatch,
    tmp_path: Path,
) -> None:
    window = _open_large_page_window(
        monkeypatch,
        tmp_path,
        _ImmediateThreadPool(),
    )
    plain_page = qimage_from_render(window._document.render_page(0))
    _search_open_document(window, "omega")
    window._document_scroll_area.horizontalScrollBar().setValue(600)
    window._document_scroll_area.verticalScrollBar().setValue(1700)
    _app().processEvents()

    page_label = window._page_labels[0]
    sharp_rect = page_label.sharp_region()
    (rectangle,) = window._search_rectangles_for_page(0)
    assert sharp_rect is not None
    x0, y0, x1, y1 = rectangle
    center = QPoint(round((x0 + x1) / 2), round((y0 + y1) / 2))
    outside = QPoint(round(x0) - 12, round(y0) - 12)
    origin = sharp_rect.topLeft().toPoint()
    # The region starts well inside the page in both directions.
    assert origin.x() >= 64
    assert origin.y() >= 64
    assert sharp_rect.toRect().contains(center)
    assert sharp_rect.toRect().contains(outside)

    sharp_image = page_label._sharp_pixmap.toImage()
    marked = sharp_image.pixelColor(center - origin)
    assert marked != plain_page.pixelColor(center)
    assert marked.blue() < marked.red()
    assert sharp_image.pixelColor(outside - origin) == plain_page.pixelColor(
        outside,
    )


def test_region_landing_during_a_zoom_gesture_keeps_its_own_zoom(
    monkeypatch,
    tmp_path: Path,
) -> None:
    app = _app()
    window = _open_large_page_window(
        monkeypatch,
        tmp_path,
        _ImmediateThreadPool(),
    )
    plain_page = qimage_from_render(window._document.render_page(0))
    _search_open_document(window, "gamma")
    # From here on renders wait until the test runs them. Scrolling to
    # the match asks for a region that starts far down the page.
    pool = _CollectingThreadPool()
    window._thread_pool = pool
    window._document_scroll_area.verticalScrollBar().setValue(1900)
    region_task = _pending_region_task(pool, window)
    page_label = window._page_labels[0]
    assert region_task._request.region[1] >= 64

    window._apply_zoom_preview(1.5, anchor_position=QPointF(10.0, 10.0))
    # Keep the gesture active even when the old render takes longer than
    # the settle interval. There may be no region at the new zoom yet.
    window._zoom_settle_timer.stop()
    previous_coverage = window._sharp_regions.get(0)
    region_task.run()
    app.processEvents()

    # The region is placed at the zoom it was rendered for and stretched
    # by the label; it does not count as covering the view at the new
    # zoom.
    assert window._document.state.zoom == 1.5
    assert page_label._sharp_zoom == 1.0
    assert page_label._page_zoom == 1.5
    # The window does not know the page image's exact size, so a request
    # may reach one pixel past the page; the engine cuts it to the page,
    # which is 1500 x 2500 pixels at the zoom the region was rendered for.
    assert page_label.sharp_region().toRect() == QRect(
        *region_task._request.region,
    ).intersected(QRect(0, 0, 1500, 2500))
    assert window._zoom_preview_gesture is not None
    coverage = window._sharp_regions.get(0)
    assert coverage == previous_coverage
    assert coverage is None or not coverage.contains(
        QRect(*region_task._request.region),
    )

    # The search mark sits on the matched text inside the region image.
    (rectangle,) = window._search_rectangles_for_page(0)
    x0, y0, x1, y1 = rectangle
    center = QPoint(round((x0 + x1) / 2), round((y0 + y1) / 2))
    scaled_center = QPoint(round(center.x() * 1.5), round(center.y() * 1.5))
    origin = page_label.sharp_region().topLeft().toPoint()
    sharp_image = page_label._sharp_pixmap.toImage()
    marked = sharp_image.pixelColor(center - origin)
    assert marked != plain_page.pixelColor(center)
    assert marked.blue() < marked.red()
    assert sharp_image.pixelColor(
        scaled_center - origin,
    ) == plain_page.pixelColor(scaled_center)


def test_zooming_in_by_gesture_replaces_the_coarse_page_image(
    monkeypatch,
    tmp_path: Path,
) -> None:
    app = _app()
    pool = _RecordingThreadPool()
    window = _open_large_page_window(monkeypatch, tmp_path, pool)
    page_label = window._page_labels[0]
    anchor = QPointF(10.0, 10.0)

    # At this size the page is rendered whole, with few pixels.
    window._apply_zoom_preview(0.4, anchor_position=anchor)
    window._settle_zoom_preview()
    app.processEvents()
    assert 0 in window._rendered_page_indexes
    assert page_label.pixmap().size() == QSize(600, 1000)
    request_count = len(_page_render_requests(pool))

    window._apply_zoom_preview(2.0, anchor_position=anchor)
    window._settle_zoom_preview()
    app.processEvents()

    # The page is shown in part now. The small image from before would
    # be far coarser than the blurry page a freshly opened page gets.
    new_requests = _page_render_requests(pool)[request_count:]
    assert 0 not in window._rendered_page_indexes
    assert page_label.sharp_region() is not None
    assert sum(request.is_base for request in new_requests) == 1
    base_pixmap = page_label.pixmap()
    assert base_pixmap.width() * base_pixmap.height() > 1_300_000
    assert _has_ink(page_label, QRect(110, 3950, 250, 70))

    # Scrolling on does not ask for the blurry page again.
    vertical_bar = window._document_scroll_area.verticalScrollBar()
    vertical_bar.setValue(vertical_bar.value() + 900)
    later_requests = _page_render_requests(pool)[request_count:]
    assert sum(request.is_base for request in later_requests) == 1


def test_zoom_gesture_renders_nothing_when_shrinking_pages_move_the_view(
    monkeypatch,
    tmp_path: Path,
) -> None:
    app = _app()
    pool = _RecordingThreadPool()
    window = _open_large_page_window(monkeypatch, tmp_path, pool)
    scroll_area = window._document_scroll_area
    scroll_area.verticalScrollBar().setValue(
        scroll_area.verticalScrollBar().maximum(),
    )
    scroll_area.horizontalScrollBar().setValue(
        scroll_area.horizontalScrollBar().maximum(),
    )
    app.processEvents()
    request_count = len(pool.tasks)
    rendered_before = set(window._rendered_page_indexes)
    anchor = QPointF(10.0, 10.0)

    # Each step shrinks the pages, which pulls the scroll bars back. The
    # last step is small enough for whole-page rendering.
    for zoom in (0.9, 0.6, 0.5):
        window._apply_zoom_preview(zoom, anchor_position=anchor)

        assert len(pool.tasks) == request_count
        assert window._rendered_page_indexes == rendered_before

    window._settle_zoom_preview()
    app.processEvents()

    new_requests = [task._request for task in pool.tasks[request_count:]]
    assert new_requests
    assert all(request.zoom == 0.5 for request in new_requests)


@pytest.mark.parametrize(
    ("points", "zoom", "ratio"),
    [
        (1500.0, 1.0, 1.0),
        (612.0, 4.0, 1.75),
        (595.3, 2.6, 1.75),
        (841.89, 3.17, 1.5),
        (100.2, 1.37, 1.25),
        (100.9, 1.0, 2.0),
    ],
)
@pytest.mark.parametrize("is_whole_page_size", [False, True])
def test_only_regions_starting_on_the_page_image_are_asked_for(
    points: float,
    zoom: float,
    ratio: float,
    *,
    is_whole_page_size: bool,
) -> None:
    _app()
    # What the engine makes of the page: its sides rounded up.
    image_width = math.ceil(points * zoom * ratio)
    image_height = math.ceil(points * 1.5 * zoom * ratio)
    # A label is sized from the page before its render, and again from
    # the whole-page image once that arrives.
    if is_whole_page_size:
        content = QSize(round(image_width / ratio), round(image_height / ratio))
    else:
        content = QSize(
            *display_size_for_page_size((points, points * 1.5), zoom=zoom),
        )
    page_label = PageSurfaceLabel()
    page_label.setFixedSize(
        content.width() + PAGE_CONTENT_CHROME,
        content.height() + PAGE_CONTENT_CHROME,
    )
    planned = region_queue._calc_page_pixel_size(page_label, ratio)
    assert planned.width() >= image_width
    assert planned.height() >= image_height

    def _is_asked_for(left: int, top: int) -> bool:
        return region_queue._is_region_on_page(
            QRect(left, top, 64, 64),
            page_label,
            ratio,
        )

    lefts = [x for x in range(planned.width() + 1) if _is_asked_for(x, 0)]
    tops = [y for y in range(planned.height() + 1) if _is_asked_for(0, y)]

    # Every start that is asked for lies on the image the engine makes,
    # and only the last few pixels of the page are given up for that.
    slack = math.ceil(2 * ratio) + 3
    assert lefts == list(range(len(lefts)))
    assert tops == list(range(len(tops)))
    assert image_width - slack <= lefts[-1] < image_width
    assert image_height - slack <= tops[-1] < image_height
    assert not _is_asked_for(lefts[-1], tops[-1] + 1)
    assert not region_queue._is_region_on_page(QRect(), page_label, ratio)
