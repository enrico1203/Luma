"""Interfaccia del motore delle routine."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from luma.errors import LumaError


@dataclass
class TestReport:
    """Esito della prova: azioni eseguite e condizioni che sarebbero state vere."""

    actions: list[dict[str, Any]] = field(default_factory=list)
    conditions: list[dict[str, Any]] = field(default_factory=list)


class RoutineEngine(ABC):
    available: bool = True

    @abstractmethod
    async def start(self, routines: list[dict[str, Any]]) -> None: ...

    @abstractmethod
    async def stop(self) -> None: ...

    @abstractmethod
    async def reload(self, routine: dict[str, Any] | None, routine_id: str) -> None:
        """Una routine è cambiata (None = cancellata)."""

    @abstractmethod
    async def test(self, routine: dict[str, Any]) -> TestReport: ...

    async def runs(self, routine_id: str, limit: int) -> list[dict[str, Any]]:
        return []

    def validate(self, definition: dict[str, Any]) -> None:  # noqa: B027 - facoltativo
        """Controlli aggiuntivi sui parametri dei blocchi. Solleva LumaError."""


class NullEngine(RoutineEngine):
    """Motore assente: le routine si salvano ma non partono."""

    available = False

    async def start(self, routines: list[dict[str, Any]]) -> None:
        return None

    async def stop(self) -> None:
        return None

    async def reload(self, routine: dict[str, Any] | None, routine_id: str) -> None:
        return None

    async def test(self, routine: dict[str, Any]) -> TestReport:
        raise LumaError("routine_engine_unavailable")
