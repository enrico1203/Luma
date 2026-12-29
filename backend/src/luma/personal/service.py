"""Liste (cose da fare, spesa), sveglie e promemoria. Tutto interno, nessun servizio esterno.

Le sveglie usano APScheduler. Quando una sveglia suona, lo stato condiviso
contiene `alarms/ringing` e i client ricevono l'evento `alarm_ringing`.
"""

from __future__ import annotations

import builtins
import re
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.core.events import EventBus
from luma.core.state import StateStore
from luma.devices.registry import iso
from luma.errors import LumaError
from luma.storage.db import utcnow
from luma.storage.models import Alarm, ListItem, Reminder, TodoList

log = structlog.get_logger(__name__)

TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
DAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def list_dict(row: TodoList, items: int = 0, open_items: int = 0) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "kind": row.kind,
        "position": row.position,
        "items": items,
        "open_items": open_items,
        "created_at": row.created_at,
    }


def item_dict(row: ListItem) -> dict[str, Any]:
    return {
        "id": row.id,
        "list_id": row.list_id,
        "text": row.text,
        "done": row.done,
        "position": row.position,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def alarm_dict(row: Alarm, next_at: datetime | None = None) -> dict[str, Any]:
    return {
        "id": row.id,
        "label": row.label,
        "time": row.time,
        "days": list(row.days or []),
        "enabled": row.enabled,
        "next_at": next_at,
        "created_at": row.created_at,
    }


def reminder_dict(row: Reminder) -> dict[str, Any]:
    return {
        "id": row.id,
        "text": row.text,
        "due_at": row.due_at,
        "done": row.done,
        "notified_at": row.notified_at,
        "created_at": row.created_at,
    }


class ListService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], bus: EventBus) -> None:
        self._sessions = sessions
        self._bus = bus

    async def lists(self) -> list[dict[str, Any]]:
        async with self._sessions() as s:
            rows = (await s.execute(select(TodoList).order_by(TodoList.position, TodoList.created_at))).scalars().all()
            counts = dict((await s.execute(select(ListItem.list_id, func.count()).group_by(ListItem.list_id))).all())
            opens = dict(
                (
                    await s.execute(
                        select(ListItem.list_id, func.count())
                        .where(ListItem.done.is_(False))
                        .group_by(ListItem.list_id)
                    )
                ).all()
            )
        return [list_dict(r, counts.get(r.id, 0), opens.get(r.id, 0)) for r in rows]

    async def get_list(self, list_id: str) -> TodoList:
        async with self._sessions() as s:
            row = await s.get(TodoList, list_id)
        if row is None:
            raise LumaError("list_not_found")
        return row

    async def create_list(self, name: str, kind: str, position: int | None) -> dict[str, Any]:
        async with self._sessions() as s:
            if position is None:
                position = int((await s.execute(select(func.count()).select_from(TodoList))).scalar_one())
            row = TodoList(name=name, kind=kind, position=position)
            s.add(row)
            await s.commit()
        self._changed(row.id)
        return list_dict(row)

    async def update_list(self, list_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        async with self._sessions() as s:
            row = await s.get(TodoList, list_id)
            if row is None:
                raise LumaError("list_not_found")
            for k in ("name", "kind", "position"):
                if fields.get(k) is not None:
                    setattr(row, k, fields[k])
            await s.commit()
        self._changed(list_id)
        return list_dict(row)

    async def delete_list(self, list_id: str) -> None:
        async with self._sessions() as s:
            row = await s.get(TodoList, list_id)
            if row is None:
                raise LumaError("list_not_found")
            await s.delete(row)
            await s.commit()
        self._changed(list_id)

    async def items(self, list_id: str) -> list[dict[str, Any]]:
        await self.get_list(list_id)
        async with self._sessions() as s:
            rows = (
                (
                    await s.execute(
                        select(ListItem)
                        .where(ListItem.list_id == list_id)
                        .order_by(ListItem.done, ListItem.position, ListItem.created_at)
                    )
                )
                .scalars()
                .all()
            )
        return [item_dict(r) for r in rows]

    async def add_item(self, list_id: str, text: str, position: int | None) -> dict[str, Any]:
        await self.get_list(list_id)
        async with self._sessions() as s:
            if position is None:
                position = int(
                    (
                        await s.execute(select(func.count()).select_from(ListItem).where(ListItem.list_id == list_id))
                    ).scalar_one()
                )
            row = ListItem(list_id=list_id, text=text, position=position)
            s.add(row)
            await s.commit()
        self._changed(list_id)
        return item_dict(row)

    async def update_item(self, list_id: str, item_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        async with self._sessions() as s:
            row = await s.get(ListItem, item_id)
            if row is None or row.list_id != list_id:
                raise LumaError("item_not_found")
            for k in ("text", "done", "position"):
                if fields.get(k) is not None:
                    setattr(row, k, fields[k])
            row.updated_at = utcnow()
            await s.commit()
        self._changed(list_id)
        return item_dict(row)

    async def delete_item(self, list_id: str, item_id: str) -> None:
        async with self._sessions() as s:
            row = await s.get(ListItem, item_id)
            if row is None or row.list_id != list_id:
                raise LumaError("item_not_found")
            await s.delete(row)
            await s.commit()
        self._changed(list_id)

    def _changed(self, list_id: str) -> None:
        self._bus.publish("list_changed", {"list_id": list_id})


class AlarmService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        scheduler: AsyncIOScheduler,
        state: StateStore,
        bus: EventBus,
        timezone: str,
    ) -> None:
        self._sessions = sessions
        self._scheduler = scheduler
        self._state = state
        self._bus = bus
        self._tz = ZoneInfo(timezone)
        self.ringing: dict[str, Any] | None = None

    # --- sveglie -----------------------------------------------------------

    @staticmethod
    def validate(time_s: str, days: list[int]) -> None:
        if not TIME_RE.match(time_s):
            raise LumaError("validation_error", "Ora non valida, formato HH:MM", details={"field": "time"})
        if any(not isinstance(d, int) or isinstance(d, bool) or not 0 <= d <= 6 for d in days) or len(set(days)) != len(
            days
        ):
            raise LumaError(
                "validation_error", "Giorni non validi: da 0 (lunedì) a 6 (domenica)", details={"field": "days"}
            )

    def _trigger(self, row: Alarm) -> CronTrigger:
        hour, minute = (int(x) for x in row.time.split(":"))
        dow = ",".join(DAY_NAMES[d] for d in sorted(row.days)) if row.days else "*"
        return CronTrigger(hour=hour, minute=minute, day_of_week=dow, timezone=self._tz)

    def _schedule(self, row: Alarm) -> None:
        job_id = f"alarm:{row.id}"
        if self._scheduler.get_job(job_id):
            self._scheduler.remove_job(job_id)
        if row.enabled:
            self._scheduler.add_job(
                self._ring, self._trigger(row), id=job_id, args=[row.id], misfire_grace_time=120, coalesce=True
            )

    def next_at(self, alarm_id: str) -> datetime | None:
        job = self._scheduler.get_job(f"alarm:{alarm_id}")
        return job.next_run_time if job is not None else None

    async def load(self) -> None:
        async with self._sessions() as s:
            alarms = (await s.execute(select(Alarm))).scalars().all()
            reminders = (
                (
                    await s.execute(
                        select(Reminder).where(
                            Reminder.done.is_(False), Reminder.notified_at.is_(None), Reminder.due_at.is_not(None)
                        )
                    )
                )
                .scalars()
                .all()
            )
        for a in alarms:
            self._schedule(a)
        for r in reminders:
            self._schedule_reminder(r)
        await self._publish()

    async def _publish(self) -> None:
        async with self._sessions() as s:
            rows = (await s.execute(select(Alarm).order_by(Alarm.time))).scalars().all()
            query = select(Reminder).where(Reminder.done.is_(False), Reminder.due_at.is_not(None))
            reminders = (await s.execute(query)).scalars().all()
        items = {
            r.id: {**alarm_dict(r, None), "next_at": iso(self.next_at(r.id)), "created_at": iso(r.created_at)}
            for r in rows
        }
        self._state.set("alarms/items", items)
        self._state.set("alarms/ringing", self.ringing)
        self._state.set("alarms/reminders", {r.id: {"text": r.text, "due_at": iso(r.due_at)} for r in reminders})

    async def list(self) -> list[dict[str, Any]]:
        async with self._sessions() as s:
            rows = (await s.execute(select(Alarm).order_by(Alarm.time))).scalars().all()
        return [alarm_dict(r, self.next_at(r.id)) for r in rows]

    async def get(self, alarm_id: str) -> dict[str, Any]:
        async with self._sessions() as s:
            row = await s.get(Alarm, alarm_id)
        if row is None:
            raise LumaError("alarm_not_found")
        return alarm_dict(row, self.next_at(alarm_id))

    async def create(
        self, label: str, time_s: str, days: builtins.list[int], enabled: bool, user_id: str | None
    ) -> dict[str, Any]:
        self.validate(time_s, days)
        async with self._sessions() as s:
            row = Alarm(label=label, time=time_s, days=sorted(days), enabled=enabled, created_by=user_id)
            s.add(row)
            await s.commit()
        self._schedule(row)
        await self._publish()
        return alarm_dict(row, self.next_at(row.id))

    async def update(self, alarm_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        async with self._sessions() as s:
            row = await s.get(Alarm, alarm_id)
            if row is None:
                raise LumaError("alarm_not_found")
            new_time = fields.get("time") or row.time
            new_days = fields["days"] if fields.get("days") is not None else list(row.days or [])
            self.validate(new_time, new_days)
            row.time = new_time
            row.days = sorted(new_days)
            if fields.get("label") is not None:
                row.label = fields["label"]
            if fields.get("enabled") is not None:
                row.enabled = fields["enabled"]
            await s.commit()
        self._schedule(row)
        await self._publish()
        return alarm_dict(row, self.next_at(alarm_id))

    async def delete(self, alarm_id: str) -> None:
        async with self._sessions() as s:
            row = await s.get(Alarm, alarm_id)
            if row is None:
                raise LumaError("alarm_not_found")
            await s.delete(row)
            await s.commit()
        job = self._scheduler.get_job(f"alarm:{alarm_id}")
        if job:
            job.remove()
        if self.ringing and self.ringing.get("alarm_id") == alarm_id:
            self.ringing = None
        await self._publish()

    async def _ring(self, alarm_id: str) -> None:
        async with self._sessions() as s:
            row = await s.get(Alarm, alarm_id)
            if row is None:
                return
            if not row.days:  # una volta sola
                row.enabled = False
                await s.commit()
                job = self._scheduler.get_job(f"alarm:{alarm_id}")
                if job:
                    job.remove()
        self.ringing = {"alarm_id": alarm_id, "label": row.label, "since": iso(utcnow())}
        log.info("alarm_ringing", alarm_id=alarm_id)
        self._state.event("alarm_ringing", dict(self.ringing))
        self._bus.publish("alarm_ringing", dict(self.ringing))
        await self._publish()

    async def ring_now(self, alarm_id: str) -> None:
        """Usato dai test e dalla prova della sveglia in console."""
        await self.get(alarm_id)
        await self._ring(alarm_id)

    async def dismiss(self) -> None:
        if self.ringing is None:
            return
        alarm_id = self.ringing.get("alarm_id")
        self.ringing = None
        self._state.event("alarm_dismissed", {"alarm_id": alarm_id})
        await self._publish()

    async def snooze(self, minutes: int) -> datetime:
        if self.ringing is None:
            raise LumaError("conflict", "Nessuna sveglia sta suonando")
        alarm_id = self.ringing["alarm_id"]
        self.ringing = None
        at = utcnow() + timedelta(minutes=minutes)
        self._scheduler.add_job(
            self._ring,
            DateTrigger(run_date=at),
            id=f"snooze:{alarm_id}",
            args=[alarm_id],
            replace_existing=True,
            misfire_grace_time=120,
        )
        self._state.event("alarm_snoozed", {"alarm_id": alarm_id, "until": iso(at)})
        await self._publish()
        return at

    # --- promemoria --------------------------------------------------------

    def _schedule_reminder(self, row: Reminder) -> None:
        job_id = f"reminder:{row.id}"
        if self._scheduler.get_job(job_id):
            self._scheduler.remove_job(job_id)
        if row.due_at is not None and not row.done and row.notified_at is None:
            run = max(row.due_at, utcnow())
            self._scheduler.add_job(
                self._remind, DateTrigger(run_date=run), id=job_id, args=[row.id], misfire_grace_time=3600
            )

    async def _remind(self, reminder_id: str) -> None:
        async with self._sessions() as s:
            row = await s.get(Reminder, reminder_id)
            if row is None or row.done or row.notified_at is not None:
                return
            row.notified_at = utcnow()
            await s.commit()
        data = {"reminder_id": row.id, "text": row.text, "due_at": iso(row.due_at)}
        self._state.event("reminder_due", data)
        self._bus.publish("reminder_due", data)

    async def reminders(self, include_done: bool) -> builtins.list[dict[str, Any]]:
        async with self._sessions() as s:
            q = select(Reminder).order_by(
                Reminder.done, Reminder.due_at.is_(None), Reminder.due_at, Reminder.created_at
            )
            if not include_done:
                q = q.where(Reminder.done.is_(False))
            rows = (await s.execute(q)).scalars().all()
        return [reminder_dict(r) for r in rows]

    async def create_reminder(self, text: str, due_at: datetime | None, user_id: str | None) -> dict[str, Any]:
        async with self._sessions() as s:
            row = Reminder(text=text, due_at=due_at, created_by=user_id)
            s.add(row)
            await s.commit()
        self._schedule_reminder(row)
        await self._publish()
        return reminder_dict(row)

    async def update_reminder(self, reminder_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        async with self._sessions() as s:
            row = await s.get(Reminder, reminder_id)
            if row is None:
                raise LumaError("reminder_not_found")
            if fields.get("text") is not None:
                row.text = fields["text"]
            if "due_at" in fields:
                row.due_at = fields["due_at"]
                row.notified_at = None
            if fields.get("done") is not None:
                row.done = fields["done"]
            await s.commit()
        self._schedule_reminder(row)
        await self._publish()
        return reminder_dict(row)

    async def delete_reminder(self, reminder_id: str) -> None:
        async with self._sessions() as s:
            row = await s.get(Reminder, reminder_id)
            if row is None:
                raise LumaError("reminder_not_found")
            await s.delete(row)
            await s.commit()
        job = self._scheduler.get_job(f"reminder:{reminder_id}")
        if job:
            job.remove()
        await self._publish()
