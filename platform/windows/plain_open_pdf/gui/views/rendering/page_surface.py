"""Page surface widgets that combine rendered page images with text overlays."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QPointF, QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QCursor,
    QHelpEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
    QPixmap,
    QResizeEvent,
    QTransform,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QLabel,
    QMenu,
    QWidget,
)

from plain_open_pdf.domains.document.pages.text.selection import (
    SelectionLayout,
    SelectionWord,
)
from plain_open_pdf.gui.views.rendering.link_hint import LinkHint
from plain_open_pdf.gui.views.rendering.page_metrics import PAGE_CONTENT_CHROME

if TYPE_CHECKING:
    from collections.abc import Sequence

    from plain_open_pdf.domains.document.models import PdfPageLink
    from plain_open_pdf.gui.views.rendering.document_selection import (
        DocumentSelection,
    )

_SELECTION_COLOR = QColor(53, 132, 228, 110)
_HITBOX_PADDING = 2.0


@dataclass(frozen=True)
class _SurfaceLink:
    rect: QRectF
    link: PdfPageLink

    @property
    def is_external(self) -> bool:
        """Return whether this link leaves the current PDF."""
        return self.link.uri is not None or self.link.file_path is not None


def _is_drag(start: QPointF, end: QPointF) -> bool:
    """Use the system drag threshold for both text and rectangle selection."""
    return (end - start).manhattanLength() >= QApplication.startDragDistance()


class PageTextOverlay(QFrame):
    """Transparent widget that selects text using exact PDF word boxes."""

    #: Release position and, for a Ctrl-click, the press position.
    link_activation_requested = Signal(QPointF, object)
    link_hover_requested = Signal(QPointF)
    link_hover_cleared = Signal()
    #: Sent when a drag in Edit PDF mode ends, with or without a rectangle,
    #: carrying where the pointer was let go.
    edit_region_selected = Signal(QPointF)

    def __init__(self, parent: QWidget | None = None) -> None:
        """Initialize the transparent overlay widget."""
        super().__init__(parent)
        self.document_selection: DocumentSelection | None = None
        self._layout = SelectionLayout(())
        self._page_zoom = 1.0
        self._selection_anchor: int | None = None
        self._selection_start: int | None = None
        self._selection_end: int | None = None
        self._drag_active = False
        self._selection_press_position: QPointF | None = None
        self._control_press: QPointF | None = None
        self._selection_dragged = False
        self._edit_selection_enabled = False
        self._edit_drag_origin: QPointF | None = None
        self._edit_selection_rect: QRectF | None = None
        self._edit_highlight_rect: QRectF | None = None
        self._interaction_flags = Qt.TextInteractionFlag.NoTextInteraction
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.hide()

    def viewport(self) -> QWidget:
        """Mirror QTextEdit's viewport API used by host context-menu code."""
        return self

    @property
    def _words(self) -> list[SelectionWord]:
        return self._layout.words

    def set_words(
        self,
        words: Sequence[tuple[float, float, float, float, str, int, int, int]],
        *,
        zoom: float,
    ) -> None:
        """Keep word boxes in PDF points across wheel zoom and repaint."""
        self._page_zoom = max(zoom, 0.001)
        self._layout = SelectionLayout(words)
        self.clear_selection()

    def set_page_zoom(self, *, zoom: float) -> None:
        """Scale the overlay without replacing its words or selection."""
        self._page_zoom = max(zoom, 0.001)
        # A click started at the old zoom cannot follow a link at the new one.
        if self._control_press is not None:
            self._control_press = None
            self._edit_drag_origin = None
        if self._drag_active:
            self._selection_dragged = True
        if (
            self._selection_start is not None
            or self._edit_selection_rect is not None
            or self._edit_highlight_rect is not None
        ):
            self.update()

    def setTextInteractionFlags(  # noqa: N802
        self,
        flags: Qt.TextInteractionFlag,
    ) -> None:
        """Match the QTextEdit-style API expected by the caller."""
        self._interaction_flags = flags
        if not self._selection_enabled():
            self.clear_selection()

    def textInteractionFlags(self) -> Qt.TextInteractionFlag:  # noqa: N802
        """Return the current selection-interaction flags."""
        return self._interaction_flags

    def selectedText(self) -> str:  # noqa: N802
        """Match the QTextCursor-style selected text helper."""
        return self.selected_text()

    def selected_text(self) -> str:
        """Return the selected words in reading order."""
        selected_indexes = self._selected_indexes()
        if not selected_indexes:
            return ""

        parts: list[str] = []
        previous_word: SelectionWord | None = None
        for word_index in selected_indexes:
            word = self._words[word_index]
            if previous_word is not None:
                if word.line_index != previous_word.line_index:
                    parts.append("\n")
                else:
                    parts.append(" ")
            parts.append(word.text)
            previous_word = word

        return "".join(parts)

    def selected_word_rectangles(
        self,
    ) -> list[tuple[float, float, float, float]]:
        """Return the selected word boxes in original PDF page coordinates."""
        return [
            self._words[word_index].page_rect
            for word_index in self._selected_indexes()
        ]

    def selected_region_rectangle(
        self,
    ) -> tuple[float, float, float, float] | None:
        """Return the selected edit rectangle in original PDF coordinates."""
        if (
            self._edit_selection_rect is None
            or self._edit_selection_rect.isEmpty()
        ):
            return None

        rect = self._edit_selection_rect
        return rect.left(), rect.top(), rect.right(), rect.bottom()

    def select_region_rectangle(
        self,
        page_rect: tuple[float, float, float, float],
    ) -> None:
        """Select one rectangular page region for edit-mode redaction."""
        x0, y0, x1, y1 = page_rect
        self._selection_anchor = None
        self._selection_start = None
        self._selection_end = None
        self._edit_selection_rect = QRectF(
            QPointF(x0, y0),
            QPointF(x1, y1),
        ).normalized()
        self.update()

    def set_edit_highlight(
        self,
        page_rect: tuple[float, float, float, float] | None,
    ) -> None:
        """Mark the text an edit rectangle caught, or clear the mark."""
        if page_rect is None:
            self._edit_highlight_rect = None
        else:
            x0, y0, x1, y1 = page_rect
            self._edit_highlight_rect = QRectF(
                QPointF(x0, y0),
                QPointF(x1, y1),
            ).normalized()
        self.update()

    def set_edit_selection_enabled(self, *, enabled: bool) -> None:
        """Toggle whether drag-to-select rectangle editing is enabled."""
        self._edit_selection_enabled = enabled
        if not enabled:
            self._control_press = None
            self._edit_drag_origin = None
            self._edit_selection_rect = None
            self._edit_highlight_rect = None
            self.update()

    def selected_word_range(self) -> tuple[int, int] | None:
        """Return the inclusive word indexes for a zoom of this same page."""
        if self._selection_start is None or self._selection_end is None:
            return None
        return self._selection_start, self._selection_end

    def select_word_range(self, start_index: int, end_index: int) -> None:
        """Select an inclusive word range for tests and programmatic flows."""
        if not self._words:
            self.clear_selection()
            return

        lower_bound = max(min(start_index, end_index), 0)
        upper_bound = min(max(start_index, end_index), len(self._words) - 1)
        if not self._drag_active:
            self._selection_anchor = lower_bound
        if self.selected_word_range() == (lower_bound, upper_bound):
            return
        self._selection_start = lower_bound
        self._selection_end = upper_bound
        self.update()

    def selectAll(self) -> None:  # noqa: N802
        """Select all extracted words."""
        if self.document_selection is not None:
            self.document_selection.clear()
        if not self._words:
            self.clear_selection()
            return

        self._selection_anchor = 0
        self._selection_start = 0
        self._selection_end = len(self._words) - 1
        self.update()

    def clear_selection(self) -> None:
        """Clear the current word selection."""
        self._selection_anchor = None
        self._selection_start = None
        self._selection_end = None
        self._drag_active = False
        self._selection_press_position = None
        self._control_press = None
        self._selection_dragged = False
        self._edit_drag_origin = None
        self._edit_selection_rect = None
        self._edit_highlight_rect = None
        self.update()

    def createStandardContextMenu(self) -> QMenu:  # noqa: N802
        """Provide explicit actions instead of relying on QTextBrowser."""
        menu = QMenu(self)
        copy_action = QAction("Copy", menu)
        copy_action.setEnabled(self.selected_word_range() is not None)
        copy_action.triggered.connect(self._copy_selection)
        menu.addAction(copy_action)

        select_all_action = QAction("Select All", menu)
        select_all_action.setEnabled(bool(self._words))
        select_all_action.triggered.connect(self.selectAll)
        menu.addAction(select_all_action)

        return menu

    def _start_word_selection(self, position: QPointF) -> None:
        """Wait for a drag before highlighting text under a link."""
        selection = self.document_selection
        word_index = (
            selection.press(self, position)
            if selection is not None
            else self.word_index_at(position)
        )
        surface = self.parentWidget()
        if word_index is None or (
            isinstance(surface, PageSurfaceLabel)
            and surface.has_link_at(position)
        ):
            self.clear_selection()
            self._selection_anchor = word_index
            return
        self._selection_anchor = word_index
        self._selection_start = word_index
        self._selection_end = word_index
        self.update()

    def _start_edit_selection(self, event: QMouseEvent) -> None:
        """Defer rectangle selection for a possible external Ctrl-click."""
        position = event.position()
        self._edit_drag_origin = position / self._page_zoom
        surface = self.parentWidget()
        if (
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
            and isinstance(surface, PageSurfaceLabel)
            and surface.has_link_at(position, external_only=True)
        ):
            self._control_press = position
            return
        self._control_press = None
        self._selection_anchor = None
        self._selection_start = None
        self._selection_end = None
        self._edit_highlight_rect = None
        self._edit_selection_rect = None
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        """Begin a link click, word selection or edit rectangle."""
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._edit_selection_enabled
        ):
            self._start_edit_selection(event)
            event.accept()
            return

        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._selection_enabled()
        ):
            self._start_word_selection(event.position())
            self._drag_active = True
            self._selection_press_position = event.position()
            self._control_press = (
                event.position()
                if event.modifiers() & Qt.KeyboardModifier.ControlModifier
                else None
            )
            self._selection_dragged = False
            event.accept()
            return

        super().mousePressEvent(event)

    def _update_edit_drag(self, origin: QPointF, position: QPointF) -> None:
        """Turn a Ctrl-click into a rectangle only after a deliberate drag."""
        if self._control_press is not None:
            if not _is_drag(self._control_press, position):
                return
            self._control_press = None
            self._edit_highlight_rect = None
        self.link_hover_cleared.emit()
        self._edit_selection_rect = QRectF(
            origin,
            position / self._page_zoom,
        ).normalized()
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        """Update the active selection or hover over a link."""
        if self._edit_drag_origin is not None and self._edit_selection_enabled:
            self._update_edit_drag(self._edit_drag_origin, event.position())
            event.accept()
            return

        if self._drag_active:
            press_position = self._selection_press_position
            if press_position is not None and _is_drag(
                press_position,
                event.position(),
            ):
                self._selection_dragged = True

        if self._drag_active and self._selection_anchor is not None:
            self.link_hover_cleared.emit()
            if not self._selection_dragged and self._selection_start is None:
                event.accept()
                return
            self._extend_selection(event.position())
            event.accept()
            return

        # Handle the move once so the parent cannot restart the tooltip.
        self.link_hover_requested.emit(event.position())
        event.accept()

    def leaveEvent(self, event) -> None:  # pyright: ignore[reportMissingParameterType] # noqa: ANN001, N802
        """Clear link feedback when the pointer leaves the text overlay."""
        self.link_hover_cleared.emit()
        super().leaveEvent(event)

    def _finish_edit_selection(self, event: QMouseEvent) -> None:
        """Finish a rectangle or follow a Ctrl-click without editing."""
        self._edit_drag_origin = None
        start = self._control_press
        self._control_press = None
        if start is not None:
            if (
                event.modifiers() & Qt.KeyboardModifier.ControlModifier
                and not _is_drag(start, event.position())
            ):
                self.link_activation_requested.emit(event.position(), start)
            return
        if self._edit_selection_rect is not None:
            rect = self._edit_selection_rect
            if min(rect.width(), rect.height()) * self._page_zoom < 1:
                self._edit_selection_rect = None
        self.update()
        self.edit_region_selected.emit(event.position())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        """Finish a link click or selection on mouse release."""
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._edit_drag_origin is not None
            and self._edit_selection_enabled
        ):
            self._finish_edit_selection(event)
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton and self._drag_active:
            self._drag_active = False
            start = self._selection_press_position
            dragged = self._selection_dragged or (
                start is not None and _is_drag(start, event.position())
            )
            if dragged:
                self._extend_selection(event.position())
            if self.document_selection is not None:
                self.document_selection.finish()
            if not dragged:
                self.link_activation_requested.emit(
                    event.position(),
                    self._control_press
                    if event.modifiers() & Qt.KeyboardModifier.ControlModifier
                    else None,
                )
            self._selection_press_position = None
            self._control_press = None
            self._selection_dragged = False
            event.accept()
            return

        super().mouseReleaseEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        """Draw the semi-transparent selection boxes over selected words."""
        super().paintEvent(event)
        selected_indexes = self._selected_indexes()
        if (
            not selected_indexes
            and self._edit_selection_rect is None
            and self._edit_highlight_rect is None
        ):
            return

        painter = QPainter(self)
        painter.scale(self._page_zoom, self._page_zoom)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_SELECTION_COLOR)
        pixel = 1.0 / self._page_zoom
        for word_index in selected_indexes:
            x0, y0, x1, y1 = self._words[word_index].page_rect
            painter.drawRect(
                QRectF(x0, y0, max(x1 - x0, pixel), max(y1 - y0, pixel)),
            )
        if self._edit_highlight_rect is not None:
            painter.drawRect(self._edit_highlight_rect)

        if self._edit_selection_rect is not None:
            painter.setBrush(QColor(53, 132, 228, 40))
            painter.setPen(QPen(QColor(53, 132, 228, 180), pixel))
            painter.drawRect(self._edit_selection_rect)
        painter.end()

    def _copy_selection(self) -> None:
        if self.document_selection is not None:
            self.document_selection.copy()
            return
        selected_text = self.selected_text()
        if not selected_text:
            return

        clipboard = QApplication.clipboard()
        clipboard.setText(selected_text)

    def _selection_enabled(self) -> bool:
        return bool(
            self._interaction_flags
            & Qt.TextInteractionFlag.TextSelectableByMouse,
        )

    def _selected_indexes(self) -> list[int]:
        bounds = self.selected_word_range()
        if bounds is None:
            return []
        start, end = bounds
        return list(range(start, end + 1))

    def word_index_at(self, position: QPointF) -> int | None:
        """Start a new selection only on a word, allowing a small hit margin."""
        point = position / self._page_zoom
        return self._layout.word_at(
            point.x(),
            point.y(),
            padding=_HITBOX_PADDING / self._page_zoom,
        )

    def word_count(self) -> int:
        """Return the number of words in visual reading order."""
        return len(self._words)

    def drag_word(self, position: QPointF, previous: int) -> int:
        """Use the page edges and column rules in either drag direction."""
        if position.y() < 0:
            return 0
        if position.y() >= self.height():
            return len(self._words) - 1
        point = position / self._page_zoom
        return self._layout.drag_index(point.x(), point.y(), previous)

    def _extend_selection(self, position: QPointF) -> None:
        """Keep the moving end of the selection still inside a column gap."""
        anchor = self._selection_anchor
        if anchor is None:
            return
        if self.document_selection is not None:
            self.document_selection.move(position)
            return
        previous = self._selection_start
        if previous == anchor:
            previous = self._selection_end
        focus = self.drag_word(
            position,
            anchor if previous is None else previous,
        )
        if focus != previous:
            self._selection_start = min(anchor, focus)
            self._selection_end = max(anchor, focus)
            self.update()


