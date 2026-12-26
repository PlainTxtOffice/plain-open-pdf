"""Check Settings, Appearance, Keyboard Shortcuts, About, and their links."""

# ruff: noqa: E402

import json
import os
import sys
from importlib import metadata

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QPalette,
    QScreen,
    QStyleHints,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QRadioButton,
)

import plain_open_pdf.gui.views.root_window.window as window_module
from engine_pdfs import create_pdf
from plain_open_pdf.gui.app import MainWindow
from plain_open_pdf.gui.models.window_state import PaneSettings
from plain_open_pdf.gui.views import appearance
from plain_open_pdf.gui.views.dialogs import settings_dialog, shortcuts_dialog
from plain_open_pdf.gui.views.dialogs.properties_dialog import (
    DocumentPropertiesDialog,
)
from plain_open_pdf.gui.views.menus.help import about_plain_open_pdf as about
from plain_open_pdf.gui.views.menus.help import feedback


@pytest.fixture(autouse=True)
def application():
    return QApplication.instance() or QApplication(sys.argv)


@pytest.fixture(autouse=True)
def settings_path(monkeypatch, tmp_path):
    path = tmp_path / "settings" / "ui-state.json"
    monkeypatch.setattr(window_module, "_PANE_SETTINGS_PATH", path)
    monkeypatch.setattr(
        window_module, "_DOCUMENT_PASSWORDS_PATH", path.with_name("passwords.json")
    )
    monkeypatch.setattr(
        window_module, "_OCR_CACHE_DIRECTORY", path.with_name("ocr-cache")
    )
    return path


@pytest.fixture(autouse=True)
def schemes(application, monkeypatch):
    # The offscreen test platform ignores scheme changes, so record them.
    requested = []
    monkeypatch.setattr(
        QStyleHints,
        "setColorScheme",
        lambda _hints, scheme: requested.append(scheme),
    )
    return requested


@pytest.fixture
def window():
    viewer = MainWindow()
    yield viewer
    viewer.close()


@pytest.fixture
def feedback_parents(monkeypatch):
    parents = []
    monkeypatch.setattr(
        feedback,
        "show_feedback_dialog",
        lambda parent, *names: parents.append((parent, *names)),
    )
    return parents


def menu(window, title):
    return next(
        item
        for item in window.menuBar().findChildren(QMenu)
        if item.title() == title
    )


def shown_window(tmp_path):
    """Return an active window with a PDF open, on the offscreen platform."""
    path = tmp_path / "keys.pdf"
    create_pdf(path, ["page"])
    viewer = MainWindow(initial_path=path)
    viewer.show()
    viewer.activateWindow()
    QApplication.processEvents()
    return viewer


@pytest.mark.parametrize("saved", [None, -1, 49, True, False, "12", 2.5, []])
def test_invalid_thumbnail_spacing_uses_the_platform_default(saved):
    assert PaneSettings.from_dict({"thumbnail_spacing": saved}).thumbnail_spacing is None


# Appearance


@pytest.mark.parametrize("saved", [None, "sepia", 1, True, []])
def test_unknown_appearance_falls_back_to_system(saved):
    assert PaneSettings.from_dict({"appearance": saved}).appearance == "system"


@pytest.mark.parametrize(
    ("choice", "scheme"),
    [
        ("light", Qt.ColorScheme.Light),
        ("dark", Qt.ColorScheme.Dark),
        ("system", Qt.ColorScheme.Unknown),
    ],
)
def test_appearance_maps_to_the_qt_scheme(choice, scheme):
    assert appearance.color_scheme(choice) == scheme


def test_viewer_and_properties_fit_a_scaled_screen(monkeypatch, tmp_path):
    # 1920 x 1080 at 200%, minus the taskbar and window title.
    work_area = QRect(1920, 0, 960, 492)
    monkeypatch.setattr(QScreen, "availableGeometry", lambda _screen: work_area)
    viewer = shown_window(tmp_path)
    viewer._page_text.show()
    viewer._notes_text.show()
    viewer._find_action.trigger()
    viewer._edit_pdf_action.trigger()
    QApplication.processEvents()

    assert viewer.width() <= 960
    assert viewer.height() <= 460
    assert viewer._search_input.isVisible()
    assert viewer._edit_mode_bar.isVisible()
    assert viewer._document_scroll_area.viewport().height() > 0
    for pane in (viewer._page_text, viewer._notes_text):
        assert pane.isVisible()
        assert pane.viewport().height() >= pane.fontMetrics().height()

    dialog = DocumentPropertiesDialog(
        current_info_dict={},
        current_custom_info_dict={},
        current_xmp_xml="",
        parent=viewer,
    )
    dialog.show()
    QApplication.processEvents()
    assert dialog.height() <= 460
    assert dialog.rect().contains(dialog.findChild(QDialogButtonBox).geometry())
    dialog.close()
    viewer.close()


