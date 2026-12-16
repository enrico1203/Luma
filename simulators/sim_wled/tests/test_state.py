import json

import pytest

from sim_wled.state import WledState, load_effects


@pytest.fixture
def st() -> WledState:
    return WledState(effects=load_effects())


def test_effects_have_unique_ids_and_known_entries():
    effects = load_effects()
    ids = [e["id"] for e in effects]
    assert len(ids) == len(set(ids))
    names = {e["id"]: e["name"] for e in effects}
    assert names[0] == "Solid"
    assert names[2] == "Breathe"
    assert names[67] == "Colorwaves"


def test_on_off_toggle(st):
    assert st.apply_json({"on": True})
    assert st.on
    st.apply_json({"on": "t"})
    assert not st.on
    assert not st.apply_json({"on": False})


def test_brightness_zero_turns_off_and_keeps_last_value(st):
    st.apply_json({"on": True, "bri": 178})
    st.apply_json({"bri": 0})
    assert not st.on
    assert st.bri == 178
    assert st.mqtt_outputs()["g"] == "0"


def test_segment_color_and_effect(st):
    st.apply_json({"on": True, "seg": [{"col": [[255, 122, 0]], "fx": 67, "sx": 200}]})
    out = st.mqtt_outputs()
    assert out["c"] == "#FF7A00"
    assert "<fx>67</fx>" in out["v"]
    assert "<sx>200</sx>" in out["v"]


def test_unknown_effect_is_ignored(st):
    st.apply_json({"seg": [{"fx": 9}]})
    st.apply_json({"seg": [{"fx": 999}]})
    assert st.seg[0].fx == 9


def test_segment_as_object_and_hex_color(st):
    st.apply_json({"seg": {"col": ["00FF80"]}})
    assert st.color_hex() == "#00FF80"


def test_http_api_payload(st):
    st.apply_api_payload("T=1&A=64&R=10&G=20&B=30&FX=2")
    assert st.on and st.bri == 64
    assert st.color_hex() == "#0A141E"
    assert st.seg[0].fx == 2


def test_json_api_payload_rejects_non_object(st):
    with pytest.raises(ValueError):
        st.apply_api_payload("[1,2]")


def test_topic_commands(st):
    st.apply_topic_command("ON")
    assert st.on
    st.apply_topic_command("120")
    assert st.bri == 120 and st.on
    st.apply_topic_command("0")
    assert not st.on
    st.apply_topic_command("T")
    assert st.on
    with pytest.raises(ValueError):
        st.apply_topic_command("BOH")


def test_color_command(st):
    st.apply_color_command("#112233")
    assert st.seg[0].col[0] == [0x11, 0x22, 0x33]
    with pytest.raises(ValueError):
        st.apply_color_command("rosso")


def test_xml_shape(st):
    st.apply_json({"on": True, "bri": 200, "seg": [{"col": [[1, 2, 3]]}]})
    xml = st.xml()
    assert xml.startswith('<?xml version="1.0" ?><vs><ac>200</ac><cl>1</cl><cl>2</cl><cl>3</cl>')
    assert xml.endswith("</vs>")


def test_state_json_is_serialisable(st):
    data = st.state_json()
    json.dumps(data)
    assert data["seg"][0]["len"] == st.led_count
    assert st.info_json()["fxcount"] == len(st.effects)
