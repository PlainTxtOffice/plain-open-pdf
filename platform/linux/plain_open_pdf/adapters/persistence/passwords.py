"""Remember PDF passwords exclusively in the desktop Secret Service."""

from __future__ import annotations

import logging
from contextlib import closing
from pathlib import Path

from keyring.backends.SecretService import Keyring
from keyring.errors import KeyringError

_KEYRING_ERRORS: tuple[type[Exception], ...] = (
    KeyringError, OSError, RuntimeError,
)
try:
    from secretstorage.exceptions import SecretStorageException

    _KEYRING_ERRORS += (SecretStorageException,)
except ImportError:
    # Keyring.priority reports an unavailable backend on non-Linux hosts.
    pass

logger = logging.getLogger(__name__)
_SERVICE = "com.plaintxtoffice.PlainOpenPDF"
# Pre-rename service name: "Open PDF" builds saved passwords under it.
_LEGACY_SERVICE = "com.plaintxtoffice.OpenPDF"


class DocumentPasswordStore:
    """Store credentials in the user's keyring, never in app files."""

    def __init__(self) -> None:
        """Select Secret Service explicitly, bypassing fallback backends."""
        self._backend: Keyring | None = None
        try:
            if Keyring.priority > 0:
                self._backend = Keyring()
        except _KEYRING_ERRORS:
            pass

    @staticmethod
    def _key(path: Path) -> str:
        """Preserve Linux filename case in credential identifiers."""
        return str(path.expanduser().resolve())

    def remember(self, *, path: Path, password: str) -> bool:
        """Return false when the desktop keyring cannot save the password."""
        if self._backend is None:
            return False
        try:
            self._backend.set_password(_SERVICE, self._key(path), password)
        except _KEYRING_ERRORS:
            logger.warning("Desktop keyring unavailable; password not saved")
            return False
        return True

    def recall(self, path: Path) -> str | None:
        """Return a saved password, or let the UI request one manually."""
        if self._backend is None:
            return None
        key = self._key(path)
        try:
            password = self._backend.get_password(_SERVICE, key)
            if password is None:
                password = self._adopt_legacy_password(self._backend, key)
            return password
        except _KEYRING_ERRORS:
            return None

    @staticmethod
    def _adopt_legacy_password(backend: Keyring, key: str) -> str | None:
        """Move a password saved before the rename to the current service.

        - The legacy entry is removed only after the new one is saved.
        """
        password = backend.get_password(_LEGACY_SERVICE, key)
        if password is None:
            return None
        try:
            backend.set_password(_SERVICE, key, password)
            backend.delete_password(_LEGACY_SERVICE, key)
        except _KEYRING_ERRORS:
            logger.warning("Desktop keyring unavailable; password not moved")
        return password

    def forget(self, path: Path) -> None:
        """Remove a saved password when the keyring is available."""
        if self._backend is None:
            return
        key = self._key(path)
        for service in (_SERVICE, _LEGACY_SERVICE):
            try:
                if self._backend.get_password(service, key) is not None:
                    self._backend.delete_password(service, key)
            except _KEYRING_ERRORS:
                logger.warning(
                    "Desktop keyring unavailable; password not removed",
                )

    def forget_all(self) -> int:
        """Remove every saved password and return how many there were.

        - The keyring is asked for the entries filed under this app's
          service names, so passwords of files that were since moved or
          deleted go too. Nothing else in the keyring is touched.
        """
        if self._backend is None:
            return 0
        count = 0
        try:
            collection = self._backend.get_preferred_collection()
            with closing(collection.connection):
                for service in (_SERVICE, _LEGACY_SERVICE):
                    for item in collection.search_items({"service": service}):
                        item.delete()
                        count += 1
        except _KEYRING_ERRORS:
            logger.warning(
                "Desktop keyring unavailable; saved passwords not removed",
            )
        return count

    def move(self, *, source_path: Path, target_path: Path) -> None:
        """Keep the old entry unless saving the renamed path succeeds."""
        if self._key(source_path) == self._key(target_path):
            return
        password = self.recall(source_path)
        if password is not None and self.remember(
            path=target_path, password=password,
        ):
            self.forget(source_path)