def test_empty_field_hints_follow_theme_changes(window):
    dialog = DocumentPropertiesDialog(
        current_info_dict={},
        current_custom_info_dict={},
        current_xmp_xml="",
    )
    for text, base in (("#ffffff", "#2d2d2d"), ("#000000", "#ffffff")):
        for field in (
            window._page_text,
            window._notes_text,
            window._search_input,
            dialog._xmp_input,
        ):
            palette = field.palette()
            palette.setColor(QPalette.ColorRole.Base, QColor(base))
            palette.setColor(QPalette.ColorRole.Text, QColor(text))
            field.setPalette(palette)
            hint = field.palette().color(QPalette.ColorRole.PlaceholderText)
            assert field.placeholderText()
            assert hint.name() == text
            # Black at 54% opacity is the minimum for 4.5:1 on white.
            assert 0.54 <= hint.alphaF() < 1
            assert field.palette().color(QPalette.ColorRole.Text) == QColor(text)
    dialog.close()


def test_appearance_is_one_row_of_three_choices():
    dialog = settings_dialog.SettingsDialog("system", lambda _choice: None)
    choices = dialog.findChildren(QRadioButton)

    assert [choice.text() for choice in choices] == ["System", "Light", "Dark"]
    assert len({choice.parentWidget() for choice in choices}) == 1
    assert dialog.findChild(QRadioButton, "appearance_system").isChecked()


def test_choosing_an_appearance_applies_saves_and_returns_at_start_up(
    window, schemes, settings_path
):
    dialog = settings_dialog.SettingsDialog(
        window._appearance, window._set_appearance, window
    )
    schemes.clear()

    dialog.findChild(QRadioButton, "appearance_dark").click()

    assert schemes == [Qt.ColorScheme.Dark]
    saved = json.loads(settings_path.read_text(encoding="utf-8"))
    assert saved["appearance"] == "dark"

    schemes.clear()
    second_window = MainWindow()
    assert schemes == [Qt.ColorScheme.Dark]
    second_window._bookmarks_pane_action.trigger()
    saved = json.loads(settings_path.read_text(encoding="utf-8"))
    assert saved["appearance"] == "dark"
    second_window.close()


def test_settings_says_when_a_choice_cannot_be_saved():
    def fail(_choice):
        raise PermissionError(13, "Access is denied")

    dialog = settings_dialog.SettingsDialog("system", fail)
    dialog.findChild(QRadioButton, "appearance_light").click()

    assert not dialog.error_label.isHidden()
    assert "Access is denied" in dialog.error_label.text()


@pytest.mark.parametrize(
    ("background", "color"), [("#202020", "#ff99a4"), ("#f3f3f3", "#c42b1c")]
)
def test_error_text_is_readable_in_light_and_dark(background, color):
    label = QLabel()
    palette = label.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor(background))
    label.setPalette(palette)

    feedback.show_error_text(label, "Something failed.")

    assert color in label.styleSheet()


# Settings, the home screen, and About


def test_file_menu_opens_settings(window, monkeypatch):
    shown = []
    monkeypatch.setattr(
        settings_dialog.SettingsDialog, "exec", lambda dialog: shown.append(dialog)
    )
    assert window._settings_action in menu(window, "File").actions()
    assert window._settings_action.shortcut().toString() == "Ctrl+,"

    window._settings_action.trigger()

    assert len(shown) == 1


def test_password_setting_follows_saved_choice(
    window, monkeypatch, settings_path
):
    """Show the saved choice and persist changes made in Settings."""
    dialogs = []
    monkeypatch.setattr(
        settings_dialog.SettingsDialog, "exec", lambda dlg: dialogs.append(dlg)
    )
    window._settings_action.trigger()
    choice = dialogs[-1].findChild(QCheckBox, "settingsRememberPasswords")
    assert not choice.isChecked()
    choice.click()
    saved = json.loads(settings_path.read_text(encoding="utf-8"))
    assert saved["remember_passwords"]

    reopened = MainWindow()
    reopened._settings_action.trigger()
    choice = dialogs[-1].findChild(QCheckBox, "settingsRememberPasswords")
    assert choice.isChecked()
    choice.click()
    saved = json.loads(settings_path.read_text(encoding="utf-8"))
    assert not saved["remember_passwords"]
    reopened.close()


