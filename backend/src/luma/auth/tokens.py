"""Token di accesso JWT (HS256, 15 minuti) e token opachi ad alta entropia."""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from typing import Any

import jwt

from luma.errors import LumaError

ISSUER = "luma"
AUDIENCE = "luma-api"

REFRESH_PREFIX = "lr_"
API_KEY_PREFIX = "lk_"


@dataclass(slots=True)
class AccessClaims:
    user_id: str
    session_id: str
    role: str
    kind: str
    exp: int


def issue_access(key: bytes, *, user_id: str, session_id: str, role: str, kind: str, ttl_s: int) -> tuple[str, int]:
    now = int(time.time())
    exp = now + ttl_s
    payload: dict[str, Any] = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": user_id,
        "sid": session_id,
        "role": role,
        "knd": kind,
        "iat": now,
        "exp": exp,
        "typ": "access",
    }
    return jwt.encode(payload, key, algorithm="HS256"), exp


def decode_access(key: bytes, token: str) -> AccessClaims:
    try:
        data = jwt.decode(
            token,
            key,
            algorithms=["HS256"],
            audience=AUDIENCE,
            issuer=ISSUER,
            options={"require": ["exp", "sub", "sid"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise LumaError("token_expired") from exc
    except jwt.PyJWTError as exc:
        raise LumaError("token_invalid") from exc
    if data.get("typ") != "access":
        raise LumaError("token_invalid")
    return AccessClaims(data["sub"], data["sid"], data.get("role", ""), data.get("knd", "app"), int(data["exp"]))


def new_refresh_token(session_id: str) -> str:
    """Formato lr_<sessione>.<segreto>: la sessione serve per trovare la riga, il segreto per verificarla."""
    return f"{REFRESH_PREFIX}{session_id}.{secrets.token_urlsafe(32)}"


def parse_refresh_token(token: str) -> str:
    if not token.startswith(REFRESH_PREFIX) or "." not in token:
        raise LumaError("token_invalid")
    sid = token[len(REFRESH_PREFIX) :].split(".", 1)[0]
    if not sid:
        raise LumaError("token_invalid")
    return sid


def new_api_key() -> tuple[str, str]:
    """Restituisce (chiave completa, prefisso visibile)."""
    prefix = secrets.token_hex(4)
    return f"{API_KEY_PREFIX}{prefix}_{secrets.token_urlsafe(32)}", prefix


def new_pairing_code() -> str:
    """Codice monouso leggibile: 10 caratteri senza simboli ambigui."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(10))
