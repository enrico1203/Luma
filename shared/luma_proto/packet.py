"""Pacchetto radio LoRa di LUMA (contracts/lora.md).

::

    0      1      2      3      4..7        8..N-9            N-8..N-1
    vt     rete   dest   mitt   contatore   contenuto cifrato  tag CCM (8)

``vt`` = 4 bit di versione (1) e 4 bit di tipo. AES-CCM a 128 bit, tag di 8 byte.
Nonce di 13 byte: rete, mittente, destinatario, contatore (4), 5 byte a zero, vt.
Il contratto dice "6 byte di zeri", ma con 6 il nonce sarebbe di 14 byte, oltre il
massimo di AES-CCM con tag di 8 byte (13): si usano 5 zeri.
Gli 8 byte di intestazione sono dati autenticati.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from enum import IntEnum

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESCCM

from . import PROTOCOL_VERSION

__all__ = [
    "PacketType",
    "Header",
    "Packet",
    "PacketError",
    "AuthError",
    "HEADER_LEN",
    "TAG_LEN",
    "MAX_PAYLOAD",
    "MAX_PACKET",
    "ADDR_GATEWAY",
    "ADDR_BROADCAST",
    "encode_packet",
    "decode_header",
    "decode_packet",
    "make_nonce",
]

HEADER_LEN = 8
TAG_LEN = 8
MAX_PAYLOAD = 224
MAX_PACKET = HEADER_LEN + MAX_PAYLOAD + TAG_LEN  # 240, il sottopacchetto massimo del modulo
ADDR_GATEWAY = 0
ADDR_BROADCAST = 255
KEY_LEN = 16


class PacketType(IntEnum):
    TELEMETRY = 1
    EVENT = 2
    ACK = 3
    CONFIG = 4
    COMMAND = 5
    PRESENCE = 6


class PacketError(ValueError):
    """Pacchetto malformato."""


class AuthError(PacketError):
    """Autenticazione fallita: chiave sbagliata o pacchetto alterato."""


@dataclass(frozen=True)
class Header:
    version: int
    type: int
    network: int
    dst: int
    src: int
    counter: int

    @property
    def vt(self) -> int:
        return ((self.version & 0x0F) << 4) | (self.type & 0x0F)

    def pack(self) -> bytes:
        return struct.pack(">BBBBI", self.vt, self.network, self.dst, self.src, self.counter)


@dataclass(frozen=True)
class Packet:
    type: PacketType
    network: int
    dst: int
    src: int
    counter: int
    payload: bytes
    version: int = PROTOCOL_VERSION

    @property
    def header(self) -> Header:
        return Header(self.version, int(self.type), self.network, self.dst, self.src, self.counter)


def make_nonce(h: Header) -> bytes:
    return struct.pack(">BBBI", h.network, h.src, h.dst, h.counter) + bytes(5) + bytes([h.vt])


def _check_key(key: bytes) -> None:
    if len(key) != KEY_LEN:
        raise ValueError("la chiave deve essere di 16 byte")


def encode_packet(pkt: Packet, key: bytes) -> bytes:
    _check_key(key)
    for name, value in (("rete", pkt.network), ("destinatario", pkt.dst), ("mittente", pkt.src)):
        if not 0 <= value <= 255:
            raise PacketError(f"{name} fuori intervallo")
    if not 0 <= pkt.counter <= 0xFFFFFFFF:
        raise PacketError("contatore fuori intervallo")
    if len(pkt.payload) > MAX_PAYLOAD:
        raise PacketError(f"contenuto di {len(pkt.payload)} byte, massimo {MAX_PAYLOAD}")
    header = pkt.header
    raw_header = header.pack()
    sealed = AESCCM(key, tag_length=TAG_LEN).encrypt(make_nonce(header), pkt.payload, raw_header)
    return raw_header + sealed


def decode_header(data: bytes) -> Header:
    if len(data) < HEADER_LEN + TAG_LEN:
        raise PacketError("pacchetto troppo corto")
    if len(data) > MAX_PACKET:
        raise PacketError("pacchetto troppo lungo")
    vt, network, dst, src, counter = struct.unpack(">BBBBI", data[:HEADER_LEN])
    version, ptype = vt >> 4, vt & 0x0F
    if version != PROTOCOL_VERSION:
        raise PacketError(f"versione {version} non supportata")
    if ptype not in PacketType._value2member_map_:
        raise PacketError(f"tipo {ptype} sconosciuto")
    return Header(version, ptype, network, dst, src, counter)


def decode_packet(data: bytes, key: bytes) -> Packet:
    """Verifica e decifra. Solleva ``AuthError`` se il tag non torna."""
    _check_key(key)
    header = decode_header(data)
    try:
        payload = AESCCM(key, tag_length=TAG_LEN).decrypt(make_nonce(header), data[HEADER_LEN:], data[:HEADER_LEN])
    except InvalidTag as exc:
        raise AuthError("autenticazione fallita") from exc
    return Packet(
        type=PacketType(header.type),
        network=header.network,
        dst=header.dst,
        src=header.src,
        counter=header.counter,
        payload=payload,
        version=header.version,
    )
