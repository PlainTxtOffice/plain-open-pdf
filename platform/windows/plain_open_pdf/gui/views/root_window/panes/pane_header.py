"""Draggable title and keyboard-accessible controls for a reading pane."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QLineF, Qt
from PySide6.QtGui import QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QToolButton,
    QWidget,
)

if TYPE_CHECKING:
    from PySide6.QtGui import QAction, QPaintEvent
    from PySide6.QtWidgets import QDockWidget, QMainWindow

Area = Qt.DockWidgetArea
_EDGES = (
    ("Move to Left", Area.LeftDockWidgetArea),
    ("Move to Bottom", Area.BottomDockWidgetArea),
    ("Move to Right", Area.RightDockWidgetArea),
)


class PaneHeader(QWidget):
    """Pass drags on the title and grip through to Qt's dock widget."""

    def __init__(
        self,
        dock: QDockWidget,
        visibility: QAction,
        window: QMainWindow,
        *controls: QWidget,
    ) -> None:
        """Keep moving or closing a pane separate from editing its contents."""
        super().__init__(dock)
        self._window = window
        self._dock = dock
        title = dock.windowTitle()
        self.setToolTip(f"Drag {title} to the left, bottom or right")
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        label = QLabel(title, self)
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 1, 1, 2)
        row.setSpacing(2)
        row.addWidget(label)
        row.addStretch()
        for control in controls:
            control.setCursor(Qt.CursorShape.ArrowCursor)
            row.addWidget(control)
        move = self._move_button = self._button(f"Move {title}")
        # The down arrow already identifies the menu.
        move.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        move.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        move.setMenu(self._move_menu(move))
        row.addWidget(move)
        close = self._hide_button = self._button(f"Hide {title}")
        close.clicked.connect(visibility.trigger)
        row.addWidget(close)
        self._update_icons()

    def _update_icons(self) -> None:
        """Keep the chevron and close mark readable in both themes."""
        self._move_button.setIcon(
            self._icon(QLineF(3.5, 6, 8, 10.5), QLineF(8, 10.5, 12.5, 6)),
        )
        self._hide_button.setIcon(
            self._icon(QLineF(4, 4, 12, 12), QLineF(4, 12, 12, 4)),
        )

    def _icon(self, first: QLineF, second: QLineF) -> QIcon:
        image = QPixmap(64, 64)
        image.fill(Qt.GlobalColor.transparent)
        with QPainter(image) as painter:
            painter.scale(4, 4)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(self.palette().buttonText().color(), 1.5)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawLine(first)
            painter.drawLine(second)
        return QIcon(image)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        """Repaint the header controls when the color scheme changes."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._update_icons()

    def _button(self, name: str) -> QToolButton:
        """Keep each icon accessible to keyboard and screen reader users."""
        button = QToolButton(self)
        button.setAutoRaise(True)
        button.setAccessibleName(name)
        button.setToolTip(name)
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        button.setCursor(Qt.CursorShape.ArrowCursor)
        return button

    def _move_menu(self, button: QToolButton) -> QMenu:
        """Offer the same three edges without requiring a drag."""
        menu = QMenu(button)
        for label, area in _EDGES:
            action = menu.addAction(label)
            action.setCheckable(True)
            action.triggered.connect(
                lambda _checked=False, edge=area: self._move(edge),
            )
        menu.aboutToShow.connect(lambda: self._mark_edge(menu))
        return menu

    def _mark_edge(self, menu: QMenu) -> None:
        """Show where the pane is even if it was last moved by dragging."""
        current = self._window.dockWidgetArea(self._dock)
        for action, (_, area) in zip(menu.actions(), _EDGES, strict=True):
            action.setChecked(current == area)

    def _move(self, area: Area) -> None:
        """Let Qt split an occupied edge while keeping both panes visible."""
        if self._window.dockWidgetArea(self._dock) != area:
            self._window.addDockWidget(area, self._dock)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        """Paint a small six-dot grip using the current theme."""
        super().paintEvent(event)
        with QPainter(self) as painter:
            painter.setOpacity(0.6)
            for across in (4, 8):
                for down in (-5, -1, 3):
                    painter.fillRect(
                        across,
                        self.height() // 2 + down,
                        2,
                        2,
                        self.palette().windowText(),
                    )
