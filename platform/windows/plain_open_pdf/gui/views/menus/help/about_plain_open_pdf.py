"""About dialog helper for PlainOpenPDF."""

from __future__ import annotations

from PySide6.QtWidgets import QMessageBox, QWidget

from plain_open_pdf.gui.views.menus.help.feedback import app_version

_DISTRIBUTION = "plain-open-pdf"


def about_text() -> str:
    """Return the About dialog text, with the app version."""
    return (
        f"PlainOpenPDF\n\nVersion {app_version(_DISTRIBUTION)}\n\n"
        "A lightweight desktop PDF viewer and editor."
    )


def show_about_plain_open_pdf_dialog(parent: QWidget) -> None:
    """Show the About PlainOpenPDF dialog."""
    QMessageBox.about(parent, "About PlainOpenPDF", about_text())
