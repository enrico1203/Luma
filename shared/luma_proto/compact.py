"""Coppie chiave-valore compatte per la radio.

Formato di una coppia: ``chiave`` (1 byte) seguita da ``tipo`` (1 byte) e dal valore.

- La chiave è l'indice in ``KEYS``. ``0xFF`` significa chiave letterale: segue
  una stringa (lunghezza varint + UTF-8). La chiave ``0`` è riservata alla
  revisione di partenza di una differenza (vedi ``config_diff``).
- I tipi sono in ``Tag``. Le stringhe frequenti (nomi dei sensori, pagine, ...)
  usano ``WORD``: un solo byte, l'indice in ``WORDS``.

Le tabelle ``KEYS`` e ``WORDS`` si possono solo allungare: cambiare un indice
esistente rompe la compatibilità con i nodi già installati.
"""

from __future__ import annotations

import math
import struct
from enum import IntEnum
from typing import Any

__all__ = [
    "KEYS",
    "WORDS",
    "Tag",
    "DELETE",
    "CompactError",
    "encode_varint",
    "decode_varint",
    "encode_value",
    "decode_value",
    "encode_pairs",
    "decode_pairs",
    "flatten",
    "unflatten",
]


class CompactError(ValueError):
    pass


class _Delete:
    _inst: _Delete | None = None

    def __new__(cls):
        if cls._inst is None:
            cls._inst = super().__new__(cls)
        return cls._inst

    def __repr__(self) -> str:  # pragma: no cover
        return "DELETE"

    def __reduce__(self):  # pragma: no cover
        return (_Delete, ())


DELETE: Any = _Delete()
"""Segnaposto: il campo va rimosso."""

BASE_REV_KEY = 0
LITERAL_KEY = 0xFF

KEYS: tuple[str | None, ...] = (
    None,  # 0: revisione di partenza
    "name",
    "uplink.type",
    "uplink.gateway",
    "radio.channel",
    "radio.power_dbm",
    "radio.air_rate_kbps",
    "radio.network",
    "modules.env_hat.enabled",
    "modules.env_hat.sensors",
    "modules.env_hat.interval_s",  # 10
    "modules.env_hat.temperature_offset_c",
    "modules.eink.enabled",
    "modules.eink.page",
    "modules.eink.refresh_s",
    "modules.camera.enabled",
    "modules.camera.resolution",
    "modules.camera.motion",
    "modules.camera.motion_sensitivity",
    "modules.camera.ignore_zones",
    "modules.camera.pre_roll_s",  # 20
    "modules.lora_gateway.enabled",
    "radio",
    "modules",
    "modules.env_hat",
    "modules.eink",
    "modules.camera",
    "modules.lora_gateway",
    "uplink",
    # argomenti di comandi ed eventi
    "page",
    "minutes",  # 30
    "sensor",
    "error",
    "value",
    "threshold",
    "reason",
    "detail",
    "modules.camera.record_motion",
    "seconds",
)
_KEY_INDEX = {k: i for i, k in enumerate(KEYS) if k is not None}

WORDS: tuple[str, ...] = (
    "temperature",
    "humidity",
    "pressure",
    "illuminance",
    "uv_index",
    "voc_index",
    "normal",
    "debug",
    "pairing",
    "error",
    "mqtt",  # 10
    "lora",
    "480p",
    "720p",
    "battery_mv",
    "boot",
    "motion",
    "sensor_error",
    "extreme",
    "low",
    "high",  # 20
    "disconnected",
    "timeout",
    "status",
)
_WORD_INDEX = {w: i for i, w in enumerate(WORDS)}


class Tag(IntEnum):
    DELETE = 0
    FALSE = 1
    TRUE = 2
    INT = 3  # zigzag varint
    DEC = 4  # zigzag varint di round(v * 1000)
    STR = 5  # varint lunghezza + UTF-8
    WORD = 6  # indice in WORDS
    LIST = 7  # varint quantità + valori
    EMPTY = 8  # oggetto vuoto {}
    NULL = 9
    F64 = 10  # double big endian, per i numeri che DEC non rappresenta


def encode_varint(n: int) -> bytes:
    if n < 0:
        raise CompactError("varint negativo")
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def decode_varint(buf: bytes, pos: int) -> tuple[int, int]:
    shift = 0
    result = 0
    while True:
        if pos >= len(buf):
            raise CompactError("varint troncato")
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, pos
        shift += 7
        if shift > 63:
            raise CompactError("varint troppo lungo")


def _zigzag(n: int) -> int:
    return (n << 1) if n >= 0 else ((-n << 1) - 1)


def _unzigzag(n: int) -> int:
    return (n >> 1) if not n & 1 else -((n + 1) >> 1)


def _encode_str(s: str) -> bytes:
    raw = s.encode("utf-8")
    return encode_varint(len(raw)) + raw


def _decode_str(buf: bytes, pos: int) -> tuple[str, int]:
    n, pos = decode_varint(buf, pos)
    if pos + n > len(buf):
        raise CompactError("stringa troncata")
    try:
        return buf[pos : pos + n].decode("utf-8"), pos + n
    except UnicodeDecodeError as exc:
        raise CompactError("stringa non UTF-8") from exc


