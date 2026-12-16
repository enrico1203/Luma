"""Modelli comuni dell'API: errori, elenchi a pagine, esito dei comandi."""

from __future__ import annotations

import base64
from datetime import datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from luma.errors import LumaError

T = TypeVar("T")


class ErrorDetail(BaseModel):
    code: str = Field(description="Codice stabile, da usare per tradurre il messaggio")
    message: str = Field(description="Testo in italiano")
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    error: ErrorDetail


class Page(BaseModel, Generic[T]):
    items: list[T]
    next_cursor: str | None = None


class Ok(BaseModel):
    ok: bool = True


CommandStatus = Literal["sent", "confirmed", "expired", "failed"]


class CommandAccepted(BaseModel):
    command_id: str
    status: CommandStatus


class CommandOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    command_id: str
    status: CommandStatus
    target_type: str
    target_id: str
    name: str
    value: Any = None
    detail: str | None = None
    created_at: datetime
    updated_at: datetime
    expires_at: datetime


ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse, "description": "Richiesta non valida"},
    401: {"model": ErrorResponse, "description": "Accesso richiesto"},
    403: {"model": ErrorResponse, "description": "Permesso negato"},
    404: {"model": ErrorResponse, "description": "Non trovato"},
    409: {"model": ErrorResponse, "description": "Conflitto"},
    422: {"model": ErrorResponse, "description": "Dati non validi"},
    429: {"model": ErrorResponse, "description": "Troppi tentativi"},
}

MAX_LIMIT = 500


def encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(f"o:{offset}".encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        if not raw.startswith("o:"):
            raise ValueError
        value = int(raw[2:])
        if value < 0:
            raise ValueError
        return value
    except (ValueError, UnicodeDecodeError) as exc:
        raise LumaError("bad_request", "Cursore non valido", details={"field": "cursor"}) from exc


def paginate(items: list[Any], limit: int, cursor: str | None) -> dict[str, Any]:
    """Pagina un elenco già in memoria."""
    limit = max(1, min(limit, MAX_LIMIT))
    offset = decode_cursor(cursor)
    chunk = items[offset : offset + limit]
    nxt = encode_cursor(offset + limit) if offset + limit < len(items) else None
    return {"items": chunk, "next_cursor": nxt}


def page_window(limit: int, cursor: str | None) -> tuple[int, int]:
    """(offset, limit) per le query: si chiede un elemento in più per sapere se c'è una pagina dopo."""
    return decode_cursor(cursor), max(1, min(limit, MAX_LIMIT))


def page_result(rows: list[Any], offset: int, limit: int) -> dict[str, Any]:
    has_more = len(rows) > limit
    return {"items": rows[:limit], "next_cursor": encode_cursor(offset + limit) if has_more else None}
