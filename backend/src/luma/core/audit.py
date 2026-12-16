"""Registro di chi ha cambiato cosa, visibile in console."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.core.permissions import Principal
from luma.storage.models import AuditEntry


class AuditLog:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def record(
        self,
        principal: Principal | None,
        action: str,
        target: str = "",
        details: dict[str, Any] | None = None,
        *,
        actor: str | None = None,
    ) -> None:
        async with self._sessions() as s:
            s.add(
                AuditEntry(
                    user_id=principal.user_id if principal else None,
                    actor=actor or (principal.actor if principal else "sistema"),
                    action=action,
                    target=target,
                    details=details or {},
                )
            )
            await s.commit()


def audit_dict(e: AuditEntry) -> dict[str, Any]:
    return {
        "id": e.id,
        "ts": e.ts,
        "user_id": e.user_id,
        "actor": e.actor,
        "action": e.action,
        "target": e.target,
        "details": e.details,
    }


async def list_audit(
    sessions: async_sessionmaker[AsyncSession],
    offset: int,
    limit: int,
    user_id: str | None = None,
    action: str | None = None,
) -> list[AuditEntry]:
    from sqlalchemy import select

    async with sessions() as s:
        q = select(AuditEntry).order_by(AuditEntry.id.desc()).offset(offset).limit(limit + 1)
        if user_id:
            q = q.where(AuditEntry.user_id == user_id)
        if action:
            q = q.where(AuditEntry.action.startswith(action))
        return list((await s.execute(q)).scalars().all())