def test_password_removal_failure_shows_no_success(
    window, monkeypatch, settings_path
):
    """Show an error if Windows refuses to delete the saved-password file."""
    # A directory at the test file path makes unlink fail even as admin.
    settings_path.with_name("passwords.json").mkdir(parents=True)
    dialogs = []
    monkeypatch.setattr(
        settings_dialog.SettingsDialog, "exec", lambda dlg: dialogs.append(dlg)
    )
    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(lambda *_args: QMessageBox.StandardButton.Yes),
    )
    window._settings_action.trigger()
    dialog = dialogs[0]
    dialog.findChild(QPushButton, "settingsForgetPasswordsButton").click()
    assert "Couldn't remove saved passwords." in dialog.error_label.text()
    assert dialog.findChild(QLabel, "settingsPasswordStatus").isHidden()


def test_feedback_is_reached_from_home_settings_and_about(
    window, feedback_parents
):
    settings = settings_dialog.SettingsDialog("system", lambda _choice: None)
    about_dialog = about.AboutDialog()

    window.findChild(QPushButton, "homeFeedbackButton").click()
    settings.findChild(QPushButton, "settingsFeedbackButton").click()
    about_dialog.findChild(QPushButton, "aboutFeedbackButton").click()

    names = ("PlainOpenPDF", "plain-open-pdf")
    assert feedback_parents == [
        (window, *names),
        (settings, *names),
        (about_dialog, *names),
    ]


def test_settings_ends_with_send_feedback_then_about(monkeypatch):
    shown = []
    monkeypatch.setattr(
        about, "show_about_plain_open_pdf_dialog", shown.append
    )
    dialog = settings_dialog.SettingsDialog("system", lambda _choice: None)
    rows = [
        button.objectName()
        for button in dialog.findChildren(QPushButton)
        if button.objectName().startswith("settings")
    ]
    assert rows == [
        "settingsForgetPasswordsButton",
        "settingsFeedbackButton",
        "settingsAboutButton",
    ]

    dialog.findChild(QPushButton, "settingsAboutButton").click()

    assert shown == [dialog]


def test_home_screen_hides_once_a_pdf_is_open(window, tmp_path):
    path = tmp_path / "home.pdf"
    create_pdf(path, ["page"])
    assert not window._empty_state.isHidden()
    window.open_document_in_tab(path)
    assert window._empty_state.isHidden()


@pytest.mark.parametrize("size", [(1100, 800), (900, 500), (700, 400)])
def test_home_screen_button_fits_and_pages_scroll(window, tmp_path, size):
    path = tmp_path / "scroll.pdf"
    create_pdf(path, ["one", "two", "three"])
    window.resize(*size)
    window.show()
    QApplication.processEvents()
    home = window._empty_state
    button = home.findChild(QPushButton, "homeFeedbackButton")
    button.setFocus()
    assert home.rect().contains(button.geometry())

    window.open_document_in_tab(path)
    QApplication.processEvents()

    vertical_bar = window._document_scroll_area.verticalScrollBar()
    assert vertical_bar.maximum() > 0
    assert vertical_bar.value() == 0


@pytest.mark.parametrize("number", [0, 867, 65535])
def test_release_about_uses_file_build_and_product_version(monkeypatch, number):
    """Keep the Git count in About and the three-part version in feedback."""
    info = feedback._FixedFileInfo(
        product_version_ms=(1 << 16) | 6,
        product_version_ls=2 << 16,
        file_version_ls=(2 << 16) | number,
    )
    monkeypatch.setattr(feedback, "__compiled__", True, raising=False)
    monkeypatch.setattr(feedback, "_file_info", lambda _path: info)
    dialog = about.AboutDialog()
    expected = "Version 1.6.2"
    if number:
        expected += f"\nBuild {number}"
    assert dialog.findChild(QLabel, "aboutVersion").text() == expected
    assert dialog.windowTitle() == "About PlainOpenPDF"
    assert feedback.app_version(about.DISTRIBUTION) == "1.6.2"


def test_missing_release_metadata_keeps_the_version_fallback(monkeypatch):
    monkeypatch.setattr(feedback, "__compiled__", True, raising=False)
    monkeypatch.setattr(feedback, "_file_info", lambda _path: None)
    assert about.version_text() == f"Version {metadata.version(about.DISTRIBUTION)}"
    assert feedback.version_and_build("no-such-distribution") == ("unknown", None)


def test_about_shows_the_version_and_links_in_order(monkeypatch):
    opened = []
    monkeypatch.setattr(
        QDesktopServices,
        "openUrl",
        lambda url: opened.append(url.toString()) or True,
    )
    dialog = about.AboutDialog()
    buttons = [
        button
        for button in dialog.findChildren(QPushButton)
        if button.objectName().startswith("about")
    ]

    assert dialog.windowTitle() == "About PlainOpenPDF"
    assert dialog.findChild(QLabel, "aboutName").text() == "PlainOpenPDF"
    version = metadata.version("plain-open-pdf")
    assert dialog.findChild(QLabel, "aboutVersion").text() == f"Version {version}"
    assert [button.text().replace("&", "") for button in buttons] == [
        "Website",
        "Privacy Policy",
        "Terms of Service",
        "User Manual",
        "Send Feedback...",
    ]
    for button in buttons[:-1]:
        button.click()
    page = "https://plaintxtoffice.com/apps/plain-open-pdf/"
    assert opened == [
        page,
        f"{page}privacy/",
        f"{page}terms/",
        "https://github.com/PlainTxtOffice/plain-open-pdf/blob/main/docs/USER_MANUAL.md",
    ]


