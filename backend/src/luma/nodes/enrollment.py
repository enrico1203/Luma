"""Richieste di abbinamento: il nodo mostra un codice, chi configura lo digita."""

from __future__ import annotations

import hmac
import secrets
from datetime import timedelta
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.core.state import StateStore
from luma.devices.registry import iso
from luma.errors import LumaError
from luma.storage.crypto import KeyRing
from luma.storage.db import utcnow
from luma.storage.models import EnrollmentClaim

log = structlog.get_logger(__name__)

MAX_PENDING = 20
MAX_CODE_ATTEMPTS = 5


class Enrollment:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], keys: KeyRing, state: StateStore, ttl_s: float
    ) -> None:
        self._sessions = sessions
        self._keys = keys
        self._state = state
        self._ttl = timedelta(seconds=ttl_s)

    def _code_hash(self, claim_id: str, code: str) -> str:
        return self._keys.hash_token(f"enroll:{claim_id}:{code}")

    # --- dalla parte del nodo ----------------------------------------------

    async def request(
        self, code: str, hardware: str, version: str, mac_hint: str | None, source_ip: str
    ) -> EnrollmentClaim:
        if not (len(code) == 6 and code.isdigit()):
            raise LumaError("validation_error", "Il codice deve avere 6 cifre", details={"field": "code"})
        if len(await self.pending()) >= MAX_PENDING:
            raise LumaError(
                "rate_limited",
                "Troppe richieste di abbinamento in attesa",
                details={"retry_after_s": 60},
                headers={"Retry-After": "60"},
            )
        now = utcnow()
        claim_id = secrets.token_urlsafe(18)
        claim = EnrollmentClaim(
            id=claim_id,
            code_hash=self._code_hash(claim_id, code),
            hardware=hardware[:64],
            version=version[:32],
            mac_hint=mac_hint[:32] if mac_hint else None,
            source_ip=source_ip[:64],
            status="pending",
            created_at=now,
            expires_at=now + self._ttl,
        )
        async with self._sessions() as s:
            s.add(claim)
            await s.commit()
        log.info("node_enroll_request", claim_id=claim.id, hardware=claim.hardware)
        await self.publish()
        self._state.event("node_enrollment", {"claim_id": claim.id, "hardware": claim.hardware})
        return claim

    async def status(self, claim_id: str) -> dict[str, Any]:
        async with self._sessions() as s:
            claim = await s.get(EnrollmentClaim, claim_id)
            if claim is None or claim.expires_at <= utcnow() or claim.status == "expired":
                raise LumaError("enrollment_not_found")
            if claim.status != "approved":
                return {"status": claim.status}
            credentials = self._keys.box.decrypt_json(claim.credentials_enc or b"", aad=claim.id.encode())
            if claim.delivered_at is None:
                claim.delivered_at = utcnow()
                await s.commit()
        return {"status": "approved", "credentials": credentials}

    # --- dalla parte di chi configura --------------------------------------

    async def pending(self) -> list[EnrollmentClaim]:
        async with self._sessions() as s:
            query = (
                select(EnrollmentClaim)
                .where(EnrollmentClaim.status == "pending", EnrollmentClaim.expires_at > utcnow())
                .order_by(EnrollmentClaim.created_at)
            )
            return list((await s.scalars(query)).all())

    async def _open(self, s: AsyncSession, claim_id: str) -> EnrollmentClaim:
        claim = await s.get(EnrollmentClaim, claim_id)
        if claim is None or claim.expires_at <= utcnow():
            raise LumaError("enrollment_not_found")
        if claim.status != "pending":
            raise LumaError("enrollment_not_pending")
        return claim

    async def check_code(self, claim_id: str, code: str) -> EnrollmentClaim:
        """La richiesta, se il codice è giusto. Dopo troppi errori viene rifiutata."""
        async with self._sessions() as s:
            claim = await self._open(s, claim_id)
            if hmac.compare_digest(claim.code_hash, self._code_hash(claim.id, code.strip())):
                return claim
            claim.failed_attempts += 1
            left = max(MAX_CODE_ATTEMPTS - claim.failed_attempts, 0)
            if left == 0:
                claim.status = "rejected"
                claim.decided_at = utcnow()
            await s.commit()
        if left == 0:
            await self.publish()
        raise LumaError("enrollment_code_mismatch", details={"attempts_left": left})

    async def approve(self, s: AsyncSession, claim_id: str, node_id: str, credentials: dict[str, Any]) -> None:
        """Lascia le credenziali pronte per il nodo, nella transazione di chi crea il nodo."""
        claim = await self._open(s, claim_id)
        claim.status = "approved"
        claim.node_id = node_id
        claim.decided_at = utcnow()
        claim.expires_at = utcnow() + self._ttl
        claim.credentials_enc = self._keys.box.encrypt_json(credentials, aad=claim.id.encode())

    async def reject(self, claim_id: str) -> None:
        async with self._sessions() as s:
            claim = await self._open(s, claim_id)
            claim.status = "rejected"
            claim.decided_at = utcnow()
            await s.commit()
        await self.publish()

    async def expire(self) -> None:
        """Chiude le richieste scadute e cancella le credenziali non ritirate."""
        async with self._sessions() as s:
            query = select(EnrollmentClaim).where(
                EnrollmentClaim.expires_at <= utcnow(), EnrollmentClaim.status != "expired"
            )
            claims = (await s.scalars(query)).all()
            if not claims:
                return
            for claim in claims:
                claim.status = "expired"
                claim.credentials_enc = None
            await s.commit()
        await self.publish()

    async def publish(self) -> None:
        self._state.set(
            "system/enrollments",
            [
                {
                    "claim_id": c.id,
                    "hardware": c.hardware,
                    "version": c.version,
                    "mac_hint": c.mac_hint,
                    "created_at": iso(c.created_at),
                    "expires_at": iso(c.expires_at),
                }
                for c in await self.pending()
            ],
        )
