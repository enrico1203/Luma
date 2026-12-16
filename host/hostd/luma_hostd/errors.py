"""Errori con codice stabile e messaggio in italiano per l'utente."""

from __future__ import annotations

from typing import Any


class HostdError(Exception):
    """Errore restituito al client come {"code","message","details"?}."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details:
            out["details"] = self.details
        return out


# Codici stabili. Il backend li usa per decidere cosa mostrare.
INVALID_REQUEST = "invalid_request"
UNKNOWN_COMMAND = "unknown_command"
INVALID_ARGS = "invalid_args"
BUSY = "busy"
TIMEOUT = "timeout"
COMMAND_FAILED = "command_failed"
UNSUPPORTED = "unsupported"
INTERNAL_ERROR = "internal_error"
WIFI_UNAVAILABLE = "wifi_unavailable"
NETWORK_NOT_FOUND = "network_not_found"
WRONG_PASSWORD = "wrong_password"
CONNECT_FAILED = "connect_failed"
DISPLAY_UNAVAILABLE = "display_unavailable"

ALL_CODES = (
    INVALID_REQUEST,
    UNKNOWN_COMMAND,
    INVALID_ARGS,
    BUSY,
    TIMEOUT,
    COMMAND_FAILED,
    UNSUPPORTED,
    INTERNAL_ERROR,
    WIFI_UNAVAILABLE,
    NETWORK_NOT_FOUND,
    WRONG_PASSWORD,
    CONNECT_FAILED,
    DISPLAY_UNAVAILABLE,
)
