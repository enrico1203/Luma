"""Uplink del nodo: ``mqtt`` (WiFi, diretto all'hub) oppure ``lora`` (attraverso il ponte)."""

from __future__ import annotations

from typing import Any, Protocol

__all__ = ["Uplink"]


class Uplink(Protocol):
    kind: str

    async def start(self) -> None: ...

    async def stop(self) -> None: ...

    async def send_telemetry(self, rec: dict[str, Any]) -> None: ...

    async def send_event(self, rec: dict[str, Any]) -> None: ...

    def state_changed(self) -> None: ...

    def pending_count(self) -> int: ...

    async def radio_params_changed(self) -> None: ...