def encode_value(value: Any) -> bytes:
    if value is DELETE:
        return bytes([Tag.DELETE])
    if value is None:
        return bytes([Tag.NULL])
    if value is True:
        return bytes([Tag.TRUE])
    if value is False:
        return bytes([Tag.FALSE])
    if isinstance(value, int):
        return bytes([Tag.INT]) + encode_varint(_zigzag(value))
    if isinstance(value, float):
        if not math.isfinite(value):
            raise CompactError("numero non finito")
        scaled = round(value * 1000)
        if scaled / 1000 == value:
            return bytes([Tag.DEC]) + encode_varint(_zigzag(scaled))
        return bytes([Tag.F64]) + struct.pack(">d", value)
    if isinstance(value, str):
        if value in _WORD_INDEX:
            return bytes([Tag.WORD, _WORD_INDEX[value]])
        return bytes([Tag.STR]) + _encode_str(value)
    if isinstance(value, (list, tuple)):
        out = bytearray([Tag.LIST])
        out += encode_varint(len(value))
        for item in value:
            out += encode_value(item)
        return bytes(out)
    if isinstance(value, dict):
        if not value:
            return bytes([Tag.EMPTY])
        raise CompactError("gli oggetti non vuoti vanno appiattiti in coppie")
    raise CompactError(f"tipo non supportato: {type(value).__name__}")


def decode_value(buf: bytes, pos: int) -> tuple[Any, int]:
    if pos >= len(buf):
        raise CompactError("valore troncato")
    tag = buf[pos]
    pos += 1
    match tag:
        case Tag.DELETE:
            return DELETE, pos
        case Tag.NULL:
            return None, pos
        case Tag.TRUE:
            return True, pos
        case Tag.FALSE:
            return False, pos
        case Tag.INT:
            n, pos = decode_varint(buf, pos)
            return _unzigzag(n), pos
        case Tag.DEC:
            n, pos = decode_varint(buf, pos)
            return _unzigzag(n) / 1000, pos
        case Tag.F64:
            if pos + 8 > len(buf):
                raise CompactError("numero troncato")
            return struct.unpack(">d", buf[pos : pos + 8])[0], pos + 8
        case Tag.STR:
            return _decode_str(buf, pos)
        case Tag.WORD:
            if pos >= len(buf):
                raise CompactError("parola troncata")
            idx = buf[pos]
            if idx >= len(WORDS):
                raise CompactError(f"parola sconosciuta {idx}")
            return WORDS[idx], pos + 1
        case Tag.LIST:
            n, pos = decode_varint(buf, pos)
            if n > len(buf):
                raise CompactError("lista troppo lunga")
            items = []
            for _ in range(n):
                item, pos = decode_value(buf, pos)
                items.append(item)
            return items, pos
        case Tag.EMPTY:
            return {}, pos
    raise CompactError(f"tipo sconosciuto {tag}")


def encode_key(path: str) -> bytes:
    idx = _KEY_INDEX.get(path)
    if idx is not None:
        return bytes([idx])
    return bytes([LITERAL_KEY]) + _encode_str(path)


def decode_key(buf: bytes, pos: int) -> tuple[str | int, int]:
    if pos >= len(buf):
        raise CompactError("chiave troncata")
    idx = buf[pos]
    pos += 1
    if idx == LITERAL_KEY:
        return _decode_str(buf, pos)
    if idx == BASE_REV_KEY:
        return BASE_REV_KEY, pos
    if idx >= len(KEYS):
        raise CompactError(f"chiave sconosciuta {idx}")
    return KEYS[idx], pos  # type: ignore[return-value]


def encode_pairs(pairs: dict[str, Any], base_rev: int | None = None) -> bytes:
    """Codifica un dizionario piatto ``percorso -> valore``."""
    out = bytearray()
    if base_rev is not None:
        out += bytes([BASE_REV_KEY]) + encode_value(int(base_rev))
    for path in sorted(pairs):
        out += encode_key(path) + encode_value(pairs[path])
    return bytes(out)


def decode_pairs(buf: bytes, pos: int = 0) -> tuple[dict[str, Any], int | None]:
    """Decodifica le coppie fino alla fine del buffer. Restituisce (coppie, base_rev)."""
    pairs: dict[str, Any] = {}
    base_rev: int | None = None
    while pos < len(buf):
        key, pos = decode_key(buf, pos)
        value, pos = decode_value(buf, pos)
        if key == BASE_REV_KEY:
            if not isinstance(value, int) or isinstance(value, bool):
                raise CompactError("revisione di partenza non intera")
            base_rev = value
        else:
            pairs[key] = value  # type: ignore[index]
    return pairs, base_rev


def flatten(obj: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    """Appiattisce un oggetto annidato in ``percorso.con.punti -> foglia``.

    Le liste sono foglie. Un oggetto vuoto è una foglia ``{}``.
    """
    out: dict[str, Any] = {}
    for key, value in obj.items():
        if "." in key:
            raise CompactError(f"chiave con punto non supportata: {key!r}")
        path = f"{prefix}{key}"
        if isinstance(value, dict) and value:
            out.update(flatten(value, path + "."))
        elif isinstance(value, dict):
            out[path] = {}
        else:
            out[path] = value
    return out


def unflatten(pairs: dict[str, Any]) -> dict[str, Any]:
    root: dict[str, Any] = {}
    for path in sorted(pairs, key=lambda p: p.count(".")):
        set_path(root, path, pairs[path])
    return root


def set_path(root: dict[str, Any], path: str, value: Any) -> None:
    parts = path.split(".")
    node = root
    for part in parts[:-1]:
        nxt = node.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            node[part] = nxt
        node = nxt
    node[parts[-1]] = {} if isinstance(value, dict) else value


def delete_path(root: dict[str, Any], path: str) -> None:
    parts = path.split(".")
    chain = [root]
    node = root
    for part in parts[:-1]:
        nxt = node.get(part)
        if not isinstance(nxt, dict):
            return
        chain.append(nxt)
        node = nxt
    node.pop(parts[-1], None)
    # toglie gli oggetti rimasti vuoti, risalendo
    for i in range(len(parts) - 1, 0, -1):
        if not chain[i]:
            chain[i - 1].pop(parts[i - 1], None)
        else:
            break
