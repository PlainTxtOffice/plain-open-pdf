"""Opening, closing, and saving documents with the PDF engine."""

from __future__ import annotations

import os
import threading
from contextlib import suppress
from typing import TYPE_CHECKING
from uuid import uuid4

import plain_open_pdf_engine

from plain_open_pdf.adapters.document.engine.document import EngineDocument
from plain_open_pdf.domains.document.errors import (
    IncorrectPasswordError,
    PasswordRequiredError,
)
from plain_open_pdf.domains.document.models import ContinuousPageResult

if TYPE_CHECKING:
    from pathlib import Path

    from plain_open_pdf.adapters.document.engine.document import EnginePage


def _temporary_pdf_path(path: Path) -> Path:
    while True:
        temporary_path = path.with_name(
            f".{path.stem}.{uuid4().hex}{path.suffix}.tmp",
        )
        if not temporary_path.exists():
            return temporary_path


def _backup_pdf_path(path: Path) -> Path:
    while True:
        backup_path = path.with_name(
            f".{path.stem}.{uuid4().hex}{path.suffix}.bak",
        )
        if not backup_path.exists():
            return backup_path


def open_document(
    path: Path,
    *,
    password: str | None = None,
) -> EngineDocument:
    """Open a PDF document from disk.

    Raises:
        PasswordRequiredError: The PDF needs a password and none was given.
        IncorrectPasswordError: The password given is wrong.

    """
    try:
        return EngineDocument.open(path, password=password)
    except plain_open_pdf_engine.PasswordRequired as error:
        if password is not None:
            msg = "The provided PDF password is incorrect."
            raise IncorrectPasswordError(msg) from error
        msg = "This PDF is password-protected and requires a password to open."
        raise PasswordRequiredError(msg) from error


#: Passwords of the protected PDFs that are open, by normalized path. They
#: are kept in memory only, for background work that opens the same file.
_OPEN_PASSWORDS: dict[str, str] = {}
_OPEN_PASSWORDS_LOCK = threading.Lock()


def _open_password_key(path: Path) -> str:
    return os.path.normcase(path.expanduser().resolve(strict=False))


def remember_open_password(path: Path, password: str | None) -> None:
    """Record the password an open PDF was opened with, or that it has none.

    - Rendering, search, and OCR run on other threads and open the file
      again there; without its password a protected PDF cannot be read.
    """
    key = _open_password_key(path)
    with _OPEN_PASSWORDS_LOCK:
        if password is None:
            _OPEN_PASSWORDS.pop(key, None)
        else:
            _OPEN_PASSWORDS[key] = password


def forget_open_password(path: Path) -> None:
    """Drop the password kept for a PDF that is no longer open."""
    remember_open_password(path, None)


def open_background_document(path: Path) -> EngineDocument:
    """Open an already open PDF again for background work.

    Raises:
        PasswordRequiredError: The PDF is protected and is not open.
        IncorrectPasswordError: The file's password changed on disk.

    """
    with _OPEN_PASSWORDS_LOCK:
        password = _OPEN_PASSWORDS.get(_open_password_key(path))
    return open_document(path, password=password)


def close_document(document: EngineDocument | None) -> None:
    """Close a document when one is open."""
    if document is not None:
        document.close()


def _write_document(document: EngineDocument, path: Path) -> None:
    """Write the document to `path`, keeping its encryption.

    - The bytes are opened again before they are written, so a file the
      engine cannot read back never replaces a good one.
    """
    data = document.native.save()
    with suppress(plain_open_pdf_engine.PasswordRequired):
        plain_open_pdf_engine.Document(data)
    path.write_bytes(data)


def save_document_copy(document: EngineDocument, path: Path) -> None:
    """Write document changes to a target path via an atomic replace."""
    temporary_path = _temporary_pdf_path(path)
    try:
        _write_document(document, temporary_path)
        temporary_path.replace(path)
    except BaseException:
        with suppress(OSError):
            temporary_path.unlink(missing_ok=True)
        raise


def save_continuous_page_copy(
    document: EngineDocument,
    path: Path,
    *,
    trim_blank_space: bool,
    password: str | None = None,
) -> ContinuousPageResult:
    """Write a copy of the document with its pages joined into one tall page.

    - The pages are joined in a second copy of the document held in
      memory, so the open document keeps its pages.
    - The copy includes the open document's unsaved changes and keeps
      its encryption.
    """
    joined = EngineDocument.from_bytes(
        document.native.save(),
        password=password,
    )
    pages, placed, blank = joined.native.join_pages(
        trim_blank_space=trim_blank_space,
    )
    temporary_path = _temporary_pdf_path(path)
    try:
        _write_document(joined, temporary_path)
        temporary_path.replace(path)
    except BaseException:
        with suppress(OSError):
            temporary_path.unlink(missing_ok=True)
        raise
    return ContinuousPageResult(
        pages=pages,
        joined=placed,
        blank_left_out=blank,
    )


def save_document_in_place(document: EngineDocument, path: Path) -> None:
    """Write document changes back to the opened file via a safe replace.

    - The document is closed only once the file is replaced. When the save
      fails, for example because another program holds the file, it stays
      open with its unsaved changes, so the save can be tried again.
    - The engine keeps the whole file in memory and holds no lock on it,
      so the file can be replaced while the document is open.
    """
    temporary_path = _temporary_pdf_path(path)
    backup_path = _backup_pdf_path(path)
    source_backed_up = False
    try:
        _write_document(document, temporary_path)
        path.replace(backup_path)
        source_backed_up = True
        temporary_path.replace(path)
    except BaseException:
        with suppress(OSError):
            temporary_path.unlink(missing_ok=True)
        if source_backed_up and backup_path.exists() and not path.exists():
            backup_path.replace(path)
        raise
    document.close()
    with suppress(OSError):
        backup_path.unlink(missing_ok=True)


def unreadable_object_count(document: EngineDocument) -> int:
    """Return how many damaged objects a save of the document leaves out."""
    return document.native.unreadable_objects()


def load_document_page(document: EngineDocument, page_index: int) -> EnginePage:
    """Load an engine page for an application workflow."""
    return document.load_page(page_index)
