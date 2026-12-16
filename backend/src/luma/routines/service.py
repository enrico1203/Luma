"""Salvataggio delle routine e collegamento con il motore."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.core.state import StateStore
from luma.devices.registry import iso
from luma.errors import LumaError
from luma.routines.engine import NullEngine, RoutineEngine
from luma.routines.models import RoutineDefinition
from luma.storage.db import utcnow
from luma.storage.models import Routine


def routine_dict(r: Routine) -> dict[str, Any]:
    return {
        "id": r.id,
        "name": r.name,
        "enabled": r.enabled,
        "definition": r.definition,
        "created_by": r.created_by,
        "created_at": r.created_at,
        "updated_at": r.updated_at,
    }


class RoutineService:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], state: StateStore, engine: RoutineEngine | None = None
    ) -> None:
        self._sessions = sessions
        self._state = state
        self.engine: RoutineEngine = engine or NullEngine()

    async def start(self) -> None:
        rows = await self.list()
        for r in rows:
            self._publish(r)
        await self.engine.start(rows)

    async def stop(self) -> None:
        await self.engine.stop()

    def _publish(self, r: dict[str, Any]) -> None:
        self._state.set(
            f"routines/{r['id']}",
            {"id": r["id"], "name": r["name"], "enabled": r["enabled"], "updated_at": iso(r["updated_at"])},
        )

    async def list(self) -> list[dict[str, Any]]:
        async with self._sessions() as s:
            rows = (await s.execute(select(Routine).order_by(Routine.created_at))).scalars().all()
        return [routine_dict(r) for r in rows]

    async def get(self, routine_id: str) -> dict[str, Any]:
        async with self._sessions() as s:
            row = await s.get(Routine, routine_id)
        if row is None:
            raise LumaError("routine_not_found")
        return routine_dict(row)

    async def create(
        self, name: str, definition: RoutineDefinition, enabled: bool, user_id: str | None
    ) -> dict[str, Any]:
        data = definition.model_dump(mode="json")
        self.engine.validate(data)
        async with self._sessions() as s:
            row = Routine(name=name, enabled=enabled, definition=data, created_by=user_id)
            s.add(row)
            await s.commit()
        out = routine_dict(row)
        self._publish(out)
        await self.engine.reload(out, row.id)
        return out

    async def update(self, routine_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        async with self._sessions() as s:
            row = await s.get(Routine, routine_id)
            if row is None:
                raise LumaError("routine_not_found")
            if fields.get("definition") is not None:
                data = fields["definition"].model_dump(mode="json")
                self.engine.validate(data)
                row.definition = data
            if fields.get("name") is not None:
                row.name = fields["name"]
            if fields.get("enabled") is not None:
                row.enabled = fields["enabled"]
            row.updated_at = utcnow()
            await s.commit()
        out = routine_dict(row)
        self._publish(out)
        await self.engine.reload(out, routine_id)
        return out

    async def delete(self, routine_id: str) -> None:
        async with self._sessions() as s:
            row = await s.get(Routine, routine_id)
            if row is None:
                raise LumaError("routine_not_found")
            await s.delete(row)
            await s.commit()
        self._state.remove(f"routines/{routine_id}")
        await self.engine.reload(None, routine_id)

    async def test(self, routine_id: str) -> dict[str, Any]:
        routine = await self.get(routine_id)
        report = await self.engine.test(routine)
        return {"actions": report.actions, "conditions": report.conditions}

    async def runs(self, routine_id: str, limit: int) -> list[dict[str, Any]]:
        await self.get(routine_id)
        return await self.engine.runs(routine_id, limit)
