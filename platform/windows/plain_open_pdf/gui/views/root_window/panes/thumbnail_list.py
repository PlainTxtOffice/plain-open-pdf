"""Keep the reading page visible while browsing thumbnail actions."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPalette, QPen
from PySide6.QtWidgets import (
    QListWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
)

if TYPE_CHECKING:
    from PySide6.QtCore import QModelIndex, QPersistentModelIndex
    from PySide6.QtGui import QMouseEvent, QPainter


class _ThumbnailDelegate(QStyledItemDelegate):
    """Outline the current page even when the reader has keyboard focus."""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        """Draw the outline over the preview without tinting the PDF."""
        view = option.widget
        if not isinstance(view, QListWidget) or view.currentIndex() != index:
            super().paint(painter, option, index)
            return

        preview = QStyleOptionViewItem(option)
        preview.state &= ~QStyle.StateFlag.State_Selected
        super().paint(painter, preview, index)
        accent = option.palette.color(
            QPalette.ColorGroup.Active,
            QPalette.ColorRole.Accent,
        )
        painter.save()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(accent, 3))
        painter.drawRect(QRectF(option.rect).adjusted(1.5, 1.5, -1.5, -1.5))
        painter.restore()


class ThumbnailList(QListWidget):
    """Navigate on left click and keep the right-click target in place."""

    def __init__(self) -> None:
        """Give each open tab its own thumbnail outline."""
        super().__init__()
        self.setItemDelegate(_ThumbnailDelegate(self))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        """Let the context menu open without selecting or scrolling first."""
        if event.button() == Qt.MouseButton.RightButton:
            event.accept()
            return
        super().mousePressEvent(event)
