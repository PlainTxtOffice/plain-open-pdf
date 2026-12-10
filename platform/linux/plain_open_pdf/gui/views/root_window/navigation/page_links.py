"""Presentation behavior for links embedded in PDF pages."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import TYPE_CHECKING, cast
from urllib.parse import unquote

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox, QWidget

from plain_open_pdf.adapters.document.errors import PDF_IO_ERRORS
from plain_open_pdf.gui.views.rendering.page_surface import PageSurfaceLabel

if TYPE_CHECKING:
    from PySide6.QtCore import QPointF
    from PySide6.QtWidgets import QLabel

    from plain_open_pdf.application.document.session import PdfDocument
    from plain_open_pdf.domains.document.models import PdfPageLink


logger = logging.getLogger(__name__)

_WINDOWS_DRIVE_PREFIX_LENGTH = 2
_URI_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
#: The only URI schemes a link in a PDF may open outside the app.
_OPENED_URI_SCHEMES = frozenset({"http", "https", "mailto"})
_SHOWN_LINK_LENGTH = 200
#: File types that a Linux desktop runs or installs when asked to open
#: them, or that run code once opened. The Windows program types are here
#: too, because Wine registers itself to run them. A link in a PDF never
#: opens these.
_RUNNABLE_SUFFIXES = frozenset(
    [
        ".appimage",
        ".bash",
        ".bat",
        ".bin",
        ".cmd",
        ".com",
        ".csh",
        ".deb",
        ".desktop",
        ".exe",
        ".fish",
        ".flatpak",
        ".flatpakref",
        ".flatpakrepo",
        ".iso",
        ".jar",
        ".jnlp",
        ".js",
        ".ksh",
        ".lnk",
        ".msi",
        ".pl",
        ".ps1",
        ".py",
        ".pyw",
        ".rb",
        ".rpm",
        ".run",
        ".scr",
        ".sh",
        ".snap",
        ".so",
        ".url",
        ".zsh",
    ],
)
#: The permission bits that mark a file as a program.
_EXECUTE_BITS = 0o111


def _is_runnable(path: Path) -> bool:
    """Return whether opening a file could run it instead of showing it.

    - A file is treated as a program when its type is in
      `_RUNNABLE_SUFFIXES` or it carries an execute permission, which is how
      Linux marks scripts and programs that have no file extension.
    """
    if path.suffix.casefold() in _RUNNABLE_SUFFIXES:
        return True
    try:
        return path.is_file() and bool(path.stat().st_mode & _EXECUTE_BITS)
    except OSError:
        return True


def _shortened(text: str) -> str:
    """Return link text short enough to show in a message."""
    if len(text) <= _SHOWN_LINK_LENGTH:
        return text
    return f"{text[:_SHOWN_LINK_LENGTH]}..."


_LOCAL_FILE_HOSTS = frozenset({"", "localhost"})


def _names_another_computer(link_text: str) -> bool:
    """Return whether a file link names a share on another computer.

    - PDFs written on Windows carry such links as `\\\\server\\share` paths.
      Linux has no such paths, so the text is checked as written, before it
      could be mistaken for a file name beside the PDF.
    - A `file:` address with a host other than this computer counts too.
    """
    text = link_text.strip()
    if text.casefold().startswith("file:"):
        return QUrl(text).host().casefold() not in _LOCAL_FILE_HOSTS
    return text.startswith("\\\\") or (
        text.startswith("//") and not text.startswith("///")
    )


class PageLinkNavigationMixin:
    """Load, resolve, and activate links from rendered PDF pages."""

    if TYPE_CHECKING:
        _document: PdfDocument
        _page_labels: list[QLabel]

        def _label_index_for_page(
            self,
            page_index: int | None,
        ) -> int | None: ...
        def _apply_zoom(
            self,
            target_zoom: float,
            *,
            anchor_position: QPointF | None = None,
        ) -> None: ...
        def _sync_current_page_ui(self, *, scroll_to_page: bool) -> None: ...
        def _scroll_to_page_position(
            self,
            *,
            page_index: int,
            position: tuple[float, float] | None,
        ) -> None: ...
        def _show_error(self, message: str) -> None: ...
        def open_document_in_tab(self, path: Path) -> None:
            """Open the given PDF file in a new document tab."""
            ...

    def _ensure_page_links_loaded(self, page_index: int) -> None:
        """Load link hotspots for one visible page."""
        label_index = self._label_index_for_page(page_index)
        if label_index is None:
            return
        page_label = self._page_labels[label_index]
        if not isinstance(page_label, PageSurfaceLabel):
            return
        try:
            page_label.set_page_links(self._document.page_links(page_index))
        except PDF_IO_ERRORS:
            logger.exception(
                "Failed to load page links for page %d",
                page_index + 1,
            )
            page_label.set_page_links([])

    def _handle_page_link_activated(self, link: PdfPageLink) -> None:
        """Open an external link or navigate to an internal target page."""
        target = None
        if link.uri is None and link.file_path is None:
            self._apply_page_link_zoom(link)
            target = self._document.resolve_page_link_target(
                target_page_index=link.target_page_index,
                target_point=link.target_point,
                named_destination=link.named_destination,
            )
        if target is not None:
            self._navigate_to_page_link_target(target)
            return
        if link.uri is not None:
            self._open_page_link_uri(link.uri)
            return
        if link.file_path is not None:
            self._open_page_link_file_target(link)

    def _open_page_link_uri(self, uri: str) -> None:
        """Open a web or email address; refuse every other kind of URI.

        - A PDF comes from someone else, and its links are handed to
          the desktop to open. A `file:` address, a bare path, or a scheme that
          starts another program would let one click run something, so only
          the schemes in `_OPENED_URI_SCHEMES` are passed on.
        """
        address = uri.strip()
        scheme_match = _URI_SCHEME_RE.match(address)
        if scheme_match is None and address.casefold().startswith("www."):
            address = f"https://{address}"
            scheme_match = _URI_SCHEME_RE.match(address)
        scheme = "" if scheme_match is None else scheme_match.group(0)[:-1]
        url = QUrl(address)
        if scheme.casefold() not in _OPENED_URI_SCHEMES or not url.isValid():
            logger.warning("Refused to open a PDF link: %s", uri)
            self._show_error(
                "This link was not opened, because it is not a web or email "
                f"address:\n{_shortened(uri)}",
            )
            return
        QDesktopServices.openUrl(url)

    def _apply_page_link_zoom(self, link: PdfPageLink) -> None:
        if link.target_zoom is not None:
            self._apply_zoom(link.target_zoom)

    def _navigate_to_page_link_target(
        self,
        target: tuple[int, tuple[float, float] | None],
    ) -> None:
        target_page_index, target_position = target
        self._document.go_to_page(target_page_index)
        self._sync_current_page_ui(scroll_to_page=False)
        self._scroll_to_page_position(
            page_index=target_page_index,
            position=target_position,
        )

    def _open_page_link_file_target(self, link: PdfPageLink) -> None:
        if link.file_path is None:
            return
        if _names_another_computer(link.file_path):
            # A server the PDF's author chose is never contacted.
            logger.warning("Refused a PDF link to a network path.")
            self._show_error(
                "This link was not opened, because it points to a file on "
                f"another computer:\n{_shortened(link.file_path.strip())}",
            )
            return
        target_path = self._resolved_page_link_file_path(link.file_path)
        if target_path is None:
            return
        if not target_path.exists():
            self._show_error(f"Linked file not found:\n{target_path}")
            return
        if target_path.suffix.casefold() != ".pdf":
            self._open_other_linked_file(target_path)
            return
        self.open_document_in_tab(target_path)
        if self._document.source_path != target_path:
            return
        self._apply_page_link_zoom(link)
        target = self._document.resolve_page_link_target(
            target_page_index=link.target_page_index,
            target_point=link.target_point,
            named_destination=link.named_destination,
        )
        if target is not None:
            self._navigate_to_page_link_target(target)

    def _open_other_linked_file(self, target_path: Path) -> None:
        """Open a linked file that is not a PDF, once the user agrees.

        - The desktop opens a file with whatever program is set for its
          type, and for a program or script that can mean running it. Those
          files are refused outright; any other file is opened only after the
          user has seen its full path and said yes.
        """
        shown_path = _shortened(str(target_path))
        if _is_runnable(target_path):
            logger.warning("Refused a PDF link to a program or script.")
            self._show_error(
                "This link points to a program or script, which PlainOpenPDF "
                f"does not open:\n{shown_path}",
            )
            return
        response = QMessageBox.question(
            cast("QWidget", self),
            "Open Linked File",
            "This link opens a file that is not a PDF, in the program "
            f"your desktop uses for it:\n\n{shown_path}\n\n"
            "Open it only if you trust where this PDF came from. Open it?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if response == QMessageBox.StandardButton.Yes:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target_path)))

    def _resolved_page_link_file_path(self, raw_path: str) -> Path | None:
        stripped_path = raw_path.strip()
        if not stripped_path:
            return None
        if self._has_unsupported_page_link_scheme(stripped_path):
            logger.warning("Ignoring non-local PDF file link: %s", raw_path)
            return None
        if stripped_path.casefold().startswith("file:"):
            target_url = QUrl(stripped_path)
            local_file = target_url.toLocalFile()
            if not local_file:
                logger.warning(
                    "Ignoring invalid file URL in PDF link: %s",
                    raw_path,
                )
                return None
            target_path = Path(local_file)
        else:
            target_path = Path(unquote(stripped_path))
        source_path = self._document.source_path
        if not target_path.is_absolute():
            if source_path is None:
                return None
            target_path = source_path.parent / target_path
        try:
            return target_path.expanduser().resolve(strict=False)
        except OSError:
            logger.warning(
                "Ignoring invalid PDF file link target: %s",
                raw_path,
            )
            return None

    @staticmethod
    def _has_unsupported_page_link_scheme(path_text: str) -> bool:
        scheme_match = _URI_SCHEME_RE.match(path_text)
        if scheme_match is None:
            return False
        if (
            len(path_text) >= _WINDOWS_DRIVE_PREFIX_LENGTH
            and path_text[1] == ":"
            and path_text[0].isalpha()
        ):
            return False
        return not path_text.casefold().startswith("file:")
