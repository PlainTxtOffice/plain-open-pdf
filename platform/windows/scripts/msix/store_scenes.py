# ruff: noqa: INP001, SLF001 - a standalone script that drives the window
"""Scenes for PlainOpenPDF's Microsoft Store screenshots.

Run by agent-workflow's `store_capture.py` through
scripts/msix/make_store_images.ps1. That script sets the Qt platform, scale
and color scheme, makes the temporary folder, shows the window off screen
and saves one `<scene>-<theme>.png` per scene. This file supplies what only
the app knows: its sample PDFs, where its settings go, and each scene.

- The sample PDFs come from the HTML files in `store_samples/`. They and the
  app's settings, remembered passwords, reading positions and OCR cache are
  written to the temporary folder, never to the owner's data.
- The window is always 1280x800: `make_window` shows it before it opens the
  report, so the capture script's `--size` option has no effect here.
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
from pathlib import Path

from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QImage,
    QPageSize,
    QPainter,
    QPdfWriter,
    QTextDocument,
)
from PySide6.QtTest import QTest
from store_capture import SceneUnavailable, settle, show_offscreen

import plain_open_pdf.gui.views.root_window.window as window_module
import plain_open_pdf_engine
from plain_open_pdf.adapters.ocr.engine import create_engine_ocr_backend
from plain_open_pdf.gui.app import MainWindow
from plain_open_pdf.gui.views.rendering.page_surface import PageSurfaceLabel

APP_NAME = "PlainOpenPDF"
WINDOW_SIZE = (1280, 800)

_SAMPLES = Path(__file__).parent / "store_samples"
_REPORT = "Annual Report 2026.pdf"
_OTHER_DOCUMENTS = ("Planting Calendar.pdf", "Volunteer Handbook.pdf")
#: The sample that the `ocr` scene turns into a scanned page.
_SCAN_SOURCE = "volunteer-handbook.html"
_SCAN = "Scanned Handbook.pdf"
#: A scan's resolution in dots per inch, and how far its page is turned.
_SCAN_DPI = 300
_SCAN_TURN_DEGREES = 0.6
#: A4 in points. The samples give their lengths in px, so one px is a point.
_PAGE_SIZE = QSizeF(595, 842)
_PAGE_MARGIN = 62
#: The width of the thumbnails pane in the `pages` scene.
_WIDE_THUMBNAILS = 230
_TITLE = re.compile(r"<title>(.*?)</title>")
#: A heading of a sample: its level and its text.
_HEADING = re.compile(r'<p class="h([12])"[^>]*>(.*?)</p>')
_NOTES = """\
Annual meeting: last Sunday of January, in the garden shed.

- Check the harvest totals on page 3 against the shed log.
- Ask the compost team for this year's temperature log.
- Print 30 copies for members without email.
"""


def prepare(folder: Path) -> None:
    """Point the app's saved data at `folder` and write the sample PDFs.

    - Reading positions and zoom are kept beside the settings file, so
      they go to `folder` with it.
    """
    window_module._PANE_SETTINGS_PATH = folder / "ui-state.json"
    window_module._DOCUMENT_PASSWORDS_PATH = folder / "passwords.json"
    window_module._OCR_CACHE_DIRECTORY = folder / "ocr-cache"
    _write_documents(folder)


def before_scene(folder: Path) -> None:
    """Give the next window fresh settings in the theme being captured.

    - A window must not restore the panes, the page or the zoom of the
      scene before it.
    - The app's own Appearance setting decides its colors. Left at System
      it would follow this PC's Windows, not the theme asked for.
    """
    shutil.rmtree(folder / "reading-positions", ignore_errors=True)
    settings = {"appearance": os.environ["STORE_CAPTURE_THEME"]}
    window_module._PANE_SETTINGS_PATH.write_text(
        json.dumps(settings),
        encoding="utf-8",
    )


def make_window(folder: Path) -> MainWindow:
    """Show a new main window with the sample report open.

    - Hides the extracted-text and notes panes, as their View menu
      entries do, so the pages get the room.
    """
    window = MainWindow()
    show_offscreen(window, WINDOW_SIZE)
    window._text_pane_action.setChecked(False)
    window._notes_pane_action.setChecked(False)
    window._open_path_in_tab(folder / _REPORT)
    settle(window)
    return window


def idle(window: MainWindow) -> bool:
    """Return whether pages and thumbnails have finished rendering."""
    return not (
        window._pending_page_indexes
        or window._pending_page_regions
        or window._pending_base_pages
        or window._thumbnail_pending_pages
    )


def close(window: MainWindow) -> None:
    """Close a window and its PDFs without saving their changes."""
    window._release_background_render_handles()
    for session in window._tab_sessions:
        session.document.close_document()
    window.hide()
    window.deleteLater()


def _write_documents(folder: Path) -> None:
    """Write each HTML sample as an A4 PDF with bookmarks for its headings."""
    style_sheet = (_SAMPLES / "style.css").read_text(encoding="utf-8")
    for source in sorted(_SAMPLES.glob("*.html")):
        markup = source.read_text(encoding="utf-8")
        title = _TITLE.findall(markup)[0]
        path = folder / f"{title}.pdf"
        writer = QPdfWriter(str(path))
        writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        writer.setTitle(title)
        document = QTextDocument()
        document.setDefaultStyleSheet(style_sheet)
        document.setHtml(markup)
        document.setPageSize(_PAGE_SIZE)
        frame_format = document.rootFrame().frameFormat()
        frame_format.setMargin(_PAGE_MARGIN)
        document.rootFrame().setFrameFormat(frame_format)
        document.print_(writer)
        del writer  # Finishes the file before the engine opens it.
        _add_bookmarks(path, markup)


def _add_bookmarks(path: Path, markup: str) -> None:
    """Add an outline entry for each heading of `markup`.

    - QPdfWriter cannot write an outline, so the app's PDF engine adds it.
    - Headings are looked up in page order; each must fit on one line.
    """
    pdf = plain_open_pdf_engine.Document.open(path)
    page_texts = [pdf.page_text(index) for index in range(pdf.page_count)]
    outline: list[tuple[int, str, int | None]] = []
    page_index = 0
    for level, heading in _HEADING.findall(markup):
        title = html.unescape(heading)
        while title not in page_texts[page_index]:
            page_index += 1
        outline.append((int(level), title, page_index))
    pdf.set_outline(outline)
    path.write_bytes(pdf.save())


def _show_page(window: MainWindow, page_number: int, offset: int = 0) -> None:
    """Fit the pages to the view's width and scroll to the top of one."""
    settle(window)  # Pane changes must reach the layout first.
    window._fit_width_action.trigger()
    settle(window)
    _scroll_to_page(window, page_number, offset)


