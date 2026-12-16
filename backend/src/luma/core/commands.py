"""Comandi con esito (sent, confirmed, expired, failed) e chiave di idempotenza.

Un comando viene salvato, inviato al driver e resta "sent" finché il
dispositivo conferma, fallisce o scade. L'esito finale arriva anche dal
WebSocket come evento `command_result`.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.core.events import EventBus
from luma.core.permissions import Principal
from luma.core.state import StateStore
from luma.errors import LumaError
from luma.storage.db import utcnow
from luma.storage.models import Command

log = structlog.get_logger(__name__)

SENT = "sent"
CONFIRMED = "confirmed"
EXPIRED = "expired"
FAILED = "failed"
FINAL = {CONFIRMED, EXPIRED, FAILED}

# riceve (command_id, expires_at) e restituisce lo stato dopo l'invio
Dispatch = Callable[[str, datetime], Awaitable[str]]


@dataclass(slots=True)
class CommandView:
    command_id: str
    status: str
    target_type: str
    target_id: str
    name: str
    value: Any
    detail: str | None
    created_at: datetime
    updated_at: datetime
    expires_at: datetime

    @classmethod
    def of(cls, row: Command) -> CommandView:
        return cls(
            row.id,
            row.status,
            row.target_type,
            row.target_id,
            row.name,
            row.value,
            row.detail,
            row.created_at,
            row.updated_at,
            row.expires_at,
        )


def _request_hash(target_type: str, target_id: str, name: str, value: Any) -> str:
    raw = json.dumps([target_type, target_id, name, value], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


class CommandService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], state: StateStore, bus: EventBus) -> None:
        self._sessions = sessions
        self._state = state
        self._bus = bus
        self._pending: dict[str, datetime] = {}
        self._task: asyncio.Task[None] | None = None
        self._locks: dict[str, asyncio.Lock] = {}

    def start(self) -> None:
        self._task = asyncio.create_task(self._expiry_loop(), name="commands-expiry")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def recover(self) -> None:
        """All'avvio: i comandi rimasti in sospeso sono scaduti o tornano in attesa."""
        now = utcnow()
        async with self._sessions() as s:
            rows = (await s.execute(select(Command).where(Command.status == SENT))).scalars().all()
            for row in rows:
                if row.expires_at <= now:
                    row.status = EXPIRED
                    row.detail = "scaduto durante il riavvio"
                    row.updated_at = now
                else:
                    self._pending[row.id] = row.expires_at
            await s.commit()

    async def submit(
        self,
        principal: Principal | None,
        *,
        target_type: str,
        target_id: str,
        name: str,
        value: Any,
        timeout_s: float,
        dispatch: Dispatch,
        idempotency_key: str | None = None,
    ) -> CommandView:
        principal_key = principal.key if principal else "system"
        req_hash = _request_hash(target_type, target_id, name, value)
        lock_key = f"{principal_key}|{idempotency_key}" if idempotency_key else None
        lock = self._locks.setdefault(lock_key, asyncio.Lock()) if lock_key else asyncio.Lock()
        async with lock:
            if idempotency_key:
                existing = await self._find_idempotent(principal_key, idempotency_key)
                if existing is not None:
                    if existing.request_hash != req_hash:
                        raise LumaError("idempotency_conflict", details={"command_id": existing.id})
                    return CommandView.of(existing)
            now = utcnow()
            expires_at = now + timedelta(seconds=timeout_s)
            row = Command(
                principal_key=principal_key,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
                user_id=principal.user_id if principal else None,
                target_type=target_type,
                target_id=target_id,
                name=name,
                value=value,
                status=SENT,
                created_at=now,
                updated_at=now,
                expires_at=expires_at,
            )
            try:
                async with self._sessions() as s:
                    s.add(row)
                    await s.commit()
            except IntegrityError:
                existing = await self._find_idempotent(principal_key, idempotency_key or "")
                if existing is None:
                    raise
                if existing.request_hash != req_hash:
                    raise LumaError("idempotency_conflict", details={"command_id": existing.id}) from None
                return CommandView.of(existing)
        if lock_key and not lock.locked():
            self._locks.pop(lock_key, None)

        self._pending[row.id] = expires_at
        try:
            status = await dispatch(row.id, expires_at)
        except LumaError as exc:
            await self.resolve(row.id, FAILED, exc.message, code=exc.code)
        except Exception as exc:  # pragma: no cover - difesa
            log.exception("command_dispatch_failed", command_id=row.id)
            await self.resolve(row.id, FAILED, str(exc) or "errore interno")
        else:
            if status in FINAL:
                await self.resolve(row.id, status)
        return await self.get(row.id)

    async def _find_idempotent(self, principal_key: str, key: str) -> Command | None:
        async with self._sessions() as s:
            return (
                await s.execute(
                    select(Command).where(Command.principal_key == principal_key, Command.idempotency_key == key)
                )
            ).scalar_one_or_none()

    async def get(self, command_id: str) -> CommandView:
        async with self._sessions() as s:
            row = await s.get(Command, command_id)
        if row is None:
            raise LumaError("command_not_found")
        return CommandView.of(row)

    async def get_row(self, command_id: str) -> Command | None:
        async with self._sessions() as s:
            return await s.get(Command, command_id)

    async def list(self, *, limit: int, offset: int, user_id: str | None = None) -> list[CommandView]:
        async with self._sessions() as s:
            q = select(Command).order_by(Command.created_at.desc(), Command.id).offset(offset).limit(limit)
            if user_id is not None:
                q = q.where(Command.user_id == user_id)
            rows = (await s.execute(q)).scalars().all()
        return [CommandView.of(r) for r in rows]

    def is_pending(self, command_id: str) -> bool:
        return command_id in self._pending

    async def resolve(
        self, command_id: str, status: str, detail: str | None = None, *, code: str | None = None
    ) -> bool:
        """Esito finale. Restituisce False se il comando era già chiuso."""
        if status not in FINAL:
            raise ValueError(status)
        self._pending.pop(command_id, None)
        async with self._sessions() as s:
            row = await s.get(Command, command_id)
            if row is None or row.status in FINAL:
                return False
            row.status = status
            row.detail = detail
            row.updated_at = utcnow()
            await s.commit()
            event = {
                "command_id": row.id,
                "status": status,
                "target_type": row.target_type,
                "target_id": row.target_id,
                "name": row.name,
                "detail": detail,
            }
            if code:
                event["code"] = code
        self._state.event("command_result", event)
        self._bus.publish("command_result", event)
        log.info("command_result", **event)
        return True

    async def expire_due(self) -> None:
        now = utcnow()
        due = [cid for cid, exp in self._pending.items() if exp <= now]
        for cid in due:
            await self.resolve(cid, EXPIRED, "nessuna conferma entro il tempo previsto")

    async def _expiry_loop(self) -> None:
        while True:
            await asyncio.sleep(0.5)
            try:
                await self.expire_due()
            except Exception:
                log.exception("command_expiry_failed")
