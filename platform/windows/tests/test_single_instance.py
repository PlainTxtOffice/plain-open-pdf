"""Focused tests for framed single-instance launch messages."""

from pathlib import Path

from plain_open_pdf.adapters.runtime.single_instance import (
    SingleInstanceCoordinator,
    _encode_launch_message,
)


class _ReadResult:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def data(self) -> bytes:
        return self._payload


class _ChunkSocket:
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = iter(chunks)
        self.aborted = False
        self.receipts = []

    def write(self, data):
        self.receipts.append(data)

    def flush(self):
        pass

    def readAll(self) -> _ReadResult:  # noqa: N802
        return _ReadResult(next(self._chunks))

    def abort(self) -> None:
        self.aborted = True


class _Window:
    def __init__(self) -> None:
        self.presented = False
        self.opened_path: Path | None = None

    def present(self) -> None:
        self.presented = True

    def open_document_in_tab(self, path: Path) -> None:
        self.opened_path = path


def test_coordinator_buffers_a_split_message() -> None:
    payload = _encode_launch_message(Path("split.pdf"))
    frame = len(payload).to_bytes(4, "big") + payload
    socket = _ChunkSocket([frame[:7], frame[7:]])
    window = _Window()
    coordinator = SingleInstanceCoordinator("split-message-test")
    coordinator._window = window
    coordinator._buffers[socket] = bytearray()

    coordinator._consume_connection(socket)
    assert window.presented is False
    assert socket.receipts == []

    coordinator._consume_connection(socket)
    assert window.presented is True
    assert window.opened_path == Path("split.pdf")
    assert socket.aborted is False
    assert socket.receipts == [b"1"]


def test_a_launch_that_arrives_during_a_dialog_waits_for_it(
    monkeypatch,
) -> None:
    from PySide6.QtWidgets import QApplication

    from plain_open_pdf.adapters.runtime import single_instance

    QApplication.instance() or QApplication([])
    dialog_open = [True]
    monkeypatch.setattr(
        single_instance,
        "_dialog_is_open",
        lambda: dialog_open[0],
    )
    window = _Window()
    coordinator = SingleInstanceCoordinator("held-launch-test")
    coordinator._window = window

    coordinator._handle_launch_message(
        _encode_launch_message(Path("C:/held.pdf")),
    )

    # The window comes forward, but the tab is not switched under the dialog.
    assert window.presented is True
    assert window.opened_path is None

    coordinator._open_held_paths()
    assert window.opened_path is None

    dialog_open[0] = False
    coordinator._open_held_paths()
    assert window.opened_path == Path("C:/held.pdf")
    assert coordinator._held_timer.isActive() is False


def test_a_forwarded_path_is_sent_as_an_absolute_path(
    monkeypatch,
    tmp_path: Path,
) -> None:
    from uuid import uuid4

    from PySide6.QtWidgets import QApplication

    application = QApplication.instance() or QApplication([])
    coordinator = SingleInstanceCoordinator(f"plainopenpdf-test-{uuid4()}")
    window = _Window()
    monkeypatch.chdir(tmp_path)
    try:
        coordinator.start_listening(window)

        assert coordinator.notify_existing_instance(Path("report.pdf")) is True
        for _ in range(3):
            application.processEvents()

        assert window.opened_path == tmp_path / "report.pdf"
    finally:
        coordinator.close()


def test_the_endpoint_name_is_kept_apart_for_each_user(monkeypatch) -> None:
    import getpass

    from plain_open_pdf import main

    monkeypatch.setattr(getpass, "getuser", lambda: "first")
    first = main._single_instance_server_name()
    monkeypatch.setattr(getpass, "getuser", lambda: "second")
    second = main._single_instance_server_name()

    assert first != second
    assert first.startswith("plainopenpdf.viewer.primary.")


def test_sender_stays_connected_until_busy_viewer_receives_path(tmp_path):
    """On Windows closing a pipe before the viewer reads it can lose a launch."""
    import os
    import subprocess
    import sys
    import time
    from uuid import uuid4

    from PySide6.QtWidgets import QApplication

    application = QApplication.instance() or QApplication([])
    name = f"plainopenpdf-test-{uuid4()}"
    viewer = _Window()
    server = SingleInstanceCoordinator(name)
    server.start_listening(viewer)
    ready = tmp_path / "sent"
    document = tmp_path / "second book (résumé).pdf"
    client = """
import sys
from pathlib import Path
from PySide6.QtCore import QCoreApplication
from plain_open_pdf.adapters.runtime import single_instance

class ObservedSocket(single_instance.QLocalSocket):
    def flush(self):
        result = super().flush()
        Path(sys.argv[2]).touch()
        return result

application = QCoreApplication([])
single_instance.QLocalSocket = ObservedSocket
sender = single_instance.SingleInstanceCoordinator(sys.argv[1])
assert sender.notify_existing_instance(Path(sys.argv[3]))
"""
    try:
        with subprocess.Popen(
            [sys.executable, "-B", "-c", client, name, str(ready), str(document)],
            cwd=Path(__file__).resolve().parents[1],
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as process:
            try:
                deadline = time.monotonic() + 15
                while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.01)
                assert ready.exists()
                # Hold off on servicing Qt until after the earlier write timeout.
                time.sleep(0.5)
                assert process.poll() is None
                deadline = time.monotonic() + 5
                while process.poll() is None and time.monotonic() < deadline:
                    application.processEvents()
                    time.sleep(0.005)
                assert process.poll() == 0
                assert viewer.opened_path == document
            finally:
                if process.poll() is None:
                    process.kill()
    finally:
        server.close()