def _scroll_to_page(
    window: MainWindow,
    page_number: int,
    offset: int = 0,
) -> None:
    """Scroll the view to `offset` pixels below the top of a page.

    - Moves the scroll bar, as dragging it does. The page selector,
      bookmarks and thumbnails stop at the least scrolling that shows the
      page, which is its lower part when it is taller than the view.
    """
    margin = window._document_layout.contentsMargins().top()
    top = _page_surface(window, page_number).y() - margin
    window._document_scroll_area.verticalScrollBar().setValue(top + offset)
    settle(window)


def _page_surface(window: MainWindow, page_number: int) -> PageSurfaceLabel:
    """Return the widget that shows a page in the view."""
    index = window._label_index_for_page(page_number - 1)
    label = None if index is None else window._page_labels[index]
    if not isinstance(label, PageSurfaceLabel):
        msg = f"Page {page_number} has no page surface."
        raise TypeError(msg)
    return label


def _select_region(
    window: MainWindow,
    page_number: int,
    first_word: str,
    last_word: str,
) -> None:
    """Select the page region from one word to another, as a drag does."""
    boxes = {
        word[4]: word[:4]
        for word in window._document.page_words(page_number - 1)
    }
    left, top = boxes[first_word][:2]
    right, bottom = boxes[last_word][2:]
    _page_surface(window, page_number).select_region_rectangle(
        (left - 3, top - 3, right + 3, bottom + 3),
    )


def _report_path(window: MainWindow) -> Path:
    """Return where the open sample report is; the other samples sit by it."""
    path = window._document.source_path
    if path is None:
        msg = "The report is not open."
        raise ValueError(msg)
    return path


def reading(window: MainWindow) -> None:
    """Show the report's first page with bookmarks and thumbnails."""
    _show_page(window, 1)


def search(window: MainWindow) -> None:
    """Search the report for a word from the page that uses it most.

    Unavailable when Find shows no search bar or the search finds nothing.
    """
    _show_page(window, 4)
    window._find_action.trigger()
    window._search_input.setText("compost")
    # The search starts once typing has paused.
    QTest.qWait(2 * window._search_debounce_timer.interval())
    settle(window)
    if window._search_bar.isHidden() or not window._search.matches:
        msg = "the search bar did not appear after Find"
        raise SceneUnavailable(msg)
    # Showing the matches redraws the pages from the top of the document.
    _scroll_to_page(window, 4)


def tabs(window: MainWindow) -> None:
    """Open two more documents in tabs and return to the report."""
    report_path = _report_path(window)
    for name in _OTHER_DOCUMENTS:
        window._open_path_in_tab(report_path.with_name(name))
    window._document_tabs.setCurrentIndex(0)
    _show_page(window, 3)


