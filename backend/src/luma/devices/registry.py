"""Registro dei dispositivi: memoria, database e stato condiviso."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.core.state import StateStore
from luma.errors import LumaError
from luma.storage.db import utcnow
from luma.storage.models import Device

log = structlog.get_logger(__name__)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.isoformat().replace("+00:00", "Z")


@dataclass
class DeviceRecord:
    id: str
    name: str
    kind: str
    source: dict[str, Any]
    capabilities: list[str]
    room_id: str | None = None
    state: dict[str, Any] = field(default_factory=dict)
    online: bool = False
    options: dict[str, Any] = field(default_factory=dict)
    updated_at: datetime = field(default_factory=utcnow)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "room_id": self.room_id,
            "kind": self.kind,
            "source": dict(self.source),
            "online": self.online,
            "capabilities": list(self.capabilities),
            "state": dict(self.state),
            "options": dict(self.options),
            "updated_at": iso(self.updated_at),
        }


class DeviceRegistry:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], state: StateStore) -> None:
        self._sessions = sessions
        self._state = state
        self._devices: dict[str, DeviceRecord] = {}
        self._dirty: set[str] = set()
        self._flush_task: asyncio.Task[None] | None = None
        self._drivers: dict[str, Any] = {}

    # --- ciclo di vita -----------------------------------------------------

    async def load(self) -> None:
        async with self._sessions() as s:
            rows = (await s.execute(select(Device))).scalars().all()
        for row in rows:
            rec = DeviceRecord(
                id=row.id,
                name=row.name,
                kind=row.kind,
                source=row.source or {},
                capabilities=list(row.capabilities or []),
                room_id=row.room_id,
                state=row.state or {},
                online=False,
                options=(row.source or {}).get("options", {}),
                updated_at=row.updated_at,
            )
            self._devices[rec.id] = rec
            self._publish(rec)

    def start(self) -> None:
        self._flush_task = asyncio.create_task(self._flush_loop(), name="devices-flush")

    async def stop(self) -> None:
        if self._flush_task:
            self._flush_task.cancel()
            try:
                await self._flush_task
            except asyncio.CancelledError:
                pass
        await self.flush()

    async def _flush_loop(self) -> None:
        while True:
            await asyncio.sleep(5)
            try:
                await self.flush()
            except Exception:
                log.exception("devices_flush_failed")

    async def flush(self) -> None:
        if not self._dirty:
            return
        ids, self._dirty = self._dirty, set()
        async with self._sessions() as s:
            for device_id in ids:
                rec = self._devices.get(device_id)
                if rec is None:
                    continue
                row = await s.get(Device, device_id)
                if row is None:
                    continue
                row.state = dict(rec.state)
                row.online = rec.online
                row.updated_at = rec.updated_at
            await s.commit()

    # --- driver ------------------------------------------------------------

    def register_driver(self, source_type: str, driver: Any) -> None:
        self._drivers[source_type] = driver

    def driver_for(self, rec: DeviceRecord) -> Any:
        return self._drivers.get(rec.source.get("type", ""))

    # --- lettura -----------------------------------------------------------

    def get(self, device_id: str) -> DeviceRecord:
        rec = self._devices.get(device_id)
        if rec is None:
            raise LumaError("device_not_found", details={"device_id": device_id})
        return rec

    def find(self, device_id: str) -> DeviceRecord | None:
        return self._devices.get(device_id)

    def all(self) -> list[DeviceRecord]:
        return sorted(self._devices.values(), key=lambda d: d.id)

    # --- scrittura ---------------------------------------------------------

    async def upsert(
        self,
        device_id: str,
        *,
        name: str,
        kind: str,
        source: dict[str, Any],
        capabilities: list[str],
        options: dict[str, Any] | None = None,
        room_id: str | None = None,
        keep_name: bool = True,
    ) -> DeviceRecord:
        """Crea o aggiorna un dispositivo. Nome e stanza scelti dall'utente restano."""
        options = options or {}
        stored_source = {**source, "options": options}
        async with self._sessions() as s:
            row = await s.get(Device, device_id)
            if row is None:
                row = Device(
                    id=device_id,
                    name=name,
                    kind=kind,
                    source=stored_source,
                    capabilities=capabilities,
                    room_id=room_id,
                    state={},
                )
                s.add(row)
            else:
                if not keep_name:
                    row.name = name
                row.kind = kind
                row.source = stored_source
                row.capabilities = capabilities
            await s.commit()
            rec = self._devices.get(device_id)
            if rec is None:
                rec = DeviceRecord(
                    id=device_id,
                    name=row.name,
                    kind=kind,
                    source=source,
                    capabilities=capabilities,
                    room_id=row.room_id,
                    state=dict(row.state or {}),
                )
                self._devices[device_id] = rec
            rec.name = row.name
            rec.kind = kind
            rec.source = dict(source)
            rec.capabilities = list(capabilities)
            rec.options = options
            rec.room_id = row.room_id
        self._publish(rec)
        return rec

    async def edit(self, device_id: str, **fields: Any) -> DeviceRecord:
        rec = self.get(device_id)
        async with self._sessions() as s:
            row = await s.get(Device, device_id)
            assert row is not None
            for key in ("name", "room_id"):
                if key in fields:
                    setattr(row, key, fields[key])
                    setattr(rec, key, fields[key])
            await s.commit()
        self._publish(rec)
        return rec

    async def remove(self, device_id: str) -> None:
        self._devices.pop(device_id, None)
        self._dirty.discard(device_id)
        async with self._sessions() as s:
            await s.execute(delete(Device).where(Device.id == device_id))
            await s.commit()
        self._state.remove(f"devices/{device_id}")

    def update_state(self, device_id: str, values: dict[str, Any], *, ts: datetime | None = None) -> bool:
        rec = self._devices.get(device_id)
        if rec is None:
            return False
        changed = False
        for key, value in values.items():
            if rec.state.get(key) != value:
                rec.state[key] = value
                changed = True
                self._state.set(f"devices/{device_id}/state/{key}", value)
        if changed:
            rec.updated_at = ts or utcnow()
            self._state.set(f"devices/{device_id}/updated_at", iso(rec.updated_at))
            self._dirty.add(device_id)
        return changed

    def set_online(self, device_id: str, online: bool) -> None:
        rec = self._devices.get(device_id)
        if rec is None or rec.online == online:
            return
        rec.online = online
        self._state.set(f"devices/{device_id}/online", online)
        self._dirty.add(device_id)

    def clear_room(self, room_id: str) -> None:
        for rec in self._devices.values():
            if rec.room_id == room_id:
                rec.room_id = None
                self._state.set(f"devices/{rec.id}/room_id", None)

    def _publish(self, rec: DeviceRecord) -> None:
        self._state.set(f"devices/{rec.id}", rec.to_dict())
