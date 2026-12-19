"""Help menu helpers for the PySide6 PDF window."""

# ruff: noqa: SLF001

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from PySide6.QtCore import QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence

from plain_open_pdf.gui.views.dialogs.shortcuts_dialog import (
    show_shortcuts_dialog,
)
from plain_open_pdf.gui.views.menus.help.about_plain_open_pdf import (
    APP_NAME,
    DISTRIBUTION,
    PRIVACY_POLICY_URL,
    TERMS_OF_SERVICE_URL,
)
from plain_open_pdf.gui.views.menus.help.feedback import add_feedback_action

if TYPE_CHECKING:
    from PySide6.QtCore import QObject
    from PySide6.QtWidgets import QMenu, QWidget

    from plain_open_pdf.gui.views.menus.menu_window_protocol import MenuWindow


def populate_help_menu(help_menu: QMenu, window: MenuWindow) -> None:
    """Populate the Help menu actions."""
    add_help_actions(window)
    help_menu.addAction(window._keyboard_shortcuts_action)
    help_menu.addSeparator()
    add_feedback_action(
        help_menu, cast("QWidget", window), APP_NAME, DISTRIBUTION
    )
    help_menu.addSeparator()
    for title, address in (
        ("Privacy Policy", PRIVACY_POLICY_URL),
        ("Terms of Service", TERMS_OF_SERVICE_URL),
    ):
        action = QAction(title, cast("QObject", window))
        action.setStatusTip(f"Open {address} in your browser.")
        action.triggered.connect(
            lambda _checked=False, address=address: open_web_page(address),
        )
        help_menu.addAction(action)
    help_menu.addSeparator()
    help_menu.addAction(window._about_action)


def open_web_page(address: str) -> None:
    """Open one of the app's web pages in the default browser."""
    QDesktopServices.openUrl(QUrl(address))


def add_help_actions(window: MenuWindow) -> None:
    """Create Help menu actions."""
    action_parent = cast("QObject", window)

    window._keyboard_shortcuts_action = QAction(
        "Keyboard Shortcuts",
        action_parent,
    )
    window._keyboard_shortcuts_action.setShortcut(QKeySequence("Ctrl+/"))
    window._keyboard_shortcuts_action.triggered.connect(
        lambda: show_shortcuts_dialog(window.menuBar()),
    )

    window._about_action = QAction("About PlainOpenPDF", action_parent)
    window._about_action.triggered.connect(
        window._show_about_dialog,
    )
