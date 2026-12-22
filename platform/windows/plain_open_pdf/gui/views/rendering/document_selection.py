"""Coordinate a single reading selection across a tab's page overlays."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from PySide6.QtCore import QEvent, QObject, QPointF, Qt
from PySide6.QtGui import QKeySequence, QMouseEvent, QShortcut
from PySide6.QtWidgets import QApplication

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from plain_open_pdf.gui.models.document_session import TabView
    from plain_open_pdf.gui.views.rendering.page_surface import (
        PageSurfaceLabel,
        PageTextOverlay,
    )


@dataclass(slots=True)
class _Drag:
    """Keep the fixed word and the moving endpoint in layout order."""

    origin: int
    anchor: int
    target: int
    focus: int
    pointer: QPointF


class DocumentSelection(QObject):
    """Route a captured mouse drag to the page under the pointer."""

    def __init__(
        self,
        view: TabView,
        load_words: Callable[[int], None],
    ) -> None:
        """Keep copying local to this tab's document area."""
        super().__init__(view.area)
        self._view = view
        self._load_words = load_words
        self._drag: _Drag | None = None
        view.container.installEventFilter(self)
        shortcut = QShortcut(QKeySequence.StandardKey.Copy, view.area)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(self.copy)

    def eventFilter(  # noqa: N802
        self,
        watched: QObject,
        event: QEvent,
    ) -> bool:
        """Clear word highlights on a left click between sheets of paper."""
        if (
            event.type() == QEvent.Type.MouseButtonPress
            and isinstance(event, QMouseEvent)
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self.clear()
        return super().eventFilter(watched, event)

    def _layer(self, index: int) -> PageTextOverlay:
        label = cast("PageSurfaceLabel", self._view.labels[index])
        return label.text_layer()

    def _selected_layers(self) -> Iterator[PageTextOverlay]:
        """Include highlights scrolled offscreen or restored after a zoom."""
        for label in self._view.labels:
            layer = cast("PageSurfaceLabel", label).text_layer()
            if layer.selected_word_range() is not None:
                yield layer

    def copy(self) -> None:
        """Copy whole or partial pages in document order, even after zoom."""
        text = "\n".join(
            layer.selected_text() for layer in self._selected_layers()
        )
        if text:
            QApplication.clipboard().setText(text)

    def spans_pages(self) -> bool:
        """Keep single-page edits from changing only part of a selection."""
        layers = self._selected_layers()
        next(layers, None)
        return next(layers, None) is not None

    def clear(self) -> None:
        """Drop the previous reading selection without touching edit boxes."""
        self.finish()
        for layer in self._selected_layers():
            layer.clear_selection()

    def finish(self) -> None:
        """Stop tracking the pointer before scrolling or rebuilding labels."""
        self._drag = None

    def press(self, layer: PageTextOverlay, point: QPointF) -> int | None:
        """Replace the old range even when the new press misses a word."""
        self.clear()
        self._view.area.viewport().setFocus(Qt.FocusReason.MouseFocusReason)
        surface = cast("PageSurfaceLabel", layer.parentWidget())
        index = self._view.labels.index(surface)
        self._load_words(self._view.page_indexes[index])
        anchor = layer.word_index_at(point)
        if anchor is not None:
            pointer = layer.mapTo(self._view.area.viewport(), point)
            self._drag = _Drag(index, anchor, index, anchor, pointer)
        return anchor

    def move(self, point: QPointF) -> None:
        """Translate events delivered to the overlay that grabbed the mouse."""
        drag = self._drag
        if drag is not None:
            origin = self._layer(drag.origin)
            drag.pointer = origin.mapTo(self._view.area.viewport(), point)
            self.follow_scroll()

    def follow_scroll(self) -> None:
        """Update a held drag even if the document moves under a still mouse."""
        drag = self._drag
        if drag is None:
            return
        view = self._view
        point = view.container.mapFrom(view.area.viewport(), drag.pointer)
        # The gap belongs to the page nearer the anchor. Do not select
        # the next page until the pointer actually reaches it.
        target = max(
            0,
            bisect_right(view.labels, point.y(), key=lambda page: page.y()) - 1,
        )
        label = view.labels[target]
        if target < drag.origin and point.y() >= label.y() + label.height():
            target += 1

        self._load_words(view.page_indexes[target])
        layer = self._layer(target)
        previous = drag.focus
        if target != drag.target:
            previous = -1 if target > drag.target else layer.word_count()
        local = layer.mapFrom(view.container, point)
        focus = layer.drag_word(local, previous)
        self._paint_range(drag, target, focus)
        drag.target, drag.focus = target, focus

    def _paint_range(self, drag: _Drag, target: int, focus: int) -> None:
        """Change only pages swept by the moving end, including reversals."""
        (first, begin), (last, end) = sorted(
            ((drag.origin, drag.anchor), (target, focus)),
        )
        start, stop = sorted((drag.target, target))
        for index in range(start, stop + 1):
            layer = self._layer(index)
            if index < first or index > last:
                layer.clear_selection()
                continue
            if index not in (drag.origin, target):
                self._load_words(self._view.page_indexes[index])
            lower = begin if index == first else 0
            upper = end if index == last else layer.word_count() - 1
            if lower > upper:
                layer.clear_selection()
            else:
                layer.select_word_range(lower, upper)
