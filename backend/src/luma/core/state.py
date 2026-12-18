"""Stato condiviso con i client e numeri progressivi per il WebSocket.

Il backend è l'unico a scrivere lo stato. Ogni modifica produce una patch con
un `seq` crescente; gli eventi usano la stessa numerazione. Le ultime
modifiche restano in un buffer per permettere ai client di riprendere.
"""

from __future__ import annotations

import asyncio
import copy
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

TOP_KEYS = ("devices", "rooms", "nodes", "connectors", "routines", "system", "media", "alarms", "calendar")

_MISSING = object()


@dataclass(slots=True)
class Message:
    seq: int
    body: dict[str, Any]
    # filtro facoltativo: solo questo utente riceve il messaggio
    audience: str | None = None
    path: str | None = None


@dataclass(eq=False)
class Subscriber:
    queue: asyncio.Queue[Message] = field(default_factory=asyncio.Queue)
    overflow: bool = False
    max_pending: int = 10000

    def push(self, msg: Message) -> None:
        if self.queue.qsize() >= self.max_pending:
            self.overflow = True
            return
        self.queue.put_nowait(msg)


def split_path(path: str) -> list[str]:
    parts = [p for p in path.strip("/").split("/") if p]
    if not parts:
        raise ValueError("percorso vuoto")
    return parts


class StateStore:
    def __init__(self, buffer_size: int = 5000) -> None:
        self._state: dict[str, Any] = {k: {} for k in TOP_KEYS}
        self._seq = 0
        self._buffer: deque[Message] = deque(maxlen=buffer_size)
        self._subscribers: set[Subscriber] = set()

    # --- lettura -----------------------------------------------------------

    @property
    def seq(self) -> int:
        return self._seq

    def snapshot(self) -> tuple[int, dict[str, Any]]:
        return self._seq, copy.deepcopy(self._state)

    def get(self, path: str, default: Any = None) -> Any:
        node: Any = self._state
        for part in split_path(path):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return copy.deepcopy(node)

    def since(self, seq: int) -> list[Message] | None:
        """Messaggi con numero maggiore di `seq`, o None se non sono più nel buffer."""
        if seq > self._seq or seq < 0:
            return None
        if seq == self._seq:
            return []
        if not self._buffer or self._buffer[0].seq > seq + 1:
            return None
        return [m for m in self._buffer if m.seq > seq]

    # --- scrittura ---------------------------------------------------------

    def set(self, path: str, value: Any) -> bool:
        """Imposta un valore. Restituisce False se non cambia nulla."""
        parts = split_path(path)
        node = self._state
        for part in parts[:-1]:
            nxt = node.get(part)
            if not isinstance(nxt, dict):
                nxt = {}
                node[part] = nxt
            node = nxt
        current = node.get(parts[-1], _MISSING)
        if current is not _MISSING and current == value:
            return False
        node[parts[-1]] = copy.deepcopy(value)
        self._emit({"type": "patch", "path": "/".join(parts), "value": copy.deepcopy(value)}, path="/".join(parts))
        return True

    def update(self, path: str, values: dict[str, Any]) -> int:
        changed = 0
        for key, value in values.items():
            if self.set(f"{path}/{key}", value):
                changed += 1
        return changed

    def remove(self, path: str) -> bool:
        parts = split_path(path)
        node: Any = self._state
        for part in parts[:-1]:
            if not isinstance(node, dict) or part not in node:
                return False
            node = node[part]
        if not isinstance(node, dict) or parts[-1] not in node:
            return False
        del node[parts[-1]]
        self._emit({"type": "patch", "path": "/".join(parts), "value": None, "op": "remove"}, path="/".join(parts))
        return True

    def event(self, kind: str, data: dict[str, Any] | None = None, audience: str | None = None) -> int:
        body = {"type": "event", "event": {"kind": kind, **(data or {})}}
        return self._emit(body, audience=audience)

    def _emit(self, body: dict[str, Any], *, audience: str | None = None, path: str | None = None) -> int:
        self._seq += 1
        body["seq"] = self._seq
        msg = Message(self._seq, body, audience, path)
        self._buffer.append(msg)
        for sub in list(self._subscribers):
            sub.push(msg)
        return self._seq

    # --- iscrizioni --------------------------------------------------------

    def subscribe(self) -> Subscriber:
        sub = Subscriber()
        self._subscribers.add(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        self._subscribers.discard(sub)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)


def coalesce(messages: Iterable[Message]) -> list[Message]:
    """Raggruppa le patch: per ogni percorso resta solo l'ultima.

    Una patch su un percorso cancella quelle precedenti sui suoi sotto-percorsi.
    Gli eventi restano tutti e nell'ordine. Il risultato è ordinato per seq.
    """
    items = list(messages)
    keep: list[Message] = []
    seen_paths: list[str] = []
    for msg in reversed(items):
        if msg.path is None:
            keep.append(msg)
            continue
        p = msg.path
        if any(p == s or p.startswith(s + "/") for s in seen_paths):
            continue
        seen_paths.append(p)
        keep.append(msg)
    keep.reverse()
    return keep
