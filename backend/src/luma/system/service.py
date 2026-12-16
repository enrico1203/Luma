"""Stato del sistema: rete e display tramite luma-hostd, tunnel, versione, salute."""

from __future__ import annotations

import asyncio
import platform
import time
from typing import Any

import structlog

from luma import __version__
from luma.core.state import StateStore
from luma.errors import LumaError
from luma.mqtt import MqttManager
from luma.system.hostd import HostdClient
from luma.system.tunnel import TunnelService

log = structlog.get_logger(__name__)


class SystemService:
    def __init__(
        self,
        hostd: HostdClient,
        tunnel: TunnelService,
        state: StateStore,
        mqtt: MqttManager,
        poll_s: float,
    ) -> None:
        self.hostd = hostd
        self.tunnel = tunnel
        self._state = state
        self._mqtt = mqtt
        self._poll_s = poll_s
        self._task: asyncio.Task[None] | None = None
        self.started_at = time.time()
        self.network: dict[str, Any] = {"available": False}
        self.tunnel_status: dict[str, Any] = {}

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="system-poll")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _loop(self) -> None:
        while True:
            try:
                await self.refresh()
            except Exception:
                log.exception("system_poll_failed")
            await asyncio.sleep(self._poll_s)

    async def refresh(self) -> None:
        try:
            result = await self.hostd.call("network_status")
            self.network = {"available": True, **(result if isinstance(result, dict) else {"raw": result})}
        except LumaError as exc:
            self.network = {"available": False, "error": exc.code}
        self.tunnel_status = await self.tunnel.status()
        self._state.set("system/network", self.network)
        self._state.set("system/tunnel", self.tunnel_status)
        self._state.set("system/mqtt", {"connected": self._mqtt.connected})

    def version(self) -> dict[str, Any]:
        return {
            "version": __version__,
            "python": platform.python_version(),
            "api": "v1",
            "uptime_s": int(time.time() - self.started_at),
        }
