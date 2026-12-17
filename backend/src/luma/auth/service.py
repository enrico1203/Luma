"""Account, sessioni (una per dispositivo), token, chiavi API, abbinamento iPhone, PIN del display."""

from __future__ import annotations

import hmac
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.auth import tokens
from luma.auth.passwords import hash_password_async, verify_password_async
from luma.config import Settings
from luma.core.permissions import KIOSK_USER_ID, Principal, Role
from luma.core.settings_store import SettingsStore
from luma.errors import LumaError
from luma.storage.crypto import KeyRing
from luma.storage.db import utcnow
from luma.storage.models import ApiKey, AuthSession, PairingCode, User

log = structlog.get_logger(__name__)

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,31}$")
PIN_RE = re.compile(r"^\d{4,8}$")
MIN_PASSWORD = 8
PIN_SETTING = "display_pin_hash"


@dataclass(slots=True)
class IssuedTokens:
    access_token: str
    access_expires_at: int
    refresh_token: str
    refresh_expires_at: datetime
    session: AuthSession
    user: User


def user_dict(u: User) -> dict[str, Any]:
    return {
        "id": u.id,
        "username": u.username,
        "display_name": u.display_name,
        "role": u.role,
        "active": u.active,
        "allowed_device_ids": list(u.allowed_device_ids or []),
        "created_at": u.created_at,
    }


def session_dict(s: AuthSession, current_id: str | None = None) -> dict[str, Any]:
    return {
        "id": s.id,
        "user_id": s.user_id,
        "kind": s.kind,
        "device_name": s.device_name,
        "user_agent": s.user_agent,
        "created_at": s.created_at,
        "last_used_at": s.last_used_at,
        "expires_at": s.expires_at,
        "revoked": s.revoked_at is not None,
        "current": s.id == current_id,
    }


