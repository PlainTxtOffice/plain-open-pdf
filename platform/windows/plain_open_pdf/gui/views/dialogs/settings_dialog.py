"""Change the app's settings, and reach feedback and About from them.

- A choice is applied and saved the moment it is made, so the window has
  only a Close button.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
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
    """Offer appearance and password settings before feedback and About."""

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
        self._remember = QCheckBox("Remember Passwords", self)
        self._remember.setObjectName("settingsRememberPasswords")
        self._remember.setToolTip(
            "Save passwords you enter for protected PDFs on this PC.",
        )
        layout.addRow("PDF Passwords", self._remember)
        self._forget = QPushButton("Forget Saved Passwords...", self)
        self._forget.setObjectName("settingsForgetPasswordsButton")
        self._forget.setAutoDefault(False)
        layout.addRow("", _left(self._forget))
        self._password_status = QLabel(self)
        self._password_status.setObjectName("settingsPasswordStatus")
        self._password_status.hide()
        layout.addRow("", self._password_status)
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

    def bind_password_settings(
        self,
        *,
        remember: bool,
        choose: Callable[[bool], None],
        forget: Callable[[], int],
    ) -> None:
        """Load the saved choice before connecting user changes."""
        self._remember.setChecked(remember)
        self._choose_remember = choose
        self._forget_all = forget
        self._remember.toggled.connect(self._choose_passwords)
        self._forget.clicked.connect(self._confirm_forget_passwords)

    def _choose_passwords(self, checked: bool) -> None:  # noqa: FBT001
        """Apply the checkbox immediately, as with appearance."""
        try:
            self._choose_remember(checked)
        except OSError as error:
            self._show_save_failure(error)
            return
        self.error_label.hide()

    def _confirm_forget_passwords(self) -> None:
        """Remove saved passwords only after explicit confirmation."""
        response = QMessageBox.question(
            self,
            "Forget Saved Passwords",
            "Delete every PDF password saved on this PC?\n\n"
            "Protected PDFs will ask for their password again.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if response != QMessageBox.StandardButton.Yes:
            return
        self._password_status.hide()
        try:
            count = self._forget_all()
        except OSError as error:
            feedback.show_error_text(
                self.error_label,
                f"Couldn't remove saved passwords. {error.strerror or error}",
            )
            return
        self.error_label.hide()
        word = "password" if count == 1 else "passwords"
        self._password_status.setText(f"Forgot {count} saved {word}.")
        self._password_status.show()

    def _choose_appearance(self, choice: QRadioButton) -> None:
        """Apply and save the clicked appearance, or say it wasn't saved."""
        try:
            self._choose(valid_appearance(choice.property("appearance")))
        except OSError as error:
            self._show_save_failure(error)
            return
        self.error_label.hide()

    def _show_save_failure(self, error: OSError) -> None:
        """Explain when a choice applies only to this window."""
        feedback.show_error_text(
            self.error_label,
            _SAVE_FAILURE.format(reason=error.strerror or str(error)),
        )


def _left(*widgets: QWidget) -> QWidget:
    """Return ``widgets`` in a row at their natural width, aligned left."""
    row = QWidget()
    line = QHBoxLayout(row)
    line.setContentsMargins(0, 0, 0, 0)
    for widget in widgets:
        line.addWidget(widget)
    line.addStretch(1)
    return row
