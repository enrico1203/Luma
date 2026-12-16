"""Validatore minimo di JSON Schema, sufficiente per gli schemi di configurazione
dei connettori e delle routine (type, properties, required, enum, const,
minimum, maximum, minLength, maxLength, pattern, items, minItems, maxItems,
additionalProperties, oneOf, default). Evita una dipendenza in più sull'hub."""

from __future__ import annotations

import re
from typing import Any

_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "null": (type(None),),
}


def _is_type(value: Any, name: str) -> bool:
    if name in ("integer", "number") and isinstance(value, bool):
        return False
    if name == "integer" and isinstance(value, float):
        return value.is_integer()
    return isinstance(value, _TYPES.get(name, (object,)))


def iter_errors(schema: dict[str, Any], value: Any, path: str = "") -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []

    def err(msg: str, where: str = path) -> None:
        errors.append({"path": where or "/", "message": msg})

    if "oneOf" in schema:
        matches = sum(1 for sub in schema["oneOf"] if not iter_errors(sub, value, path))
        if matches != 1:
            err("non corrisponde a nessuna delle forme ammesse")
        return errors
    typ = schema.get("type")
    if typ is not None:
        names = typ if isinstance(typ, list) else [typ]
        if not any(_is_type(value, t) for t in names):
            err(f"tipo atteso: {', '.join(names)}")
            return errors
    if "const" in schema and value != schema["const"]:
        err(f"valore atteso: {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        err("valore non ammesso")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            err(f"minimo {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            err(f"massimo {schema['maximum']}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            err(f"almeno {schema['minLength']} caratteri")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            err(f"al massimo {schema['maxLength']} caratteri")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            err("formato non valido")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            err(f"almeno {schema['minItems']} elementi")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            err(f"al massimo {schema['maxItems']} elementi")
        if isinstance(schema.get("items"), dict):
            for i, item in enumerate(value):
                errors.extend(iter_errors(schema["items"], item, f"{path}/{i}"))
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                err("campo obbligatorio", f"{path}/{key}")
        for key, sub in value.items():
            if key in props:
                errors.extend(iter_errors(props[key], sub, f"{path}/{key}"))
            elif schema.get("additionalProperties") is False:
                err("campo non previsto", f"{path}/{key}")
            elif isinstance(schema.get("additionalProperties"), dict):
                errors.extend(iter_errors(schema["additionalProperties"], sub, f"{path}/{key}"))
    return errors


def apply_defaults(schema: dict[str, Any], value: dict[str, Any]) -> dict[str, Any]:
    out = dict(value)
    for key, sub in (schema.get("properties") or {}).items():
        if key not in out and "default" in sub:
            out[key] = sub["default"]
    return out
