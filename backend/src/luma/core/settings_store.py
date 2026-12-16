"""Impostazioni dell'hub salvate nel database (tabella settings), con cache in memoria."""

from __future__ import annotations

import copy
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.storage.models import Setting


class SettingsStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._cache: dict[str, Any] = {}

    async def load(self) -> None:
        async with self._sessions() as s:
            rows = (await s.execute(select(Setting))).scalars().all()
        self._cache = {r.key: r.value for r in rows}

    def get(self, key: str, default: Any = None) -> Any:
        if key in self._cache:
            return copy.deepcopy(self._cache[key])
        return default

    async def set(self, key: str, value: Any) -> None:
        async with self._sessions() as s:
            row = await s.get(Setting, key)
            if row is None:
                s.add(Setting(key=key, value=value))
            else:
                row.value = value
            await s.commit()
        self._cache[key] = copy.deepcopy(value)

    async def delete(self, key: str) -> None:
        async with self._sessions() as s:
            row = await s.get(Setting, key)
            if row is not None:
                await s.delete(row)
                await s.commit()
        self._cache.pop(key, None)
