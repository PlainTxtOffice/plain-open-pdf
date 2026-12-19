# ruff: noqa: E402

import json
import os
import sys

from importlib import metadata
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest

from PySide6.QtGui import QAction
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication
from PySide6.QtWidgets import QMenu
from PySide6.QtWidgets import QPushButton

import plain_open_pdf.gui.views.root_window.window as app_module
from plain_open_pdf.gui.app import MainWindow
from plain_open_pdf.gui.views.menus.help import feedback


@pytest.fixture(autouse=True)
def _isolate_ui_settings(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        app_module,
        "_PANE_SETTINGS_PATH",
        tmp_path / "ui-state.json",
    )


@pytest.fixture
def opened_urls(monkeypatch) -> list[str]:
    urls: list[str] = []

    def open_url(url) -> bool:
        urls.append(url.toString())
        return True

    monkeypatch.setattr(QDesktopServices, "openUrl", open_url)
    return urls


@pytest.fixture
def known_system(monkeypatch) -> None:
    monkeypatch.setattr(feedback, "app_version", lambda _distribution: "0.1.0")
    monkeypatch.setattr(feedback, "linux_os_name", lambda: "Ubuntu 24.04.1 LTS")
    monkeypatch.setattr(feedback.platform, "release", lambda: "6.8.0-45-generic")


def _app() -> QApplication:
    return QApplication.instance() or QApplication(sys.argv)


def test_mailto_carries_subject_and_summary_only() -> None:
    summary = feedback.format_system_summary(
        app_name="Plain Open PDF",
        version="0.1.0",
        os_name="Ubuntu 24.04.1 LTS",
        kernel_release="6.8.0-45-generic",
        runtime="x86_64, Qt 6.12.0, wayland",
    )

    url = feedback.feedback_mailto(
        "Plain Open PDF",
        feedback.FeedbackKind.BUG_REPORT,
        summary,
    )

    parts = urlsplit(url)
    query = parse_qs(parts.query)
    assert parts.scheme == "mailto"
    assert parts.path == feedback.FEEDBACK_ADDRESS
    assert feedback.FEEDBACK_ADDRESS == "feedback@plaintxtoffice.com"
    assert query["subject"] == ["Plain Open PDF bug report (Linux)"]
    assert query["body"] == [
        "\r\n\r\nPlain Open PDF 0.1.0\r\n"
        "Ubuntu 24.04.1 LTS (Linux 6.8.0-45-generic)\r\n"
        "x86_64, Qt 6.12.0, wayland",
    ]
    assert set(query) == {"subject", "body"}


def test_mailto_names_feature_requests_and_encodes_reserved_characters() -> None:
    url = feedback.feedback_mailto(
        "A&B ?=#",
        feedback.FeedbackKind.FEATURE_REQUEST,
        "x",
    )

    query = parse_qs(urlsplit(url).query)
    assert query["subject"] == ["A&B ?=# feature request (Linux)"]
    assert query["body"] == ["\r\n\r\nx"]


def test_os_name_comes_from_os_release(monkeypatch) -> None:
    monkeypatch.setattr(
        feedback.platform,
        "freedesktop_os_release",
        lambda: {"NAME": "Fedora Linux", "PRETTY_NAME": "Fedora Linux 41"},
    )
    assert feedback.linux_os_name() == "Fedora Linux 41"

    monkeypatch.setattr(
        feedback.platform,
        "freedesktop_os_release",
        lambda: {"NAME": "Debian GNU/Linux"},
    )
    assert feedback.linux_os_name() == "Debian GNU/Linux"


def test_missing_os_release_names_unknown_distribution(monkeypatch) -> None:
    def missing() -> dict[str, str]:
        raise OSError("no os-release")

    monkeypatch.setattr(feedback.platform, "freedesktop_os_release", missing)

    assert feedback.linux_os_name() == "Unknown distribution"


def test_version_comes_from_installed_metadata(monkeypatch) -> None:
    def version(distribution: str) -> str:
        if distribution == "plain-open-pdf":
            return "0.1.0"
        raise metadata.PackageNotFoundError(distribution)

    monkeypatch.setattr(feedback.metadata, "version", version)

    assert feedback.app_version("plain-open-pdf") == "0.1.0"
    assert feedback.app_version("no-such-distribution") == "unknown"


