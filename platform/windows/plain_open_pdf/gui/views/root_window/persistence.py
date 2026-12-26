"""Presentation mapping for persisted desktop preferences."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Protocol, cast

from plain_open_pdf.gui.models.window_state import PaneSettings
from plain_open_pdf.gui.views.appearance import apply_appearance
from plain_open_pdf.gui.views.dialogs.settings_dialog import SettingsDialog

if TYPE_CHECKING:
    from pathlib import Path

    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QSlider, QWidget

    from plain_open_pdf.adapters.persistence.desktop import DesktopPersistence
    from plain_open_pdf.gui.models.window_state import Appearance
    from plain_open_pdf.gui.views.root_window.navigation.view_panes import (
        PaneLayout,
    )


logger = logging.getLogger(__name__)


class _PersistenceHost(Protocol):
    """Describe the main-window API required by PersistenceMixin."""

    _persistence: DesktopPersistence
    _is_restoring_pane_visibility: bool
    _is_text_selection_mode: bool
    _panes: PaneLayout
    _thumbnail_spacing: QSlider
    _appearance: Appearance
    _bookmarks_pane_action: QAction
    _thumbnails_pane_action: QAction
    _text_pane_action: QAction
    _notes_pane_action: QAction
    _browse_mouse_mode_action: QAction
    _text_selection_mouse_mode_action: QAction
    _remember_passwords: bool
    _switch_tabs_with_wheel_action: QAction

    def _apply_text_selection_mode(self) -> None: ...
    def _load_pane_visibility_settings(self) -> PaneSettings: ...
    def _persist_pane_visibility_settings(self) -> None: ...
    def _set_appearance(self, appearance: Appearance) -> None: ...
    def _set_remember_passwords(self, *, checked: bool) -> None: ...


class PersistenceMixin:
    """Map persisted desktop preferences to presentation state."""

    _appearance: Appearance = "system"
    _remember_passwords: bool = False

    def _restore_pane_visibility_settings(self: _PersistenceHost) -> None:
        settings = self._load_pane_visibility_settings()
        self._appearance = settings.appearance
        apply_appearance(self._appearance)
        self._is_restoring_pane_visibility = True
        try:
            self._panes.restore(
                settings.pane_layout,
                thumbnails_on_left=settings.thumbnails_on_left,
            )
            self._bookmarks_pane_action.setChecked(settings.bookmarks_visible)
            self._thumbnails_pane_action.setChecked(settings.thumbnails_visible)
            if settings.thumbnail_spacing is not None:
                self._thumbnail_spacing.setValue(settings.thumbnail_spacing)
            self._text_pane_action.setChecked(settings.text_visible)
            self._notes_pane_action.setChecked(settings.notes_visible)
            self._remember_passwords = settings.remember_passwords
            self._switch_tabs_with_wheel_action.setChecked(
                settings.switch_tabs_with_wheel,
            )
            self._is_text_selection_mode = True
            self._browse_mouse_mode_action.setChecked(True)
            self._text_selection_mouse_mode_action.setChecked(False)
            self._apply_text_selection_mode()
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
            thumbnails_on_left=self._panes.thumbnails_on_left,
            pane_layout=self._panes.save(),
            thumbnail_spacing=self._thumbnail_spacing.value(),
            remember_passwords=self._remember_passwords,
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

    def _set_remember_passwords(
        self: _PersistenceHost,
        *,
        checked: bool,
    ) -> None:
        """Remember the user's choice without deleting saved passwords."""
        self._remember_passwords = checked
        self._persist_pane_visibility_settings()

    def _show_settings_dialog(self: _PersistenceHost) -> None:
        dialog = SettingsDialog(
            self._appearance,
            self._set_appearance,
            cast("QWidget", self),
        )
        dialog.bind_password_settings(
            remember=self._remember_passwords,
            choose=lambda value: self._set_remember_passwords(checked=value),
            forget=self._persistence.forget_all_passwords,
        )
        dialog.exec()
        dialog.deleteLater()

    def _load_pane_visibility_settings(self: _PersistenceHost) -> PaneSettings:
        return PaneSettings.from_dict(self._persistence.load_preferences())

    def _remember_document_password(
        self: _PersistenceHost,
        *,
        path: Path,
        password: str,
    ) -> None:
        if not self._remember_passwords:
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
