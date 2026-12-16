"""Notifiche della casa: si salvano, arrivano ai client come evento e si possono rileggere."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Literal

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.core.events import Event, EventBus
from luma.core.state import StateStore
from luma.devices.registry import iso
from luma.storage.db import utcnow
from luma.storage.models import Notification

KEPT_DAYS = 30

Level = Literal["info", "warning"]


def notification_dict(row: Notification) -> dict[str, Any]:
    return {
        "id": row.id,
        "ts": row.ts,
        "title": row.title,
        "text": row.text,
        "level": row.level,
        "source": row.source,
        "read": row.read,
    }


class NotificationService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], state: StateStore, bus: EventBus) -> None:
        self._sessions = sessions
        self._state = state
        self._bus = bus
        bus.subscribe("reminder_due", self._on_reminder)

    async def notify(self, text: str, *, title: str = "", level: Level = "info", source: str = "sistema") -> None:
        async with self._sessions() as s:
            row = Notification(title=title[:64], text=text[:500], level=level, source=source)
            s.add(row)
            await s.commit()
        data = {**notification_dict(row), "ts": iso(row.ts)}
        self._state.event("notification", data)
        self._bus.publish("notification", data)

    async def _on_reminder(self, event: Event) -> None:
        await self.notify(event.data["text"], title="Promemoria", source="promemoria")

    async def list(self, *, offset: int, limit: int) -> list[dict[str, Any]]:
        async with self._sessions() as s:
            query = select(Notification).order_by(Notification.id.desc()).offset(offset).limit(limit)
            return [notification_dict(r) for r in (await s.execute(query)).scalars().all()]

    async def mark_all_read(self) -> None:
        async with self._sessions() as s:
            await s.execute(update(Notification).where(Notification.read.is_(False)).values(read=True))
            await s.commit()
        self._state.event("notifications_read")

    async def clear(self) -> None:
        async with self._sessions() as s:
            await s.execute(delete(Notification))
            await s.commit()
        self._state.event("notifications_read")

    async def prune(self) -> None:
        async with self._sessions() as s:
            await s.execute(delete(Notification).where(Notification.ts < utcnow() - timedelta(days=KEPT_DAYS)))
            await s.commit()
