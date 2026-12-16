"""Differenza compatta tra due configurazioni e sua applicazione.

La differenza è un dizionario piatto ``percorso -> valore`` dove ``DELETE``
indica un campo rimosso. Il campo ``rev`` non fa parte della differenza: viaggia
a parte nel pacchetto di configurazione.

Pacchetto radio di tipo configurazione (contenuto in chiaro)::

    revisione (uint32 BE) | coppie compatte (compact.encode_pairs)

La prima coppia, chiave 0, è la revisione di partenza: ``0`` significa
"configurazione completa", da applicare a un oggetto vuoto. Se il nodo ha una
revisione attiva diversa da quella di partenza risponde ``BASE_MISMATCH`` e il
ponte manda la configurazione completa.
"""

from __future__ import annotations

import copy
import struct
from typing import Any

from .compact import DELETE, CompactError, decode_pairs, delete_path, encode_pairs, flatten, set_path

__all__ = [
    "diff",
    "apply",
    "encode_config_payload",
    "decode_config_payload",
    "ConfigPayload",
    "DELETE",
]

_EXCLUDED = {"rev"}


def _flat(cfg: dict[str, Any] | None) -> dict[str, Any]:
    if not cfg:
        return {}
    return flatten({k: v for k, v in cfg.items() if k not in _EXCLUDED})


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b, strict=True))
    if type(a) is not type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
        return False
    # 2.4 e 2 sono diversi, 2 e 2.0 sono uguali ma conserviamo il tipo nuovo
    return a == b and type(a) is type(b)


def diff(old: dict[str, Any] | None, new: dict[str, Any]) -> dict[str, Any]:
    """Coppie che trasformano ``old`` in ``new`` (``rev`` escluso)."""
    fo, fn = _flat(old), _flat(new)
    out: dict[str, Any] = {}
    for path, value in fn.items():
        if path not in fo or not _same(fo[path], value):
            out[path] = copy.deepcopy(value)
    for path in fo:
        if path not in fn:
            out[path] = DELETE
    return out


def apply(old: dict[str, Any] | None, changes: dict[str, Any], rev: int | None = None) -> dict[str, Any]:
    """Applica la differenza. Le rimozioni vengono prima delle impostazioni."""
    result = copy.deepcopy({k: v for k, v in (old or {}).items() if k not in _EXCLUDED})
    for path, value in changes.items():
        if value is DELETE:
            delete_path(result, path)
    for path in sorted((p for p, v in changes.items() if v is not DELETE), key=lambda p: p.count(".")):
        set_path(result, path, copy.deepcopy(changes[path]))
    if rev is not None:
        result = {"rev": rev, **result}
    elif old and "rev" in old:
        result = {"rev": old["rev"], **result}
    return result


class ConfigPayload:
    __slots__ = ("rev", "base_rev", "changes")

    def __init__(self, rev: int, base_rev: int, changes: dict[str, Any]):
        self.rev = rev
        self.base_rev = base_rev
        self.changes = changes

    def __repr__(self) -> str:  # pragma: no cover
        return f"ConfigPayload(rev={self.rev}, base_rev={self.base_rev}, changes={self.changes!r})"

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, ConfigPayload)
            and (self.rev, self.base_rev) == (other.rev, other.base_rev)
            and self.changes.keys() == other.changes.keys()
            and all(
                (self.changes[k] is DELETE and other.changes[k] is DELETE) or self.changes[k] == other.changes[k]
                for k in self.changes
            )
        )


def encode_config_payload(rev: int, base_rev: int, changes: dict[str, Any]) -> bytes:
    if not 0 < rev <= 0xFFFFFFFF:
        raise CompactError("revisione fuori intervallo")
    return struct.pack(">I", rev) + encode_pairs(changes, base_rev=base_rev)


def decode_config_payload(buf: bytes) -> ConfigPayload:
    if len(buf) < 4:
        raise CompactError("configurazione troncata")
    (rev,) = struct.unpack(">I", buf[:4])
    pairs, base_rev = decode_pairs(buf, 4)
    return ConfigPayload(rev, base_rev or 0, pairs)
