"""Presentation mapping for persisted desktop preferences."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Protocol, cast

from PySide6.QtWidgets import QMessageBox, QWidget

from plain_open_pdf.gui.models.window_state import PaneSettings
from plain_open_pdf.gui.views.appearance import apply_appearance
from plain_open_pdf.gui.views.dialogs.settings_dialog import (
    show_settings_dialog,
)

if TYPE_CHECKING:
    from pathlib import Path

    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QSlider, QStatusBar

    from plain_open_pdf.adapters.persistence.desktop import DesktopPersistence
    from plain_open_pdf.gui.models.window_state import Appearance


logger = logging.getLogger(__name__)


class _PersistenceHost(Protocol):
    """Describe the main-window API required by PersistenceMixin."""

    _persistence: DesktopPersistence
    _is_restoring_pane_visibility: bool
    _is_text_selection_mode: bool
    _thumbnails_on_left: bool
    _thumbnail_spacing: QSlider
    _appearance: Appearance
    _bookmarks_pane_action: QAction
    _thumbnails_pane_action: QAction
    _text_pane_action: QAction
    _notes_pane_action: QAction
    _browse_mouse_mode_action: QAction
    _text_selection_mouse_mode_action: QAction
    _bookmarks_left_side_action: QAction
    _thumbnails_left_side_action: QAction
    _remember_passwords_action: QAction
    _switch_tabs_with_wheel_action: QAction

    def statusBar(self) -> QStatusBar: ...  # noqa: N802
    def _apply_text_selection_mode(self) -> None: ...
    def _apply_side_pane_layout(self) -> None: ...
    def _load_pane_visibility_settings(self) -> PaneSettings: ...
    def _persist_pane_visibility_settings(self) -> None: ...
    def _set_appearance(self, appearance: Appearance) -> None: ...


class PersistenceMixin:
    """Map persisted desktop preferences to presentation state."""

    _appearance: Appearance = "system"

    def _restore_pane_visibility_settings(self: _PersistenceHost) -> None:
        settings = self._load_pane_visibility_settings()
        self._appearance = settings.appearance
        apply_appearance(self._appearance)
        self._is_restoring_pane_visibility = True
        try:
            self._bookmarks_pane_action.setChecked(settings.bookmarks_visible)
            self._thumbnails_pane_action.setChecked(settings.thumbnails_visible)
            if settings.thumbnail_spacing is not None:
                self._thumbnail_spacing.setValue(settings.thumbnail_spacing)
            self._text_pane_action.setChecked(settings.text_visible)
            self._notes_pane_action.setChecked(settings.notes_visible)
            self._remember_passwords_action.setChecked(
                settings.remember_passwords,
            )
            self._switch_tabs_with_wheel_action.setChecked(
                settings.switch_tabs_with_wheel,
            )
            self._is_text_selection_mode = True
            self._browse_mouse_mode_action.setChecked(True)
            self._text_selection_mouse_mode_action.setChecked(False)
            self._apply_text_selection_mode()
            self._thumbnails_on_left = settings.thumbnails_on_left
            self._bookmarks_left_side_action.setChecked(
                not self._thumbnails_on_left,
            )
            self._thumbnails_left_side_action.setChecked(
                self._thumbnails_on_left,
            )
            self._apply_side_pane_layout()
        finally:
            self._is_restoring_pane_visibility = False

    def _persist_pane_visibility_settings(self: _PersistenceHost) -> None:
        if self._is_restoring_pane_visibility:
            return
        settings = PaneSettings(
            bookmarks_visible=self._bookmarks_pane_action.isChecked(),
            thumbnails_visible=self._thumbnails_pane_action.isChecked(),
            text_visible=self._text_pane_action.isChecked(),
            notes_visible=self._notes_pane_action.isChecked(),
            text_selection_mode=self._is_text_selection_mode,
            thumbnails_on_left=self._thumbnails_on_left,
            thumbnail_spacing=self._thumbnail_spacing.value(),
            remember_passwords=self._remember_passwords_action.isChecked(),
            switch_tabs_with_wheel=(
                self._switch_tabs_with_wheel_action.isChecked()
            ),
            appearance=self._appearance,
        )
        self._persistence.save_preferences(settings.as_dict())

    def _set_appearance(
        self: _PersistenceHost,
        appearance: Appearance,
    ) -> None:
        """Recolor the app and remember the choice."""
        self._appearance = appearance
        apply_appearance(appearance)
        self._persist_pane_visibility_settings()

    def _show_settings_dialog(self: _PersistenceHost) -> None:
        show_settings_dialog(
            cast("QWidget", self),
            self._appearance,
            self._set_appearance,
        )

    def _load_pane_visibility_settings(self: _PersistenceHost) -> PaneSettings:
        return PaneSettings.from_dict(self._persistence.load_preferences())

    def _remember_document_password(
        self: _PersistenceHost,
        *,
        path: Path,
        password: str,
    ) -> None:
        if not self._remember_passwords_action.isChecked():
            return
        if not self._persistence.remember_password(
            path=path,
            password=password,
        ):
            logger.warning(
                "Remembered PDF passwords are unavailable on this platform.",
            )

    def _recall_document_password(
        self: _PersistenceHost,
        path: Path,
    ) -> str | None:
        return self._persistence.recall_password(path)

    def _forget_document_password(self: _PersistenceHost, path: Path) -> None:
        self._persistence.forget_password(path)

    def _forget_saved_passwords(self: _PersistenceHost) -> None:
        """Delete every saved PDF password after the user confirms."""
        response = QMessageBox.question(
            cast("QWidget", self),
            "Forget Saved Passwords",
            "Delete every PDF password saved on this PC?\n\n"
            "Protected PDFs will ask for their password again.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if response != QMessageBox.StandardButton.Yes:
            return
        count = self._persistence.forget_all_passwords()
        password_word = "password" if count == 1 else "passwords"
        self.statusBar().showMessage(
            f"Forgot {count} saved {password_word}.",
            5000,
        )

    def _move_remembered_document_password(
        self: _PersistenceHost,
        *,
        source_path: Path,
        target_path: Path,
    ) -> None:
        self._persistence.move_password(
            source_path=source_path,
            target_path=target_path,
        )
