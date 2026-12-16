import pytest
from luma_proto.packet import MAX_PAYLOAD
from luma_proto.payloads import (
    Ack,
    AckStatus,
    Command,
    CommandCode,
    Event,
    EventType,
    PayloadError,
    Presence,
    Reading,
    RxWindow,
    Telemetry,
    decode_ack,
    decode_command,
    decode_event,
    decode_presence,
    decode_telemetry,
    encode_ack,
    encode_command,
    encode_event,
    encode_presence,
    encode_telemetry,
    max_readings_per_packet,
)

FULL = {
    "temperature": -3.25,
    "humidity": 87.5,
    "pressure": 1001.3,
    "illuminance": 54321,
    "uv_index": 0.4,
    "voc_index": 250,
    "battery_mv": 3912,
}


def test_telemetry_single():
    t = Telemetry(seq=42, readings=[Reading({"temperature": 21.4, "humidity": 55.0})])
    buf = encode_telemetry(t)
    assert len(buf) == 4 + 2 + 2 + 2
    out = decode_telemetry(buf)
    assert out.seq == 42 and out.readings[0].values == {"temperature": 21.4, "humidity": 55.0}
    assert not out.ack_request and out.age_s == 0


def test_telemetry_backlog_age_ack():
    readings = [Reading(dict(FULL), 0)] + [Reading({**FULL, "temperature": -3.25 - i}, 60 * i) for i in range(1, 8)]
    t = Telemetry(seq=1000, readings=readings, age_s=7200, ack_request=True)
    out = decode_telemetry(encode_telemetry(t))
    assert out.ack_request and out.age_s == 7200
    assert len(out.readings) == 8
    assert [out.seq_of(i) for i in range(8)] == list(range(1000, 992, -1))
    assert out.readings[3].offset_s == 180
    assert out.readings[3].values["temperature"] == -6.25
    assert out.readings[0].values == FULL


def test_telemetry_clamping_and_rounding():
    t = Telemetry(seq=1, readings=[Reading({"temperature": 400.0, "uv_index": 99.0, "illuminance": 10**9})])
    out = decode_telemetry(encode_telemetry(t)).readings[0].values
    assert out["temperature"] == 327.67 and out["uv_index"] == 25.5 and out["illuminance"] == 0xFFFFFF


def test_telemetry_errors():
    with pytest.raises(PayloadError):
        encode_telemetry(Telemetry(seq=1, readings=[]))
    with pytest.raises(PayloadError):
        encode_telemetry(Telemetry(seq=1, readings=[Reading({"co2": 400})]))
    with pytest.raises(PayloadError):
        encode_telemetry(Telemetry(seq=5, readings=[Reading({"temperature": 1}), Reading({"humidity": 1}, 10)]))
    with pytest.raises(PayloadError):
        decode_telemetry(b"\x00\x00\x00\x01\x00\x01\x00")  # valore troncato
    with pytest.raises(PayloadError):
        decode_telemetry(b"\x00\x00\x00\x01\x01\x00")  # bit riservato
    good = encode_telemetry(Telemetry(seq=1, readings=[Reading({"temperature": 1})]))
    with pytest.raises(PayloadError):
        decode_telemetry(good + b"\x01")  # quantità senza letture


def test_max_readings_fit():
    sensors = list(FULL)
    n = max_readings_per_packet(sensors)
    readings = [Reading(dict(FULL), i * 60) for i in range(n)]
    buf = encode_telemetry(Telemetry(seq=500, readings=readings, age_s=10))
    assert len(buf) <= MAX_PAYLOAD
    readings.append(Reading(dict(FULL), n * 60))
    assert len(encode_telemetry(Telemetry(seq=500, readings=readings, age_s=10))) > MAX_PAYLOAD


def test_event_round_trip():
    e = Event(seq=9, type=EventType.SENSOR_ERROR, data={"sensor": "humidity", "error": "timeout"}, age_s=5)
    out = decode_event(encode_event(e))
    assert out == e
    assert EventType.from_name("extreme") is EventType.EXTREME and EventType.BOOT.wire_name == "boot"


def test_ack_round_trip():
    a = Ack(counter=77, status=AckStatus.FAILED, detail=Ack.config_detail(11, "modulo env_hat non avviato"))
    out = decode_ack(encode_ack(a))
    assert out == a
    assert out.parse_config_detail() == (11, "modulo env_hat non avviato")
    with pytest.raises(PayloadError):
        decode_ack(b"\x00\x00\x00\x01\x63")


def test_rx_window():
    seen = {10, 11, 13, 40}
    w = RxWindow.from_seen(40, seen)
    assert w.base == 9
    w2 = RxWindow.unpack(w.pack())
    assert w2.received(10) and w2.received(11) and not w2.received(12) and w2.received(40)
    assert w2.received(8) is None and w2.received(41) is None


def test_command_round_trip():
    c = Command(short_id=0xBEEF, code=CommandCode.EINK_PAGE, args={"page": "debug"})
    buf = encode_command(c)
    assert len(buf) == 3 + 3
    assert decode_command(buf) == c
    assert decode_command(encode_command(Command(1, CommandCode.WIFI_WINDOW, {"minutes": 15}))).args == {"minutes": 15}
    with pytest.raises(PayloadError):
        CommandCode.from_name("format_disk")


def test_presence_round_trip():
    p = Presence(
        seq=5,
        rev=12,
        version="0.1.3",
        uptime_s=86400,
        last_error="sensore umidità assente da 3 ore e più",
        ack_request=True,
        radio_probe=True,
        modules={"env_hat": "ok", "eink": "error", "camera": "off", "lora_gateway": "off"},
    )
    out = decode_presence(encode_presence(p))
    assert out.seq == 5 and out.rev == 12 and out.version == "0.1.3" and out.uptime_s == 86400
    assert out.ack_request and out.radio_probe
    assert out.modules == p.modules
    assert p.last_error.startswith(out.last_error) and len(out.last_error.encode()) <= 40


def test_presence_without_trailing_fields():
    p = Presence(seq=1, rev=2, version="1.2.3", uptime_s=3)
    buf = encode_presence(p)[:-2]
    out = decode_presence(buf)
    assert out.rev == 2 and not out.ack_request and out.modules["env_hat"] == "off"
