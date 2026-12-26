"""Draft bug reports and feature requests to Plain Text Office.

- Mirror the iOS ``Feedback.swift`` and Android ``Feedback.kt`` screens: the
  email draft carries only a subject and a short app and system summary, and
  nothing is sent unless the user sends it from their email app.
- Never add documents, file paths, settings, or other user content.
- Depend only on the standard library and PySide6 so the same file can be
  copied unchanged into every Plain Text Office Windows app.
"""

from __future__ import annotations

import ctypes
import platform
import sys
from enum import Enum
from importlib import metadata
from pathlib import Path
from typing import cast
from urllib.parse import quote

from PySide6.QtCore import QCoreApplication, QUrl, qVersion
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QMenu,
    QPushButton,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

FEEDBACK_ADDRESS = "feedback@plaintxtoffice.com"
WEB_FORM_URL = "https://plaintxtoffice.com/feedback/"

_EMAIL_FAILURE = (
    "No email app is set up on this computer. Use the Web Form instead."
)
_WEB_FORM_FAILURE = (
    "The web form couldn't be opened. Use Report a Bug or Request a "
    "Feature to write an email instead."
)
_INTRO = (
    "Found a problem or have an idea? Report a Bug and Request a Feature open "
    "a draft in your email app, addressed to Plain Text Office, with your app "
    "version, how it was installed, and your Windows version filled in. Use "
    "the Web Form opens the feedback form in your browser. Nothing is sent "
    "unless you send it."
)
_BUG_HINT = "For a bug, please include what you did and what happened."
_WORD_BITS = 16
_NO_PACKAGE = 15700  # APPMODEL_ERROR_NO_PACKAGE: not a packaged app.
_PORTABLE_MARKER = "portable.marker"
_MARKER_SEARCH_DEPTH = 6
_WORD_MASK = 0xFFFF
_DARK_LIGHTNESS = 128


class FeedbackKind(Enum):
    """Kind of feedback a drafted email is about."""

    BUG_REPORT = "bug report"
    FEATURE_REQUEST = "feature request"


def feedback_subject(app_name: str, kind: FeedbackKind) -> str:
    """Return the draft subject, such as ``Plain Todo bug report (Windows)``."""
    return f"{app_name} {kind.value} (Windows)"


def feedback_body(summary: str) -> str:
    """Return blank lines for the user's message, ending with the summary."""
    return "\n\n" + summary


def format_system_summary(
    *,
    app_name: str,
    version: str,
    windows_release: str,
    windows_build: str,
    runtime: str,
) -> str:
    """Return the three-line app, Windows, and runtime summary."""
    return (
        f"{app_name} {version}\n"
        f"Windows {windows_release} ({windows_build})\n"
        f"{runtime}"
    )


def with_install_line(summary: str, install: str) -> str:
    """Return the summary with an install line after its app line."""
    app_line, _, rest = summary.partition("\n")
    return f"{app_line}\nInstall: {install}\n{rest}"


def install_kind() -> str:
    """Return how this copy of the app was installed.

    - ``Microsoft Store`` when Windows runs it as a packaged app.
    - ``Dev`` with the build date and revision for local development builds.
    - ``Portable`` when the build bundles ``portable.marker``, which only the
      portable build does.
    - ``Installer`` for any other compiled build, and ``Source`` when the app
      runs from its source code.
    """
    if "__compiled__" not in globals():
        return "Source"
    if has_package_identity():
        return "Microsoft Store"
    application = QCoreApplication.instance()
    if application and (build := application.property("developmentBuild")):
        return f"Dev ({build})"
    folder = Path(__file__).resolve().parent
    for _ in range(_MARKER_SEARCH_DEPTH):
        if (folder / _PORTABLE_MARKER).is_file():
            return "Portable"
        folder = folder.parent
    return "Installer"


def has_package_identity() -> bool:
    """Return True when Windows runs this process as a packaged (Store) app."""
    if sys.platform != "win32":
        return False
    length = ctypes.c_uint32(0)
    kernel32 = ctypes.WinDLL("kernel32")
    result = kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
    return result != _NO_PACKAGE


def system_summary(app_name: str, distribution: str) -> str:
    """Return app and system facts that help reproduce a report."""
    release, build, _, _ = platform.win32_ver()
    summary = format_system_summary(
        app_name=app_name,
        version=app_version(distribution),
        windows_release=release or platform.release(),
        windows_build=build or platform.version(),
        runtime=f"{platform.machine()}, Qt {qVersion()}",
    )
    return with_install_line(summary, install_kind())


def feedback_mailto(app_name: str, kind: FeedbackKind, summary: str) -> str:
    """Return a ``mailto:`` URL that drafts feedback to Plain Text Office.

    - Percent-encode every reserved character and use CRLF line breaks in the
      body, as RFC 6068 requires.
    """
    subject = quote(feedback_subject(app_name, kind), safe="")
    body_text = feedback_body(summary).replace("\n", "\r\n")
    body = quote(body_text, safe="")
    return f"mailto:{FEEDBACK_ADDRESS}?subject={subject}&body={body}"


class _FixedFileInfo(ctypes.Structure):
    """Mirror the Win32 ``VS_FIXEDFILEINFO`` structure."""

    _fields_ = (
        ("signature", ctypes.c_uint32),
        ("struct_version", ctypes.c_uint32),
        ("file_version_ms", ctypes.c_uint32),
        ("file_version_ls", ctypes.c_uint32),
        ("product_version_ms", ctypes.c_uint32),
        ("product_version_ls", ctypes.c_uint32),
    )


