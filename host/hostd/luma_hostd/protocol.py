"""Protocollo JSON a righe di luma-hostd, condiviso con sim-hostd.

Richiesta:  {"id": "...", "cmd": "network_status", "args": {}}
Risposta:   {"id": "...", "ok": true, "result": {...}}
            {"id": "...", "ok": false, "error": {"code": "...", "message": "..."}}

Ogni riga è un oggetto JSON in UTF-8 terminato da "\\n". Le risposte arrivano
nello stesso ordine delle richieste sulla stessa connessione.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from typing import Any, Protocol

from . import errors
from .errors import HostdError

PROTOCOL_VERSION = 1
MAX_LINE_BYTES = 16 * 1024
MAX_ID_LEN = 64

SERVICES = ("backend", "web", "mqtt", "media", "voice", "cloudflared")

log = logging.getLogger("luma_hostd.protocol")

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")


# --- validazione degli argomenti -------------------------------------------------


class Field:
    def __init__(self, required: bool = True, default: Any = None):
        self.required = required
        self.default = default

    def check(self, name: str, value: Any) -> Any:  # pragma: no cover - interfaccia
        raise NotImplementedError


class Bool(Field):
    def check(self, name: str, value: Any) -> bool:
        if not isinstance(value, bool):
            raise _bad(name, "deve essere true o false")
        return value


class Int(Field):
    def __init__(self, lo: int, hi: int, **kw: Any):
        super().__init__(**kw)
        self.lo, self.hi = lo, hi

    def check(self, name: str, value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise _bad(name, "deve essere un numero intero")
        if not self.lo <= value <= self.hi:
            raise _bad(name, f"deve essere tra {self.lo} e {self.hi}")
        return value


class Enum(Field):
    def __init__(self, values: tuple[str, ...], **kw: Any):
        super().__init__(**kw)
        self.values = values

    def check(self, name: str, value: Any) -> str:
        if not isinstance(value, str) or value not in self.values:
            raise _bad(name, "valore non ammesso", {"allowed": list(self.values)})
        return value


class Ssid(Field):
    def check(self, name: str, value: Any) -> str:
        if not isinstance(value, str):
            raise _bad(name, "deve essere un testo")
        raw = value.encode("utf-8")
        if not 1 <= len(raw) <= 32:
            raise _bad(name, "deve avere da 1 a 32 byte")
        if _CONTROL.search(value):
            raise _bad(name, "contiene caratteri non ammessi")
        return value


class WifiPassword(Field):
    """WPA-PSK: da 8 a 63 caratteri ASCII stampabili, oppure 64 cifre esadecimali.

    Stringa vuota o assente indica una rete aperta.
    """

    def check(self, name: str, value: Any) -> str:
        if not isinstance(value, str):
            raise _bad(name, "deve essere un testo")
        if value == "":
            return value
        if _HEX64.match(value):
            return value
        if not 8 <= len(value) <= 63:
            raise _bad(name, "deve avere da 8 a 63 caratteri")
        if any(not (0x20 <= ord(c) <= 0x7E) for c in value):
            raise _bad(name, "ammessi solo caratteri ASCII stampabili")
        return value


def _bad(name: str, why: str, extra: dict[str, Any] | None = None) -> HostdError:
    details = {"field": name}
    if extra:
        details.update(extra)
    return HostdError(errors.INVALID_ARGS, f"Argomento '{name}' non valido: {why}", details)


# Elenco chiuso dei comandi. Nessun altro nome viene accettato.
COMMANDS: dict[str, dict[str, Field]] = {
    "network_status": {},
    "wifi_scan": {},
    "wifi_connect": {
        "ssid": Ssid(),
        "password": WifiPassword(required=False, default=""),
        "hidden": Bool(required=False, default=False),
    },
    "wifi_forget": {"ssid": Ssid()},
    # percent assente: legge il valore attuale
    "display_brightness": {"percent": Int(0, 100, required=False)},
    # on assente: legge lo stato attuale
    "display_power": {"on": Bool(required=False)},
    "kiosk_restart": {},
    "service_restart": {"name": Enum(SERVICES)},
    "host_info": {},
    "update_check": {},
    "update_apply": {},
    "reboot": {},
    "shutdown": {},
}

# Argomenti da non scrivere mai nei registri.
SECRET_ARGS = {"password"}


def validate_args(cmd: str, args: Any) -> dict[str, Any]:
    if cmd not in COMMANDS:
        raise HostdError(errors.UNKNOWN_COMMAND, "Comando sconosciuto", {"cmd": cmd[:64]})
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise HostdError(errors.INVALID_ARGS, "Gli argomenti devono essere un oggetto JSON")
    spec = COMMANDS[cmd]
    extra = sorted(set(args) - set(spec))
    if extra:
        raise HostdError(errors.INVALID_ARGS, "Argomenti non previsti", {"unexpected": extra[:10]})
    out: dict[str, Any] = {}
    for name, field in spec.items():
        if name in args:
            out[name] = field.check(name, args[name])
        elif field.required:
            raise _bad(name, "obbligatorio")
        elif field.default is not None:
            out[name] = field.default
    return out


def redact(args: dict[str, Any]) -> dict[str, Any]:
    return {k: ("***" if k in SECRET_ARGS else v) for k, v in args.items()}


# --- elaborazione di una riga ---------------------------------------------------


class Dispatcher(Protocol):
    def dispatch(self, cmd: str, args: dict[str, Any]) -> Any: ...


def _valid_id(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return -(2**53) <= value <= 2**53
    if isinstance(value, str):
        return 1 <= len(value) <= MAX_ID_LEN
    return False


def error_response(req_id: Any, err: HostdError) -> dict[str, Any]:
    return {"id": req_id, "ok": False, "error": err.to_dict()}


def process_line(line: bytes | str, dispatcher: Dispatcher) -> dict[str, Any]:
    """Interpreta una riga e restituisce la risposta (sempre un dict)."""
    req_id: Any = None
    try:
        if isinstance(line, bytes):
            if len(line) > MAX_LINE_BYTES:
                raise HostdError(errors.INVALID_REQUEST, "Richiesta troppo lunga")
            try:
                line = line.decode("utf-8")
            except UnicodeDecodeError:
                raise HostdError(errors.INVALID_REQUEST, "La richiesta non è UTF-8 valido") from None
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            raise HostdError(errors.INVALID_REQUEST, "La richiesta non è JSON valido") from None
        if not isinstance(req, dict):
            raise HostdError(errors.INVALID_REQUEST, "La richiesta deve essere un oggetto JSON")
        if "id" in req and _valid_id(req["id"]):
            req_id = req["id"]
        else:
            raise HostdError(errors.INVALID_REQUEST, "Campo 'id' mancante o non valido")
        extra = sorted(set(req) - {"id", "cmd", "args"})
        if extra:
            raise HostdError(errors.INVALID_REQUEST, "Campi non previsti", {"unexpected": extra[:10]})
        cmd = req.get("cmd")
        if not isinstance(cmd, str):
            raise HostdError(errors.INVALID_REQUEST, "Campo 'cmd' mancante o non valido")
        args = validate_args(cmd, req.get("args"))
        log.info("cmd id=%s %s %s", req_id, cmd, redact(args))
        result = dispatcher.dispatch(cmd, args)
        return {"id": req_id, "ok": True, "result": result}
    except HostdError as e:
        log.info("errore id=%s %s", req_id, e.code)
        return error_response(req_id, e)
    except Exception:  # noqa: BLE001 - mai far cadere la connessione per un bug
        log.exception("errore interno id=%s", req_id)
        return error_response(req_id, HostdError(errors.INTERNAL_ERROR, "Errore interno di luma-hostd"))


def encode(response: dict[str, Any]) -> bytes:
    return (json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


class FuncDispatcher:
    """Dispatcher che associa ogni comando a un metodo `cmd_<nome>`."""

    def __init__(self, target: Any):
        self._target = target

    def dispatch(self, cmd: str, args: dict[str, Any]) -> Any:
        fn: Callable[..., Any] | None = getattr(self._target, f"cmd_{cmd}", None)
        if fn is None:
            raise HostdError(errors.UNSUPPORTED, "Comando non disponibile su questo host")
        return fn(**args)
