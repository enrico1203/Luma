"""Client minimo del Chrome DevTools Protocol, solo libreria standard.

Serve per le misure del kiosk (H-01, H-02, H-04) e per controllare che Chromium
risponda. Si collega a una porta di debug aperta su 127.0.0.1.
"""

from __future__ import annotations

import base64
import json
import os
import socket
import struct
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any


class CDPError(Exception):
    pass


def targets(port: int, host: str = "127.0.0.1", timeout: float = 5) -> list[dict[str, Any]]:
    with urllib.request.urlopen(f"http://{host}:{port}/json/list", timeout=timeout) as r:
        return json.loads(r.read().decode())


def version(port: int, host: str = "127.0.0.1", timeout: float = 5) -> dict[str, Any]:
    with urllib.request.urlopen(f"http://{host}:{port}/json/version", timeout=timeout) as r:
        return json.loads(r.read().decode())


def wait_for_port(port: int, timeout: float = 30) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: Exception | None = None
    while time.monotonic() < deadline:
        try:
            return version(port, timeout=2)
        except OSError as e:
            last = e
            time.sleep(0.5)
    raise CDPError(f"porta di debug {port} non raggiungibile: {last}")


class WebSocket:
    """Client WebSocket (RFC 6455) ridotto al necessario: testo, ping, chiusura."""

    def __init__(self, url: str, timeout: float = 30):
        u = urllib.parse.urlparse(url)
        if u.scheme != "ws":
            raise CDPError("solo ws:// locale")
        self.sock = socket.create_connection((u.hostname, u.port or 80), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        path = u.path + ("?" + u.query if u.query else "")
        req = (
            f"GET {path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise CDPError("handshake WebSocket interrotto")
            head += chunk
        status, _, rest = head.partition(b"\r\n\r\n")
        if b" 101 " not in status.split(b"\r\n", 1)[0]:
            raise CDPError("handshake WebSocket rifiutato: " + status.split(b"\r\n", 1)[0].decode())
        self._buf = rest

    def _recv_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(max(65536, n - len(self._buf)))
            if not chunk:
                raise CDPError("connessione WebSocket chiusa")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def send(self, text: str) -> None:
        payload = text.encode()
        header = bytearray([0x81])
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack(">H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", n)
        mask = os.urandom(4)
        header += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def recv(self) -> str:
        parts: list[bytes] = []
        while True:
            b0, b1 = self._recv_exact(2)
            opcode = b0 & 0x0F
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._recv_exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._recv_exact(8))[0]
            if b1 & 0x80:
                mask = self._recv_exact(4)
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(self._recv_exact(n)))
            else:
                data = self._recv_exact(n)
            if opcode == 0x8:
                raise CDPError("il browser ha chiuso la connessione")
            if opcode == 0x9:  # ping
                continue
            if opcode in (0x0, 0x1, 0x2):
                parts.append(data)
                if b0 & 0x80:
                    return b"".join(parts).decode()

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


class CDP:
    def __init__(self, ws_url: str, timeout: float = 60):
        self.ws = WebSocket(ws_url, timeout=timeout)
        self._id = 0
        self.events: list[dict[str, Any]] = []
        self.listeners: list[Callable[[dict[str, Any]], None]] = []

    @classmethod
    def page(cls, port: int) -> CDP:
        pages = [t for t in targets(port) if t.get("type") == "page"]
        if not pages:
            raise CDPError("nessuna pagina aperta")
        return cls(pages[0]["webSocketDebuggerUrl"])

    @classmethod
    def browser(cls, port: int) -> CDP:
        return cls(version(port)["webSocketDebuggerUrl"])

    def call(self, method: str, params: dict[str, Any] | None = None, timeout: float = 60) -> dict[str, Any]:
        self._id += 1
        my = self._id
        self.ws.send(json.dumps({"id": my, "method": method, "params": params or {}}))
        self.ws.sock.settimeout(timeout)
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == my:
                if "error" in msg:
                    raise CDPError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            if "method" in msg:
                self._event(msg)

    def _event(self, msg: dict[str, Any]) -> None:
        for fn in self.listeners:
            fn(msg)
        self.events.append(msg)
        if len(self.events) > 2000:
            del self.events[:1000]

    def wait_event(self, method: str, timeout: float = 30) -> dict[str, Any]:
        for i, e in enumerate(self.events):
            if e.get("method") == method:
                del self.events[i]
                return e
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.ws.sock.settimeout(max(0.1, deadline - time.monotonic()))
            try:
                msg = json.loads(self.ws.recv())
            except TimeoutError:
                break
            if msg.get("method") == method:
                for fn in self.listeners:
                    fn(msg)
                return msg
            if "method" in msg:
                self._event(msg)
        raise CDPError(f"evento {method} non arrivato")

    def evaluate(self, expr: str, timeout: float = 60) -> Any:
        r = self.call(
            "Runtime.evaluate",
            {"expression": expr, "awaitPromise": True, "returnByValue": True},
            timeout=timeout,
        )
        if "exceptionDetails" in r:
            raise CDPError("eccezione JavaScript: " + json.dumps(r["exceptionDetails"])[:500])
        return r.get("result", {}).get("value")

    def close(self) -> None:
        self.ws.close()
