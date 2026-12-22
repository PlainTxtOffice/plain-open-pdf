"""Adapt the viewer to the Windows display and color scheme."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QSize, Qt
from PySide6.QtGui import QGuiApplication, QPalette
from PySide6.QtWidgets import QWidget

if TYPE_CHECKING:
    from PySide6.QtWidgets import QLineEdit, QTextEdit

    from plain_open_pdf.gui.models.window_state import Appearance

_SCHEMES = {
    "light": Qt.ColorScheme.Light,
    "dark": Qt.ColorScheme.Dark,
}


def color_scheme(appearance: Appearance) -> Qt.ColorScheme:
    """Return the Qt color scheme for a saved appearance.

    - ``system`` gives ``Unknown``, which tells Qt to follow Windows.
    """
    return _SCHEMES.get(appearance, Qt.ColorScheme.Unknown)


def apply_appearance(appearance: Appearance) -> None:
    """Recolor every open window to match ``appearance``."""
    QGuiApplication.styleHints().setColorScheme(color_scheme(appearance))


def set_initial_size(window: QWidget, width: int, height: int) -> None:
    """Leave room for the window frame on small or scaled displays."""
    size = QSize(width, height)
    screen = window.screen()
    if screen is not None:
        size = size.boundedTo(screen.availableGeometry().size() * 0.9)
    window.resize(size)


def _update_hint_color(field: QWidget) -> None:
    palette = field.palette()
    color = palette.color(QPalette.ColorGroup.Active, QPalette.ColorRole.Text)
    # Qt's half-opacity black falls below 4.5:1 on a white background.
    color.setAlphaF(0.7)
    if palette.color(QPalette.ColorRole.PlaceholderText) != color:
        palette.setColor(QPalette.ColorRole.PlaceholderText, color)
        field.setPalette(palette)


class _HintPalette(QObject):
    """Keep hints readable when the app or Windows switches themes."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        """Refresh only the placeholder role when the field palette changes."""
        if event.type() == QEvent.Type.PaletteChange and isinstance(
            watched, QWidget
        ):
            _update_hint_color(watched)
        return False


def set_hint_text(field: QLineEdit | QTextEdit, text: str) -> None:
    """Show a readable hint until the user enters text."""
    field.setPlaceholderText(text)
    field.installEventFilter(_HintPalette(field))
    _update_hint_color(field)
