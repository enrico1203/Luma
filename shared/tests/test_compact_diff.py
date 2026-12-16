import random

import pytest
from conftest import random_config
from luma_proto import compact
from luma_proto.compact import DELETE, CompactError, decode_value, encode_value
from luma_proto.config_diff import apply, decode_config_payload, diff, encode_config_payload
from luma_proto.packet import MAX_PAYLOAD
from luma_proto.schema import iter_errors


@pytest.mark.parametrize(
    "value",
    [
        0,
        1,
        -1,
        63,
        -64,
        2**31,
        -(2**40),
        True,
        False,
        None,
        0.3,
        62.5,
        -9.999,
        1e-7,
        123456.789123,
        "",
        "temperature",
        "Giardino",
        "è un nodo",
        [],
        ["temperature", "humidity"],
        [[0.1, 0.2, 0.3, 0.4]],
        {},
    ],
)
def test_value_round_trip(value):
    buf = encode_value(value)
    out, pos = decode_value(buf, 0)
    assert pos == len(buf)
    assert out == value and type(out) is type(value) or (isinstance(value, tuple) and out == list(value))


def test_word_is_one_byte():
    assert len(encode_value("temperature")) == 2


def test_delete_round_trip():
    out, _ = decode_value(encode_value(DELETE), 0)
    assert out is DELETE


@pytest.mark.parametrize("buf", [b"\x03", b"\x05\x05ab", b"\x06\xff", b"\x63", b"\x07\x05\x01", b"\x0a\x00"])
def test_truncated_or_unknown(buf):
    with pytest.raises(CompactError):
        decode_value(buf, 0)


def test_tables_have_no_duplicates():
    keys = [k for k in compact.KEYS if k is not None]
    assert len(keys) == len(set(keys))
    assert len(compact.WORDS) == len(set(compact.WORDS))
    assert len(compact.KEYS) < 255 and len(compact.WORDS) <= 256


def test_flatten_unflatten(base_config):
    flat = compact.flatten(base_config)
    assert flat["modules.eink.page"] == "debug"
    assert compact.unflatten(flat) == base_config


def test_diff_sensor_change(base_config):
    new = {**base_config, "rev": 13}
    new["modules"] = {
        **base_config["modules"],
        "env_hat": {**base_config["modules"]["env_hat"], "sensors": ["temperature", "uv_index"]},
    }
    d = diff(base_config, new)
    assert d == {"modules.env_hat.sensors": ["temperature", "uv_index"]}
    payload = encode_config_payload(13, 12, d)
    assert len(payload) < 20
    decoded = decode_config_payload(payload)
    assert decoded.rev == 13 and decoded.base_rev == 12
    assert apply(base_config, decoded.changes, rev=decoded.rev) == new


def test_diff_removal_and_empty_objects(base_config):
    new = dict(base_config, rev=13)
    new["modules"] = {"camera": {}}
    new.pop("radio")
    d = diff(base_config, new)
    assert d["radio.channel"] is DELETE
    assert d["modules.camera"] == {}
    assert apply(base_config, d, rev=13) == new
    back = diff(new, base_config)
    assert apply(new, back, rev=12) == base_config


def test_full_config_from_empty_fits_in_packet(base_config):
    payload = encode_config_payload(12, 0, diff(None, base_config))
    assert len(payload) <= MAX_PAYLOAD
    p = decode_config_payload(payload)
    assert p.base_rev == 0
    assert apply({}, p.changes, rev=p.rev) == base_config


def test_random_configs_property():
    rng = random.Random(1234)
    for i in range(500):
        old = random_config(rng, rev=i + 1)
        new = random_config(rng, rev=i + 2)
        assert iter_errors(old) == [] and iter_errors(new) == [], (old, new)
        d = diff(old, new)
        decoded = decode_config_payload(encode_config_payload(new["rev"], old["rev"], d))
        assert decoded.base_rev == old["rev"]
        result = apply(old, decoded.changes, rev=decoded.rev)
        assert result == new, (old, new, d)
        assert diff(new, result) == {}


def test_unknown_key_uses_literal():
    buf = compact.encode_pairs({"modules.future.flag": True})
    assert buf[0] == compact.LITERAL_KEY
    pairs, base = compact.decode_pairs(buf)
    assert pairs == {"modules.future.flag": True} and base is None
