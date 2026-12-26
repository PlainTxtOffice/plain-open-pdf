"""Persistence facade for desktop state."""

from __future__ import annotations

import hashlib
import logging
import os
from typing import TYPE_CHECKING

from plain_open_pdf.adapters.persistence.passwords import DocumentPasswordStore
from plain_open_pdf.adapters.persistence.preferences import UiPreferencesStore
from plain_open_pdf.domains.document.pages.view_state import MAX_ZOOM, MIN_ZOOM

if TYPE_CHECKING:
    from pathlib import Path

_MAX_INDEX_DIGITS = 10
_MAX_ZOOM_BYTES = 32
logger = logging.getLogger(__name__)


class DesktopPersistence:
    """Coordinate local preferences, reading positions and PDF passwords."""

    def __init__(
        self,
        *,
        preferences_path: Path,
        passwords_path: Path,
    ) -> None:
        """Build the local persistence adapters used by the desktop app."""
        self._preferences = UiPreferencesStore(preferences_path)
        self._positions = preferences_path.with_name("reading-positions")
        self._passwords = DocumentPasswordStore(passwords_path)

    def load_preferences(self) -> dict[str, object]:
        """Return raw persisted desktop preferences."""
        return self._preferences.load()

    def save_preferences(self, settings: dict[str, bool | int | str]) -> None:
        """Persist desktop preferences."""
        self._preferences.save(settings)

    def _position_path(self, path: Path) -> Path:
        """Keep document names out of the reading history on disk."""
        key = os.fsencode(os.path.normcase(path))
        return self._positions / hashlib.sha256(key).hexdigest()

    def load_page_index(self, path: Path) -> int:
        """Start on the first page if the saved position is unavailable."""
        try:
            with self._position_path(path).open("rb") as stream:
                value = stream.read(_MAX_INDEX_DIGITS + 1)
        except OSError:
            return 0
        if len(value) > _MAX_INDEX_DIGITS or not value.isdigit():
            return 0
        return int(value)

    def save_page_index(self, path: Path, index: int) -> None:
        """Remember the last page without blocking close on a write error."""
        target = self._position_path(path)
        self._write_position(target, str(index) if index else None)

    def load_zoom(self, path: Path) -> float:
        """Use actual size for missing or invalid zoom records."""
        target = self._position_path(path).with_suffix(".zoom")
        try:
            with target.open("rb") as stream:
                value = stream.read(_MAX_ZOOM_BYTES + 1)
            zoom = float(value)
        except OSError, ValueError:
            return 1.0
        if len(value) > _MAX_ZOOM_BYTES or not MIN_ZOOM <= zoom <= MAX_ZOOM:
            return 1.0
        return zoom

    def save_zoom(self, path: Path, zoom: float) -> None:
        """Keep zoom independent of the page record, even on page one."""
        target = self._position_path(path).with_suffix(".zoom")
        self._write_position(target, str(zoom) if zoom != 1.0 else None)

    def _write_position(self, target: Path, value: str | None) -> None:
        """Remove defaults and tolerate an unavailable settings folder."""
        try:
            if value is None:
                target.unlink(missing_ok=True)
                return
            self._positions.mkdir(parents=True, exist_ok=True)
            target.write_text(value, encoding="utf-8")
        except OSError:
            logger.warning("Could not save reading position")

    def remember_password(self, *, path: Path, password: str) -> bool:
        """Persist a protected document password when supported."""
        return self._passwords.remember(path=path, password=password)

    def recall_password(self, path: Path) -> str | None:
        """Return a remembered password, if it remains valid."""
        return self._passwords.recall(path)

    def forget_password(self, path: Path) -> None:
        """Remove a remembered password."""
        self._passwords.forget(path)

    def forget_all_passwords(self) -> int:
        """Remove every remembered password and return how many there were."""
        return self._passwords.forget_all()

    def move_password(self, *, source_path: Path, target_path: Path) -> None:
        """Move a remembered password after a document rename."""
        self._passwords.move(source_path=source_path, target_path=target_path)
