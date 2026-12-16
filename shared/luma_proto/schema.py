"""Validazione della configurazione dei nodi.

Lo schema è una copia di ``contracts/schemas/node-config.schema.json`` inclusa nel
pacchetto (un test controlla che le due copie coincidano). La validazione usa un
piccolo validatore interno che copre le parole chiave usate dallo schema, così il
nodo non dipende da ``jsonschema``. Se ``jsonschema`` è installato si può usare
``validate_with_jsonschema`` per un controllo incrociato.
"""

from __future__ import annotations

import json
import math
from functools import cache
from importlib import resources
from typing import Any

__all__ = [
    "ValidationError",
    "load_schema",
    "iter_errors",
    "validate_config",
    "is_valid_config",
    "validate_with_jsonschema",
]


class ValidationError(ValueError):
    """Configurazione non valida. ``errors`` contiene un messaggio per problema."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors) if errors else "configurazione non valida")


@cache
def load_schema(name: str = "node-config.schema.json") -> dict[str, Any]:
    with resources.files("luma_proto").joinpath("schemas", name).open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _type_ok(value: Any, expected: str) -> bool:
    match expected:
        case "object":
            return isinstance(value, dict)
        case "array":
            return isinstance(value, list)
        case "string":
            return isinstance(value, str)
        case "boolean":
            return isinstance(value, bool)
        case "integer":
            if isinstance(value, bool):
                return False
            if isinstance(value, int):
                return True
            return isinstance(value, float) and value.is_integer()
        case "number":
            return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
        case "null":
            return value is None
    return False


def _equal(a: Any, b: Any) -> bool:
    # JSON Schema: 1 == 1.0 ma True != 1
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    return a == b


def _path(path: tuple) -> str:
    if not path:
        return "(radice)"
    return "/".join(str(p) for p in path)


def _validate(value: Any, schema: dict[str, Any], path: tuple, errors: list[str]) -> None:
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_type_ok(value, t) for t in types):
            errors.append(f"{_path(path)}: tipo atteso {'/'.join(types)}")
            return
    if "const" in schema and not _equal(value, schema["const"]):
        errors.append(f"{_path(path)}: valore atteso {schema['const']!r}")
    if "enum" in schema and not any(_equal(value, e) for e in schema["enum"]):
        errors.append(f"{_path(path)}: valore {value!r} non ammesso")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{_path(path)}: minimo {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{_path(path)}: massimo {schema['maximum']}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{_path(path)}: almeno {schema['minLength']} caratteri")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{_path(path)}: al massimo {schema['maxLength']} caratteri")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{_path(path + (key,))}: campo obbligatorio mancante")
        for key, item in value.items():
            if key in props:
                _validate(item, props[key], path + (key,), errors)
            elif schema.get("additionalProperties") is False:
                errors.append(f"{_path(path + (key,))}: campo non previsto")
            elif isinstance(schema.get("additionalProperties"), dict):
                _validate(item, schema["additionalProperties"], path + (key,), errors)
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{_path(path)}: almeno {schema['minItems']} elementi")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{_path(path)}: al massimo {schema['maxItems']} elementi")
        if schema.get("uniqueItems"):
            seen: list[str] = []
            for item in value:
                key = json.dumps(item, sort_keys=True)
                if key in seen:
                    errors.append(f"{_path(path)}: elementi ripetuti")
                    break
                seen.append(key)
        if isinstance(schema.get("items"), dict):
            for i, item in enumerate(value):
                _validate(item, schema["items"], path + (i,), errors)
    if "oneOf" in schema:
        matches = 0
        for sub in schema["oneOf"]:
            sub_errors: list[str] = []
            _validate(value, sub, path, sub_errors)
            if not sub_errors:
                matches += 1
        if matches != 1:
            errors.append(f"{_path(path)}: deve corrispondere a una sola delle varianti ammesse")
    if "anyOf" in schema:
        if not any(not _collect(value, sub, path) for sub in schema["anyOf"]):
            errors.append(f"{_path(path)}: nessuna variante ammessa corrisponde")


def _collect(value: Any, schema: dict[str, Any], path: tuple) -> list[str]:
    errs: list[str] = []
    _validate(value, schema, path, errs)
    return errs


def iter_errors(config: Any, schema: dict[str, Any] | None = None) -> list[str]:
    """Restituisce l'elenco dei problemi (vuoto se la configurazione è valida)."""
    return _collect(config, schema or load_schema(), ())


def validate_config(config: Any) -> dict[str, Any]:
    """Valida e restituisce la configurazione. Solleva ``ValidationError``."""
    errors = iter_errors(config)
    if errors:
        raise ValidationError(errors)
    return config


def is_valid_config(config: Any) -> bool:
    return not iter_errors(config)


def validate_with_jsonschema(config: Any) -> list[str]:
    """Controllo con la libreria ``jsonschema``, se presente (solo per i test)."""
    import jsonschema  # type: ignore[import-not-found]

    validator = jsonschema.Draft202012Validator(load_schema())
    return [e.message for e in validator.iter_errors(config)]
