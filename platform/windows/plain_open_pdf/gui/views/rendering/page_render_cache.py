"""Visible-page render queue and cache behavior."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Protocol

from PySide6.QtGui import QImage, QPixmap

from plain_open_pdf.adapters.document.engine.qt import qimage_from_render
from plain_open_pdf.adapters.document.errors import PDF_IO_ERRORS
from plain_open_pdf.gui.views.rendering.page_metrics import PAGE_CONTENT_CHROME
from plain_open_pdf.gui.views.rendering.page_rendering import (
    PageRenderRequest,
    PageRenderTask,
)
from plain_open_pdf.gui.views.rendering.page_surface import PageSurfaceLabel

if TYPE_CHECKING:
    from threading import Lock

    from PySide6.QtCore import QPointF, QRect, QThreadPool
    from PySide6.QtWidgets import QLabel

    from plain_open_pdf.application.document.session import PdfDocument
    from plain_open_pdf.domains.document.models import Rectangle
    from plain_open_pdf.gui.models.window_state import RenderGenerations
    from plain_open_pdf.gui.views.rendering.regions.geometry import RegionPlan
    from plain_open_pdf.gui.views.rendering.zoom.preview import (
        ZoomPreviewGesture,
    )

logger = logging.getLogger(__name__)


class _PageRenderCacheHost(Protocol):
    """Describe the main-window API required by PageRenderCacheMixin."""

    _document: PdfDocument
    _page_labels: list[QLabel]
    _visible_page_indexes: list[int]
    _rendered_page_indexes: set[int]
    _pending_page_indexes: dict[int, int]
    _desired_page_indexes: set[int]
    _generations: RenderGenerations
    _render_request_counter: int
    _render_request_lock: Lock
    _render_scope_generation: int
    _render_scope_page_indexes: frozenset[int]
    _thread_pool: QThreadPool
    _sharp_regions: dict[int, QRect]
    _pending_page_regions: dict[int, tuple[int, QRect, bool]]
    _pending_base_pages: dict[int, int]
    _region_page_indexes: set[int]
    _failed_page_indexes: set[int]
    _zoom_preview_gesture: ZoomPreviewGesture | None

    def _visible_label_range(self) -> tuple[int, int]: ...
    def _geometry_cache_is_ready(self) -> bool: ...
    def _label_index_for_page(
        self,
        page_index: int | None,
    ) -> int | None: ...
    def _update_current_page_highlight(self) -> None: ...
    def _render_device_pixel_ratio(self) -> float: ...
    def _highlight_search_matches(
        self,
        *,
        pixmap: QPixmap,
        rectangles: tuple[Rectangle, ...],
        origin: QPointF | None = None,
        zoom: float | None = None,
    ) -> QPixmap: ...
    def _calc_page_plan(self, page_index: int) -> RegionPlan | None: ...
    def _is_large_page(self, page_index: int) -> bool: ...
    def _queue_region_render(
        self,
        page_index: int,
        plan: RegionPlan,
    ) -> None: ...
    def _update_page_preview(self, page_index: int, image: QImage) -> None: ...
    def _clear_page_region(self, page_index: int) -> None: ...
    def _ensure_page_links_loaded(self, page_index: int) -> None: ...
    def _search_rectangles_for_page(
        self,
        page_index: int,
    ) -> tuple[Rectangle, ...]: ...
    def _ensure_page_words_loaded(self, page_index: int) -> None: ...
    def _evict_far_off_pages(self) -> None: ...

    def _handle_page_render_cancelled(
        self,
        _generation: int,
        page_index: int,
        request_token: int,
    ) -> None: ...

    def _handle_page_render_failed(
        self,
        generation: int,
        page_index: int,
        request_token: int | None,
        error_message: str,
    ) -> None: ...

    def _handle_page_rendered(
        self,
        generation: int,
        page_index: int,
        request_token: int | None,
        image: QImage,
    ) -> None: ...

    def _is_page_render_pending(
        self,
        page_index: int,
    ) -> bool: ...

    def _is_render_request_current(
        self,
        generation: int,
        page_index: int,
        request_token: int,
    ) -> bool: ...

    @staticmethod
    def _page_placeholder_text(page_index: int) -> str: ...

    def _pages_to_keep_cached(self) -> tuple[int, ...]: ...

    def _pages_to_render(self) -> tuple[int, ...]: ...

    def _pages_near_viewport(self, margin: int) -> tuple[int, ...]: ...

    def _queue_page_render(self, page_index: int) -> None: ...

    def _register_pending_page_render(
        self,
        page_index: int,
    ) -> int: ...

    def _render_dirty_page(self, page_index: int) -> None: ...

    def _retire_pending_page_render(
        self,
        page_index: int,
        request_token: int | None,
    ) -> None: ...

    def _sync_render_request_scope(self) -> None: ...

    def _cancel_pending_renders(self) -> None: ...


class PageRenderCacheMixin:
    """Manage visible page render requests and cached page pixmaps."""

    def _refresh_visible_pages(self: _PageRenderCacheHost) -> None:
        page_indexes_to_render = set(self._pages_to_render())
        self._desired_page_indexes = page_indexes_to_render
        self._sync_render_request_scope()
        self._evict_far_off_pages()

        for page_index in sorted(page_indexes_to_render):
            self._queue_page_render(page_index)

    def _pages_near_viewport(
        self: _PageRenderCacheHost,
        margin: int,
    ) -> tuple[int, ...]:
        """Expand visible labels by a margin and map them to document pages."""
        if not self._page_labels:
            return ()

        first_visible, last_visible = self._visible_label_range()
        first_label = max(first_visible - margin, 0)
        last_label = min(last_visible + margin, len(self._page_labels) - 1)
        return tuple(
            self._visible_page_indexes[label_index]
            for label_index in range(first_label, last_label + 1)
        )

    def _pages_to_render(self: _PageRenderCacheHost) -> tuple[int, ...]:
        """Render visible pages plus one neighboring label on each side."""
        return self._pages_near_viewport(1)

    def _render_page_label(self: _PageRenderCacheHost, page_index: int) -> None:
        if page_index in self._rendered_page_indexes:
            return

        self._queue_page_render(page_index)

    def _queue_page_render(self: _PageRenderCacheHost, page_index: int) -> None:
        """Start the render a page still needs, if any.

        - A large page of a saved document gets only its visible part
          rendered; every other page is rendered whole.
        - A document with unsaved changes renders whole pages right away,
          from the open document instead of the file.
        - A large page gets nothing while the pages are being laid out:
          where the view is on it is unknown then, and it must not be
          rendered whole by mistake. A refresh follows the layout.
        """
        if page_index in self._rendered_page_indexes:
            return

        if not self._document.is_dirty():
            plan = self._calc_page_plan(page_index)
            if plan is not None:
                self._queue_region_render(page_index, plan)
                return

            if not self._geometry_cache_is_ready() and self._is_large_page(
                page_index,
            ):
                return

        if self._is_page_render_pending(page_index):
            return

        if self._document.is_dirty():
            self._render_dirty_page(page_index)
            return

        source_path = self._document.source_path
        if source_path is None:
            return

        request_token = self._register_pending_page_render(page_index)
        task = PageRenderTask(
            request=PageRenderRequest(
                source_path=source_path,
                render_revision=self._document.render_revision,
                page_index=page_index,
                zoom=self._document.state.zoom,
                device_pixel_ratio=self._render_device_pixel_ratio(),
                generation=self._generations.render,
                request_token=request_token,
                is_still_current=self._is_render_request_current,
            ),
        )
        task.signals.rendered.connect(self._handle_page_rendered)
        task.signals.failed.connect(self._handle_page_render_failed)
        task.signals.cancelled.connect(self._handle_page_render_cancelled)
        self._thread_pool.start(task)

    def _sync_render_request_scope(self: _PageRenderCacheHost) -> None:
        with self._render_request_lock:
            self._render_scope_generation = self._generations.render
            self._render_scope_page_indexes = frozenset(
                self._desired_page_indexes,
            )

    def _reset_render_request_scope(self: _PageRenderCacheHost) -> None:
        """Retire unfinished work and invalidate the old layout's regions."""
        self._cancel_pending_renders()
        self._sharp_regions.clear()

    def _cancel_pending_renders(self: _PageRenderCacheHost) -> None:
        """Cancel requests while preserving regions painted on a hidden tab."""
        with self._render_request_lock:
            self._render_scope_generation = self._generations.render
            self._render_scope_page_indexes = frozenset()
            self._pending_page_indexes.clear()
            self._pending_page_regions.clear()
            self._pending_base_pages.clear()
            self._failed_page_indexes.clear()

    def _is_page_render_pending(
        self: _PageRenderCacheHost,
        page_index: int,
    ) -> bool:
        with self._render_request_lock:
            return page_index in self._pending_page_indexes

    def _register_pending_page_render(
        self: _PageRenderCacheHost,
        page_index: int,
    ) -> int:
        with self._render_request_lock:
            self._render_request_counter += 1
            request_token = self._render_request_counter
            self._pending_page_indexes[page_index] = request_token
            return request_token

    def _is_render_request_current(
        self: _PageRenderCacheHost,
        generation: int,
        page_index: int,
        request_token: int,
    ) -> bool:
        with self._render_request_lock:
            return (
                generation == self._render_scope_generation
                and page_index in self._render_scope_page_indexes
                and self._pending_page_indexes.get(page_index) == request_token
            )

    def _retire_pending_page_render(
        self: _PageRenderCacheHost,
        page_index: int,
        request_token: int | None,
    ) -> None:
        if request_token is None:
            return

        with self._render_request_lock:
            if self._pending_page_indexes.get(page_index) != request_token:
                return
            del self._pending_page_indexes[page_index]

    def _handle_page_rendered(
        self: _PageRenderCacheHost,
        generation: int,
        page_index: int,
        request_token: int | None,
        image: QImage,
    ) -> None:
        self._retire_pending_page_render(page_index, request_token)
        if generation != self._generations.render:
            return

        if page_index not in self._desired_page_indexes:
            return

        # A whole page requested before the next wheel burst can finish
        # during it. Resizing even an offscreen page to that old image
        # height would move every page below it away from the cursor.
        if self._zoom_preview_gesture is not None:
            self._update_page_preview(page_index, image)
            return

        page_pixmap = QPixmap.fromImage(image)
        highlighted_pixmap = self._highlight_search_matches(
            pixmap=page_pixmap,
            rectangles=self._search_rectangles_for_page(page_index),
        )

        label_index = self._label_index_for_page(page_index)
        if label_index is None:
            return

        page_label = self._page_labels[label_index]
        page_label.setPixmap(highlighted_pixmap)
        page_label.setText("")
        # The whole page is sharp now, so a region from an earlier, larger
        # zoom must not stay painted over it.
        self._clear_page_region(page_index)
        logical_size = highlighted_pixmap.deviceIndependentSize()
        page_label.setFixedSize(
            round(logical_size.width()) + PAGE_CONTENT_CHROME,
            round(logical_size.height()) + PAGE_CONTENT_CHROME,
        )
        self._rendered_page_indexes.add(page_index)
        self._failed_page_indexes.discard(page_index)
        self._ensure_page_links_loaded(page_index)
        self._ensure_page_words_loaded(page_index)
        self._update_current_page_highlight()

    def _handle_page_render_failed(
        self: _PageRenderCacheHost,
        generation: int,
        page_index: int,
        request_token: int | None,
        error_message: str,
    ) -> None:
        self._retire_pending_page_render(page_index, request_token)
        if generation != self._generations.render:
            return

        # Remembered so a large page is not rendered again and again
        # while the user scrolls: the result would be the same failure.
        self._failed_page_indexes.add(page_index)
        label_index = self._label_index_for_page(page_index)
        if label_index is None:
            return

        page_label = self._page_labels[label_index]
        # The message replaces the page image, so a region painted over
        # it has to go as well.
        self._clear_page_region(page_index)
        page_label.setText(
            f"Failed to render page {page_index + 1}\n{error_message}",
        )

    def _clear_page_region(self: _PageRenderCacheHost, page_index: int) -> None:
        """Remove a page's sharp region and forget what it covered."""
        label_index = self._label_index_for_page(page_index)
        if label_index is not None:
            page_label = self._page_labels[label_index]
            if isinstance(page_label, PageSurfaceLabel):
                page_label.clear_sharp_region()
        self._sharp_regions.pop(page_index, None)
        self._region_page_indexes.discard(page_index)

    def _handle_page_render_cancelled(
        self: _PageRenderCacheHost,
        _generation: int,
        page_index: int,
        request_token: int,
    ) -> None:
        self._retire_pending_page_render(page_index, request_token)

    def _render_dirty_page(self: _PageRenderCacheHost, page_index: int) -> None:
        try:
            device_pixel_ratio = self._render_device_pixel_ratio()
            image = qimage_from_render(
                self._document.render_page(
                    page_index,
                    device_pixel_ratio=device_pixel_ratio,
                ),
            )
            image.setDevicePixelRatio(device_pixel_ratio)
        except PDF_IO_ERRORS as error:
            logger.exception(
                "Failed to render dirty page %d",
                page_index + 1,
            )
            self._handle_page_render_failed(
                self._generations.render,
                page_index,
                None,
                str(error),
            )
            return

        self._handle_page_rendered(
            self._generations.render,
            page_index,
            None,
            image,
        )

    def _evict_far_off_pages(self: _PageRenderCacheHost) -> None:
        """Drop the images of pages far from the view to save memory.

        - Covers whole-page images and, for large pages, the sharp region
          with the blurry page under it.
        """
        keep_page_indexes = set(self._pages_to_keep_cached())
        page_indexes_to_evict = (
            self._rendered_page_indexes | self._region_page_indexes
        ) - keep_page_indexes
        for page_index in sorted(page_indexes_to_evict):
            self._rendered_page_indexes.discard(page_index)
            self._clear_page_region(page_index)
            label_index = self._label_index_for_page(page_index)
            if label_index is None:
                continue

            page_label = self._page_labels[label_index]
            page_label.setPixmap(QPixmap())
            page_label.setText(self._page_placeholder_text(page_index))

    def _pages_to_keep_cached(self: _PageRenderCacheHost) -> tuple[int, ...]:
        """Retain visible pages plus three neighboring labels on each side."""
        return self._pages_near_viewport(3)

    @staticmethod
    def _page_placeholder_text(page_index: int) -> str:
        return f"Loading page {page_index + 1}..."
