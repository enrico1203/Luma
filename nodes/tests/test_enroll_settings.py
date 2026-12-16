import asyncio
import json

import pytest
from conftest import run
from luma_node.enroll import EnrollClient, EnrollRejected, HttpError, discover_hub
from luma_node.identity import Identity, identity_from_preset, load_identity, save_identity
from luma_node.settings import Settings
from luma_node.storage import DataDir
from luma_proto.enroll import LoraCredentials, MqttCredentials

APPROVED = {
    "status": "approved",
    "credentials": {
        "node_id": "n2",
        "mqtt": {"host": "hub.local", "port": 1883, "username": "n2", "password": "segreto"},
        "lora": {"network": 1, "addr": 2, "key_b64": "AAECAwQFBgcICQoLDA0ODw=="},
        "config": {"rev": 1, "name": "Giardino", "uplink": {"type": "lora", "gateway": "n1"}, "modules": {}},
    },
}


class FakeHub:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def __call__(self, method, url, body=None, timeout=10.0):
        self.calls.append((method, url, body))
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


async def no_sleep(_):
    await asyncio.sleep(0)


def test_enroll_happy_path():
    hub = FakeHub([(201, {"claim_id": "abc", "poll_after_s": 2}), (200, {"status": "pending"}), (200, APPROVED)])
    shown = []

    async def show(code):
        shown.append(code)

    client = EnrollClient("http://hub", "Raspberry Pi Zero 2 W", "0.1.0", "aa:bb:cc", http=hub, sleep=no_sleep)
    creds = run(client.run(show))
    assert creds.node_id == "n2" and creds.lora.addr == 2 and creds.mqtt.password == "segreto"
    method, url, body = hub.calls[0]
    assert (method, url) == ("POST", "http://hub/api/v1/nodes/enroll")
    assert body == {"code": shown[0], "hardware": "Raspberry Pi Zero 2 W", "version": "0.1.0", "mac_hint": "aa:bb:cc"}
    assert len(shown[0]) == 6 and shown[0].isdigit()
    assert hub.calls[1][:2] == ("GET", "http://hub/api/v1/nodes/enroll/abc")


def test_enroll_expired_claim_new_code_and_errors():
    hub = FakeHub(
        [
            OSError("rete assente"),
            (201, {"claim_id": "a1", "poll_after_s": 1}),
            HttpError(500),
            HttpError(404),
            (201, {"claim_id": "a2", "poll_after_s": 1}),
            (200, APPROVED),
        ]
    )
    shown = []

    async def show(code):
        shown.append(code)

    client = EnrollClient("http://hub", "hw", "0.1.0", http=hub, sleep=no_sleep)
    creds = run(client.run(show))
    assert creds.node_id == "n2"
    assert len(shown) == 3  # un codice per ogni nuova richiesta
    assert hub.calls[-1][1].endswith("/a2")


def test_enroll_rejected():
    hub = FakeHub([(201, {"claim_id": "x"}), (200, {"status": "rejected"})])

    async def show(code):
        pass

    with pytest.raises(EnrollRejected):
        run(EnrollClient("http://hub", "hw", "0.1.0", http=hub, sleep=no_sleep).run(show))


def test_discover_fallback(monkeypatch):
    import luma_node.enroll as enroll

    monkeypatch.setattr(enroll, "_mdns_lookup", lambda t: None)
    monkeypatch.setattr(enroll.socket, "gethostbyname", lambda h: (_ for _ in ()).throw(OSError()))
    assert run(discover_hub("http://10.0.0.5:8080/")) == "http://10.0.0.5:8080"
    assert run(discover_hub("")) is None
    monkeypatch.setattr(enroll, "_mdns_lookup", lambda t: "http://hub:80")
    assert run(discover_hub("http://x")) == "http://hub:80"


def test_identity_file_is_private(tmp_path):
    data = DataDir(tmp_path)
    ident = Identity("n2", MqttCredentials("h", 1883, "n2", "pw"), LoraCredentials(1, 2, bytes(16)), "http://hub")
    save_identity(data, ident)
    assert (tmp_path / "identity.json").stat().st_mode & 0o777 == 0o600
    assert load_identity(data) == ident


def test_preset_identity():
    ident, cfg = identity_from_preset(
        {
            "node_id": "n2",
            "mqtt_host": "",
            "lora_addr": "2",
            "lora_network": "1",
            "lora_key_b64": "AAECAwQFBgcICQoLDA0ODw==",
            "config_json": json.dumps({"rev": 1}),
        }
    )
    assert ident.mqtt is None and ident.lora.addr == 2 and cfg == {"rev": 1}


def test_settings_file_and_env(tmp_path):
    f = tmp_path / "node.toml"
    f.write_text(
        '[node]\ndata_dir = "/tmp/x"\ndrivers = "sim"\nhub_url = "http://hub"\n'
        '[radio]\nserial = "/dev/ttyAMA0"\nm0_pin = 5\n'
        '[eink]\ndriver = "none"\nwidth = 296\nheight = 128\n'
        "[sim]\nerror_rate = 0.1\nseed = 4\n"
        "[timing]\nack_timeout_s = 3\n"
    )
    s = Settings.load(str(f), env={})
    assert (s.data_dir, s.drivers, s.hub_url, s.serial, s.m0_pin, s.m1_pin) == (
        "/tmp/x",
        "sim",
        "http://hub",
        "/dev/ttyAMA0",
        5,
        27,
    )
    assert (s.eink, s.eink_width, s.eink_height, s.sim_error_rate, s.sim_seed) == ("none", 296, 128, 0.1, 4)
    assert s.timing.ack_timeout_s == 3.0
    s = Settings.load(
        str(f),
        env={
            "LUMA_DATA_DIR": "/data",
            "LUMA_EINK_SIZE": "212x104",
            "LUMA_INTERVAL_SCALE": "0.5",
            "LUMA_NODE_ID": "n9",
            "LUMA_MQTT_HOST": "mqtt",
        },
    )
    assert s.data_dir == "/data" and (s.eink_width, s.eink_height) == (212, 104) and s.interval_scale == 0.5
    assert s.preset_identity["node_id"] == "n9"
    s = Settings.load(str(tmp_path / "manca.toml"), env={})
    assert s.drivers == "real" and s.eink_width == 250
