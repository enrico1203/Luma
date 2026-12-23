"""Comandi che un nodo accetta e controllo dei loro argomenti."""

from __future__ import annotations

from typing import Any

from luma.errors import LumaError

# Per ogni argomento i valori ammessi: un intervallo oppure un elenco.
COMMANDS: dict[str, dict[str, range | tuple[str, ...]]] = {
    "eink_page": {"page": ("normal", "status", "debug", "pairing", "error")},
    "eink_refresh": {},
    "reboot": {},
    "wifi_window": {"minutes": range(1, 61)},
    "read_now": {},
    "camera_record": {"seconds": range(5, 61)},
}


def check_command(name: str, args: dict[str, Any], uplink: str) -> None:
    """Solleva un errore se il comando non esiste o gli argomenti non vanno bene."""
    spec = COMMANDS.get(name)
    if spec is None:
        raise LumaError("node_command_unknown", details={"name": name, "allowed": sorted(COMMANDS)})
    if extra := set(args) - set(spec):
        raise LumaError("invalid_value", details={"reason": "argomenti non previsti", "fields": sorted(extra)})
    if name == "wifi_window" and uplink != "lora":
        raise LumaError("invalid_value", "Il comando vale solo per i nodi LoRa", details={"name": name})
    for field, allowed in spec.items():
        if field not in args:
            raise LumaError("invalid_value", details={"reason": "argomento mancante", "field": field})
        value = args[field]
        if isinstance(allowed, range):
            if type(value) is not int or value not in allowed:
                limits = {"minimum": allowed.start, "maximum": allowed.stop - 1}
                raise LumaError("invalid_value", details={"field": field, **limits})
        elif value not in allowed:
            raise LumaError("invalid_value", details={"field": field, "allowed": list(allowed)})
