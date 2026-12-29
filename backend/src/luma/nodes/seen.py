"""Messaggi già ricevuti: il ponte ritrasmette, e ogni lettura deve contare una volta sola."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.storage.db import utcnow
from luma.storage.models import SeenSeq

WINDOW = 4096  # numeri ricordati per ogni nodo
KEEP = timedelta(days=7)


class SeenMessages:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._recent: dict[str, deque[int]] = {}
        self._unsaved: list[dict[str, Any]] = []
        self.duplicates = 0

    async def load(self) -> None:
        self._recent.clear()
        async with self._sessions() as s:
            query = select(SeenSeq.node_id, SeenSeq.seq).where(SeenSeq.ts >= utcnow() - KEEP).order_by(SeenSeq.ts)
            for node_id, seq in await s.execute(query):
                self._of(node_id).append(seq)

    def _of(self, node_id: str) -> deque[int]:
        return self._recent.setdefault(node_id, deque(maxlen=WINDOW))

    def is_new(self, node_id: str, seq: int, now: datetime) -> bool:
        """Registra il numero e dice se è la prima volta che arriva."""
        recent = self._of(node_id)
        if seq in recent:
            self.duplicates += 1
            return False
        recent.append(seq)
        self._unsaved.append({"node_id": node_id, "seq": seq, "ts": now})
        return True

    async def flush(self) -> None:
        rows, self._unsaved = self._unsaved, []
        if not rows:
            return
        async with self._sessions() as s:
            await s.execute(insert(SeenSeq).values(rows).on_conflict_do_nothing())
            await s.commit()

    async def prune(self) -> int:
        async with self._sessions() as s:
            result = await s.execute(delete(SeenSeq).where(SeenSeq.ts < utcnow() - KEEP))
            await s.commit()
        return cast(CursorResult[Any], result).rowcount or 0

    async def forget(self, node_id: str) -> None:
        self._recent.pop(node_id, None)
        self._unsaved = [row for row in self._unsaved if row["node_id"] != node_id]
        async with self._sessions() as s:
            await s.execute(delete(SeenSeq).where(SeenSeq.node_id == node_id))
            await s.commit()
