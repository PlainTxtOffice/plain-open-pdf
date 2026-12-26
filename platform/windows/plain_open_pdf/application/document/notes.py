"""Notes stored as a document attachment."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plain_open_pdf.adapters.document.engine.content.attachments import (
    read_text_attachment,
    text_attachment_exists,
    write_text_attachment,
)
from plain_open_pdf.domains.document.properties.notes import NotesState

if TYPE_CHECKING:
    from plain_open_pdf.adapters.document.engine.document import (
        EngineDocument,
    )

NOTES_ATTACHMENT_NAME = "notes.txt"
LEGACY_NOTES_ATTACHMENT_NAME = "notes.md"
NOTES_ATTACHMENT_DESCRIPTION = "PlainOpenPDF document notes"


class DocumentNotes:
    """Coordinate attachment persistence with pure notes state."""

    def __init__(self) -> None:
        """Start with empty notes."""
        self._state = NotesState()

    def text(self) -> str:
        """Return the current notes text."""
        return self._state.text()

    def update(self, text: str) -> bool:
        """Update notes and report whether they changed."""
        return self._state.update(text)

    def is_saved(self) -> bool:
        """Return whether the notes match the last successful save."""
        return self._state.is_saved()

    def mark_saved(self) -> None:
        """Record the current text as saved after a successful PDF write."""
        self._state.mark_saved()

    def load(self, document: EngineDocument) -> None:
        """Seed notes text from the document's attachment, if present."""
        notes_attachment_name = NOTES_ATTACHMENT_NAME
        if not text_attachment_exists(
            document,
            name=notes_attachment_name,
        ):
            notes_attachment_name = LEGACY_NOTES_ATTACHMENT_NAME
        text = read_text_attachment(
            document,
            name=notes_attachment_name,
        )
        self._state.load(text)

    def _matches_attachment(self, document: EngineDocument) -> bool:
        """Check for an undone draft left behind by a copy or failed save."""
        if text_attachment_exists(document, name=LEGACY_NOTES_ATTACHMENT_NAME):
            return False
        if not self.text():
            return not text_attachment_exists(
                document,
                name=NOTES_ATTACHMENT_NAME,
            )
        stored = read_text_attachment(document, name=NOTES_ATTACHMENT_NAME)
        return stored == self.text()

    def flush(self, document: EngineDocument) -> None:
        """Apply pending note text to the in-memory PDF before saving."""
        if self.is_saved() and self._matches_attachment(document):
            return

        write_text_attachment(
            document,
            name=NOTES_ATTACHMENT_NAME,
            text=self._state.text(),
            description=NOTES_ATTACHMENT_DESCRIPTION,
        )
        write_text_attachment(
            document,
            name=LEGACY_NOTES_ATTACHMENT_NAME,
            text="",
            description=NOTES_ATTACHMENT_DESCRIPTION,
        )
