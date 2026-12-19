"""Open a PDF dragged from the file manager onto the main window."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QTextEdit

if TYPE_CHECKING:
    from PySide6.QtCore import QMimeData
    from PySide6.QtGui import QDragEnterEvent, QDropEvent


def dropped_pdf(mime_data: QMimeData) -> Path | None:
    """Return the one local PDF being dragged, if there is exactly one."""
    urls = mime_data.urls()
    if len(urls) != 1 or not urls[0].isLocalFile():
        return None
    path = Path(urls[0].toLocalFile())
    if path.suffix.lower() != ".pdf" or not path.is_file():
        return None
    return path


class NotesTextEdit(QTextEdit):
    """Plain-text notes that leave dragged files to the window."""

    def canInsertFromMimeData(self, source: QMimeData) -> bool:  # noqa: N802
        """Refuse files, which Qt would insert as ``file:///`` addresses."""
        return not source.hasUrls() and super().canInsertFromMimeData(source)


class _FileDropHost(Protocol):
    """Describe the main-window API required by FileDropMixin."""

    def _open_path_in_tab(self, path: Path) -> None: ...


class FileDropMixin:
    """Open one PDF dropped anywhere on the window, in a tab."""

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        """Accept one local PDF unless a dialog is waiting for an answer."""
        if (
            QApplication.activeModalWidget() is None
            and dropped_pdf(event.mimeData()) is not None
        ):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dropEvent(  # noqa: N802
        self: _FileDropHost,
        event: QDropEvent,
    ) -> None:
        """Open the dropped PDF; the file itself is never moved.

        - Open it after the drop has finished, because the file manager waits
          for the drop and a password prompt would hold it up.
        """
        path = dropped_pdf(event.mimeData())
        if path is None:
            event.ignore()
            return
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        QTimer.singleShot(0, lambda: self._open_path_in_tab(path))
