"""Show the active document's Save action as a floppy disk."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QToolButton

if TYPE_CHECKING:
    from PySide6.QtGui import QAction


class SaveButton(QToolButton):
    """Follow the File menu action and the current toolbar colors."""

    def __init__(self, action: QAction) -> None:
        """Keep the icon compact and give screen readers the command name."""
        super().__init__()
        self.setObjectName("save-button")
        self.setAccessibleName("Save")
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.setIconSize(QSize(18, 18))
        action.setToolTip("Save the current PDF")
        action.setIconVisibleInMenu(False)
        self.setDefaultAction(action)
        self._update_icon(action)

    def _update_icon(self, action: QAction) -> None:
        """Show a gray disk when the active tab has nothing to save."""
        color = self.palette().color(
            QPalette.ColorGroup.Active,
            QPalette.ColorRole.ButtonText,
        )
        icon = QIcon(self._disk(color))
        icon.addPixmap(self._disk(QColor("#999999")), QIcon.Mode.Disabled)
        action.setIcon(icon)

    @staticmethod
    def _disk(color: QColor) -> QPixmap:
        """Draw the clipped corner, shutter and label at high resolution."""
        disk = QPainterPath()
        disk.moveTo(2, 2)
        disk.lineTo(13, 2)
        disk.lineTo(16, 5)
        disk.lineTo(16, 16)
        disk.lineTo(2, 16)
        disk.closeSubpath()
        disk.addRect(QRectF(5, 2, 6, 5))
        disk.moveTo(9, 4)
        disk.lineTo(9, 5)
        disk.addRect(QRectF(5, 10, 8, 6))
        image = QPixmap(72, 72)
        image.fill(Qt.GlobalColor.transparent)
        with QPainter(image) as painter:
            painter.scale(4, 4)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(color, 1.5)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawPath(disk)
        return image

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        """Refresh the disk when the app or system changes theme."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            action = self.defaultAction()
            if action is not None:
                self._update_icon(action)