class AuthService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        keys: KeyRing,
        settings: Settings,
        store: SettingsStore,
    ) -> None:
        self._sessions = sessions
        self._keys = keys
        self._settings = settings
        self._store = store
        self._kiosk_unlocked_until = 0.0

    # --- utenti ------------------------------------------------------------

    @staticmethod
    def _check_username(username: str) -> str:
        username = username.strip().lower()
        if not USERNAME_RE.match(username):
            raise LumaError(
                "validation_error",
                "Nome utente non valido: da 2 a 32 caratteri tra lettere minuscole, cifre, "
                "punto, trattino e trattino basso",
                details={"field": "username"},
            )
        return username

    @staticmethod
    def _check_password(password: str) -> None:
        if len(password) < MIN_PASSWORD:
            raise LumaError("password_too_short")

    async def count_admins(self) -> int:
        async with self._sessions() as s:
            return int(
                (
                    await s.execute(select(func.count()).select_from(User).where(User.role == Role.admin, User.active))
                ).scalar_one()
            )

    async def create_user(
        self,
        username: str,
        password: str,
        role: Role,
        display_name: str | None = None,
        allowed_device_ids: list[str] | None = None,
    ) -> User:
        username = self._check_username(username)
        self._check_password(password)
        if role == Role.display:
            raise LumaError("validation_error", "Il ruolo display è riservato al kiosk", details={"field": "role"})
        pw_hash = await hash_password_async(password)
        async with self._sessions() as s:
            exists = (await s.execute(select(User.id).where(User.username == username))).scalar_one_or_none()
            if exists:
                raise LumaError("username_taken")
            user = User(
                username=username,
                display_name=(display_name or username).strip()[:64] or username,
                password_hash=pw_hash,
                role=role.value,
                allowed_device_ids=list(allowed_device_ids or []),
            )
            s.add(user)
            await s.commit()
            return user

    async def list_users(self) -> list[User]:
        async with self._sessions() as s:
            return list((await s.execute(select(User).order_by(User.created_at, User.username))).scalars().all())

    async def get_user(self, user_id: str) -> User:
        async with self._sessions() as s:
            user = await s.get(User, user_id)
        if user is None:
            raise LumaError("user_not_found")
        return user

    async def update_user(self, user_id: str, **fields: Any) -> User:
        async with self._sessions() as s:
            user = await s.get(User, user_id)
            if user is None:
                raise LumaError("user_not_found")
            demoting = ("role" in fields and fields["role"] != Role.admin) or fields.get("active") is False
            if user.role == Role.admin and demoting:
                others = (
                    await s.execute(
                        select(func.count())
                        .select_from(User)
                        .where(User.role == Role.admin, User.active, User.id != user_id)
                    )
                ).scalar_one()
                if others == 0:
                    raise LumaError("last_admin")
            if "role" in fields and fields["role"] == Role.display:
                raise LumaError("validation_error", "Il ruolo display è riservato al kiosk", details={"field": "role"})
            for key in ("display_name", "role", "active", "allowed_device_ids"):
                if key in fields and fields[key] is not None:
                    value = fields[key]
                    setattr(user, key, value.value if isinstance(value, Role) else value)
            if "password" in fields and fields["password"]:
                self._check_password(fields["password"])
                user.password_hash = await hash_password_async(fields["password"])
            await s.commit()
            if fields.get("active") is False or fields.get("password"):
                await self._revoke_all(s, user_id, "user_changed")
        return user

    async def delete_user(self, user_id: str) -> None:
        async with self._sessions() as s:
            user = await s.get(User, user_id)
            if user is None:
                raise LumaError("user_not_found")
            if user.role == Role.admin:
                others = (
                    await s.execute(
                        select(func.count())
                        .select_from(User)
                        .where(User.role == Role.admin, User.active, User.id != user_id)
                    )
                ).scalar_one()
                if others == 0:
                    raise LumaError("last_admin")
            await s.delete(user)
            await s.commit()

    async def change_own_password(self, user_id: str, current: str, new: str) -> None:
        user = await self.get_user(user_id)
        if not await verify_password_async(user.password_hash, current):
            raise LumaError("invalid_credentials", "Password attuale errata")
        await self.update_user(user_id, password=new)

    # --- accesso -----------------------------------------------------------

    async def login(
        self, username: str, password: str, *, kind: str, device_name: str = "", user_agent: str = ""
    ) -> IssuedTokens:
        username = username.strip().lower()
        async with self._sessions() as s:
            user = (await s.execute(select(User).where(User.username == username))).scalar_one_or_none()
        ok = await verify_password_async(user.password_hash if user else None, password)
        if not ok or user is None or not user.active:
            raise LumaError("invalid_credentials")
        return await self.open_session(user, kind=kind, device_name=device_name, user_agent=user_agent)

    async def open_session(self, user: User, *, kind: str, device_name: str = "", user_agent: str = "") -> IssuedTokens:
        now = utcnow()
        async with self._sessions() as s:
            session = AuthSession(
                user_id=user.id,
                kind=kind,
                device_name=device_name[:128],
                user_agent=user_agent[:256],
                refresh_hash="",
                created_at=now,
                last_used_at=now,
                expires_at=now + timedelta(days=self._settings.refresh_ttl_days),
            )
            s.add(session)
            await s.flush()
            refresh = tokens.new_refresh_token(session.id)
            session.refresh_hash = self._keys.hash_token(refresh)
            await s.commit()
        access, exp = tokens.issue_access(
            self._keys.jwt,
            user_id=user.id,
            session_id=session.id,
            role=user.role,
            kind=kind,
            ttl_s=self._settings.access_ttl_s,
        )
        return IssuedTokens(access, exp, refresh, session.expires_at, session, user)

    async def refresh(self, refresh_token: str) -> IssuedTokens:
        """Rotazione: ogni rinnovo invalida il token precedente.

        Se arriva un token già ruotato, qualcuno lo ha copiato: la sessione viene revocata.
        """
        sid = tokens.parse_refresh_token(refresh_token)
        presented = self._keys.hash_token(refresh_token)
        now = utcnow()
        async with self._sessions() as s:
            session = await s.get(AuthSession, sid)
            if session is None:
                raise LumaError("token_invalid")
            if session.revoked_at is not None:
                raise LumaError("session_revoked")
            if session.expires_at <= now:
                raise LumaError("token_expired")
            if hmac.compare_digest(presented, session.refresh_hash):
                pass
            elif session.prev_refresh_hash and hmac.compare_digest(presented, session.prev_refresh_hash):
                session.revoked_at = now
                session.revoked_reason = "reuse"
                await s.commit()
                log.warning("refresh_token_reuse", session_id=sid, user_id=session.user_id)
                raise LumaError("session_revoked", details={"reason": "reuse"})
            else:
                raise LumaError("token_invalid")
            user = await s.get(User, session.user_id)
            if user is None or not user.active:
                raise LumaError("session_revoked")
            new_refresh = tokens.new_refresh_token(session.id)
            session.prev_refresh_hash = session.refresh_hash
            session.refresh_hash = self._keys.hash_token(new_refresh)
            session.generation += 1
            session.last_used_at = now
            session.expires_at = now + timedelta(days=self._settings.refresh_ttl_days)
            await s.commit()
        access, exp = tokens.issue_access(
            self._keys.jwt,
            user_id=user.id,
            session_id=session.id,
            role=user.role,
            kind=session.kind,
            ttl_s=self._settings.access_ttl_s,
        )
        return IssuedTokens(access, exp, new_refresh, session.expires_at, session, user)

    async def principal_from_access(self, token: str, *, via_cookie: bool = False) -> Principal:
        claims = tokens.decode_access(self._keys.jwt, token)
        async with self._sessions() as s:
            session = await s.get(AuthSession, claims.session_id)
            if session is None or session.revoked_at is not None:
                raise LumaError("session_revoked")
            user = await s.get(User, claims.user_id)
        if user is None or not user.active:
            raise LumaError("session_revoked")
        return _principal(user, session.kind, session_id=session.id, via_cookie=via_cookie, token_exp=claims.exp)

    async def list_sessions(self, user_id: str | None) -> list[AuthSession]:
        async with self._sessions() as s:
            q = select(AuthSession).where(AuthSession.revoked_at.is_(None), AuthSession.expires_at > utcnow())
            if user_id:
                q = q.where(AuthSession.user_id == user_id)
            return list((await s.execute(q.order_by(AuthSession.last_used_at.desc()))).scalars().all())

    async def get_session(self, session_id: str) -> AuthSession:
        async with self._sessions() as s:
            session = await s.get(AuthSession, session_id)
        if session is None:
            raise LumaError("session_not_found")
        return session

    async def revoke_session(self, session_id: str, reason: str = "logout") -> None:
        async with self._sessions() as s:
            session = await s.get(AuthSession, session_id)
            if session is None:
                raise LumaError("session_not_found")
            if session.revoked_at is None:
                session.revoked_at = utcnow()
                session.revoked_reason = reason
                await s.commit()

    async def _revoke_all(self, s: AsyncSession, user_id: str, reason: str) -> None:
        rows = (
            (
                await s.execute(
                    select(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
                )
            )
            .scalars()
            .all()
        )
        for row in rows:
            row.revoked_at = utcnow()
            row.revoked_reason = reason
        await s.commit()

    def csrf_token(self, session_id: str) -> str:
        return self._keys.csrf_for(session_id)

    def check_csrf(self, session_id: str | None, header: str | None, cookie: str | None) -> None:
        if not session_id or not header or not cookie:
            raise LumaError("csrf_failed")
        expected = self._keys.csrf_for(session_id)
        if not (hmac.compare_digest(header, expected) and hmac.compare_digest(cookie, expected)):
            raise LumaError("csrf_failed")

    # --- chiavi API --------------------------------------------------------

    async def create_api_key(self, user_id: str, name: str) -> tuple[ApiKey, str]:
        key, prefix = tokens.new_api_key()
        async with self._sessions() as s:
            row = ApiKey(user_id=user_id, name=name[:64], key_hash=self._keys.hash_token(key), prefix=prefix)
            s.add(row)
            await s.commit()
        return row, key

    async def list_api_keys(self, user_id: str | None) -> list[ApiKey]:
        async with self._sessions() as s:
            q = select(ApiKey).where(ApiKey.revoked_at.is_(None)).order_by(ApiKey.created_at)
            if user_id:
                q = q.where(ApiKey.user_id == user_id)
            return list((await s.execute(q)).scalars().all())

    async def revoke_api_key(self, key_id: str, user_id: str | None) -> None:
        async with self._sessions() as s:
            row = await s.get(ApiKey, key_id)
            if row is None or row.revoked_at is not None or (user_id and row.user_id != user_id):
                raise LumaError("api_key_not_found")
            row.revoked_at = utcnow()
            await s.commit()

    async def principal_from_api_key(self, key: str) -> Principal:
        h = self._keys.hash_token(key)
        async with self._sessions() as s:
            row = (await s.execute(select(ApiKey).where(ApiKey.key_hash == h))).scalar_one_or_none()
            if row is None or row.revoked_at is not None:
                raise LumaError("token_invalid")
            user = await s.get(User, row.user_id)
            if user is None or not user.active:
                raise LumaError("token_invalid")
            row.last_used_at = utcnow()
            await s.commit()
        return _principal(user, "api_key", api_key_id=row.id)

    # --- abbinamento iPhone ------------------------------------------------

    async def create_pairing_code(self, user_id: str, created_by: str | None) -> tuple[str, datetime]:
        await self.get_user(user_id)
        code = tokens.new_pairing_code()
        expires = utcnow() + timedelta(seconds=self._settings.pairing_code_ttl_s)
        async with self._sessions() as s:
            s.add(
                PairingCode(
                    code_hash=self._keys.hash_token(code), user_id=user_id, created_by=created_by, expires_at=expires
                )
            )
            await s.commit()
        return code, expires

    async def redeem_pairing_code(self, code: str, *, device_name: str, user_agent: str) -> IssuedTokens:
        code = code.strip().upper().replace("-", "").replace(" ", "")
        h = self._keys.hash_token(code)
        now = utcnow()
        async with self._sessions() as s:
            row = (await s.execute(select(PairingCode).where(PairingCode.code_hash == h))).scalar_one_or_none()
            if row is None or row.used_at is not None or row.expires_at <= now:
                raise LumaError("pairing_code_invalid")
            row.used_at = now
            user = await s.get(User, row.user_id)
            await s.commit()
        if user is None or not user.active:
            raise LumaError("pairing_code_invalid")
        return await self.open_session(user, kind="app", device_name=device_name or "iPhone", user_agent=user_agent)

    # --- kiosk e PIN -------------------------------------------------------

    async def principal_for_user(self, user_id: str) -> Principal:
        """Un account usato dal display al posto del suo: lo sceglie un amministratore."""
        user = await self.get_user(user_id)
        if not user.active:
            raise LumaError("user_not_found")
        return _principal(user, "agent")

    def kiosk_principal(self, setup_mode: bool) -> Principal:
        unlocked = setup_mode or time.monotonic() < self._kiosk_unlocked_until
        return Principal(
            user_id=KIOSK_USER_ID,
            username="display",
            role=Role.display,
            kind="kiosk",
            unlocked=unlocked,
        )

    @property
    def pin_set(self) -> bool:
        return bool(self._store.get(PIN_SETTING))

    async def set_pin(self, pin: str) -> None:
        if not PIN_RE.match(pin):
            raise LumaError("validation_error", "Il PIN deve avere da 4 a 8 cifre", details={"field": "pin"})
        await self._store.set(PIN_SETTING, await hash_password_async(pin))

    async def clear_pin(self) -> None:
        await self._store.delete(PIN_SETTING)

    async def unlock_kiosk(self, pin: str) -> float:
        hashed = self._store.get(PIN_SETTING)
        if not hashed:
            raise LumaError("pin_not_set")
        if not await verify_password_async(hashed, pin):
            raise LumaError("pin_invalid")
        self._kiosk_unlocked_until = time.monotonic() + self._settings.kiosk_unlock_ttl_s
        return float(self._settings.kiosk_unlock_ttl_s)

    def lock_kiosk(self) -> None:
        self._kiosk_unlocked_until = 0.0

    @property
    def kiosk_unlock_remaining_s(self) -> int:
        return max(0, int(self._kiosk_unlocked_until - time.monotonic()))


def _principal(user: User, kind: str, **fields: Any) -> Principal:
    return Principal(
        user_id=user.id,
        username=user.username,
        role=Role(user.role),
        kind=kind,
        allowed_device_ids=list(user.allowed_device_ids or []),
        **fields,
    )
