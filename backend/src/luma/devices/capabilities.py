"""Modello a capacità: display, routine e app ragionano per capacità, non per modello."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from luma.errors import LumaError


@dataclass(frozen=True, slots=True)
class Capability:
    name: str
    label: str
    writable: bool
    value_type: str  # boolean | integer | number | rgb | string | object
    state_key: str
    unit: str | None = None
    minimum: float | None = None
    maximum: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "writable": self.writable,
            "value_type": self.value_type,
            "state_key": self.state_key,
            "unit": self.unit,
            "minimum": self.minimum,
            "maximum": self.maximum,
        }


CAPABILITIES: dict[str, Capability] = {
    c.name: c
    for c in [
        Capability("switch", "Accensione", True, "boolean", "on"),
        Capability("brightness", "Luminosità", True, "integer", "brightness", "%", 0, 100),
        Capability("color", "Colore", True, "rgb", "color"),
        Capability("effect", "Animazione", True, "string", "effect"),
        Capability("temperature", "Temperatura", False, "number", "temperature", "°C"),
        Capability("humidity", "Umidità", False, "number", "humidity", "%", 0, 100),
        Capability("pressure", "Pressione", False, "number", "pressure", "hPa"),
        Capability("illuminance", "Luce", False, "number", "illuminance", "lx", 0),
        Capability("uv_index", "Indice UV", False, "number", "uv_index", None, 0),
        Capability("voc_index", "Indice VOC", False, "number", "voc_index", None, 0),
        Capability("motion", "Movimento", False, "boolean", "motion"),
        Capability("room_dark", "Stanza buia", False, "boolean", "room_dark"),
        Capability("camera", "Telecamera", True, "object", "camera"),
    ]
}

SENSOR_METRICS = ("temperature", "humidity", "pressure", "illuminance", "uv_index", "voc_index")


PYTHON_TYPES: dict[str, type | tuple[type, ...]] = {
    "boolean": bool,
    "integer": int,
    "number": (int, float),
    "rgb": list,
    "string": str,
    "object": dict,
}


def matches_type(capability: Capability, value: Any) -> bool:
    """Il valore è del tipo della capacità. In Python True è anche un intero, qui no."""
    if isinstance(value, bool):
        return capability.value_type == "boolean"
    return isinstance(value, PYTHON_TYPES[capability.value_type])


def validate_value(capability: str, value: Any, options: dict[str, Any] | None = None) -> Any:
    """Controlla e normalizza il valore di un comando. Solleva invalid_value."""
    cap = CAPABILITIES.get(capability)
    if cap is None or not cap.writable:
        raise LumaError("capability_not_supported", details={"capability": capability})

    def bad(reason: str) -> LumaError:
        return LumaError("invalid_value", details={"capability": capability, "reason": reason})

    match cap.value_type:
        case "boolean":
            if not isinstance(value, bool):
                raise bad("atteso vero o falso")
            return value
        case "integer":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value):
                raise bad("atteso un numero intero")
            v = int(value)
            if (cap.minimum is not None and v < cap.minimum) or (cap.maximum is not None and v > cap.maximum):
                raise bad(f"atteso un valore tra {int(cap.minimum or 0)} e {int(cap.maximum or 0)}")
            return v
        case "rgb":
            if (
                not isinstance(value, list)
                or len(value) != 3
                or not all(isinstance(c, int) and not isinstance(c, bool) and 0 <= c <= 255 for c in value)
            ):
                raise bad("atteso [r, g, b] con valori tra 0 e 255")
            return value
        case "string":
            if not isinstance(value, str) or not value:
                raise bad("attesa una stringa")
            allowed = (options or {}).get("effects")
            if capability == "effect" and allowed is not None and value not in allowed:
                raise bad("animazione sconosciuta")
            return value
        case _:
            if not isinstance(value, dict):
                raise bad("atteso un oggetto")
            return value