def test_build_info_version_reads_packaged_archive(tmp_path: Path) -> None:
    (tmp_path / "build-info.json").write_text(
        json.dumps({"version": "0.2.0", "python": "3.14.0"}),
        encoding="utf-8",
    )

    assert feedback.build_info_version(tmp_path) == "0.2.0"


def test_build_info_version_ignores_missing_or_malformed_files(
    tmp_path: Path,
) -> None:
    assert feedback.build_info_version(tmp_path) is None
    (tmp_path / "build-info.json").write_text("{not json", encoding="utf-8")
    assert feedback.build_info_version(tmp_path) is None
    (tmp_path / "build-info.json").write_text('["0.2.0"]', encoding="utf-8")
    assert feedback.build_info_version(tmp_path) is None


def test_bug_button_drafts_email_and_closes(
    opened_urls: list[str],
    known_system: None,
) -> None:
    _app()
    dialog = feedback.FeedbackDialog("Plain Open PDF", "plain-open-pdf")

    dialog.findChild(QPushButton, "feedbackReportBugButton").click()

    assert len(opened_urls) == 1
    query = parse_qs(urlsplit(opened_urls[0]).query)
    assert query["subject"] == ["Plain Open PDF bug report (Linux)"]
    assert query["body"][0].startswith(
        "\r\n\r\nPlain Open PDF 0.1.0\r\n"
        "Ubuntu 24.04.1 LTS (Linux 6.8.0-45-generic)\r\n",
    )
    assert dialog.result() == feedback.FeedbackDialog.DialogCode.Accepted


def test_draft_never_includes_open_document_details(
    opened_urls: list[str],
    known_system: None,
    tmp_path: Path,
) -> None:
    _app()
    window = MainWindow()
    window.setWindowTitle(f"secret-report.pdf - {tmp_path}")
    dialog = feedback.FeedbackDialog("Plain Open PDF", "plain-open-pdf", window)

    dialog.findChild(QPushButton, "feedbackRequestFeatureButton").click()

    body = parse_qs(urlsplit(opened_urls[0]).query)["body"][0]
    assert "secret-report" not in body
    assert str(tmp_path) not in body
    assert body.count("\r\n") == 4


def test_web_form_button_opens_the_feedback_page(opened_urls: list[str]) -> None:
    _app()
    dialog = feedback.FeedbackDialog("Plain Open PDF", "plain-open-pdf")

    dialog.findChild(QPushButton, "feedbackWebFormButton").click()

    assert opened_urls == ["https://plaintxtoffice.com/feedback/"]
    assert dialog.result() == feedback.FeedbackDialog.DialogCode.Accepted


def test_missing_email_app_keeps_dialog_open_with_alternative(
    monkeypatch,
    known_system: None,
) -> None:
    _app()
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda _url: False)
    dialog = feedback.FeedbackDialog("Plain Open PDF", "plain-open-pdf")

    dialog.findChild(QPushButton, "feedbackRequestFeatureButton").click()

    assert not dialog.error_label.isHidden()
    assert "Use the Web Form" in dialog.error_label.text()
    assert dialog.result() == feedback.FeedbackDialog.DialogCode.Rejected


def test_failed_web_form_suggests_email(monkeypatch) -> None:
    _app()
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda _url: False)
    dialog = feedback.FeedbackDialog("Plain Open PDF", "plain-open-pdf")

    dialog.findChild(QPushButton, "feedbackWebFormButton").click()

    assert not dialog.error_label.isHidden()
    assert "Report a Bug" in dialog.error_label.text()
    assert dialog.result() == feedback.FeedbackDialog.DialogCode.Rejected


def test_help_menu_send_feedback_opens_dialog(monkeypatch) -> None:
    _app()
    shown: list[tuple[object, str, str]] = []
    monkeypatch.setattr(
        feedback,
        "show_feedback_dialog",
        lambda *args: shown.append(args),
    )
    window = MainWindow()

    menus = {
        menu.title(): menu for menu in window.menuBar().findChildren(QMenu)
    }
    help_actions = menus["Help"].actions()
    labels = [
        "-" if action.isSeparator() else action.text()
        for action in help_actions
    ]
    action = window.findChild(QAction, "sendFeedbackAction")

    assert labels == [
        "Keyboard Shortcuts",
        "-",
        "Send &Feedback...",
        "-",
        "Privacy Policy",
        "Terms of Service",
        "-",
        "About PlainOpenPDF",
    ]
    assert action is help_actions[2]

    action.trigger()

    assert shown == [(window, "PlainOpenPDF", "plain-open-pdf")]
