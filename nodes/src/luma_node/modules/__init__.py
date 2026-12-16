"""Moduli del nodo. Ognuno si avvia e si ferma in base alla configurazione."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from luma_proto.config import NodeConfig

if TYPE_CHECKING:  # pragma: no cover
    from ..runtime import NodeRuntime

__all__ = ["Module", "ModuleError", "CommandResult"]


class ModuleError(RuntimeError):
    """Il modulo non parte: la configurazione torna alla revisione precedente."""


CommandResult = tuple[str, str | None]  # ("done" | "failed" | "rejected", dettaglio)


class Module:
    name = ""

    def __init__(self, runtime: "NodeRuntime"):
        self.rt = runtime
        self.status = "off"  # ok | error | off
        self.error: str | None = None
        self.running = False

    async def start(self, cfg: NodeConfig) -> None:
        """Avvia con la configurazione data. Solleva ``ModuleError`` se non può partire."""
        self.running = True
        self.status = "ok"

    async def stop(self) -> None:
        self.running = False
        self.status = "off"
        self.error = None

    async def command(self, name: str, args: dict[str, Any]) -> CommandResult | None:
        """Gestisce un comando. None se il comando non è di questo modulo."""
        return None

    def set_error(self, message: str | None) -> None:
        self.error = message
        if message:
            self.status = "error"
            self.rt.note_error(f"{self.name}: {message}")
        elif self.running:
            self.status = "ok"
