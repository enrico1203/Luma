"""Clip della telecamera: file sul disco dell'hub, elenco nel database."""

from __future__ import annotations

import asyncio
import builtins
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, BinaryIO

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.core.settings_store import SettingsStore
from luma.devices.registry import DeviceRegistry, iso
from luma.errors import LumaError
from luma.storage.db import utcnow
from luma.storage.models import Clip

log = structlog.get_logger(__name__)

KEEP_DAYS_SETTING = "clips_keep_days"
KEEP_DAYS = 14  # D-19


class ClipService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        store: SettingsStore,
        registry: DeviceRegistry,
        folder: Path,
        max_bytes: int,
    ) -> None:
        self._sessions = sessions
        self._store = store
        self._registry = registry
        self._folder = folder
        self._max_bytes = max_bytes

    @property
    def keep_days(self) -> int:
        return self._store.get(KEEP_DAYS_SETTING, KEEP_DAYS)

    def video_path(self, clip_id: str) -> Path:
        return self._folder / f"{clip_id}.mp4"

    def thumbnail_path(self, clip_id: str) -> Path:
        return self._folder / f"{clip_id}.jpg"

    async def add(
        self,
        device_id: str,
        clip_id: str,
        started_at: datetime,
        duration_s: float,
        video: BinaryIO,
        thumbnail: BinaryIO,
    ) -> Clip:
        """Salva una clip. Se il nodo la rimanda perché non ha visto la risposta, resta una sola."""
        async with self._sessions() as s:
            if (known := await s.get(Clip, clip_id)) is not None:
                return known
            await asyncio.to_thread(self._write, clip_id, video, thumbnail)
            clip = Clip(
                id=clip_id,
                device_id=device_id,
                started_at=started_at,
                duration_s=duration_s,
                size_bytes=self.video_path(clip_id).stat().st_size,
            )
            s.add(clip)
            await s.commit()
        self._registry.update_state(device_id, {"last_clip_at": iso(started_at)})
        await self.prune()
        return clip

    def _write(self, clip_id: str, video: BinaryIO, thumbnail: BinaryIO) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        for source, path in ((video, self.video_path(clip_id)), (thumbnail, self.thumbnail_path(clip_id))):
            with path.open("wb") as target:
                shutil.copyfileobj(source, target)

    async def list(self, device_id: str, limit: int, offset: int) -> list[Clip]:
        query = select(Clip).where(Clip.device_id == device_id).order_by(Clip.started_at.desc())
        async with self._sessions() as s:
            return list((await s.execute(query.limit(limit).offset(offset))).scalars())

    async def get(self, clip_id: str) -> Clip:
        async with self._sessions() as s:
            clip = await s.get(Clip, clip_id)
        if clip is None:
            raise LumaError("clip_not_found")
        return clip

    async def video(self, clip_id: str) -> bytes:
        """Il file MP4 di una clip, per mandarlo fuori casa (per esempio su Telegram)."""
        await self.get(clip_id)
        return await asyncio.to_thread(self.video_path(clip_id).read_bytes)

    async def delete(self, clip_id: str) -> None:
        await self._remove([await self.get(clip_id)])

    async def prune(self) -> int:
        """Toglie le clip più vecchie del limite e, se non basta, le più vecchie oltre lo spazio concesso."""
        oldest = utcnow() - timedelta(days=self.keep_days)
        # spazio occupato da ogni clip insieme a tutte le più recenti
        used = func.sum(Clip.size_bytes).over(order_by=(Clip.started_at.desc(), Clip.id))
        ranked = select(Clip.id, Clip.started_at, used.label("used")).subquery()
        excess = select(ranked.c.id).where((ranked.c.started_at < oldest) | (ranked.c.used > self._max_bytes))
        async with self._sessions() as s:
            clips = list((await s.execute(select(Clip).where(Clip.id.in_(excess)))).scalars())
        await self._remove(clips)
        return len(clips)

    async def _remove(self, clips: builtins.list[Clip]) -> None:
        async with self._sessions() as s:
            for clip in clips:
                self.video_path(clip.id).unlink(missing_ok=True)
                self.thumbnail_path(clip.id).unlink(missing_ok=True)
                await s.delete(clip)
            await s.commit()


def clip_dict(clip: Clip) -> dict[str, Any]:
    base = f"/api/v1/camera/clips/{clip.id}"
    return {
        "id": clip.id,
        "device_id": clip.device_id,
        "started_at": clip.started_at,
        "duration_s": clip.duration_s,
        "size_bytes": clip.size_bytes,
        "video_url": f"{base}/video",
        "thumbnail_url": f"{base}/thumbnail",
    }
