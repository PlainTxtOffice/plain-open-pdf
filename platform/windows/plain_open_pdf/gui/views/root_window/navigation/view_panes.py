"""Dock the reading panes around the document without detached windows."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QDockWidget, QMainWindow

from plain_open_pdf.gui.views.root_window.panes.pane_header import PaneHeader

if TYPE_CHECKING:
    from collections.abc import Callable

    from PySide6.QtWidgets import QWidget

Area = Qt.DockWidgetArea
_LAYOUT_VERSION = 1
_MAX_LAYOUT_CHARS = 32_768
_MAX_RESIZE_ROOM = 48
_MIN_SPLIT_COLUMNS = 2


def _split_widths(
    widths: list[int],
    minimums: list[int],
    spare: int,
) -> list[int]:
    """Share existing space before borrowing any width from the PDF."""
    room = sum(widths) - sum(minimums)
    margin = min(_MAX_RESIZE_ROOM, (room + spare) // len(widths))
    targets = [
        max(width, minimum + margin)
        for width, minimum in zip(widths, minimums, strict=True)
    ]
    needed = sum(targets) - sum(widths)
    for index, minimum in enumerate(minimums):
        available = targets[index] - minimum - margin
        transfer = min(needed, available)
        targets[index] -= transfer
        needed -= transfer
    return targets


class PaneLayout:
    """Own the four docks and their shared, window-wide arrangement."""

    def __init__(
        self,
        window: QMainWindow,
        changed: Callable[[], None],
    ) -> None:
        """Allow splits in both directions, without tabbing panes together."""
        self._window = window
        self._changed = changed
        self._docks: dict[str, QDockWidget] = {}
        window.setDockOptions(QMainWindow.DockOption.AllowNestedDocks)
        window.setCorner(Qt.Corner.BottomLeftCorner, Area.LeftDockWidgetArea)
        window.setCorner(Qt.Corner.BottomRightCorner, Area.RightDockWidgetArea)

    def add(
        self,
        title: str,
        body: QWidget,
        area: Area,
        *controls: QWidget,
    ) -> QAction:
        """Attach a draggable header and return the View menu toggle."""
        dock = QDockWidget(title, self._window)
        dock.setObjectName(title.lower().replace(" ", "-") + "-dock")
        dock.setAllowedAreas(
            Area.LeftDockWidgetArea
            | Area.BottomDockWidgetArea
            | Area.RightDockWidgetArea,
        )
        dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable)
        dock.setWidget(body)
        action = QAction(title, dock)
        action.setCheckable(True)
        action.setChecked(True)
        action.toggled.connect(dock.setVisible)
        action.toggled.connect(lambda: self._dock_changed(dock))
        dock.setTitleBarWidget(
            PaneHeader(dock, action, self._window, *controls),
        )
        self._window.addDockWidget(area, dock)
        self._docks[title] = dock
        dock.dockLocationChanged.connect(partial(self._dock_changed, dock))
        return action

    def _dock_changed(
        self,
        dock: QDockWidget,
        area: Area | None = None,
    ) -> None:
        """Wait for Qt to finish placing a moved or newly visible pane."""
        if area == Area.NoDockWidgetArea or not self._all_docked():
            return
        if not dock.isHidden():
            moved = area is not None and self._window.isVisible()
            adjust = partial(self._allow_side_resize, dock, moved=moved)
            QTimer.singleShot(0, dock, adjust)
        self._changed()

    def _allow_side_resize(self, dock: QDockWidget, *, moved: bool) -> None:
        """Leave room for a divider to move in either direction."""
        window = self._window
        if not dock.isVisible() or not self._all_docked():
            return
        area = window.dockWidgetArea(dock)
        if area not in (Area.LeftDockWidgetArea, Area.RightDockWidgetArea):
            return
        # Only panes crossing this row share its horizontal space.
        down = dock.geometry().center().y()
        columns = [
            pane
            for pane in self._docks.values()
            if pane.isVisible()
            and window.dockWidgetArea(pane) == area
            and pane.y() <= down <= pane.geometry().bottom()
        ]
        if len(columns) < _MIN_SPLIT_COLUMNS:
            return
        minimums = [pane.minimumSizeHint().width() for pane in columns]
        widths = [pane.width() for pane in columns]
        # Keep saved widths unless the entire row was locked at its minimum.
        if not moved and sum(widths) > sum(minimums):
            return
        document = window.centralWidget()
        if document is None:
            return
        # Keep most of the reading area free even on a small screen.
        spare = max(0, document.width() - document.minimumSizeHint().width())
        targets = _split_widths(widths, minimums, spare // 4)
        if targets != widths:
            window.resizeDocks(columns, targets, Qt.Orientation.Horizontal)

    def _all_docked(self) -> bool:
        """Reject temporary, detached or unsupported pane placements."""
        return all(
            not dock.isFloating()
            and dock.isAreaAllowed(self._window.dockWidgetArea(dock))
            for dock in self._docks.values()
        )

    @property
    def thumbnails(self) -> QDockWidget:
        """Return the dock whose orientation determines the preview strip."""
        return self._docks["Thumbnails"]

    @property
    def thumbnails_on_left(self) -> bool:
        """Keep the previous side preference readable by older builds."""
        area = self._window.dockWidgetArea(self.thumbnails)
        return area == Area.LeftDockWidgetArea

    def save(self) -> str:
        """Keep split positions, pane order and sizes in the local settings."""
        return self._window.saveState(_LAYOUT_VERSION).data().hex()

    def restore(self, layout: str | None, *, thumbnails_on_left: bool) -> None:
        """Honor the previous side preference until a dock layout is saved."""
        if layout and len(layout) <= _MAX_LAYOUT_CHARS:
            try:
                data = QByteArray(bytes.fromhex(layout))
            except ValueError:
                data = QByteArray()
            original = self._window.saveState(_LAYOUT_VERSION)
            if data and self._window.restoreState(data, _LAYOUT_VERSION):
                if self._all_docked():
                    return
                self._window.restoreState(original, _LAYOUT_VERSION)
        if thumbnails_on_left:
            self._window.addDockWidget(Area.LeftDockWidgetArea, self.thumbnails)
            self._window.addDockWidget(
                Area.RightDockWidgetArea,
                self._docks["Bookmarks"],
            )
        self._window.resizeDocks(
            [self._docks["Extracted Text"], self._docks["Notes"]],
            [120, 120],
            Qt.Orientation.Vertical,
        )
