"""Local-socket coordination for a single desktop application instance."""

from __future__ import annotations

import contextlib
import json
import logging
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from PySide6.QtCore import QObject, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

if TYPE_CHECKING:
    from collections.abc import Mapping


logger = logging.getLogger(__name__)
_HEADER_SIZE = 4
_MAX_MESSAGE_SIZE = 1024 * 1024
_RECEIVED = b"1"
_RECEIPT_TIMEOUT_MS = 10_000
#: How often a launch held back by an open dialog is tried again.
_HELD_LAUNCH_RETRY_MS = 250


def _dialog_is_open() -> bool:
    """Return whether the app is waiting on a modal dialog."""
    if QApplication.instance() is None:
        return False
    return QApplication.activeModalWidget() is not None


class SingleInstanceServerStartError(RuntimeError):
    """Raised when the primary-instance local server cannot be started."""

    def __init__(self, server_error: str) -> None:
        """Store the local-server startup failure details."""
        super().__init__(
            f"Could not start the single-instance server: {server_error}",
        )


class InstanceWindow(Protocol):
    """Window operations used by forwarded launch requests."""

    def present(self) -> None: ...  # noqa: D102

    def open_document_in_tab(self, path: Path) -> None: ...  # noqa: D102


class SingleInstanceCoordinator(QObject):
    """Own the primary endpoint and forward launches from later processes."""

    def __init__(self, server_name: str) -> None:
        """Initialize the coordinator for a specific local server name."""
        super().__init__()
        self._server_name = server_name
        self._server: QLocalServer | None = None
        self._window: InstanceWindow | None = None
        self._connections: set[QLocalSocket] = set()
        self._buffers: dict[QLocalSocket, bytearray] = {}
        self._held_paths: list[Path] = []
        self._held_timer = QTimer(self)
        self._held_timer.setInterval(_HELD_LAUNCH_RETRY_MS)
        self._held_timer.timeout.connect(self._open_held_paths)

    def notify_existing_instance(self, pdf_path: Path | None) -> bool:
        """Forward a length-delimited launch request when a primary exists."""
        socket = QLocalSocket(self)
        socket.connectToServer(self._server_name)
        if not socket.waitForConnected(200):
            socket.abort()
            return False

        # The primary has its own working folder, so a relative path would
        # name a different file there.
        if pdf_path is not None:
            pdf_path = pdf_path.absolute()
        payload = _encode_launch_message(pdf_path)
        frame = len(payload).to_bytes(_HEADER_SIZE, "big") + payload
        socket.write(frame)
        socket.flush()
        # On Windows, a successful write can still be lost when the sender
        # exits before the busy viewer has read its pipe. Keep the forwarding
        # process alive until the viewer receives the frame. A loopback call
        # on the listener's own thread cannot wait for its own event loop.
        if self._server is None:
            if not socket.bytesAvailable():
                socket.waitForReadyRead(_RECEIPT_TIMEOUT_MS)
            receipt = socket.read(1) if socket.bytesAvailable() else b""
            if receipt != _RECEIVED:
                # An older viewer might have opened the file without replying.
                # Never retry an ambiguous delivery or start a second viewer.
                logger.warning("The open window did not confirm the launch.")
        else:
            socket.waitForBytesWritten(200)
        socket.disconnectFromServer()
        socket.waitForDisconnected(200)
        socket.close()
        return True

    def start_listening(self, window: InstanceWindow) -> None:
        """Claim the endpoint for the primary process."""
        server = QLocalServer(self)
        if not server.listen(self._server_name):
            QLocalServer.removeServer(self._server_name)
            if not server.listen(self._server_name):
                raise SingleInstanceServerStartError(server.errorString())

        self._server = server
        self._window = window
        server.newConnection.connect(self._handle_new_connection)

    def close(self) -> None:
        """Release the endpoint on shutdown."""
        if self._server is not None:
            self._server.close()
            QLocalServer.removeServer(self._server_name)
            self._server = None

    def _handle_new_connection(self) -> None:
        server = self._server
        if server is None:
            return

        while server.hasPendingConnections():
            socket = server.nextPendingConnection()
            if socket is None:
                return
            self._connections.add(socket)
            self._buffers[socket] = bytearray()
            socket.readyRead.connect(partial(self._consume_connection, socket))
            socket.disconnected.connect(
                partial(self._finalize_connection, socket),
            )

    def _consume_connection(self, socket: QLocalSocket) -> None:
        buffer = self._buffers.get(socket)
        if buffer is None:
            return
        buffer.extend(bytes(socket.readAll().data()))

        while len(buffer) >= _HEADER_SIZE:
            payload_size = int.from_bytes(buffer[:_HEADER_SIZE], "big")
            if payload_size > _MAX_MESSAGE_SIZE:
                logger.error("Discarded oversized launch message")
                socket.abort()
                return
            frame_size = _HEADER_SIZE + payload_size
            if len(buffer) < frame_size:
                return
            payload = bytes(buffer[_HEADER_SIZE:frame_size])
            del buffer[:frame_size]
            # A file can wait behind a modal dialog. Acknowledge its receipt
            # before opening it or doing any expensive work on the GUI thread.
            socket.write(_RECEIVED)
            socket.flush()
            self._handle_launch_message(payload)

    def _finalize_connection(self, socket: QLocalSocket) -> None:
        self._connections.discard(socket)
        self._buffers.pop(socket, None)
        with contextlib.suppress(RuntimeError):
            socket.close()

    def _handle_launch_message(self, payload: bytes) -> None:
        window = self._window
        if window is None:
            return

        message = _decode_launch_message(payload)
        if message is None:
            return
        window.present()
        raw_path = message.get("pdf_path")
        if not isinstance(raw_path, str) or not raw_path:
            return
        # A dialog such as "Unsaved Changes" runs its own event loop, and
        # this message can arrive inside it. Opening a tab then would
        # switch documents under the dialog, which would go on to save or
        # close the wrong one. The file is opened once the dialog is gone.
        if _dialog_is_open() or self._held_paths:
            self._held_paths.append(Path(raw_path))
            self._held_timer.start()
            return
        window.open_document_in_tab(Path(raw_path))

    def _open_held_paths(self) -> None:
        """Open the files that arrived while a dialog was open."""
        window = self._window
        if window is None:
            self._held_paths.clear()
        while self._held_paths and window is not None:
            if _dialog_is_open():
                return
            window.open_document_in_tab(self._held_paths.pop(0))
        self._held_timer.stop()


def _encode_launch_message(pdf_path: Path | None) -> bytes:
    return json.dumps(
        {"pdf_path": str(pdf_path) if pdf_path is not None else None},
    ).encode("utf-8")


def _decode_launch_message(payload: bytes) -> Mapping[str, object] | None:
    try:
        message = json.loads(payload.decode("utf-8"))
    except UnicodeDecodeError, json.JSONDecodeError:
        logger.exception("Discarded malformed launch message")
        return None
    return message if isinstance(message, dict) else None
