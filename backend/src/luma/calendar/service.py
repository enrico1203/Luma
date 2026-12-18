"""Calendario dell'hub.

Gli eventi locali stanno nel database. Quelli di Google, Microsoft e degli
indirizzi iCal li legge ciascun connettore e li pubblica nei propri dati; questo
servizio li unisce e mette il risultato nello stato condiviso, sotto `calendar`:

- `calendar/calendars`: i calendari disponibili e se si possono modificare;
- `calendar/events`: gli eventi da 35 giorni fa a 120 giorni da oggi, in ordine.

Creare, modificare o eliminare un evento di un calendario collegato passa per
le azioni del suo connettore, che poi ripubblica i propri eventi.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.connectors.service import ConnectorService
from luma.core.state import StateStore
from luma.errors import LumaError
from luma.storage.db import utcnow
from luma.storage.models import CalendarEvent

log = structlog.get_logger(__name__)

LOCAL = "local"
LOCAL_NAME = "LUMA"
# tipi di connettore che portano eventi; i primi due si possono anche modificare
WRITABLE_TYPES = ("google_calendar", "microsoft_calendar")
READ_ONLY_TYPES = ("calendar",)
PAST_DAYS = 35
FUTURE_DAYS = 120
FIELDS = ("title", "start", "end", "all_day", "location", "notes")


def window(tz: ZoneInfo) -> tuple[datetime, datetime]:
    """Il periodo che l'hub tiene a portata: lo usano anche i connettori."""
    today = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    return today - timedelta(days=PAST_DAYS), today + timedelta(days=FUTURE_DAYS)


def event_dict(row: CalendarEvent, tz: ZoneInfo) -> dict[str, Any]:
    return {
        "id": row.id,
        "calendar": LOCAL,
        "title": row.title,
        "start": row.start.astimezone(tz).isoformat(),
        "end": row.end.astimezone(tz).isoformat(),
        "all_day": row.all_day,
        "location": row.location,
        "notes": row.notes,
        "editable": True,
    }


def check_range(fields: dict[str, Any]) -> None:
    if fields["end"] <= fields["start"]:
        raise LumaError("calendar_range_invalid")


