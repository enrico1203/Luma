"""Bus degli eventi interno: collega i servizi senza dipendenze dirette.

Ogni gestore gira isolato: un'eccezione viene registrata e non ferma gli altri.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import structlog

log = structlog.get_logger(__name__)

Handler = Callable[["Event"], Awaitable[None] | None]


@dataclass(slots=True)
class Event:
    kind: str
    data: dict[str, Any] = field(default_factory=dict)


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = defaultdict(list)
        self._tasks: set[asyncio.Task[None]] = set()

    def subscribe(self, kind: str, handler: Handler) -> Callable[[], None]:
        """`kind` è un tipo preciso oppure "*" per tutti."""
        self._handlers[kind].append(handler)

        def _unsubscribe() -> None:
            if handler in self._handlers[kind]:
                self._handlers[kind].remove(handler)

        return _unsubscribe

    def publish(self, kind: str, data: dict[str, Any] | None = None) -> None:
        event = Event(kind, data or {})
        for handler in [*self._handlers.get(kind, ()), *self._handlers.get("*", ())]:
            try:
                result = handler(event)
            except Exception:
                log.exception("event_handler_failed", kind=kind)
                continue
            if asyncio.iscoroutine(result):
                task = asyncio.ensure_future(self._guard(kind, result))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)

    @staticmethod
    async def _guard(kind: str, coro: Awaitable[None]) -> None:
        try:
            await coro
        except Exception:
            log.exception("event_handler_failed", kind=kind)

    async def drain(self) -> None:
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)
