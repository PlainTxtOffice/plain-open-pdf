"""Application entry point for the desktop PDF viewer."""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import getpass
import hashlib
import logging
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from plain_open_pdf.adapters.ocr.engine import create_engine_ocr_backend
from plain_open_pdf.adapters.runtime.single_instance import (
    SingleInstanceCoordinator,
    SingleInstanceServerStartError,
)
from plain_open_pdf.application.startup import (
    pre_rename_storage_root,
    prepare_storage,
)
from plain_open_pdf.config.crash_reporting import install_crash_handlers
from plain_open_pdf.config.path_handler import ASSETS_DIR
from plain_open_pdf.gui.views.dialogs.crash_dialog import QtCrashNotifier

if TYPE_CHECKING:
    from collections.abc import Sequence

    from plain_open_pdf.adapters.ocr.backend import PdfOcrBackend

logger = logging.getLogger(__name__)


_APP_NAME = "PlainOpenPDF"
# The log file keeps the name it had before the display name lost its
# spaces, so an update goes on writing to the same file.
_LOG_NAME = "Plain Open PDF"
_APP_USER_MODEL_ID = "plainopenpdf.viewer.0"
_APP_ICON_PATH = ASSETS_DIR / "plain_open_pdf.ico"
_APP_FONT_DIRECTORY = ASSETS_DIR / "fonts"
_SINGLE_INSTANCE_SERVER_NAME = "plainopenpdf.viewer.primary"


def _single_instance_server_name() -> str:
    """Return the launch-forwarding endpoint for this user's sign-in session.

    - Named pipes are shared by everyone signed in to the PC, so one fixed
      name would let only the first user's copy start. The name carries the
      user and the Windows session, which keeps each sign-in apart.
    """
    user = hashlib.sha256(getpass.getuser().casefold().encode()).hexdigest()
    session = ctypes.c_ulong(0)
    with contextlib.suppress(AttributeError, OSError):
        ctypes.windll.kernel32.ProcessIdToSessionId(
            os.getpid(),
            ctypes.byref(session),
        )
    return f"{_SINGLE_INSTANCE_SERVER_NAME}.{user[:16]}.{session.value}"


def build_argument_parser() -> argparse.ArgumentParser:
    """Build the command-line parser for the desktop viewer.

    Returns:
        The parser that accepts an optional PDF path to open at launch.

    """
    parser = argparse.ArgumentParser(
        description="PlainOpenPDF desktop viewer",
    )
    parser.add_argument(
        "pdf_path",
        nargs="?",
        type=Path,
        help="Optional PDF to open on launch.",
    )
    return parser


def _claim_windows_taskbar_identity() -> None:
    """Tag the process so the Windows taskbar uses our icon, not Python's."""
    if sys.platform != "win32":
        return

    with contextlib.suppress(AttributeError, OSError):
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            _APP_USER_MODEL_ID,
        )


def _configure_qt_font_directory() -> None:
    """Point Qt at bundled fonts when the directory exists."""
    if _APP_FONT_DIRECTORY.exists():
        os.environ.setdefault("QT_QPA_FONTDIR", str(_APP_FONT_DIRECTORY))


def _create_default_ocr_backend() -> PdfOcrBackend | None:
    """Return the OCR backend: the engine built into the app."""
    return create_engine_ocr_backend()


def main(argv: Sequence[str] | None = None) -> int:
    """Run the desktop PDF viewer application.

    Returns:
        The Qt application exit code.

    """
    parser = build_argument_parser()
    arguments = parser.parse_args(argv)

    prepare_storage()
    # Import storage consumers only after migration and fallback selection.
    from plain_open_pdf.config.logging.log_config import (  # noqa: PLC0415
        application_log_path,
        configure_logging,
    )
    from plain_open_pdf.gui.app import MainWindow  # noqa: PLC0415

    configure_logging(_LOG_NAME)
    pre_rename_root = pre_rename_storage_root()
    if pre_rename_root is not None:
        logger.warning(
            "Data folder could not be renamed and stays at %s; a later start "
            "retries once no other running copy of the app uses it.",
            pre_rename_root,
        )
    log_path = application_log_path(_LOG_NAME)
    install_crash_handlers(log_path=log_path)
    _claim_windows_taskbar_identity()
    _configure_qt_font_directory()

    application = QApplication(list(argv) if argv is not None else sys.argv)
    application.setApplicationName(_APP_NAME)
    install_crash_handlers(
        notify=QtCrashNotifier(application).notify,
        log_path=log_path,
    )
    if _APP_ICON_PATH.exists():
        application.setWindowIcon(QIcon(str(_APP_ICON_PATH)))

    single_instance = SingleInstanceCoordinator(_single_instance_server_name())
    if single_instance.notify_existing_instance(arguments.pdf_path):
        return 0

    window = MainWindow(
        initial_path=arguments.pdf_path,
        ocr_backend=_create_default_ocr_backend(),
    )
    try:
        single_instance.start_listening(window)
    except SingleInstanceServerStartError:
        # The app still works; later launches open their own window.
        logger.exception("Launches will not be forwarded to this window.")
    application.aboutToQuit.connect(single_instance.close)
    window.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
