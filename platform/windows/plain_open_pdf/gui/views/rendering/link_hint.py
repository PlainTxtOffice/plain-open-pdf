"""Show the Ctrl-click hint within the viewer's existing window."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QToolTip, QWidget

if TYPE_CHECKING:
    from PySide6.QtGui import QHideEvent


class LinkHint(QLabel):
    """Paint the text and background together without a native popup."""

    dismissed = Signal()

    def __init__(self, page: QWidget, position: QPoint) -> None:
        """Keep the hint inside the window, even at the edge of a page."""
        window = page.window()
        super().__init__(page.toolTip(), window)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFont(QToolTip.font())
        self.setPalette(QApplication.palette())
        self.setAutoFillBackground(True)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setContentsMargins(6, 3, 6, 3)
        if self.sizeHint().width() > window.width():
            self.setWordWrap(True)
            self.setFixedWidth(window.width())
        self.adjustSize()

        point = page.mapTo(window, position)
        left = min(point.x() + 6, window.width() - self.width())
        top = point.y() + 18
        if top + self.height() > window.height():
            top = point.y() - self.height() - 6
        self.move(max(left, 0), max(top, 0))

        # Scrolling moves the page container under a stationary pointer.
        ancestor: QWidget | None = page
        while ancestor is not None:
            ancestor.installEventFilter(self)
            ancestor = ancestor.parentWidget()
        page.destroyed.connect(self.deleteLater)
        self.show()
        QTimer.singleShot(10_000, self, self.hide)

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        """Release this transient label and its event filters on dismissal."""
        super().hideEvent(event)
        self.dismissed.emit()
        self.deleteLater()

    def eventFilter(  # noqa: N802
        self,
        watched: QObject,
        event: QEvent,
    ) -> bool:
        """Dismiss the hint when its position no longer describes the page."""
        if event.type() in (
            QEvent.Type.Hide,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.Move,
            QEvent.Type.Resize,
            QEvent.Type.WindowDeactivate,
            QEvent.Type.Wheel,
        ):
            self.hide()
        return super().eventFilter(watched, event)
