"""List the app's keyboard shortcuts, read from its own menus.

The list is built from the menu commands each time it opens, so it always
matches what the keys really do.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

if TYPE_CHECKING:
    from PySide6.QtWidgets import QMenu, QMenuBar, QWidget

# Keys handled outside the menus: (place, command, keys).
PANE_KEYS = (
    ("Window", "Close PlainOpenPDF", "Alt+F4"),
    ("Find box", "Hide the search bar", "Esc"),
    ("Page view", "Copy selected text", "Ctrl+C"),
    ("Page view", "Previous page, in Single Page View", "Up"),
    ("Page view", "Next page, in Single Page View", "Down"),
    ("Page view", "Zoom in or out", "Ctrl+Mouse Wheel"),
)
# Space between a command and its shortcut. The Windows 11 style leaves none
# when that command is the menu's widest, so a long command ran into its key.
SHORTCUT_GAP = 28


def _plain(text: str) -> str:
    """Return a menu label without its access-key marker or ellipsis."""
    return text.replace("&", "").removesuffix("...")


def shortcut_rows(menu_bar: QMenuBar) -> list[tuple[str, str, str]]:
    """Return (menu, command, keys) for every menu command with a shortcut.

    - Commands keep their menu order, then the pane keys follow.
    - A command with more than one shortcut lists them all.
    """
    rows: list[tuple[str, str, str]] = []
    for menu_action in menu_bar.actions():
        menu = cast("QMenu | None", menu_action.menu())
        if menu is None:
            continue
        for action in menu.actions():
            keys = [
                sequence.toString(QKeySequence.SequenceFormat.NativeText)
                for sequence in action.shortcuts()
                if not sequence.isEmpty()
            ]
            if keys:
                rows.append(
                    (
                        _plain(menu_action.text()),
                        _plain(action.text()),
                        " or ".join(keys),
                    ),
                )
    rows.extend(PANE_KEYS)
    return rows


def leave_room_for_keys(menu: QMenu) -> None:
    """Widen ``menu`` so its widest command keeps a gap before its key."""
    if any(not action.shortcut().isEmpty() for action in menu.actions()):
        menu.setMinimumWidth(menu.sizeHint().width() + SHORTCUT_GAP)


class ShortcutsDialog(QDialog):
    """Show every keyboard shortcut in a read-only table."""

    def __init__(
        self,
        rows: list[tuple[str, str, str]],
        parent: QWidget | None = None,
    ) -> None:
        """Fill the table with ``rows`` of place, command, and keys."""
        super().__init__(parent)
        self.setWindowTitle("Keyboard Shortcuts")
        self.setMinimumSize(560, 400)
        layout = QVBoxLayout(self)
        self.table = QTableWidget(len(rows), 3, self)
        self.table.setObjectName("shortcutsTable")
        self.table.setHorizontalHeaderLabels(["Place", "Command", "Shortcut"])
        self.table.setAccessibleName("Keyboard shortcuts")
        self.table.verticalHeader().hide()
        self.table.setWordWrap(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows,
        )
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._columns_sized = False

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        """Fit the columns once and leave subsequent sizing to the reader."""
        super().showEvent(event)
        if self._columns_sized:
            return
        self._columns_sized = True

        # The Windows style can elide even the widest cell at its size
        # hint. Allow extra room for its insets at the current font size.
        self.table.resizeColumnsToContents()
        header = self.table.horizontalHeader()
        padding = self.table.fontMetrics().height()
        for column in range(header.count()):
            header.resizeSection(column, header.sectionSize(column) + padding)

        spare = self.table.viewport().width() - header.length()
        if spare > 0:
            header.resizeSection(1, header.sectionSize(1) + spare)


def show_shortcuts_dialog(menu_bar: QMenuBar) -> None:
    """Open the Keyboard Shortcuts window for ``menu_bar``'s menus."""
    dialog = ShortcutsDialog(shortcut_rows(menu_bar), menu_bar.window())
    dialog.exec()
    dialog.deleteLater()
