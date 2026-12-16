"""Tunnel cloudflared: token scritto in un file condiviso e stato letto dalle metriche.

Il token arriva dal display o dalla console e finisce in LUMA_TUNNEL_TOKEN_FILE,
in un volume condiviso con il container di cloudflared (che lo legge con
--token-file). Lo stato si ricava da /ready di cloudflared, con le metriche
Prometheus come riserva.
"""

from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from typing import Any

import httpx
import structlog

from luma.errors import LumaError

log = structlog.get_logger(__name__)

_HA_RE = re.compile(r"^cloudflared_tunnel_ha_connections\s+([0-9.eE+-]+)$", re.M)


def validate_token(token: str) -> dict[str, Any]:
    """Un token di cloudflared è un JSON in base64 con a (account), t (tunnel), s (segreto)."""
    token = token.strip()
    if not 50 <= len(token) <= 4096 or not re.fullmatch(r"[A-Za-z0-9+/=_-]+", token):
        raise LumaError("tunnel_token_invalid")
    padded = token + "=" * (-len(token) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded) if ("-" in token or "_" in token) else base64.b64decode(padded)
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise LumaError("tunnel_token_invalid") from exc
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) and data.get(k) for k in ("a", "t", "s")):
        raise LumaError("tunnel_token_invalid")
    return {"account_tag": data["a"], "tunnel_id": data["t"]}


# Leggibile dal gruppo di cloudflared, che legge il token dal volume condiviso.
TOKEN_FILE_MODE = 0o640


class TunnelService:
    def __init__(self, token_file: Path, metrics_url: str | None) -> None:
        self._file = token_file
        self._metrics = metrics_url.rstrip("/") if metrics_url else None

    @property
    def configured(self) -> bool:
        try:
            return self._file.exists() and self._file.stat().st_size > 0
        except OSError:
            return False

    def tunnel_id(self) -> str | None:
        try:
            return validate_token(self._file.read_text())["tunnel_id"]
        except (OSError, LumaError):
            return None

    def write_token(self, token: str) -> dict[str, Any]:
        info = validate_token(token)
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._file.with_name(self._file.name + ".tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, TOKEN_FILE_MODE)
            with os.fdopen(fd, "w") as fh:
                fh.write(token.strip() + "\n")
            os.chmod(tmp, TOKEN_FILE_MODE)
            os.replace(tmp, self._file)
        except OSError as exc:
            log.error("tunnel_token_write_failed", error=str(exc))
            raise LumaError("tunnel_token_write_failed", details={"reason": type(exc).__name__}) from exc
        log.info("tunnel_token_saved", tunnel_id=info["tunnel_id"])
        return info

    def clear_token(self) -> None:
        try:
            self._file.unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise LumaError("tunnel_token_write_failed", details={"reason": type(exc).__name__}) from exc

    async def status(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "configured": self.configured,
            "tunnel_id": self.tunnel_id(),
            "reachable": False,
            "connected": False,
            "connections": 0,
        }
        if not self._metrics:
            return out
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                r = await client.get(f"{self._metrics}/ready")
                out["reachable"] = True
                try:
                    data = r.json()
                    out["connections"] = int(data.get("readyConnections") or 0)
                except ValueError:
                    pass
                if out["connections"] == 0 and r.status_code == 404:
                    m = await client.get(f"{self._metrics}/metrics")
                    found = _HA_RE.search(m.text)
                    out["connections"] = int(float(found.group(1))) if found else 0
                out["connected"] = out["connections"] > 0
        except httpx.HTTPError:
            pass
        return out
