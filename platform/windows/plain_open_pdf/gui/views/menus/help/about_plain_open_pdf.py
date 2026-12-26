"""Show the app's icon, name, version, and links to its pages."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from plain_open_pdf.config import edition
from plain_open_pdf.gui.views.menus.help import feedback

APP_NAME = edition.current.name
DISTRIBUTION = "plain-open-pdf"
#: The app's own pages on the website. The policy text lives there, not in
#: the app, so it cannot go out of date in an installed copy.
WEBSITE_URL = "https://plaintxtoffice.com/apps/plain-open-pdf/"
PRIVACY_POLICY_URL = f"{WEBSITE_URL}privacy/"
TERMS_OF_SERVICE_URL = f"{WEBSITE_URL}terms/"
USER_MANUAL_URL = (
    "https://github.com/PlainTxtOffice/plain-open-pdf"
    "/blob/main/docs/USER_MANUAL.md"
)
# Every Plain Text Office app lists its pages in this order, then Send
# Feedback.
LINKS = (
    ("&Website", "aboutWebsiteButton", WEBSITE_URL),
    ("&Privacy Policy", "aboutPrivacyButton", PRIVACY_POLICY_URL),
    ("&Terms of Service", "aboutTermsButton", TERMS_OF_SERVICE_URL),
    ("User &Manual", "aboutManualButton", USER_MANUAL_URL),
)
_ICON_SIZE = 64
_NAME_SCALE = 1.3
_OPEN_FAILURE = "The page couldn't be opened. Visit {url} in your browser."


def version_text() -> str:
    """Show the product version and the build number when available."""
    version, number = feedback.version_and_build(DISTRIBUTION)
    number = edition.current.build_number or number
    label = f"Version {version}"
    return f"{label}\nBuild {number}" if number else label


class AboutDialog(QDialog):
    """Show the app's identity and open its pages or the feedback dialog."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the dialog with one button per page."""
        super().__init__(parent)
        self.setWindowTitle(f"About {APP_NAME}")
        self.setMinimumWidth(300)
        layout = QVBoxLayout(self)
        icon = QLabel(self)
        icon.setObjectName("aboutIcon")
        pixmap = QApplication.windowIcon().pixmap(_ICON_SIZE, _ICON_SIZE)
        icon.setPixmap(pixmap)
        icon.setVisible(not pixmap.isNull())
        layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignHCenter)
        name = QLabel(APP_NAME, self)
        name.setObjectName("aboutName")
        font = name.font()
        font.setPointSizeF(font.pointSizeF() * _NAME_SCALE)
        font.setBold(True)
        name.setFont(font)
        layout.addWidget(name, 0, Qt.AlignmentFlag.AlignHCenter)
        version = QLabel(version_text(), self)
        version.setObjectName("aboutVersion")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        version.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse,
        )
        layout.addWidget(version, 0, Qt.AlignmentFlag.AlignHCenter)
        for label, object_name, url in LINKS:
            button = QPushButton(label, self)
            button.setObjectName(object_name)
            button.setToolTip(url)
            button.clicked.connect(
                lambda _checked=False, url=url: self._open(url),
            )
            layout.addWidget(button)
        send = QPushButton("Send &Feedback...", self)
        send.setObjectName("aboutFeedbackButton")
        send.clicked.connect(
            lambda: feedback.show_feedback_dialog(self, APP_NAME, DISTRIBUTION),
        )
        layout.addWidget(send)
        self.error_label = QLabel(self)
        self.error_label.setObjectName("aboutError")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout.addWidget(self.error_label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _open(self, url: str) -> None:
        """Open a page in the browser, or say where to find it."""
        if QDesktopServices.openUrl(QUrl(url)):
            self.error_label.hide()
            return
        feedback.show_error_text(
            self.error_label,
            _OPEN_FAILURE.format(url=url),
        )


def show_about_plain_open_pdf_dialog(parent: QWidget | None) -> None:
    """Show the About dialog modally and release it afterwards."""
    dialog = AboutDialog(parent)
    dialog.exec()
    dialog.deleteLater()
