"""Tools for the active PDF."""

# ruff: noqa: SLF001

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PySide6.QtWidgets import QMenu

    from plain_open_pdf.gui.views.menus.menu_window_protocol import MenuWindow


def populate_tools_menu(tools_menu: QMenu, window: MenuWindow) -> None:
    """Group text recognition commands by the pages they process."""
    recognize = tools_menu.addMenu("Recognize Scanned Text")
    window._run_ocr_page_action = recognize.addAction("Current Page")
    window._run_ocr_page_action.triggered.connect(
        window._run_ocr_for_current_page,
    )
    window._run_ocr_document_action = recognize.addAction("Entire Document")
    window._run_ocr_document_action.triggered.connect(
        window._run_ocr_for_document,
    )