def _file_info(path: Path) -> _FixedFileInfo | None:
    """Read a copy of the executable's version fields on Windows."""
    if sys.platform != "win32" or not path.is_file():
        return None
    version_dll = ctypes.WinDLL("version")
    size = version_dll.GetFileVersionInfoSizeW(str(path), None)
    if not size:
        return None
    data = ctypes.create_string_buffer(size)
    if not version_dll.GetFileVersionInfoW(str(path), 0, size, data):
        return None
    pointer = ctypes.c_void_p()
    length = ctypes.c_uint()
    if not version_dll.VerQueryValueW(
        data, "\\", ctypes.byref(pointer), ctypes.byref(length)
    ):
        return None
    needed = ctypes.sizeof(_FixedFileInfo)
    if not pointer.value or length.value < needed:
        return None
    return _FixedFileInfo.from_buffer_copy(ctypes.string_at(pointer, needed))


def _product_version(info: _FixedFileInfo) -> str:
    """Omit the trailing zero in a Windows product version like 1.6.0.0."""
    parts = [
        info.product_version_ms >> _WORD_BITS,
        info.product_version_ms & _WORD_MASK,
        info.product_version_ls >> _WORD_BITS,
        info.product_version_ls & _WORD_MASK,
    ]
    if parts[-1] == 0:
        parts.pop()
    return ".".join(str(part) for part in parts)


def version_and_build(distribution: str) -> tuple[str, str | None]:
    """Read the packaged product version and optional file build number.

    - Prefer the running executable over stale Python package metadata.
    - Source runs have no executable build number.
    """
    if "__compiled__" in globals():
        for candidate in (sys.executable, sys.argv[0]):
            info = _file_info(Path(candidate))
            if info is not None:
                number = info.file_version_ls & _WORD_MASK
                return _product_version(info), str(number) if number else None
    try:
        return metadata.version(distribution), None
    except metadata.PackageNotFoundError:
        return "unknown", None


def app_version(distribution: str) -> str:
    """Return the app version for the feedback draft."""
    return version_and_build(distribution)[0]


def open_feedback_email(
    app_name: str, distribution: str, kind: FeedbackKind
) -> bool:
    """Open a feedback draft in the user's email app.

    - Return False when no email app accepts the draft.
    """
    summary = system_summary(app_name, distribution)
    url = feedback_mailto(app_name, kind, summary)
    return QDesktopServices.openUrl(QUrl(url, QUrl.ParsingMode.StrictMode))


def open_web_form() -> bool:
    """Open the feedback web form in the browser; return False on failure."""
    return QDesktopServices.openUrl(QUrl(WEB_FORM_URL))


def show_error_text(label: QLabel, message: str) -> None:
    """Show ``message`` in a red that stays readable in light and dark."""
    is_dark = label.palette().window().color().lightness() < _DARK_LIGHTNESS
    label.setStyleSheet(f"color: {'#ff99a4' if is_dark else '#c42b1c'};")
    label.setText(message)
    label.show()


class FeedbackDialog(QDialog):
    """Offer a bug report, a feature request, or the feedback web form.

    - Close after the email app or browser accepts the request; otherwise
      keep the dialog open and show what to try instead.
    """

    def __init__(
        self, app_name: str, distribution: str, parent: QWidget | None = None
    ) -> None:
        """Build the dialog for the named app and its package distribution."""
        super().__init__(parent)
        self._app_name = app_name
        self._distribution = distribution
        self.setWindowTitle("Send Feedback")
        layout = QVBoxLayout(self)
        intro = QLabel(_INTRO, self)
        intro.setWordWrap(True)
        layout.addWidget(intro)
        hint = QLabel(_BUG_HINT, self)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addWidget(
            self._button(
                "Report a &Bug",
                "feedbackReportBugButton",
                FeedbackKind.BUG_REPORT,
            )
        )
        layout.addWidget(
            self._button(
                "Request a &Feature",
                "feedbackRequestFeatureButton",
                FeedbackKind.FEATURE_REQUEST,
            )
        )
        web_form = QPushButton("Use the &Web Form", self)
        web_form.setObjectName("feedbackWebFormButton")
        web_form.clicked.connect(self._open_web_form)
        layout.addWidget(web_form)
        self.error_label = QLabel(self)
        self.error_label.setObjectName("feedbackError")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout.addWidget(self.error_label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _button(self, label: str, name: str, kind: FeedbackKind) -> QPushButton:
        button = QPushButton(label, self)
        button.setObjectName(name)
        button.clicked.connect(lambda: self._send_email(kind))
        return button

    def _send_email(self, kind: FeedbackKind) -> None:
        opened = open_feedback_email(self._app_name, self._distribution, kind)
        self._finish(opened=opened, failure=_EMAIL_FAILURE)

    def _open_web_form(self) -> None:
        self._finish(opened=open_web_form(), failure=_WEB_FORM_FAILURE)

    def _finish(self, *, opened: bool, failure: str) -> None:
        if opened:
            self.error_label.hide()
            self.accept()
            return
        show_error_text(self.error_label, failure)


def show_feedback_dialog(
    parent: QWidget | None, app_name: str, distribution: str
) -> None:
    """Show the feedback dialog modally and release it afterwards."""
    dialog = FeedbackDialog(app_name, distribution, parent)
    dialog.exec()
    dialog.deleteLater()


def add_feedback_action(
    target: QMenu | QToolBar,
    parent: QWidget,
    app_name: str,
    distribution: str,
) -> QAction:
    """Add a ``Send Feedback...`` action that opens the feedback dialog.

    - Look the parent up when triggered; a slot that captured it would keep
      the parent alive after its window closes.
    """
    action = QAction("Send &Feedback...", parent)
    action.setObjectName("sendFeedbackAction")
    action.triggered.connect(
        lambda: show_feedback_dialog(
            cast("QWidget", action.parent()), app_name, distribution
        )
    )
    target.addAction(action)
    return action
