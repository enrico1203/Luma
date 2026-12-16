"""Telecamera del nodo 1: non ancora disponibile.

La fase 7 del piano porterà video, movimento e clip. Fino ad allora il modulo
accetta la configurazione (così il nodo 1 può già averla attiva) ma resta
spento e rifiuta ``camera_snapshot`` con un messaggio chiaro.
"""

from __future__ import annotations

from typing import Any

from luma_proto.config import NodeConfig

from . import CommandResult, Module

NOT_AVAILABLE = "telecamera non ancora disponibile (fase 7)"


class CameraModule(Module):
    name = "camera"

    async def start(self, cfg: NodeConfig) -> None:
        self.running = True
        self.status = "off"
        self.error = NOT_AVAILABLE

    async def command(self, name: str, args: dict[str, Any]) -> CommandResult | None:
        if name == "camera_snapshot":
            return "rejected", NOT_AVAILABLE
        return None