def redact(window: MainWindow) -> None:
    """Remove one figure in Edit PDF mode and select a row to remove next.

    - Scrolls after the removal: it leaves the page selector on another
      page than the one in view until the view is scrolled.
    - Enters Edit PDF mode again after the removal: the pages it redraws
      take no selection until then.
    """
    _show_page(window, 7, offset=40)
    window._edit_pdf_action.trigger()
    _select_region(window, 7, "$1,170", "$1,170")
    window._remove_selected_text_action.trigger()
    settle(window)
    _scroll_to_page(window, 7)
    window._edit_pdf_action.trigger()
    _select_region(window, 7, "Neighborhood", "$2,500")


def pages(window: MainWindow) -> None:
    """Rotate one page from a wide thumbnails pane and select the one before.

    - Moves the thumbnails pane to the left side, as dragging its header
      there does, and widens it, as dragging its divider does.
    - Rotates with the handler of the thumbnail menu's Rotate Right entry.
    - Uses Single Page View: in the continuous view a rotated page widens
      the scrolled area, and Fit Width then leaves the other pages off
      center.
    """
    window._bookmarks_pane_action.setChecked(False)
    pane = window._panes.thumbnails
    window.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, pane)
    window._single_page_view_action.setChecked(True)
    settle(window)
    window.resizeDocks([pane], [_WIDE_THUMBNAILS], Qt.Orientation.Horizontal)
    settle(window)
    window._rotate_thumbnail_page(2)
    thumbnails = window._thumbnail_list
    thumbnails.setCurrentRow(1)
    _show_page(window, 2)
    scroll_bar = thumbnails.verticalScrollBar()
    scroll_bar.setValue(
        scroll_bar.value()
        + thumbnails.visualItemRect(thumbnails.item(1)).top(),
    )


def _write_scan(path: Path) -> None:
    """Write the first page of a sample as a scan: one gray image, no text.

    - The page is drawn slightly turned on off-white paper, as a scanner
      gives it, so the PDF has no text until the app recognizes it.
    """
    document = QTextDocument()
    document.setDefaultStyleSheet(
        (_SAMPLES / "style.css").read_text(encoding="utf-8"),
    )
    document.setHtml((_SAMPLES / _SCAN_SOURCE).read_text(encoding="utf-8"))
    document.setPageSize(_PAGE_SIZE)
    frame_format = document.rootFrame().frameFormat()
    frame_format.setMargin(_PAGE_MARGIN)
    document.rootFrame().setFrameFormat(frame_format)
    scale = _SCAN_DPI / 72
    width = round(_PAGE_SIZE.width() * scale)
    height = round(_PAGE_SIZE.height() * scale)
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(0xFFF6F4EE)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.translate(width / 2, height / 2)
    painter.rotate(_SCAN_TURN_DEGREES)
    painter.translate(-width / 2, -height / 2)
    painter.scale(scale, scale)
    document.drawContents(
        painter,
        QRectF(0, 0, _PAGE_SIZE.width(), _PAGE_SIZE.height()),
    )
    painter.end()
    image = image.convertToFormat(QImage.Format.Format_Grayscale8)
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    writer.setResolution(_SCAN_DPI)
    writer.setTitle("Scanned Handbook")
    page_painter = QPainter(writer)
    page_painter.drawImage(QRectF(0, 0, writer.width(), writer.height()), image)
    page_painter.end()
    del writer  # Finishes the file before the engine opens it.


def ocr(window: MainWindow) -> None:
    """Recognize the text of a scanned page and show it in the text pane.

    - The scan opens in a second tab with the app's own OCR engine, as
      `Recognize Text on This Page` uses it.
    - Unavailable when the engine returns no text.
    """
    scan_path = _report_path(window).with_name(_SCAN)
    _write_scan(scan_path)
    window._ocr_backend = create_engine_ocr_backend()
    window._open_path_in_tab(scan_path)
    window._text_pane_action.setChecked(True)
    _show_page(window, 1)
    window._run_ocr_for_current_page()
    for _ in range(600):
        QTest.qWait(100)
        if not window._ocr.active:
            break
    settle(window)
    if not window._document.ocr_results():
        msg = "text recognition returned no text"
        raise SceneUnavailable(msg)
    _show_page(window, 1)


def notes(window: MainWindow) -> None:
    """Type plain-text notes into the notes pane."""
    window._notes_pane_action.setChecked(True)
    _show_page(window, 8)
    window._notes_text.setPlainText(_NOTES)


SCENES = {
    "reading": reading,
    "search": search,
    "tabs": tabs,
    "redact": redact,
    "pages": pages,
    "notes": notes,
    "ocr": ocr,
}
