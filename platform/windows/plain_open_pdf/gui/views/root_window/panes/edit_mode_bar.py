"""Keep the active editing mode visible above the scrolling PDF."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget


class EditModeBar(QWidget):
    """Show a compact editing cue with a direct way back to reading."""

    def __init__(self) -> None:
        """Use the system font and a standard keyboard-accessible button."""
        super().__init__()
        self.title = QLabel("Edit PDF")
        font = self.title.font()
        font.setBold(True)
        self.title.setFont(font)
        self.read_button = QPushButton("Back to Read")

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 3, 8, 3)
        row.setSpacing(8)
        row.addWidget(self.title)
        row.addStretch()
        row.addWidget(self.read_button)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        """Match the amber background to the theme without tinting controls."""
        palette = self.palette()
        light_text = (
            palette.windowText().color().lightness()
            > palette.window().color().lightness()
        )
        background = QColor("#704b0b" if light_text else "#ffdf96")
        with QPainter(self) as painter:
            painter.fillRect(event.rect(), background)
