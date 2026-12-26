"""View menu helpers for the PySide6 PDF window."""

# ruff: noqa: SLF001

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from PySide6.QtGui import QAction, QActionGroup

if TYPE_CHECKING:
    from PySide6.QtCore import QObject
    from PySide6.QtWidgets import QMenu

    from plain_open_pdf.gui.views.menus.menu_window_protocol import MenuWindow


def populate_view_menu(view_menu: QMenu, window: MenuWindow) -> None:
    """Populate the View menu actions."""
    view_menu.addAction(window._actual_size_action)
    view_menu.addAction(window._fit_width_action)
    view_menu.addAction(window._fit_page_action)
    view_menu.addAction(window._single_page_view_action)
    view_menu.addSeparator()
    add_mouse_mode_actions(window)
    view_menu.addAction(window._browse_mouse_mode_action)
    view_menu.addSeparator()
    view_menu.addAction(window._bookmarks_pane_action)
    view_menu.addAction(window._thumbnails_pane_action)
    view_menu.addAction(window._text_pane_action)
    view_menu.addAction(window._notes_pane_action)
    view_menu.addSeparator()
    add_tab_actions(window)
    view_menu.addAction(window._switch_tabs_with_wheel_action)


def add_tab_actions(window: MenuWindow) -> None:
    """Create the option that lets the mouse wheel switch document tabs."""
    action_parent = cast("QObject", window)

    window._switch_tabs_with_wheel_action = QAction(
        "Switch Tabs With Mouse Wheel",
        action_parent,
    )
    window._switch_tabs_with_wheel_action.setCheckable(True)
    window._switch_tabs_with_wheel_action.setChecked(False)
    window._switch_tabs_with_wheel_action.toggled.connect(
        lambda is_enabled: window._set_switch_tabs_with_wheel(
            enabled=is_enabled,
        ),
    )


def add_mouse_mode_actions(window: MenuWindow) -> None:
    """Create mutually exclusive mouse mode actions for extracted text pane."""
    action_parent = cast("QObject", window)

    mouse_mode_group = QActionGroup(action_parent)
    mouse_mode_group.setExclusive(True)

    window._browse_mouse_mode_action = QAction(
        "Read Mode",
        action_parent,
    )
    window._browse_mouse_mode_action.setCheckable(True)
    window._browse_mouse_mode_action.setChecked(True)
    window._browse_mouse_mode_action.triggered.connect(
        window._set_browse_mouse_mode,
    )
    mouse_mode_group.addAction(window._browse_mouse_mode_action)

    window._text_selection_mouse_mode_action = QAction(
        "Read Mode",
        action_parent,
    )
    window._text_selection_mouse_mode_action.setCheckable(True)
    window._text_selection_mouse_mode_action.triggered.connect(
        window._set_text_selection_mouse_mode,
    )
    mouse_mode_group.addAction(
        window._text_selection_mouse_mode_action,
    )