class PageSurfaceLabel(QLabel):
    """Render one page pixmap and optionally expose a selectable text layer."""

    link_activated = Signal(object)

    def __init__(self) -> None:
        """Initialize the page surface widget."""
        super().__init__()
        self._text_layer = PageTextOverlay(self)
        self._text_layer.link_activation_requested.connect(
            self._activate_link_at,
        )
        self._text_layer.link_hover_requested.connect(
            self._update_overlay_link_hover,
        )
        self._text_layer.link_hover_cleared.connect(self._clear_link_hover)
        self._page_links: list[_SurfaceLink] = []
        self._hovered_link: _SurfaceLink | None = None
        self._link_hint: LinkHint | None = None
        self._pressed_external_link: _SurfaceLink | None = None
        self._page_zoom = 1.0
        self._sharp_pixmap: QPixmap | None = None
        self._sharp_rect = QRectF()
        self._sharp_zoom = 1.0
        self._text_layer.hide()
        self.setMouseTracking(True)

    def event(self, event: QEvent) -> bool:
        """Use Qt's hover delay but paint link hints in the viewer."""
        if (
            not isinstance(event, QHelpEvent)
            or event.type() != QEvent.Type.ToolTip
            or self._hovered_link is None
            or not self._hovered_link.is_external
        ):
            return super().event(event)

        point = self._content_position(QPointF(event.pos()))
        if (
            self._link_hint is None
            and self._surface_link_at(point) == self._hovered_link
        ):
            self._link_hint = LinkHint(self, event.pos())
            self._link_hint.dismissed.connect(self._forget_link_hint)
            self._text_layer.installEventFilter(self._link_hint)
        event.accept()
        return True

    def _forget_link_hint(self) -> None:
        self._link_hint = None

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        """Resize the text layer to match the page surface."""
        super().resizeEvent(event)
        self._layout_text_layer()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        """Paint the page, its sharp region, and the hovered link underline."""
        super().paintEvent(event)
        if self._sharp_pixmap is None and self._hovered_link is None:
            return

        painter = QPainter(self)
        self._paint_sharp_region(painter)
        self._paint_link_underline(painter)
        painter.end()

    def _paint_sharp_region(self, painter: QPainter) -> None:
        """Draw the sharp region over the page image, if one is set.

        - At the zoom the region was rendered for, each of its pixels is
          drawn on one screen pixel; see `_draw_region_on_pixel_grid`.
        - At any other zoom it is stretched to stay over the same part of
          the page until a new render replaces it.
        """
        sharp_pixmap = self._sharp_pixmap
        if sharp_pixmap is None:
            return

        inset = PAGE_CONTENT_CHROME / 2
        rect = self._sharp_rect
        factor = self._page_zoom / self._sharp_zoom
        if factor == 1.0:
            _draw_region_on_pixel_grid(
                painter,
                sharp_pixmap,
                page_origin=QPointF(inset, inset),
                rect=rect,
            )
            return

        painter.drawPixmap(
            QRectF(
                inset + rect.x() * factor,
                inset + rect.y() * factor,
                rect.width() * factor,
                rect.height() * factor,
            ),
            sharp_pixmap,
            QRectF(sharp_pixmap.rect()),
        )

    def _paint_link_underline(self, painter: QPainter) -> None:
        """Underline the link under the pointer, if there is one."""
        if self._hovered_link is None:
            return

        inset = PAGE_CONTENT_CHROME / 2
        link_rect = (
            QTransform.fromScale(
                self._page_zoom,
                self._page_zoom,
            )
            .mapRect(self._hovered_link.rect)
            .translated(inset, inset)
        )
        underline_y = link_rect.bottom() - 1.0
        painter.setPen(
            QPen(
                self.palette().color(QPalette.ColorRole.Link),
                1.5,
            ),
        )
        painter.drawLine(
            QPointF(link_rect.left(), underline_y),
            QPointF(link_rect.right(), underline_y),
        )

    def set_sharp_region(
        self,
        pixmap: QPixmap,
        *,
        rect: QRectF,
        zoom: float,
    ) -> None:
        """Show a sharp image over one rectangle of the page.

        - `rect` is in logical pixels from the top left of the page content
          at `zoom`, the zoom the image was rendered for.
        - The region only paints over the page image; it never changes the
          label's size, so text selection and links stay where they are.
        """
        self._sharp_pixmap = pixmap
        self._sharp_rect = QRectF(rect)
        self._sharp_zoom = max(zoom, 0.001)
        self.update()

    def clear_sharp_region(self) -> None:
        """Stop showing the sharp region."""
        if self._sharp_pixmap is None:
            return

        self._sharp_pixmap = None
        self._sharp_rect = QRectF()
        self.update()

    def sharp_region(self) -> QRectF | None:
        """Return the rectangle of the sharp region, or None without one.

        - The rectangle is in logical pixels at the zoom the region was
          rendered for, as given to `set_sharp_region`.
        """
        if self._sharp_pixmap is None:
            return None

        return QRectF(self._sharp_rect)

    def text_layer(self) -> PageTextOverlay:
        """Return the child widget that hosts the selectable text overlay."""
        return self._text_layer

    def set_page_text_words(
        self,
        words: Sequence[tuple[float, float, float, float, str, int, int, int]],
        *,
        zoom: float,
    ) -> None:
        """Set the word-based text overlay for one page at the current zoom."""
        if zoom != self._page_zoom:
            self.set_page_zoom(zoom=zoom)
        self._text_layer.set_words(words, zoom=zoom)
        self._layout_text_layer()

    def set_page_zoom(self, *, zoom: float) -> None:
        """Update the zoom of the page shown on this label.

        - Selection and link geometry stays in PDF points during a preview.
        - A sharp region rendered for another zoom is stretched to match.
        """
        self._page_zoom = max(zoom, 0.001)
        self._text_layer.set_page_zoom(zoom=self._page_zoom)
        self._pressed_external_link = None
        if self._hovered_link is not None:
            self._clear_link_hover()
        if self._sharp_pixmap is not None:
            self.update()

    def set_page_links(
        self,
        links: Sequence[PdfPageLink],
    ) -> None:
        """Convert the current render's link bounds back to page points."""
        to_page = QTransform.fromScale(1 / self._page_zoom, 1 / self._page_zoom)
        self._page_links = [
            _SurfaceLink(
                rect=to_page.mapRect(
                    QRectF(x0, y0, max(x1 - x0, 1.0), max(y1 - y0, 1.0)),
                ),
                link=link,
            )
            for link in links
            for x0, y0, x1, y1 in [link.bounds]
        ]
        self._clear_link_hover()

    def set_text_selection_enabled(self, *, enabled: bool) -> None:
        """Toggle whether the overlaid text layer accepts mouse selection."""
        self._text_layer.set_edit_selection_enabled(enabled=False)
        if enabled:
            interaction_flags = (
                Qt.TextInteractionFlag.TextSelectableByMouse
                | Qt.TextInteractionFlag.TextSelectableByKeyboard
            )
            self._text_layer.setTextInteractionFlags(interaction_flags)
            self._text_layer.show()
            self._text_layer.raise_()
            self._clear_link_hover()
            return

        self._text_layer.clear_selection()
        self._text_layer.setTextInteractionFlags(
            Qt.TextInteractionFlag.NoTextInteraction,
        )
        self._text_layer.hide()
        self._clear_link_hover()

    def set_edit_selection_enabled(self, *, enabled: bool) -> None:
        """Toggle whether the overlaid text layer accepts rectangle edits."""
        if enabled:
            self._text_layer.clear_selection()
            self._text_layer.setTextInteractionFlags(
                Qt.TextInteractionFlag.NoTextInteraction,
            )
            self._text_layer.set_edit_selection_enabled(enabled=True)
            self._text_layer.show()
            self._text_layer.raise_()
            self._clear_link_hover()
            return

        self._text_layer.set_edit_selection_enabled(enabled=False)
        self._text_layer.hide()
        self._clear_link_hover()

    def selected_text(self) -> str:
        """Return the currently selected text from the overlay."""
        return self._text_layer.selected_text()

    def selected_word_rectangles(
        self,
    ) -> list[tuple[float, float, float, float]]:
        """Return the selected overlay word boxes in PDF page coordinates."""
        return self._text_layer.selected_word_rectangles()

    def selected_redaction_rectangles(
        self,
    ) -> list[tuple[float, float, float, float]]:
        """Return the currently selected page regions for removal."""
        region_rectangle = self._text_layer.selected_region_rectangle()
        if region_rectangle is not None:
            return [region_rectangle]

        return self._text_layer.selected_word_rectangles()

    def select_region_rectangle(
        self,
        page_rect: tuple[float, float, float, float],
    ) -> None:
        """Programmatically select one rectangular page region."""
        self._text_layer.select_region_rectangle(page_rect)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        """Follow internal links immediately and start external Ctrl-clicks."""
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_external_link = None
            position = self._content_position(event.position())
            active_link = self._surface_link_at(position)
            if active_link is not None:
                if not active_link.is_external:
                    self.link_activated.emit(active_link.link)
                elif event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                    self._pressed_external_link = active_link
                event.accept()
                return

        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        """Finish a Ctrl-click on the same external link."""
        if (
            event.button() != Qt.MouseButton.LeftButton
            or self._pressed_external_link is None
        ):
            super().mouseReleaseEvent(event)
            return
        pressed = self._pressed_external_link
        self._pressed_external_link = None
        position = self._content_position(event.position())
        if (
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
            and self._surface_link_at(position) == pressed
        ):
            self.link_activated.emit(pressed.link)
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        """Show link feedback when the browse surface is over a page link."""
        self._update_link_hover(event.position())
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # pyright: ignore[reportMissingParameterType] # noqa: ANN001, N802
        """Clear link feedback after leaving the page surface."""
        self._clear_link_hover()
        super().leaveEvent(event)

    def _layout_text_layer(self) -> None:
        inset = PAGE_CONTENT_CHROME // 2
        self._text_layer.setGeometry(
            inset,
            inset,
            max(self.width() - PAGE_CONTENT_CHROME, 0),
            max(self.height() - PAGE_CONTENT_CHROME, 0),
        )

    def has_link_at(
        self,
        content_position: QPointF,
        *,
        external_only: bool = False,
    ) -> bool:
        """Return whether an overlay press landed on a link."""
        target = self._surface_link_at(content_position)
        return target is not None and (not external_only or target.is_external)

    def _surface_link_at(
        self,
        content_position: QPointF | None,
    ) -> _SurfaceLink | None:
        if content_position is None:
            return None
        page_position = content_position / self._page_zoom
        for surface_link in self._page_links:
            if surface_link.rect.contains(page_position):
                return surface_link

        return None

    def _activate_link_at(
        self,
        position: QPointF,
        control_press: QPointF | None,
    ) -> None:
        """Follow an overlay link, requiring Ctrl for external targets."""
        target = self._surface_link_at(position)
        if target is None:
            return
        if target.is_external and control_press is None:
            return
        if (
            control_press is not None
            and self._surface_link_at(control_press) != target
        ):
            return
        self.link_activated.emit(target.link)

    def _content_position(self, position: QPointF) -> QPointF | None:
        inset = PAGE_CONTENT_CHROME / 2
        content_position = QPointF(position.x() - inset, position.y() - inset)
        if content_position.x() < 0 or content_position.y() < 0:
            return None

        return content_position

    def _update_overlay_link_hover(self, content_position: QPointF) -> None:
        self._set_hovered_link(self._surface_link_at(content_position))

    def _update_link_hover(self, position: QPointF) -> None:
        content_position = self._content_position(position)
        self._set_hovered_link(self._surface_link_at(content_position))

    def _clear_link_hover(self) -> None:
        self._set_hovered_link(None)

    def _set_hovered_link(self, hovered_link: _SurfaceLink | None) -> None:
        if hovered_link != self._hovered_link:
            self._hovered_link = hovered_link
            hint = (
                "Ctrl+click to open this link"
                if hovered_link is not None and hovered_link.is_external
                else ""
            )
            # Adjacent link boxes can share the same visible hint.
            if hint != self.toolTip():
                if self._link_hint is not None:
                    self._link_hint.hide()
                self.setToolTip(hint)
            self.update()

        cursor_widget = (
            self._text_layer if self._text_layer.isVisible() else self
        )
        inactive_widget = (
            self if cursor_widget is self._text_layer else self._text_layer
        )
        inactive_widget.unsetCursor()
        if hovered_link is None:
            cursor_widget.unsetCursor()
            return

        cursor_widget.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))


