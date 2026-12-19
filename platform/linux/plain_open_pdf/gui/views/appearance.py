"""Show the app light, dark, or following the desktop's color scheme."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

if TYPE_CHECKING:
    from plain_open_pdf.gui.models.window_state import Appearance

_SCHEMES = {
    "light": Qt.ColorScheme.Light,
    "dark": Qt.ColorScheme.Dark,
}


def color_scheme(appearance: Appearance) -> Qt.ColorScheme:
    """Return the Qt color scheme for a saved appearance.

    - ``system`` gives ``Unknown``, which tells Qt to follow the desktop.
    """
    return _SCHEMES.get(appearance, Qt.ColorScheme.Unknown)


def apply_appearance(appearance: Appearance) -> None:
    """Recolor every open window to match ``appearance``."""
    QGuiApplication.styleHints().setColorScheme(color_scheme(appearance))
