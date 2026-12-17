"""Client del socket Unix di luma-hostd.

Protocollo JSON a righe: {"id","cmd","args"} -> {"id","ok","result"} oppure
{"id","ok":false,"error":{"code","message","details"?}}. Il backend può usare
solo l'elenco chiuso di comandi qui sotto (lo stesso di host/hostd).
"""

from __future__ import annotations

import asyncio
import itertools
import json
from pathlib import Path
from typing import Any

import structlog

from luma.errors import LumaError

log = structlog.get_logger(__name__)

COMMANDS = (
    "network_status",
    "wifi_scan",
    "wifi_connect",
    "wifi_forget",
    "display_brightness",
    "display_power",
    "kiosk_restart",
    "service_restart",
    "host_info",
    "update_check",
    "update_apply",
    "reboot",
    "shutdown",
)
SERVICES = ("backend", "web", "mqtt", "media", "voice", "cloudflared")

# tempi massimi per i comandi lenti, in secondi
SLOW = {
    "wifi_scan": 30.0,
    "wifi_connect": 60.0,
    "update_check": 90.0,
    "update_apply": 600.0,
    "kiosk_restart": 30.0,
    "service_restart": 60.0,
}

# codici di luma-hostd -> codici dell'API
ERROR_MAP = {
    "wrong_password": "wifi_wrong_password",
    "network_not_found": "wifi_network_not_found",
    "wifi_unavailable": "wifi_unavailable",
    "connect_failed": "wifi_connect_failed",
    "display_unavailable": "display_unavailable",
    "busy": "hostd_busy",
    "unsupported": "hostd_unsupported",
    "timeout": "hostd_timeout",
    "invalid_args": "validation_error",
}


class HostdClient:
    def __init__(self, socket_path: Path, timeout_s: float) -> None:
        self._path = socket_path
        self._timeout = timeout_s
        self._ids = itertools.count(1)

    @property
    def available(self) -> bool:
        return self._path.exists()

    async def call(self, cmd: str, args: dict[str, Any] | None = None, *, timeout: float | None = None) -> Any:
        if cmd not in COMMANDS:
            raise ValueError(cmd)
        req_id = str(next(self._ids))
        line = json.dumps({"id": req_id, "cmd": cmd, "args": args or {}}, separators=(",", ":")) + "\n"
        limit = timeout or max(self._timeout, SLOW.get(cmd, 0.0))
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_unix_connection(str(self._path)), 3.0)
        except (OSError, TimeoutError) as exc:
            raise LumaError("hostd_unavailable", details={"reason": type(exc).__name__}) from exc
        try:
            writer.write(line.encode())
            await writer.drain()
            raw = await asyncio.wait_for(reader.readline(), limit)
        except TimeoutError as exc:
            raise LumaError("hostd_timeout", details={"cmd": cmd}) from exc
        except OSError as exc:
            raise LumaError("hostd_unavailable", details={"reason": type(exc).__name__}) from exc
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass
        if not raw:
            raise LumaError("hostd_unavailable", details={"reason": "connessione chiusa"})
        try:
            resp = json.loads(raw)
        except ValueError as exc:
            raise LumaError("hostd_error", details={"reason": "risposta non valida"}) from exc
        if resp.get("ok"):
            return resp.get("result")
        err = resp.get("error") or {}
        code = str(err.get("code", "internal_error"))
        details = {"hostd_code": code, **(err.get("details") or {})}
        mapped = ERROR_MAP.get(code, "hostd_error")
        message = err.get("message") if mapped in ("hostd_error", "validation_error") else None
        log.info("hostd_error", cmd=cmd, code=code)
        raise LumaError(mapped, message, details=details)
