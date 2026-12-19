"""Change the app's settings, and reach feedback and About from them.

- A choice is applied and saved the moment it is made, so the window has
  only a Close button.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QWidget,
)

from plain_open_pdf.gui.models.window_state import (
    APPEARANCES,
    Appearance,
    valid_appearance,
)
from plain_open_pdf.gui.views.menus.help import (
    about_plain_open_pdf,
    feedback,
)

if TYPE_CHECKING:
    from collections.abc import Callable

APPEARANCE_LABELS: dict[Appearance, str] = {
    "system": "System",
    "light": "Light",
    "dark": "Dark",
}
_SAVE_FAILURE = "Your choice applies now but couldn't be saved: {reason}"


class SettingsDialog(QDialog):
    """Offer Appearance, then Send Feedback and About as the last rows."""

    def __init__(
        self,
        appearance: Appearance,
        choose_appearance: Callable[[Appearance], None],
        parent: QWidget | None = None,
    ) -> None:
        """Show the current settings.

        - ``choose_appearance`` applies and saves a choice, and raises
          ``OSError`` when it can't be saved.
        """
        super().__init__(parent)
        self._choose = choose_appearance
        self.setWindowTitle("Settings")
        self.setMinimumWidth(360)
        layout = QFormLayout(self)
        self._add_appearance_row(layout, appearance)
        send = QPushButton("Send &Feedback...", self)
        send.setObjectName("settingsFeedbackButton")
        send.clicked.connect(
            lambda: feedback.show_feedback_dialog(
                self,
                about_plain_open_pdf.APP_NAME,
                about_plain_open_pdf.DISTRIBUTION,
            ),
        )
        layout.addRow(_left(send))
        about = QPushButton("&About PlainOpenPDF...", self)
        about.setObjectName("settingsAboutButton")
        about.clicked.connect(
            lambda: about_plain_open_pdf.show_about_plain_open_pdf_dialog(self),
        )
        layout.addRow(_left(about))
        self.error_label = QLabel(self)
        self.error_label.setObjectName("settingsError")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout.addRow(self.error_label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def _add_appearance_row(
        self,
        layout: QFormLayout,
        current: Appearance,
    ) -> None:
        """Offer System, Light, and Dark as one row of round buttons."""
        self._appearance_group = QButtonGroup(self)
        choices = []
        for key in APPEARANCES:
            choice = QRadioButton(APPEARANCE_LABELS[key], self)
            choice.setObjectName(f"appearance_{key}")
            choice.setProperty("appearance", key)
            choice.setChecked(key == current)
            self._appearance_group.addButton(choice)
            choices.append(choice)
        self._appearance_group.buttonClicked.connect(self._choose_appearance)
        layout.addRow("Appearance", _left(*choices))

    def _choose_appearance(self, choice: QRadioButton) -> None:
        """Apply and save the clicked appearance, or say it wasn't saved."""
        try:
            self._choose(valid_appearance(choice.property("appearance")))
        except OSError as error:
            reason = error.strerror or str(error)
            feedback.show_error_text(
                self.error_label,
                _SAVE_FAILURE.format(reason=reason),
            )
            return
        self.error_label.hide()


def show_settings_dialog(
    parent: QWidget,
    appearance: Appearance,
    choose_appearance: Callable[[Appearance], None],
) -> None:
    """Show the Settings window modally and release it afterwards."""
    dialog = SettingsDialog(appearance, choose_appearance, parent)
    dialog.exec()
    dialog.deleteLater()


def _left(*widgets: QWidget) -> QWidget:
    """Return ``widgets`` in a row at their natural width, aligned left."""
    row = QWidget()
    line = QHBoxLayout(row)
    line.setContentsMargins(0, 0, 0, 0)
    for widget in widgets:
        line.addWidget(widget)
    line.addStretch(1)
    return row
