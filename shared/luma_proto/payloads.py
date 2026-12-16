"""Contenuto in chiaro dei pacchetti radio.

Tutti gli interi sono big endian.

Telemetria (tipo 1)::

    seq (4) | mappa (2) | [età (3)] | valori della lettura più recente
            | [quantità (1) | per ognuna: scarto in secondi (2) + valori]

- Mappa: bit 0..6 sensori presenti (``SENSOR_FIELDS``), bit 14 conferma
  richiesta, bit 15 età presente. I bit 7..13 sono riservati e devono essere 0.
- Età: secondi trascorsi tra la lettura più recente e la trasmissione (uint24).
  Serve quando il nodo recupera letture rimaste in memoria.
- Le letture arretrate hanno gli stessi sensori della più recente e ``seq``
  consecutivi all'indietro: la k-esima ha ``seq - k``.

Evento (tipo 2)::

    seq (4) | tipo (1) | età (3) | dati in coppie compatte

Conferma (tipo 3)::

    contatore confermato (4) | esito (1) | dettaglio (facoltativo)

Il dettaglio dipende da cosa si conferma: per telemetria, eventi e presenza è
la finestra di ricezione (``RxWindow``), per una configurazione la revisione
attiva (4) seguita dal messaggio d'errore in UTF-8, per un comando il messaggio
in UTF-8.

Comando (tipo 5)::

    identificativo breve (2) | codice (1) | argomenti in coppie compatte

Presenza (tipo 6)::

    seq (4) | revisione attiva (4) | versione (3) | accensione in secondi (4)
            | lunghezza errore (1) | errore UTF-8 | [flag (1) | moduli (1)]

Moduli: 2 bit ciascuno in ordine env_hat, eink, camera, lora_gateway
(0 spento, 1 attivo, 2 errore).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

from .compact import CompactError, decode_pairs, encode_pairs, flatten, unflatten

__all__ = [
    "SensorField",
    "SENSOR_FIELDS",
    "SENSOR_BY_NAME",
    "MAP_ACK_REQUEST",
    "MAP_AGE",
    "PayloadError",
    "Reading",
    "Telemetry",
    "Event",
    "EventType",
    "Ack",
    "AckStatus",
    "RxWindow",
    "Command",
    "CommandCode",
    "Presence",
    "MODULE_ORDER",
    "encode_telemetry",
    "decode_telemetry",
    "encode_event",
    "decode_event",
    "encode_ack",
    "decode_ack",
    "encode_command",
    "decode_command",
    "encode_presence",
    "decode_presence",
    "reading_size",
    "max_readings_per_packet",
]


class PayloadError(ValueError):
    pass


@dataclass(frozen=True)
class SensorField:
    bit: int
    name: str
    fmt: str  # struct, senza ordine
    scale: float  # valore codificato = round(valore * scale)
    lo: int
    hi: int
    integer: bool = False

    @property
    def size(self) -> int:
        return 3 if self.fmt == "u24" else struct.calcsize(">" + self.fmt)

    def encode(self, value: float) -> bytes:
        raw = int(round(float(value) * self.scale))
        raw = max(self.lo, min(self.hi, raw))
        if self.fmt == "u24":
            return raw.to_bytes(3, "big")
        return struct.pack(">" + self.fmt, raw)

    def decode(self, buf: bytes, pos: int) -> tuple[float | int, int]:
        if pos + self.size > len(buf):
            raise PayloadError(f"valore di {self.name} troncato")
        if self.fmt == "u24":
            raw = int.from_bytes(buf[pos : pos + 3], "big")
        else:
            (raw,) = struct.unpack(">" + self.fmt, buf[pos : pos + self.size])
        value = raw / self.scale
        return (int(round(value)) if self.integer else round(value, 4)), pos + self.size


SENSOR_FIELDS: tuple[SensorField, ...] = (
    SensorField(0, "temperature", "h", 100, -32768, 32767),
    SensorField(1, "humidity", "H", 100, 0, 65535),
    SensorField(2, "pressure", "H", 10, 0, 65535),
    SensorField(3, "illuminance", "u24", 1, 0, 0xFFFFFF, integer=True),
    SensorField(4, "uv_index", "B", 10, 0, 255),
    SensorField(5, "voc_index", "H", 1, 0, 65535, integer=True),
    SensorField(6, "battery_mv", "H", 1, 0, 65535, integer=True),
)
SENSOR_BY_NAME = {f.name: f for f in SENSOR_FIELDS}
MAP_ACK_REQUEST = 1 << 14
MAP_AGE = 1 << 15
_SENSOR_MASK = 0x7F
_RESERVED_MASK = 0x3F80
MAX_U24 = 0xFFFFFF


@dataclass
class Reading:
    values: dict[str, float | int]
    offset_s: int = 0  # secondi prima della lettura più recente


@dataclass
class Telemetry:
    seq: int
    readings: list[Reading]  # la prima è la più recente
    age_s: int = 0
    ack_request: bool = False

    def seq_of(self, index: int) -> int:
        return self.seq - index


def _sensor_map(values: dict[str, Any]) -> tuple[int, list[SensorField]]:
    unknown = set(values) - SENSOR_BY_NAME.keys()
    if unknown:
        raise PayloadError(f"sensori sconosciuti: {sorted(unknown)}")
    fields = [f for f in SENSOR_FIELDS if f.name in values]
    m = 0
    for f in fields:
        m |= 1 << f.bit
    return m, fields


def reading_size(sensors: set[str] | list[str] | tuple[str, ...]) -> int:
    return sum(SENSOR_BY_NAME[s].size for s in sensors)


def max_readings_per_packet(sensors, max_payload: int = 224) -> int:
    """Quante letture con questi sensori stanno in un pacchetto (con età)."""
    per = reading_size(sensors)
    fixed = 4 + 2 + 3 + per  # seq, mappa, età, più recente
    if fixed > max_payload:
        return 0
    extra = (max_payload - fixed - 1) // (2 + per) if max_payload - fixed >= 1 + 2 + per else 0
    return 1 + min(extra, 255)


def encode_telemetry(t: Telemetry) -> bytes:
    if not t.readings:
        raise PayloadError("telemetria senza letture")
    if not 0 <= t.seq <= 0xFFFFFFFF or t.seq - (len(t.readings) - 1) < 0:
        raise PayloadError("seq fuori intervallo")
    m, fields = _sensor_map(t.readings[0].values)
    flags = m
    if t.ack_request:
        flags |= MAP_ACK_REQUEST
    age = max(0, int(round(t.age_s)))
    if age:
        flags |= MAP_AGE
    out = bytearray(struct.pack(">IH", t.seq, flags))
    if age:
        out += min(age, MAX_U24).to_bytes(3, "big")
    for f in fields:
        out += f.encode(t.readings[0].values[f.name])
    extras = t.readings[1:]
    if extras:
        if len(extras) > 255:
            raise PayloadError("troppe letture arretrate")
        out.append(len(extras))
        for r in extras:
            if set(r.values) != set(t.readings[0].values):
                raise PayloadError("le letture arretrate devono avere gli stessi sensori")
            if not 0 <= r.offset_s <= 0xFFFF:
                raise PayloadError("scarto fuori intervallo")
            out += struct.pack(">H", int(r.offset_s))
            for f in fields:
                out += f.encode(r.values[f.name])
    return bytes(out)


def decode_telemetry(buf: bytes) -> Telemetry:
    if len(buf) < 6:
        raise PayloadError("telemetria troncata")
    seq, flags = struct.unpack(">IH", buf[:6])
    if flags & _RESERVED_MASK:
        raise PayloadError("bit riservati nella mappa")
    pos = 6
    age = 0
    if flags & MAP_AGE:
        if len(buf) < pos + 3:
            raise PayloadError("età troncata")
        age = int.from_bytes(buf[pos : pos + 3], "big")
        pos += 3
    fields = [f for f in SENSOR_FIELDS if flags & (1 << f.bit)]

    def read_values(p: int) -> tuple[dict[str, float | int], int]:
        vals: dict[str, float | int] = {}
        for f in fields:
            vals[f.name], p = f.decode(buf, p)
        return vals, p

    latest, pos = read_values(pos)
    readings = [Reading(latest, 0)]
    if pos < len(buf):
        count = buf[pos]
        pos += 1
        if count > seq:
            raise PayloadError("seq delle letture arretrate negativo")
        for _ in range(count):
            if pos + 2 > len(buf):
                raise PayloadError("scarto troncato")
            (offset,) = struct.unpack(">H", buf[pos : pos + 2])
            pos += 2
            vals, pos = read_values(pos)
            readings.append(Reading(vals, offset))
    if pos != len(buf):
        raise PayloadError("byte in eccesso nella telemetria")
    return Telemetry(seq=seq, readings=readings, age_s=age, ack_request=bool(flags & MAP_ACK_REQUEST))


# --- eventi -----------------------------------------------------------------


class EventType(IntEnum):
    MOTION = 1
    SENSOR_ERROR = 2
    EXTREME = 3
    BOOT = 4

    @property
    def wire_name(self) -> str:
        return self.name.lower()

    @classmethod
    def from_name(cls, name: str) -> "EventType":
        return cls[name.upper()]


@dataclass
class Event:
    seq: int
    type: EventType
    data: dict[str, Any] = field(default_factory=dict)
    age_s: int = 0


def encode_event(e: Event) -> bytes:
    age = min(max(0, int(round(e.age_s))), MAX_U24)
    return struct.pack(">IB", e.seq, int(e.type)) + age.to_bytes(3, "big") + encode_pairs(flatten(e.data))


def decode_event(buf: bytes) -> Event:
    if len(buf) < 8:
        raise PayloadError("evento troncato")
    seq, etype = struct.unpack(">IB", buf[:5])
    try:
        et = EventType(etype)
    except ValueError as exc:
        raise PayloadError(f"tipo di evento {etype} sconosciuto") from exc
    age = int.from_bytes(buf[5:8], "big")
    try:
        pairs, _ = decode_pairs(buf, 8)
    except CompactError as exc:
        raise PayloadError(str(exc)) from exc
    return Event(seq=seq, type=et, data=unflatten(pairs), age_s=age)


# --- conferme ---------------------------------------------------------------


class AckStatus(IntEnum):
    OK = 0
    FAILED = 1
    REJECTED = 2
    BASE_MISMATCH = 3
    UNSUPPORTED = 4
    DUPLICATE = 5  # già ricevuto ed eseguito: vale come OK


@dataclass
class Ack:
    counter: int
    status: AckStatus = AckStatus.OK
    detail: bytes = b""

    # dettagli tipizzati
    @staticmethod
    def config_detail(active_rev: int, error: str = "") -> bytes:
        return struct.pack(">I", active_rev) + error.encode("utf-8")[:120]

    def parse_config_detail(self) -> tuple[int, str]:
        if len(self.detail) < 4:
            return 0, self.detail.decode("utf-8", "replace")
        (rev,) = struct.unpack(">I", self.detail[:4])
        return rev, self.detail[4:].decode("utf-8", "replace")

    @staticmethod
    def text_detail(text: str) -> bytes:
        return text.encode("utf-8")[:120]

    def parse_text_detail(self) -> str:
        return self.detail.decode("utf-8", "replace")


def encode_ack(a: Ack) -> bytes:
    return struct.pack(">IB", a.counter, int(a.status)) + a.detail


def decode_ack(buf: bytes) -> Ack:
    if len(buf) < 5:
        raise PayloadError("conferma troncata")
    counter, status = struct.unpack(">IB", buf[:5])
    try:
        st = AckStatus(status)
    except ValueError as exc:
        raise PayloadError(f"esito {status} sconosciuto") from exc
    return Ack(counter=counter, status=st, detail=bytes(buf[5:]))


@dataclass
class RxWindow:
    """Quali ``seq`` il ponte ha ricevuto: bit i = ``base + i`` ricevuto (32 bit)."""

    base: int
    bitmap: int

    SIZE = 32

    def pack(self) -> bytes:
        return struct.pack(">II", self.base, self.bitmap & 0xFFFFFFFF)

    @classmethod
    def unpack(cls, buf: bytes) -> "RxWindow":
        if len(buf) < 8:
            raise PayloadError("finestra di ricezione troncata")
        base, bitmap = struct.unpack(">II", buf[:8])
        return cls(base, bitmap)

    @classmethod
    def from_seen(cls, last_seq: int, seen) -> "RxWindow":
        base = max(0, last_seq - cls.SIZE + 1)
        bitmap = 0
        for i in range(cls.SIZE):
            if base + i in seen:
                bitmap |= 1 << i
        return cls(base, bitmap)

    def received(self, seq: int) -> bool | None:
        """True/False se ``seq`` è nella finestra, None se è fuori."""
        if self.base <= seq < self.base + self.SIZE:
            return bool(self.bitmap >> (seq - self.base) & 1)
        return None


# --- comandi ----------------------------------------------------------------


class CommandCode(IntEnum):
    EINK_PAGE = 1
    EINK_REFRESH = 2
    REBOOT = 3
    WIFI_WINDOW = 4
    READ_NOW = 5
    CAMERA_SNAPSHOT = 6

    @property
    def wire_name(self) -> str:
        return self.name.lower()

    @classmethod
    def from_name(cls, name: str) -> "CommandCode":
        try:
            return cls[name.upper()]
        except KeyError as exc:
            raise PayloadError(f"comando {name!r} sconosciuto") from exc


@dataclass
class Command:
    short_id: int
    code: CommandCode
    args: dict[str, Any] = field(default_factory=dict)


def encode_command(c: Command) -> bytes:
    if not 0 <= c.short_id <= 0xFFFF:
        raise PayloadError("identificativo breve fuori intervallo")
    return struct.pack(">HB", c.short_id, int(c.code)) + encode_pairs(flatten(c.args))


def decode_command(buf: bytes) -> Command:
    if len(buf) < 3:
        raise PayloadError("comando troncato")
    sid, code = struct.unpack(">HB", buf[:3])
    try:
        cc = CommandCode(code)
    except ValueError as exc:
        raise PayloadError(f"codice di comando {code} sconosciuto") from exc
    try:
        pairs, _ = decode_pairs(buf, 3)
    except CompactError as exc:
        raise PayloadError(str(exc)) from exc
    return Command(short_id=sid, code=cc, args=unflatten(pairs))


# --- presenza ---------------------------------------------------------------

MODULE_ORDER = ("env_hat", "eink", "camera", "lora_gateway")
_MODULE_CODES = {"off": 0, "ok": 1, "error": 2}
_MODULE_NAMES = {v: k for k, v in _MODULE_CODES.items()}
PRESENCE_ACK_REQUEST = 0x01
PRESENCE_RADIO_PROBE = 0x02


@dataclass
class Presence:
    seq: int
    rev: int
    version: str
    uptime_s: int
    last_error: str = ""
    ack_request: bool = False
    radio_probe: bool = False
    modules: dict[str, str] = field(default_factory=dict)


def _pack_version(v: str) -> bytes:
    parts = [int(p) if p.isdigit() else 0 for p in (v.split(".") + ["0", "0", "0"])[:3]]
    return bytes(max(0, min(255, p)) for p in parts)


def encode_presence(p: Presence) -> bytes:
    err = p.last_error.encode("utf-8")[:40]
    # non tagliare a metà un carattere UTF-8
    err = err.decode("utf-8", "ignore").encode("utf-8")
    flags = (PRESENCE_ACK_REQUEST if p.ack_request else 0) | (PRESENCE_RADIO_PROBE if p.radio_probe else 0)
    mods = 0
    for i, name in enumerate(MODULE_ORDER):
        mods |= _MODULE_CODES.get(p.modules.get(name, "off"), 0) << (2 * i)
    return (
        struct.pack(">II", p.seq, p.rev)
        + _pack_version(p.version)
        + struct.pack(">IB", max(0, min(0xFFFFFFFF, int(p.uptime_s))), len(err))
        + err
        + bytes([flags, mods])
    )


def decode_presence(buf: bytes) -> Presence:
    if len(buf) < 16:
        raise PayloadError("presenza troncata")
    seq, rev = struct.unpack(">II", buf[:8])
    version = ".".join(str(b) for b in buf[8:11])
    uptime, n = struct.unpack(">IB", buf[11:16])
    if 16 + n > len(buf):
        raise PayloadError("errore troncato")
    err = buf[16 : 16 + n].decode("utf-8", "replace")
    pos = 16 + n
    flags = buf[pos] if pos < len(buf) else 0
    mods_raw = buf[pos + 1] if pos + 1 < len(buf) else 0
    modules = {name: _MODULE_NAMES.get((mods_raw >> (2 * i)) & 3, "off") for i, name in enumerate(MODULE_ORDER)}
    return Presence(
        seq=seq,
        rev=rev,
        version=version,
        uptime_s=uptime,
        last_error=err,
        ack_request=bool(flags & PRESENCE_ACK_REQUEST),
        radio_probe=bool(flags & PRESENCE_RADIO_PROBE),
        modules=modules,
    )
