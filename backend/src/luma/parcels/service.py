"""Elenco dei pacchi. Lo stato automatico e la scheda del display sono del connettore `parcels`."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.connectors.service import ConnectorService
from luma.errors import LumaError
from luma.storage.db import utcnow
from luma.storage.models import Parcel

FIELDS = ("code", "label", "carrier", "status", "eta")


def parcel_dict(row: Parcel) -> dict[str, Any]:
    return {"id": row.id, **{f: getattr(row, f) for f in FIELDS}, "updated_at": row.updated_at}


class ParcelService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], connectors: ConnectorService) -> None:
        self._sessions = sessions
        self._connectors = connectors

    async def list(self) -> list[dict[str, Any]]:
        async with self._sessions() as s:
            rows = (await s.execute(select(Parcel).order_by(Parcel.created_at.desc()))).scalars().all()
        return [parcel_dict(r) for r in rows]

    async def create(self, fields: dict[str, Any]) -> dict[str, Any]:
        async with self._sessions() as s:
            if (await s.execute(select(Parcel.id).where(Parcel.code == fields["code"]))).first():
                raise LumaError("conflict", "Questo pacco c’è già")
            row = Parcel(**fields)
            s.add(row)
            await s.commit()
        await self._connectors.wake("parcels")
        return parcel_dict(row)

    async def update(self, parcel_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        async with self._sessions() as s:
            row = await s.get(Parcel, parcel_id)
            if row is None:
                raise LumaError("parcel_not_found")
            for key, value in fields.items():
                setattr(row, key, value)
            row.updated_at = utcnow()
            await s.commit()
        await self._connectors.wake("parcels")
        return parcel_dict(row)

    async def delete(self, parcel_id: str) -> None:
        async with self._sessions() as s:
            row = await s.get(Parcel, parcel_id)
            if row is None:
                raise LumaError("parcel_not_found")
            await s.delete(row)
            await s.commit()
        await self._connectors.wake("parcels")