def test_about_names_the_address_when_no_browser_opens(monkeypatch):
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda _url: False)
    dialog = about.AboutDialog()

    dialog.findChild(QPushButton, "aboutWebsiteButton").click()

    assert not dialog.error_label.isHidden()
    assert about.WEBSITE_URL in dialog.error_label.text()


# Keyboard shortcuts


def test_shortcut_list_comes_from_the_menus(window):
    rows = shortcuts_dialog.shortcut_rows(window.menuBar())

    assert rows == [
        ("File", "Close Tab", "Ctrl+W"),
        ("File", "Settings", "Ctrl+,"),
        ("Edit", "Find", "Ctrl+F"),
        ("Help", "Keyboard Shortcuts", "Ctrl+/"),
        *shortcuts_dialog.PANE_KEYS,
    ]
    window._print_action.setShortcut("Ctrl+P")
    assert ("File", "Print", "Ctrl+P") in shortcuts_dialog.shortcut_rows(
        window.menuBar()
    )


def test_keyboard_shortcuts_opens_the_list(window, monkeypatch):
    shown = []
    monkeypatch.setattr(
        shortcuts_dialog.ShortcutsDialog,
        "exec",
        lambda dialog: shown.append(
            [
                tuple(dialog.table.item(row, column).text() for column in range(3))
                for row in range(dialog.table.rowCount())
            ]
        ),
    )

    window._keyboard_shortcuts_action.trigger()

    assert shown == [shortcuts_dialog.shortcut_rows(window.menuBar())]


def test_shortcut_columns_fit_and_allow_dragging(window, application):
    rows = shortcuts_dialog.shortcut_rows(window.menuBar())
    dialog = shortcuts_dialog.ShortcutsDialog(rows, window)
    dialog.show()
    application.processEvents()
    try:
        table = dialog.table
        header = table.horizontalHeader()
        metrics = table.fontMetrics()
        interactive = QHeaderView.ResizeMode.Interactive
        for column in range(3):
            assert header.sectionResizeMode(column) == interactive
            widest = max(metrics.horizontalAdvance(row[column]) for row in rows)
            assert header.sectionSize(column) >= widest + metrics.height()

        width = header.sectionSize(0)
        handle = QPoint(width - 1, header.height() // 2)
        end = handle + QPoint(30, 0)
        button = Qt.MouseButton.LeftButton
        QTest.mousePress(header.viewport(), button, pos=handle)
        QTest.mouseMove(header.viewport(), end)
        QTest.mouseRelease(header.viewport(), button, pos=end)
        application.processEvents()
        assert header.sectionSize(0) > width
        resized = header.sectionSize(0)
        dialog.resize(dialog.width() + 100, dialog.height())
        application.processEvents()
        assert header.sectionSize(0) == resized
    finally:
        dialog.close()


def test_pressing_ctrl_f_shows_the_search_bar(tmp_path):
    """Find had the shortcut but sat in no menu, so the key did nothing."""
    window = shown_window(tmp_path)
    try:
        QTest.keyClick(window, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        QApplication.processEvents()
        assert not window._search_bar.isHidden()
    finally:
        window.close()


@pytest.mark.parametrize(
    ("key", "dialog"),
    [
        (Qt.Key.Key_Slash, shortcuts_dialog.ShortcutsDialog),
        (Qt.Key.Key_Comma, settings_dialog.SettingsDialog),
    ],
)
def test_pressing_the_new_keys_opens_their_windows(
    tmp_path, monkeypatch, key, dialog
):
    shown = []
    monkeypatch.setattr(dialog, "exec", lambda _dialog: shown.append(key))
    window = shown_window(tmp_path)
    try:
        QTest.keyClick(window, key, Qt.KeyboardModifier.ControlModifier)
        QApplication.processEvents()
        assert shown == [key]
    finally:
        window.close()


def test_menus_leave_a_gap_before_shortcuts(window):
    help_menu = menu(window, "Help")
    natural = QMenu()
    for action in help_menu.actions():
        natural.addAction(action)
    gap = shortcuts_dialog.SHORTCUT_GAP
    assert help_menu.minimumWidth() >= natural.sizeHint().width() + gap
