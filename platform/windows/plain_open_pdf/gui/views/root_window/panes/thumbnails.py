"""Thumbnail navigation behavior for the PySide6 PDF window."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Protocol

from PySide6.QtCore import QPoint, QRect, QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QListView,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QStyle,
)

from plain_open_pdf.adapters.document.engine.qt import pixmap_from_render
from plain_open_pdf.adapters.document.errors import PDF_IO_ERRORS
from plain_open_pdf.gui.views.rendering.thumbnail_rendering import (
    ThumbnailRenderTask,
)

if TYPE_CHECKING:
    from pathlib import Path

    from PySide6.QtCore import QThreadPool
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QListWidget, QScrollBar, QSlider

    from plain_open_pdf.application.document.session import PdfDocument
    from plain_open_pdf.gui.models.window_state import (
        RenderGenerations,
        SyncGuards,
    )

logger = logging.getLogger(__name__)

# Single source of truth for thumbnail sizing: the base on-screen icon box.
# The cell, pane width, and render resolution are all derived from it so
# the navigation pane cannot reserve space the thumbnails never use.
# Side previews fit the width and bottom previews fit the height. The
# slider changes only the distance between successive previews.
_THUMBNAIL_ICON_SIZE = QSize(140, 180)
# Render at 2x the icon box so thumbnails stay crisp on HiDPI displays.
_THUMBNAIL_RENDER_SCALE = 2


def _along_strip(view: QListView, size: QSize) -> int:
    """Measure a cell or viewport along the scrolling direction."""
    if view.flow() == QListView.Flow.LeftToRight:
        return size.width()
    return size.height()


def _strip_scrollbar(view: QListView) -> QScrollBar:
    """Track scrolling along the active strip axis."""
    if view.flow() == QListView.Flow.LeftToRight:
        return view.horizontalScrollBar()
    return view.verticalScrollBar()


def _show_current_preview(view: QListWidget) -> None:
    """Wait for the final dock geometry before scrolling to the selection."""
    current = view.currentItem()
    if view.isVisible() and current is not None:
        view.scrollToItem(current)


class _ThumbnailNavigationHost(Protocol):
    """Describe the main-window API required by ThumbnailNavigationMixin."""

    _sync: SyncGuards
    _generations: RenderGenerations
    _document: PdfDocument
    _thumbnail_list: QListWidget
    _thumbnail_spacing: QSlider
    _thumbnail_rendered_pages: set[int]
    _thumbnail_pending_pages: set[int]
    _thumbnail_rerender_timer: QTimer
    _thread_pool: QThreadPool

    def _next_generation_token(self) -> int: ...
    def _clear_search_results(self) -> None: ...
    def _populate_bookmarks(self) -> None: ...
    def _refresh_document_view(self, *, scroll_to_page: bool) -> None: ...
    def _show_error(self, message: str) -> None: ...
    def _sync_current_page_ui(self, *, scroll_to_page: bool) -> None: ...
    def _rotate_current_page(self) -> None: ...
    def _delete_thumbnail_page(
        self,
        page_index: int,
    ) -> None: ...

    def _handle_thumbnail_render_failed(
        self,
        generation: int,
        page_index: int,
        _error_message: str,
    ) -> None: ...

    def _handle_thumbnail_rendered(
        self,
        generation: int,
        page_index: int,
        image: QImage,
    ) -> None: ...

    def _populate_thumbnails(self) -> None: ...

    def _persist_pane_visibility_settings(self) -> None: ...

    def _queue_thumbnail_render(
        self,
        page_index: int,
        *,
        source_path: Path,
    ) -> None: ...

    def _refresh_visible_thumbnails(self) -> None: ...

    def _render_dirty_thumbnail(
        self,
        page_index: int,
    ) -> None: ...

    def _rotate_thumbnail_page(
        self,
        page_index: int,
    ) -> None: ...

    def _thumbnail_cell_padding(self) -> QSize: ...

    def _thumbnail_item_size(self) -> QSize: ...

    @staticmethod
    def _thumbnail_item_text(_page_index: int) -> str: ...

    def _thumbnail_page_aspect(self) -> float: ...

    def _thumbnail_render_max_dimension(self) -> int: ...

    def _update_thumbnail_grid_size(
        self,
        previous_size: QSize | None = None,
    ) -> None: ...

    def _visible_thumbnail_range(
        self,
    ) -> tuple[int, int] | None: ...


class ThumbnailNavigationMixin:
    """Populate and react to the thumbnail navigation pane."""

    def _handle_thumbnail_selected(
        self: _ThumbnailNavigationHost,
        page_index: int,
    ) -> None:
        if self._sync.thumbnail_list or page_index < 0:
            return

        if not self._document.has_document():
            return

        self._document.go_to_page(page_index)
        self._sync_current_page_ui(scroll_to_page=True)

    def _show_thumbnail_context_menu(
        self: _ThumbnailNavigationHost,
        position: QPoint,
    ) -> None:
        if not self._document.has_document():
            return

        item = self._thumbnail_list.itemAt(position)
        if item is None:
            return

        page_index = self._thumbnail_list.row(item)
        if page_index < 0:
            return

        menu = QMenu(self._thumbnail_list)
        rotate_action = menu.addAction("Rotate Right")
        delete_action = menu.addAction("Delete Page")
        delete_action.setEnabled(self._document.state.page_count > 1)
        selected_action = menu.exec(
            self._thumbnail_list.viewport().mapToGlobal(position),
        )
        if selected_action is rotate_action:
            self._rotate_thumbnail_page(page_index)
        elif selected_action is delete_action:
            self._delete_thumbnail_page(page_index)

    def _rotate_thumbnail_page(
        self: _ThumbnailNavigationHost,
        page_index: int,
    ) -> None:
        """Rotate the page represented by one thumbnail."""
        if not 0 <= page_index < self._document.state.page_count:
            return

        self._document.go_to_page(page_index)
        self._rotate_current_page()

    def _delete_thumbnail_page(
        self: _ThumbnailNavigationHost,
        page_index: int,
    ) -> None:
        if not self._document.has_document():
            return

        page_count = self._document.state.page_count
        if page_count <= 1 or not 0 <= page_index < page_count:
            return

        confirmation = QMessageBox.question(
            self._thumbnail_list,
            "Delete Page",
            f"Delete page {page_index + 1}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirmation != QMessageBox.StandardButton.Yes:
            return

        try:
            self._document.delete_page(page_index)
        except PDF_IO_ERRORS as error:
            self._show_error(f"Failed to delete page:\n{error}")
            return

        self._clear_search_results()
        self._populate_bookmarks()
        self._populate_thumbnails()
        self._refresh_document_view(scroll_to_page=True)

    def _populate_thumbnails(self: _ThumbnailNavigationHost) -> None:
        self._generations.thumbnail = self._next_generation_token()
        # Removing the selected row can emit a valid neighboring row.
        # Rebuilding the list must never navigate the document.
        with QSignalBlocker(self._thumbnail_list):
            self._thumbnail_list.clear()
        self._thumbnail_rendered_pages.clear()
        self._thumbnail_pending_pages.clear()
        if not self._document.has_document():
            return

        if self._document.source_path is None:
            return

        size_hint = self._thumbnail_item_size()
        for page_index in range(self._document.state.page_count):
            item = QListWidgetItem(
                QIcon(),
                self._thumbnail_item_text(page_index),
            )
            item.setSizeHint(size_hint)
            self._thumbnail_list.addItem(item)

        self._update_thumbnail_grid_size()
        self._refresh_visible_thumbnails()

    def _trim_tab_thumbnails(self: _ThumbnailNavigationHost) -> None:
        """Keep only the visible thumbnails and their margin on a hidden tab."""
        rows = self._visible_thumbnail_range()
        if rows is None:
            return

        first, last = rows
        for row in self._thumbnail_rendered_pages.copy():
            if first <= row <= last:
                continue
            item = self._thumbnail_list.item(row)
            if item is not None:
                item.setIcon(QIcon())
            self._thumbnail_rendered_pages.discard(row)

    def _handle_thumbnail_list_scrolled(
        self: _ThumbnailNavigationHost,
        _value: int,
    ) -> None:
        self._refresh_visible_thumbnails()

    def _refresh_visible_thumbnails(self: _ThumbnailNavigationHost) -> None:
        if not self._document.has_document():
            return

        source_path = self._document.source_path
        if source_path is None:
            return

        visible_range = self._visible_thumbnail_range()
        if visible_range is None:
            return

        first_row, last_row = visible_range
        for page_index in range(first_row, last_row + 1):
            self._queue_thumbnail_render(page_index, source_path=source_path)

    def _visible_thumbnail_range(
        self: _ThumbnailNavigationHost,
    ) -> tuple[int, int] | None:
        count = self._thumbnail_list.count()
        if count == 0:
            return None

        # Either viewport edge can fall in a gap where indexAt finds no
        # item. Use the cell stride to avoid loading the whole book.
        view = self._thumbnail_list
        stride = _along_strip(view, view.gridSize())
        if stride <= 0:
            return None
        start = _strip_scrollbar(view).value()
        end = start + max(_along_strip(view, view.viewport().size()) - 1, 0)
        first_row = start // stride
        last_row = end // stride

        preload_margin = 3
        first_row = max(first_row - preload_margin, 0)
        last_row = min(last_row + preload_margin, count - 1)
        return first_row, last_row

    def _queue_thumbnail_render(
        self: _ThumbnailNavigationHost,
        page_index: int,
        *,
        source_path: Path,
    ) -> None:
        if page_index in self._thumbnail_rendered_pages:
            return
        if page_index in self._thumbnail_pending_pages:
            return

        if self._document.is_dirty():
            self._render_dirty_thumbnail(page_index)
            return

        self._thumbnail_pending_pages.add(page_index)
        task = ThumbnailRenderTask(
            source_path=source_path,
            render_revision=self._document.render_revision,
            page_index=page_index,
            max_dimension=self._thumbnail_render_max_dimension(),
            generation=self._generations.thumbnail,
        )
        task.signals.rendered.connect(self._handle_thumbnail_rendered)
        task.signals.failed.connect(self._handle_thumbnail_render_failed)
        self._thread_pool.start(task)

    def _handle_thumbnail_rendered(
        self: _ThumbnailNavigationHost,
        generation: int,
        page_index: int,
        image: QImage,
    ) -> None:
        if generation != self._generations.thumbnail:
            return

        self._thumbnail_pending_pages.discard(page_index)
        item = self._thumbnail_list.item(page_index)
        if item is None:
            return

        item.setIcon(QIcon(QPixmap.fromImage(image)))
        self._thumbnail_rendered_pages.add(page_index)

    def _handle_thumbnail_render_failed(
        self: _ThumbnailNavigationHost,
        generation: int,
        page_index: int,
        _error_message: str,
    ) -> None:
        if generation != self._generations.thumbnail:
            return

        self._thumbnail_pending_pages.discard(page_index)
        item = self._thumbnail_list.item(page_index)
        if item is None:
            return

        item.setText(f"Page {page_index + 1}")
        self._thumbnail_rendered_pages.add(page_index)

    def _render_dirty_thumbnail(
        self: _ThumbnailNavigationHost,
        page_index: int,
    ) -> None:
        item = self._thumbnail_list.item(page_index)
        if item is None:
            return

        try:
            thumbnail = pixmap_from_render(
                self._document.render_thumbnail(
                    page_index,
                    max_dimension=self._thumbnail_render_max_dimension(),
                ),
            )
        except PDF_IO_ERRORS:
            logger.exception(
                "Failed to render dirty thumbnail for page %d",
                page_index + 1,
            )
            item.setText(f"Page {page_index + 1}")
            self._thumbnail_rendered_pages.add(page_index)
            return

        item.setIcon(QIcon(thumbnail))
        self._thumbnail_rendered_pages.add(page_index)

    @staticmethod
    def _thumbnail_item_text(_page_index: int) -> str:
        return ""

    @staticmethod
    def _thumbnail_icon_size() -> QSize:
        return QSize(_THUMBNAIL_ICON_SIZE)

    def _orient_thumbnails(
        self: _ThumbnailNavigationHost,
        area: Qt.DockWidgetArea,
    ) -> None:
        """Scroll across the bottom or down either side of the document."""
        view = self._thumbnail_list
        horizontal = area == Qt.DockWidgetArea.BottomDockWidgetArea
        if horizontal == (view.flow() == QListView.Flow.LeftToRight):
            return
        on = Qt.ScrollBarPolicy.ScrollBarAlwaysOn
        off = Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        flow = QListView.Flow
        view.setFlow(flow.LeftToRight if horizontal else flow.TopToBottom)
        view.setHorizontalScrollBarPolicy(on if horizontal else off)
        view.setVerticalScrollBarPolicy(off if horizontal else on)
        self._update_thumbnail_grid_size()
        QTimer.singleShot(0, view, lambda: _show_current_preview(view))
        self._refresh_visible_thumbnails()

    def _thumbnail_cell_padding(self: _ThumbnailNavigationHost) -> QSize:
        """Keep focus margins on both axes and add spacing along the strip."""
        style = self._thumbnail_list.style()
        focus_margin = style.pixelMetric(
            QStyle.PixelMetric.PM_FocusFrameHMargin,
            None,
            self._thumbnail_list,
        )
        margin = 2 * (focus_margin + 1)
        spacing = margin + self._thumbnail_spacing.value()
        if self._thumbnail_list.flow() == QListView.Flow.LeftToRight:
            return QSize(spacing, margin)
        return QSize(margin, spacing)

    def _change_thumbnail_spacing(self: _ThumbnailNavigationHost) -> None:
        """Keep the same previews in view as the gap changes."""
        view = self._thumbnail_list
        scroll = _strip_scrollbar(view)
        old_stride = _along_strip(view, view.gridSize())
        start = scroll.value()
        center = _along_strip(view, view.viewport().size()) // 2
        self._update_thumbnail_grid_size()
        if view.count():
            view.doItemsLayout()
            if old_stride > 0 and start > 0:
                scale = _along_strip(view, view.gridSize()) / old_stride
                scroll.setValue(round((start + center) * scale) - center)
            self._refresh_visible_thumbnails()
        if not self._thumbnail_spacing.isSliderDown():
            self._persist_pane_visibility_settings()

    def _thumbnail_item_size(self: _ThumbnailNavigationHost) -> QSize:
        """Keep the gap outside the thumbnail's hit area and highlight."""
        padding = self._thumbnail_cell_padding()
        margin = min(padding.width(), padding.height())
        return self._thumbnail_list.iconSize() + QSize(margin, margin)

    def _thumbnail_render_max_dimension(self: _ThumbnailNavigationHost) -> int:
        icon_size = self._thumbnail_list.iconSize()
        if icon_size.isEmpty():
            icon_size = _THUMBNAIL_ICON_SIZE
        return _THUMBNAIL_RENDER_SCALE * max(
            icon_size.width(),
            icon_size.height(),
        )

    def _thumbnail_page_aspect(self: _ThumbnailNavigationHost) -> float:
        """Return the first page's height-to-width ratio.

        - clamped to sane bounds
        - so unusual page shapes cannot produce extreme cells.
        """
        base_aspect = (
            _THUMBNAIL_ICON_SIZE.height() / _THUMBNAIL_ICON_SIZE.width()
        )
        if (
            not self._document.has_document()
            or self._document.state.page_count == 0
        ):
            return base_aspect

        try:
            width, height = self._document.page_display_size(0)
        except PDF_IO_ERRORS:
            return base_aspect
        if width <= 0 or height <= 0:
            return base_aspect
        return min(max(height / width, 0.5), 2.5)

    def _update_thumbnail_grid_size(
        self: _ThumbnailNavigationHost,
        previous_size: QSize | None = None,
    ) -> None:
        """Fit previews to the width of a side or height of a bottom pane."""
        view = self._thumbnail_list
        # A resize can clip the selected preview before the new cells exist.
        # Do not pull readers back if they were browsing a different page.
        current = view.currentItem()
        if (
            previous_size is not None
            and current is not None
            and QRect(QPoint(), previous_size).intersects(
                view.visualItemRect(current),
            )
        ):
            QTimer.singleShot(0, view, lambda: _show_current_preview(view))
        padding = self._thumbnail_cell_padding()
        if not view.isVisible():
            # Pre-layout geometry is meaningless; keep the base cell size
            # until the pane is shown and reports its real width.
            icon_size = QSize(_THUMBNAIL_ICON_SIZE)
        elif view.flow() == QListView.Flow.LeftToRight:
            height = max(1, view.viewport().height() - padding.height())
            width = round(height / self._thumbnail_page_aspect())
            icon_size = QSize(max(1, width), height)
        else:
            viewport_width = view.viewport().width()
            icon_width = max(
                viewport_width - padding.width(),
                _THUMBNAIL_ICON_SIZE.width(),
            )
            icon_size = QSize(
                icon_width,
                round(icon_width * self._thumbnail_page_aspect()),
            )
        grid_size = icon_size + padding
        icon_changed = icon_size != view.iconSize()
        if not icon_changed and grid_size == view.gridSize():
            return

        view.setGridSize(grid_size)
        if not icon_changed:
            # Moving the slider only changes the gap between existing items.
            return

        view.setIconSize(icon_size)
        size_hint = self._thumbnail_item_size()
        for row in range(view.count()):
            item = view.item(row)
            if item is not None:
                item.setSizeHint(size_hint)
        if self._thumbnail_rendered_pages:
            # Existing icons were rendered for the old size; re-render at
            # the new resolution once resize activity settles.
            self._thumbnail_rerender_timer.start()

    def _rerender_thumbnails(self: _ThumbnailNavigationHost) -> None:
        """Discard rendered thumbnails and re-render at the current size."""
        self._generations.thumbnail = self._next_generation_token()
        self._thumbnail_rendered_pages.clear()
        self._thumbnail_pending_pages.clear()
        self._refresh_visible_thumbnails()
