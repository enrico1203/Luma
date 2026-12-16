import os

import pytest
from luma_proto.packet import (
    HEADER_LEN,
    MAX_PAYLOAD,
    TAG_LEN,
    AuthError,
    Header,
    Packet,
    PacketError,
    PacketType,
    decode_header,
    decode_packet,
    encode_packet,
    make_nonce,
)
from luma_proto.payloads import Reading, Telemetry, encode_telemetry

KEY = bytes(range(16))


def make(payload=b"ciao", counter=7, ptype=PacketType.TELEMETRY):
    return Packet(type=ptype, network=1, dst=0, src=2, counter=counter, payload=payload)


def test_round_trip():
    pkt = make()
    data = encode_packet(pkt, KEY)
    assert len(data) == HEADER_LEN + 4 + TAG_LEN
    assert data[0] == 0x11 and data[1] == 1 and data[2] == 0 and data[3] == 2
    assert data[4:8] == (7).to_bytes(4, "big")
    assert decode_packet(data, KEY) == pkt


def test_nonce_layout():
    h = Header(1, 4, 9, 2, 0, 0x01020304)
    n = make_nonce(h)
    assert len(n) == 13
    assert n == bytes([9, 0, 2, 1, 2, 3, 4, 0, 0, 0, 0, 0, 0x14])


def test_payload_is_encrypted():
    data = encode_packet(make(b"A" * 32), KEY)
    assert b"A" * 8 not in data


def test_every_byte_tamper_detected():
    data = encode_packet(make(b"temperatura 21.4"), KEY)
    for i in range(len(data)):
        for bit in (0x01, 0x80):
            bad = bytearray(data)
            bad[i] ^= bit
            with pytest.raises(PacketError):
                decode_packet(bytes(bad), KEY)


def test_header_tamper_is_auth_error():
    data = bytearray(encode_packet(make(), KEY))
    data[3] = 5  # mittente diverso
    with pytest.raises(AuthError):
        decode_packet(bytes(data), KEY)


def test_wrong_key():
    data = encode_packet(make(), KEY)
    with pytest.raises(AuthError):
        decode_packet(data, os.urandom(16))


def test_limits():
    encode_packet(make(b"x" * MAX_PAYLOAD), KEY)
    with pytest.raises(PacketError):
        encode_packet(make(b"x" * (MAX_PAYLOAD + 1)), KEY)
    with pytest.raises(PacketError):
        decode_header(b"\x11" * 10)
    with pytest.raises(PacketError):
        decode_header(bytes([0x21]) + bytes(20))  # versione 2
    with pytest.raises(PacketError):
        decode_header(bytes([0x1F]) + bytes(20))  # tipo 15
    with pytest.raises(ValueError):
        encode_packet(make(), b"corta")


def test_full_reading_size():
    """Una lettura completa (6 sensori dell'HAT) sta in 34 byte: 8 + 4 seq + 2 mappa + 12 + 8."""
    t = Telemetry(
        seq=1,
        readings=[
            Reading(
                {
                    "temperature": 21.4,
                    "humidity": 55.1,
                    "pressure": 1013.2,
                    "illuminance": 1200,
                    "uv_index": 2.3,
                    "voc_index": 101,
                }
            )
        ],
    )
    data = encode_packet(make(encode_telemetry(t)), KEY)
    assert len(data) == 34