#: Painter transforms that only move and scale, without turning.
_UPRIGHT_TRANSFORMS = (
    QTransform.TransformationType.TxNone,
    QTransform.TransformationType.TxTranslate,
    QTransform.TransformationType.TxScale,
)
#: Largest difference at which two pixel ratios count as the same.
_PIXEL_RATIO_TOLERANCE = 1e-6


def _draw_region_on_pixel_grid(
    painter: QPainter,
    pixmap: QPixmap,
    *,
    page_origin: QPointF,
    rect: QRectF,
) -> None:
    """Draw a region of a page with each of its pixels on one screen pixel.

    - `page_origin` is the top left of the page image on the widget and
      `rect` is the region inside the page, both in logical pixels.
    - On a screen with a fractional pixel ratio an ordinary draw call
      resamples the image, which repeats or drops a row or a column of
      pixels somewhere in it. Here the page origin is moved to the
      nearest screen pixel and the image is copied without scaling.
    - Every region of one page is placed from the same rounded page
      origin, so a new region never sits a pixel away from the one it
      replaces.
    - Falls back to an ordinary draw when the image was not rendered for
      this screen's pixel ratio or the painter is rotated or sheared.
    """
    ratio = pixmap.devicePixelRatio()
    to_screen = painter.deviceTransform()
    to_widget, is_invertible = to_screen.inverted()
    if (
        not is_invertible
        or to_screen.type() not in _UPRIGHT_TRANSFORMS
        or abs(to_screen.m11() - ratio) > _PIXEL_RATIO_TOLERANCE
        or abs(to_screen.m22() - ratio) > _PIXEL_RATIO_TOLERANCE
    ):
        painter.drawPixmap(page_origin + rect.topLeft(), pixmap)
        return

    origin = to_screen.map(page_origin)
    size = QSizeF(pixmap.size())
    target = QRectF(
        QPointF(
            math.floor(origin.x() + 0.5) + round(rect.x() * ratio),
            math.floor(origin.y() + 0.5) + round(rect.y() * ratio),
        ),
        size,
    )
    painter.save()
    # With this transform the painter works in screen pixels.
    painter.setWorldTransform(to_widget * painter.worldTransform())
    painter.drawPixmap(target, pixmap, QRectF(QPointF(0.0, 0.0), size))
    painter.restore()
