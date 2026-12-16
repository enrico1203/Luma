"""Stanze e disposizione delle schede del display."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.core.state import StateStore
from luma.devices.registry import DeviceRegistry, iso
from luma.errors import LumaError
from luma.storage.db import utcnow
from luma.storage.models import Device, Layout, Room

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


def slugify(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", norm).strip("-")
    return slug[:64] or "stanza"


def room_dict(r: Room) -> dict[str, Any]:
    return {"id": r.id, "name": r.name, "icon": r.icon, "position": r.position}


def layout_dict(r: Layout) -> dict[str, Any]:
    return {"id": r.id, "name": r.name, "data": r.data, "version": r.version, "updated_at": r.updated_at}


class RoomService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], state: StateStore, registry: DeviceRegistry) -> None:
        self._sessions = sessions
        self._state = state
        self._registry = registry

    async def load(self) -> None:
        for r in await self.list():
            self._state.set(f"rooms/{r['id']}", r)

    async def list(self) -> list[dict[str, Any]]:
        async with self._sessions() as s:
            rows = (await s.execute(select(Room).order_by(Room.position, Room.name))).scalars().all()
        return [room_dict(r) for r in rows]

    async def get(self, room_id: str) -> dict[str, Any]:
        async with self._sessions() as s:
            row = await s.get(Room, room_id)
        if row is None:
            raise LumaError("room_not_found")
        return room_dict(row)

    async def create(self, name: str, room_id: str | None, icon: str | None, position: int | None) -> dict[str, Any]:
        rid = room_id or slugify(name)
        if not SLUG_RE.match(rid):
            raise LumaError(
                "validation_error",
                "Identificativo non valido: lettere minuscole, cifre e trattini",
                details={"field": "id"},
            )
        async with self._sessions() as s:
            if await s.get(Room, rid) is not None:
                if room_id:
                    raise LumaError("room_exists")
                base, k = rid, 2
                while await s.get(Room, f"{base}-{k}") is not None:
                    k += 1
                rid = f"{base}-{k}"
            if position is None:
                position = int((await s.execute(select(func.count()).select_from(Room))).scalar_one())
            row = Room(id=rid, name=name, icon=icon, position=position)
            s.add(row)
            await s.commit()
        out = room_dict(row)
        self._state.set(f"rooms/{rid}", out)
        return out

    async def update(self, room_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        async with self._sessions() as s:
            row = await s.get(Room, room_id)
            if row is None:
                raise LumaError("room_not_found")
            for k in ("name", "icon", "position"):
                if k in fields and (fields[k] is not None or k == "icon"):
                    setattr(row, k, fields[k])
            await s.commit()
        out = room_dict(row)
        self._state.set(f"rooms/{room_id}", out)
        return out

    async def delete(self, room_id: str) -> None:
        async with self._sessions() as s:
            row = await s.get(Room, room_id)
            if row is None:
                raise LumaError("room_not_found")
            devices = (await s.execute(select(Device).where(Device.room_id == room_id))).scalars().all()
            for d in devices:
                d.room_id = None
            await s.delete(row)
            await s.commit()
        self._registry.clear_room(room_id)
        self._state.remove(f"rooms/{room_id}")

    async def exists(self, room_id: str) -> bool:
        async with self._sessions() as s:
            return await s.get(Room, room_id) is not None


class LayoutService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], state: StateStore) -> None:
        self._sessions = sessions
        self._state = state

    async def list(self) -> list[dict[str, Any]]:
        async with self._sessions() as s:
            rows = (await s.execute(select(Layout).order_by(Layout.id))).scalars().all()
        return [layout_dict(r) for r in rows]

    async def get(self, layout_id: str) -> dict[str, Any]:
        async with self._sessions() as s:
            row = await s.get(Layout, layout_id)
        if row is None:
            raise LumaError("layout_not_found")
        return layout_dict(row)

    async def put(
        self, layout_id: str, name: str | None, data: dict[str, Any], expected_version: int | None
    ) -> dict[str, Any]:
        if not SLUG_RE.match(layout_id):
            raise LumaError("validation_error", "Identificativo non valido", details={"field": "id"})
        async with self._sessions() as s:
            row = await s.get(Layout, layout_id)
            if row is None:
                if expected_version not in (None, 0):
                    raise LumaError("conflict", "La disposizione è cambiata nel frattempo", details={"version": 0})
                row = Layout(id=layout_id, name=name or layout_id, data=data, version=1, updated_at=utcnow())
                s.add(row)
            else:
                if expected_version is not None and expected_version != row.version:
                    raise LumaError(
                        "conflict", "La disposizione è cambiata nel frattempo", details={"version": row.version}
                    )
                row.data = data
                if name:
                    row.name = name
                row.version += 1
                row.updated_at = utcnow()
            await s.commit()
        out = layout_dict(row)
        self._state.event(
            "layout_changed", {"layout_id": layout_id, "version": row.version, "updated_at": iso(row.updated_at)}
        )
        return out

    async def delete(self, layout_id: str) -> None:
        async with self._sessions() as s:
            row = await s.get(Layout, layout_id)
            if row is None:
                raise LumaError("layout_not_found")
            await s.delete(row)
            await s.commit()
        self._state.event("layout_changed", {"layout_id": layout_id, "deleted": True})
