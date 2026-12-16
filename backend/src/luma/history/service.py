"""Storico dei sensori.

- Lettura grezza per 30 giorni (history_raw).
- Media di 15 minuti per un anno (history_15m).
- Media giornaliera senza scadenza (history_daily).

Le letture si accumulano in memoria e si scrivono a gruppi (LUMA_HISTORY_FLUSH_S
o LUMA_HISTORY_FLUSH_MAX), insieme all'aggiornamento delle medie: così la
scheda SD dell'hub fa poche scritture grandi invece di tante piccole.
"""

from __future__ import annotations

import asyncio
import math
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

import structlog
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.errors import LumaError
from luma.storage.models import History15m, HistoryDaily, HistoryRaw

log = structlog.get_logger(__name__)

BUCKET_15M = 900
BUCKET_1H = 3600
BUCKET_1D = 86400

Resolution = Literal["auto", "raw", "15m", "1h", "1d"]


@dataclass(slots=True)
class Reading:
    device_id: str
    metric: str
    ts: float
    value: float


def _bucket(ts: float, size: int) -> int:
    return int(ts // size) * size


def to_iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat().replace("+00:00", "Z")


class HistoryService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        *,
        flush_s: float,
        flush_max: int,
        raw_days: int,
        m15_days: int,
    ) -> None:
        self._sessions = sessions
        self._flush_s = flush_s
        self._flush_max = flush_max
        self._raw_days = raw_days
        self._m15_days = m15_days
        self._pending: list[Reading] = []
        self._lock = asyncio.Lock()
        self._wake = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self.written = 0

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="history-flush")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        await self.flush()

    def record(self, device_id: str, metric: str, ts: float, value: float) -> None:
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
            return
        self._pending.append(Reading(device_id, metric, float(ts), float(value)))
        if len(self._pending) >= self._flush_max:
            self._wake.set()

    @property
    def pending(self) -> int:
        return len(self._pending)

    async def _loop(self) -> None:
        while True:
            try:
                await asyncio.wait_for(self._wake.wait(), self._flush_s)
            except TimeoutError:
                pass
            self._wake.clear()
            try:
                await self.flush()
            except Exception:
                log.exception("history_flush_failed")

    async def flush(self) -> int:
        async with self._lock:
            if not self._pending:
                return 0
            batch, self._pending = self._pending, []
            try:
                await self._write(batch)
            except Exception:
                # si riprova al giro dopo, senza perdere le letture
                self._pending = batch + self._pending
                raise
            self.written += len(batch)
            return len(batch)

    async def _write(self, batch: list[Reading]) -> None:
        aggs: dict[tuple[str, str, int, int], list[float]] = defaultdict(list)
        for r in batch:
            aggs[(r.device_id, r.metric, BUCKET_15M, _bucket(r.ts, BUCKET_15M))].append(r.value)
            aggs[(r.device_id, r.metric, BUCKET_1D, _bucket(r.ts, BUCKET_1D))].append(r.value)
        async with self._sessions() as s:
            await s.execute(
                HistoryRaw.__table__.insert(),
                [{"device_id": r.device_id, "metric": r.metric, "ts": r.ts, "value": r.value} for r in batch],
            )
            for (device_id, metric, size, bucket), values in aggs.items():
                model = History15m if size == BUCKET_15M else HistoryDaily
                n = len(values)
                avg = sum(values) / n
                stmt = pg_insert(model).values(
                    device_id=device_id,
                    metric=metric,
                    bucket=bucket,
                    avg=avg,
                    min=min(values),
                    max=max(values),
                    count=n,
                )
                ex = stmt.excluded
                stmt = stmt.on_conflict_do_update(
                    index_elements=["device_id", "metric", "bucket"],
                    set_={
                        "avg": (model.avg * model.count + ex.avg * ex.count) / (model.count + ex.count),
                        "min": func.least(model.min, ex.min),
                        "max": func.greatest(model.max, ex.max),
                        "count": model.count + ex.count,
                    },
                )
                await s.execute(stmt)
            await s.commit()

    async def prune(self, now: float | None = None) -> dict[str, int]:
        now = now or time.time()
        raw_cut = now - self._raw_days * BUCKET_1D
        m15_cut = now - self._m15_days * BUCKET_1D
        async with self._sessions() as s:
            r1 = await s.execute(delete(HistoryRaw).where(HistoryRaw.ts < raw_cut))
            r2 = await s.execute(delete(History15m).where(History15m.bucket < m15_cut))
            await s.commit()
        return {"raw": r1.rowcount or 0, "15m": r2.rowcount or 0}

    # --- lettura -----------------------------------------------------------

    async def series(self) -> list[dict[str, Any]]:
        async with self._sessions() as s:
            rows = (
                await s.execute(
                    select(
                        HistoryDaily.device_id,
                        HistoryDaily.metric,
                        func.min(HistoryDaily.bucket),
                        func.max(HistoryDaily.bucket),
                        func.sum(HistoryDaily.count),
                    ).group_by(HistoryDaily.device_id, HistoryDaily.metric)
                )
            ).all()
        return [
            {"device_id": d, "metric": m, "first_day": to_iso(a), "last_day": to_iso(b), "count": int(c)}
            for d, m, a, b, c in rows
        ]

    def choose(self, resolution: Resolution, start: float, end: float, now: float) -> str:
        if resolution != "auto":
            return resolution
        span = end - start
        raw_ok = start >= now - self._raw_days * BUCKET_1D
        if span <= 2 * BUCKET_1D and raw_ok:
            return "raw"
        m15_ok = start >= now - self._m15_days * BUCKET_1D
        if span <= 14 * BUCKET_1D and m15_ok:
            return "15m"
        if span <= 120 * BUCKET_1D and m15_ok:
            return "1h"
        return "1d"

    async def query(
        self,
        device_id: str,
        metric: str,
        start: float,
        end: float,
        resolution: Resolution = "auto",
        limit: int = 10000,
    ) -> dict[str, Any]:
        if end <= start:
            raise LumaError("history_range_invalid", details={"reason": "la fine deve seguire l'inizio"})
        await self.flush()
        now = time.time()
        res = self.choose(resolution, start, end, now)
        points: list[dict[str, Any]] = []
        async with self._sessions() as s:
            if res == "raw":
                rows = (
                    await s.execute(
                        select(HistoryRaw.ts, HistoryRaw.value)
                        .where(
                            HistoryRaw.device_id == device_id,
                            HistoryRaw.metric == metric,
                            HistoryRaw.ts >= start,
                            HistoryRaw.ts < end,
                        )
                        .order_by(HistoryRaw.ts)
                        .limit(limit)
                    )
                ).all()
                points = [{"ts": to_iso(ts), "value": v} for ts, v in rows]
            elif res in ("15m", "1h"):
                rows = (
                    await s.execute(
                        select(History15m.bucket, History15m.avg, History15m.min, History15m.max, History15m.count)
                        .where(
                            History15m.device_id == device_id,
                            History15m.metric == metric,
                            History15m.bucket >= _bucket(start, BUCKET_15M),
                            History15m.bucket < end,
                        )
                        .order_by(History15m.bucket)
                    )
                ).all()
                if res == "1h":
                    rows = _regroup(rows, BUCKET_1H)
                points = [
                    {"ts": to_iso(b), "value": round(a, 4), "min": mn, "max": mx, "count": c}
                    for b, a, mn, mx, c in rows[:limit]
                ]
            elif res == "1d":
                rows = (
                    await s.execute(
                        select(
                            HistoryDaily.bucket,
                            HistoryDaily.avg,
                            HistoryDaily.min,
                            HistoryDaily.max,
                            HistoryDaily.count,
                        )
                        .where(
                            HistoryDaily.device_id == device_id,
                            HistoryDaily.metric == metric,
                            HistoryDaily.bucket >= _bucket(start, BUCKET_1D),
                            HistoryDaily.bucket < end,
                        )
                        .order_by(HistoryDaily.bucket)
                        .limit(limit)
                    )
                ).all()
                points = [
                    {"ts": to_iso(b), "value": round(a, 4), "min": mn, "max": mx, "count": c}
                    for b, a, mn, mx, c in rows
                ]
            else:
                raise LumaError("history_range_invalid", details={"reason": "risoluzione sconosciuta"})
        return {
            "device_id": device_id,
            "metric": metric,
            "resolution": res,
            "from": to_iso(start),
            "to": to_iso(end),
            "points": points,
        }


def _regroup(rows: list[Any], size: int) -> list[tuple[int, float, float, float, int]]:
    groups: dict[int, list[Any]] = {}
    for row in rows:
        groups.setdefault(_bucket(row[0], size), []).append(row)
    out = []
    for b in sorted(groups):
        rs = groups[b]
        total = sum(r[4] for r in rs)
        avg = sum(r[1] * r[4] for r in rs) / total if total else 0.0
        out.append((b, avg, min(r[2] for r in rs), max(r[3] for r in rs), total))
    return out