class CalendarService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        state: StateStore,
        connectors: ConnectorService,
        scheduler: AsyncIOScheduler,
        timezone: str,
    ) -> None:
        self._sessions = sessions
        self._state = state
        self._connectors = connectors
        self._scheduler = scheduler
        self._tz = ZoneInfo(timezone)
        self._local: list[dict[str, Any]] = []
        self._task: asyncio.Task[None] | None = None

    async def load(self) -> None:
        await self._reload()
        # a mezzanotte il periodo pubblicato si sposta di un giorno
        self._scheduler.add_job(self._reload, "cron", hour=0, minute=1, id="calendar_window", replace_existing=True)
        self._task = asyncio.create_task(self._watch())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    # --- lettura -----------------------------------------------------------

    def calendars(self) -> list[dict[str, Any]]:
        out = [{"id": LOCAL, "type": LOCAL, "name": LOCAL_NAME, "writable": True, "connected": True}]
        for instance_id, kind in sorted(self._connectors.active().items()):
            if kind not in WRITABLE_TYPES + READ_ONLY_TYPES:
                continue
            data = self._state.get(f"connectors/{instance_id}/data") or {}
            connected = data.get("connected", True)
            name = data.get("name") or {"google_calendar": "Google", "microsoft_calendar": "Microsoft"}.get(
                kind, "iCal"
            )
            out.append(
                {
                    "id": instance_id,
                    "type": kind,
                    "name": name,
                    "writable": kind in WRITABLE_TYPES and connected,
                    "connected": connected,
                }
            )
        return out

    def events(self, start: datetime | None = None, end: datetime | None = None) -> list[dict[str, Any]]:
        """Gli eventi già letti, eventualmente solo quelli che toccano un periodo."""
        out = list(self._local)
        for cal in self.calendars()[1:]:
            data = self._state.get(f"connectors/{cal['id']}/data") or {}
            for event in data.get("events", []):
                out.append({**event, "calendar": cal["id"], "editable": cal["writable"]})
        if start:
            out = [e for e in out if datetime.fromisoformat(e["end"]) > start]
        if end:
            out = [e for e in out if datetime.fromisoformat(e["start"]) < end]
        return sorted(out, key=lambda e: (e["start"], e["title"]))

    def _writable(self, calendar_id: str) -> None:
        cal = next((c for c in self.calendars() if c["id"] == calendar_id), None)
        if cal is None:
            raise LumaError("calendar_not_found", details={"calendar": calendar_id})
        if not cal["writable"]:
            raise LumaError("calendar_read_only", details={"calendar": calendar_id})

    # --- scrittura ---------------------------------------------------------

    async def create(self, calendar_id: str, fields: dict[str, Any], user_id: str | None) -> dict[str, Any]:
        check_range(fields)
        self._writable(calendar_id)
        if calendar_id != LOCAL:
            result = await self._connectors.run_action(calendar_id, "create_event", _remote(fields))
            return {**result, "calendar": calendar_id, "editable": True}
        async with self._sessions() as s:
            row = CalendarEvent(**{k: fields.get(k) for k in FIELDS}, created_by=user_id)
            s.add(row)
            await s.commit()
        await self._reload()
        return event_dict(row, self._tz)

    async def update(self, calendar_id: str, event_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        self._writable(calendar_id)
        if calendar_id != LOCAL:
            current = next((e for e in self.events() if e["calendar"] == calendar_id and e["id"] == event_id), None)
            if current is None:
                raise LumaError("calendar_event_not_found")
            merged = {
                "start": datetime.fromisoformat(current["start"]),
                "end": datetime.fromisoformat(current["end"]),
                **fields,
            }
            check_range(merged)
            params = {"id": event_id, **_remote({**current, **merged})}
            result = await self._connectors.run_action(calendar_id, "update_event", params)
            return {**result, "calendar": calendar_id, "editable": True}
        async with self._sessions() as s:
            row = await s.get(CalendarEvent, event_id)
            if row is None:
                raise LumaError("calendar_event_not_found")
            for key, value in fields.items():
                setattr(row, key, value)
            check_range({"start": row.start, "end": row.end})
            row.updated_at = utcnow()
            await s.commit()
        await self._reload()
        return event_dict(row, self._tz)

    async def delete(self, calendar_id: str, event_id: str) -> None:
        self._writable(calendar_id)
        if calendar_id != LOCAL:
            await self._connectors.run_action(calendar_id, "delete_event", {"id": event_id})
            return
        async with self._sessions() as s:
            row = await s.get(CalendarEvent, event_id)
            if row is None:
                raise LumaError("calendar_event_not_found")
            await s.delete(row)
            await s.commit()
        await self._reload()

    # --- stato condiviso ---------------------------------------------------

    async def _reload(self) -> None:
        start, end = window(self._tz)
        async with self._sessions() as s:
            query = (
                select(CalendarEvent)
                .where(CalendarEvent.end > start, CalendarEvent.start < end)
                .order_by(CalendarEvent.start)
            )
            rows = (await s.execute(query)).scalars().all()
        self._local = [event_dict(r, self._tz) for r in rows]
        self._publish()

    def _publish(self) -> None:
        self._state.set("calendar/calendars", self.calendars())
        self._state.set("calendar/events", self.events())

    async def _watch(self) -> None:
        sub = self._state.subscribe()
        try:
            while True:
                parts = ((await sub.queue.get()).path or "").split("/")
                # i dati di un calendario, o un calendario che si avvia o si ferma
                if parts[0] != "connectors" or len(parts) < 3 or parts[2] not in ("data", "status"):
                    continue
                kind = self._connectors.active().get(parts[1])
                published = {c["id"] for c in self._state.get("calendar/calendars") or []}
                if kind in WRITABLE_TYPES + READ_ONLY_TYPES or parts[1] in published:
                    try:
                        self._publish()
                    except Exception:
                        log.exception("calendar_publish_failed")
        finally:
            self._state.unsubscribe(sub)


def _remote(fields: dict[str, Any]) -> dict[str, Any]:
    """I campi come li ricevono le azioni dei connettori: date in ISO 8601."""
    out: dict[str, Any] = {}
    for key in FIELDS:
        if key in fields:
            value = fields[key]
            out[key] = value.isoformat() if isinstance(value, datetime) else value
    return out
