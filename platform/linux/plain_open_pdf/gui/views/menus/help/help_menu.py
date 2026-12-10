"""Help menu helpers for the PySide6 PDF window."""

# ruff: noqa: SLF001

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from PySide6.QtCore import QUrl
from PySide6.QtGui import QAction, QDesktopServices

from plain_open_pdf.gui.views.menus.help.feedback import add_feedback_action

if TYPE_CHECKING:
    from PySide6.QtCore import QObject
    from PySide6.QtWidgets import QMenu, QWidget

    from plain_open_pdf.gui.views.menus.menu_window_protocol import MenuWindow

APP_NAME = "PlainOpenPDF"
DISTRIBUTION = "plain-open-pdf"
#: The app's own pages on the website. The policy text lives there, not in
#: the app, so it cannot go out of date in an installed copy.
PRIVACY_POLICY_URL = "https://plaintxtoffice.com/apps/plain-open-pdf/privacy/"
TERMS_OF_SERVICE_URL = "https://plaintxtoffice.com/apps/plain-open-pdf/terms/"


def populate_help_menu(help_menu: QMenu, window: MenuWindow) -> None:
    """Populate the Help menu actions."""
    add_help_actions(window)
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

    window._about_action = QAction("About PlainOpenPDF", action_parent)
    window._about_action.triggered.connect(
        window._show_about_dialog,
    )
