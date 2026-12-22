"""Show the outline tree with its expand and collapse buttons."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QLineF, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QToolButton,
    QTreeWidget,
    QVBoxLayout,
    QWidget,
)


def _outline_icon(palette: QPalette, *, expand: bool) -> QIcon:
    """Draw stacked squares with a plus or minus in the current text color."""
    image = QPixmap(64, 64)
    image.fill(Qt.GlobalColor.transparent)
    with QPainter(image) as painter:
        painter.scale(4, 4)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(palette.buttonText().color(), 1.25))
        painter.drawRoundedRect(QRectF(1.5, 4.5, 10, 10), 1, 1)
        painter.drawLine(QLineF(5, 1.5, 14.5, 1.5))
        painter.drawLine(QLineF(14.5, 1.5, 14.5, 11))
        painter.drawLine(QLineF(4, 9.5, 9, 9.5))
        if expand:
            painter.drawLine(QLineF(6.5, 7, 6.5, 12))
    return QIcon(image)


def _outline_button(name: str) -> QToolButton:
    """Expose the icon's purpose on hover and to assistive tools."""
    button = QToolButton()
    button.setToolTip(name)
    button.setAccessibleName(name)
    button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    return button


class BookmarkPane(QWidget):
    """Keep the outline and its controls together when moving the pane."""

    def __init__(self) -> None:
        """Build the header above the scrollable tree."""
        super().__init__()
        self.expand_button = _outline_button("Expand All")
        self.collapse_button = _outline_button("Collapse All")
        self._update_icons()
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.set_nested(nested=False)

        header = QHBoxLayout()
        header.setContentsMargins(6, 0, 0, 0)
        header.setSpacing(4)
        header.addWidget(QLabel("Bookmarks"))
        header.addStretch()
        header.addWidget(self.expand_button)
        header.addWidget(self.collapse_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(header)
        layout.addWidget(self.tree)

    def set_nested(self, *, nested: bool) -> None:
        """Enable the buttons only when there are branches to open or close."""
        self.tree.setRootIsDecorated(nested)
        self.expand_button.setEnabled(nested)
        self.collapse_button.setEnabled(nested)

    def _update_icons(self) -> None:
        """Match the buttons to the active light or dark palette."""
        palette = self.palette()
        self.expand_button.setIcon(_outline_icon(palette, expand=True))
        self.collapse_button.setIcon(_outline_icon(palette, expand=False))

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        """Recolor the symbols when Windows or the app changes theme."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._update_icons()
