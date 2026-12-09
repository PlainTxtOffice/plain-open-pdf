"""About dialog helper for PlainOpenPDF."""

from __future__ import annotations

from PySide6.QtWidgets import QMessageBox, QWidget


def show_about_plain_open_pdf_dialog(parent: QWidget) -> None:
    """Show the About PlainOpenPDF dialog."""
    QMessageBox.about(
        parent,
        "About PlainOpenPDF",
        "PlainOpenPDF\n\nA lightweight desktop PDF viewer and editor.",
    )
