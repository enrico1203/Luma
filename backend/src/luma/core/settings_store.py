"""Impostazioni dell'hub salvate nel database (tabella settings), con cache in memoria."""

from __future__ import annotations

import copy
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.storage.models import Setting

GENERAL_KEY = "general"


class DisplaySettings(BaseModel):
    theme: Literal["light", "dark", "auto"] = Field(
        "auto",
        description="auto: scuro quando la webcam dell'hub vede la stanza buia; senza webcam, dopo il tramonto",
    )
    idle_s: int = Field(120, ge=0, le=3600, description="Secondi senza tocchi prima dello schermo a riposo (0 = mai)")
    idle_brightness: int = Field(20, ge=0, le=100)
    quiet_hours: dict[str, str] | None = Field(None, description='Per esempio {"from":"23:00","to":"07:00"}')
    wake_on_presence: bool = Field(True, description="Esce dal riposo quando la webcam dell'hub vede qualcuno")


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

    def display(self) -> DisplaySettings:
        return DisplaySettings(**(self.get(GENERAL_KEY, {}).get("display") or {}))
