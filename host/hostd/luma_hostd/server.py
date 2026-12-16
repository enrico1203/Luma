"""Server su socket Unix, condiviso da luma-hostd e sim-hostd."""

from __future__ import annotations

import grp
import logging
import os
import socket
import socketserver
import stat
import struct
import threading
from typing import Any

from . import errors, protocol
from .errors import HostdError

log = logging.getLogger("luma_hostd.server")

MAX_CONNECTIONS = 16
IDLE_TIMEOUT_S = 300


def peer_credentials(sock: socket.socket) -> tuple[int, int, int] | None:
    """(pid, uid, gid) del processo collegato, solo su Linux."""
    so_peercred = getattr(socket, "SO_PEERCRED", None)
    if so_peercred is None:
        return None
    try:
        data = sock.getsockopt(socket.SOL_SOCKET, so_peercred, struct.calcsize("3i"))
        return struct.unpack("3i", data)
    except OSError:
        return None


class _Handler(socketserver.StreamRequestHandler):
    server: "HostdServer"

    def setup(self) -> None:
        super().setup()
        self.request.settimeout(IDLE_TIMEOUT_S)

    def handle(self) -> None:
        if not self.server.slots.acquire(blocking=False):
            err = HostdError(errors.BUSY, "Troppe connessioni aperte")
            self.wfile.write(protocol.encode(protocol.error_response(None, err)))
            return
        try:
            creds = peer_credentials(self.request)
            log.debug("connessione da pid/uid/gid=%s", creds)
            while True:
                try:
                    line = self.rfile.readline(protocol.MAX_LINE_BYTES + 1)
                except (TimeoutError, OSError):
                    return
                if not line:
                    return
                if len(line) > protocol.MAX_LINE_BYTES and not line.endswith(b"\n"):
                    err = HostdError(errors.INVALID_REQUEST, "Richiesta troppo lunga")
                    self.wfile.write(protocol.encode(protocol.error_response(None, err)))
                    return
                if not line.strip():
                    continue
                resp = protocol.process_line(line.rstrip(b"\r\n"), self.server.dispatcher)
                try:
                    self.wfile.write(protocol.encode(resp))
                    self.wfile.flush()
                except OSError:
                    return
        finally:
            self.server.slots.release()


class HostdServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(
        self,
        path: str,
        dispatcher: protocol.Dispatcher,
        group: str | int | None = None,
        mode: int = 0o660,
    ):
        self.dispatcher = dispatcher
        self.slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        self.socket_path = path
        _remove_stale(path)
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        # Nessuna finestra in cui il socket è accessibile a tutti.
        old = os.umask(0o177)
        try:
            super().__init__(path, _Handler)
        finally:
            os.umask(old)
        gid = _resolve_gid(group)
        if gid is not None:
            os.chown(path, -1, gid)
        os.chmod(path, mode)

    def server_close(self) -> None:
        super().server_close()
        try:
            os.unlink(self.socket_path)
        except FileNotFoundError:
            pass


def _resolve_gid(group: str | int | None) -> int | None:
    if group is None or group == "":
        return None
    if isinstance(group, int):
        return group
    if group.isdigit():
        return int(group)
    try:
        return grp.getgrnam(group).gr_gid
    except KeyError:
        log.warning("gruppo %s inesistente: il socket resta del gruppo del processo", group)
        return None


def _remove_stale(path: str) -> None:
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    if not stat.S_ISSOCK(st.st_mode):
        raise RuntimeError(f"{path} esiste e non è un socket")
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    probe.settimeout(1)
    try:
        probe.connect(path)
    except OSError:
        os.unlink(path)  # socket rimasto da un processo terminato
        return
    finally:
        probe.close()
    raise RuntimeError(f"un altro processo ascolta già su {path}")


class Client:
    """Client minimo, usato dai test e dallo strumento da riga di comando."""

    def __init__(self, path: str, timeout: float = 60):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        self.sock.connect(path)
        self.file = self.sock.makefile("rwb")
        self._next = 0

    def call(self, cmd: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        import json

        self._next += 1
        req: dict[str, Any] = {"id": str(self._next), "cmd": cmd}
        if args is not None:
            req["args"] = args
        self.file.write((json.dumps(req) + "\n").encode())
        self.file.flush()
        line = self.file.readline()
        if not line:
            raise ConnectionError("connessione chiusa da luma-hostd")
        return json.loads(line)

    def send_raw(self, data: bytes) -> dict[str, Any] | None:
        import json

        self.file.write(data)
        self.file.flush()
        line = self.file.readline()
        return json.loads(line) if line else None

    def close(self) -> None:
        try:
            self.file.close()
        finally:
            self.sock.close()

    def __enter__(self) -> "Client":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
