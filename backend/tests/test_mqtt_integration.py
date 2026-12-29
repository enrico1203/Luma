"""Prove con un Mosquitto vero e Dynamic Security (marcatore mqtt)."""

import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import ctx_of, make_settings, mqtt_env, setup_admin, wait_for
from fastapi.testclient import TestClient
from mqtt_helpers import SyncClient, prepare_broker
from test_nodes import GARDEN_CFG, GATEWAY_CFG, approve, enroll

pytestmark = pytest.mark.mqtt


@pytest.fixture(scope="module")
def broker() -> dict[str, Any]:
    env = mqtt_env()
    assert env is not None
    prepare_broker(env["host"], env["port"], env["username"], env["password"])
    return env


@pytest.fixture
def mclient(tmp_path: Path, broker: dict[str, Any]) -> Iterator[TestClient]:
    from luma.app import create_app

    settings = make_settings(
        tmp_path,
        mqtt_enabled=True,
        mqtt_dynsec=True,
        mqtt_host=broker["host"],
        mqtt_port=broker["port"],
        mqtt_username=broker["username"],
        mqtt_password=broker["password"],
        mqtt_client_id=f"luma-backend-test-{uuid.uuid4().hex[:6]}",
        mqtt_public_host=broker["host"],
        mqtt_public_port=broker["port"],
        device_command_timeout_s=5,
    )
    with TestClient(create_app(settings, configure_logs=False)) as c:
        wait_for(lambda: ctx_of(c).mqtt.connected, timeout=10)
        yield c
        backend = SyncClient(broker["host"], broker["port"], broker["username"], broker["password"])
        for t in (
            "luma/nodes/n1/config/set",
            "luma/nodes/n2/config/set",
            "luma/nodes/n1/state",
            "luma/nodes/n2/state",
            "luma/nodes/n1/config/applied",
            "luma/gateways/n1/peers",
        ):
            backend.publish(t, b"", retain=True)
        backend.close()


def node_client(broker: dict[str, Any], creds: dict[str, Any], **kw: Any) -> SyncClient:
    m = creds["mqtt"]
    return SyncClient(m["host"], m["port"], m["username"], m["password"], client_id=f"node-{m['username']}", **kw)


def test_simulated_node_appears_in_api(mclient: TestClient, broker: dict[str, Any]) -> None:
    c = mclient
    admin = setup_admin(c)
    claim = enroll(c)
    approve(c, admin, claim, GATEWAY_CFG)
    creds = c.get(f"/api/v1/nodes/enroll/{claim}").json()["credentials"]
    n1 = node_client(broker, creds, will=("luma/nodes/n1/state", {"online": False}))
    n1.subscribe("luma/nodes/n1/config/set")
    n1.subscribe("luma/nodes/n1/cmd")
    _, cfg, retained = n1.expect("luma/nodes/n1/config/set")
    assert cfg["rev"] == 1 and retained is True and cfg["modules"]["lora_gateway"]["enabled"] is True

    n1.publish(
        "luma/nodes/n1/state",
        {
            "online": True,
            "ts": time.time(),
            "version": "0.1.0",
            "rev": 1,
            "uplink": "mqtt",
            "uptime_s": 3,
            "modules": {"camera": "ok"},
        },
        retain=True,
    )
    n1.publish("luma/nodes/n1/config/applied", {"rev": 1, "ok": True}, retain=True)
    wait_for(lambda: c.get("/api/v1/nodes/n1", headers=admin).json()["online"])
    wait_for(lambda: c.get("/api/v1/nodes/n1", headers=admin).json()["config_status"] == "applied")

    # comando con esito: il nodo lo riceve e risponde su cmd/result
    r = c.post("/api/v1/nodes/n1/commands", headers=admin, json={"name": "eink_refresh"})
    assert r.status_code == 202 and r.json()["status"] == "sent"
    cid = r.json()["command_id"]
    _, cmd, _ = n1.expect("luma/nodes/n1/cmd")
    assert cmd["id"] == cid and cmd["name"] == "eink_refresh" and cmd["expires_ts"] > time.time()
    n1.publish("luma/nodes/n1/cmd/result", {"id": cid, "status": "done"})
    wait_for(lambda: c.get(f"/api/v1/commands/{cid}", headers=admin).json()["status"] == "confirmed")

    # un nodo non può cambiarsi la configurazione da solo
    watcher = SyncClient(broker["host"], broker["port"], broker["username"], broker["password"])
    n1.publish(
        "luma/nodes/n1/config/set", {"rev": 99, "name": "x", "uplink": {"type": "mqtt"}, "modules": {}}, retain=True
    )
    time.sleep(0.5)
    watcher.subscribe("luma/nodes/n1/config/set")
    _, current, _ = watcher.expect("luma/nodes/n1/config/set")
    assert current["rev"] == 1

    # né scrivere fuori dai propri topic o leggere quelli della striscia
    watcher.subscribe("luma/#")
    n1.subscribe("luma/led/#")
    time.sleep(0.5)
    for topic in ("luma/nodes/n1/cmd", "luma/gateways/n1/peers", "luma/nodes/n3/telemetry", "luma/led/api"):
        n1.publish(topic, "vietato")
    n1.publish("luma/nodes/n1/fine", "permesso")
    while (arrived := watcher.messages.get(timeout=5))[0] != "luma/nodes/n1/fine":
        assert arrived[1] != b"vietato", arrived[0]
    watcher.publish("luma/led/prova", "riservato")
    time.sleep(0.5)
    while not n1.messages.empty():
        assert not n1.messages.get()[0].startswith("luma/led/")
    watcher.close()

    # testamento: il nodo sparisce senza salutare
    n1.close(clean=False)
    wait_for(lambda: c.get("/api/v1/nodes/n1", headers=admin).json()["online"] is False, timeout=15)


def test_lora_node_through_gateway_with_dedup(mclient: TestClient, broker: dict[str, Any]) -> None:
    c = mclient
    admin = setup_admin(c)
    claim1 = enroll(c)
    approve(c, admin, claim1, GATEWAY_CFG)
    gw_creds = c.get(f"/api/v1/nodes/enroll/{claim1}").json()["credentials"]
    claim2 = enroll(c, "222222")
    approve(c, admin, claim2, GARDEN_CFG, "222222")
    n2_creds = c.get(f"/api/v1/nodes/enroll/{claim2}").json()["credentials"]
    assert n2_creds["lora"]["addr"] == 2

    gw = node_client(broker, gw_creds)
    gw.subscribe("luma/gateways/n1/peers")
    gw.subscribe("luma/nodes/n2/config/set")
    _, peers, _ = gw.expect("luma/gateways/n1/peers", pred=lambda v: v and v.get("peers"))
    assert peers["network"] == 1
    assert peers["peers"] == [{"id": "n2", "addr": 2, "key": n2_creds["lora"]["key_b64"]}]
    _, cfg2, _ = gw.expect("luma/nodes/n2/config/set")
    assert cfg2["uplink"] == {"type": "lora", "gateway": "n1"}

    # il ponte pubblica a nome di n2, anche due volte lo stesso pacchetto
    reading = {
        "ts": time.time() - 5,
        "seq": 7,
        "values": {"temperature": 4.25, "humidity": 91.0},
        "via": {"gateway": "n1", "rssi": -101, "snr": 3.0},
    }
    gw.publish("luma/nodes/n2/telemetry", reading)
    gw.publish("luma/nodes/n2/telemetry", reading)
    later = {**reading, "ts": reading["ts"] + 1, "seq": 8, "values": {"temperature": 4.5}}
    gw.publish("luma/nodes/n2/telemetry", later)
    wait_for(lambda: c.get("/api/v1/devices/n2", headers=admin).json()["state"].get("temperature") == 4.5)
    ctx = ctx_of(c)
    assert ctx.nodes.seen.duplicates == 1
    hist = c.get(
        "/api/v1/history", headers=admin, params={"device_id": "n2", "metric": "temperature", "resolution": "raw"}
    ).json()
    assert [p["value"] for p in hist["points"]] == [4.25, 4.5]
    assert c.get("/api/v1/nodes/n2", headers=admin).json()["via"]["rssi"] == -101

    # n2 da solo (credenziali sue) non può scrivere i dati di n1
    n2 = node_client(broker, n2_creds)
    n2.publish("luma/nodes/n1/telemetry", {"ts": time.time(), "seq": 1, "values": {"temperature": 99}})
    time.sleep(0.5)
    assert c.get("/api/v1/devices/n1", headers=admin).json()["state"].get("temperature") is None
    n2.close()

    # spostando n2 su MQTT il ponte perde il ruolo di n2
    r = c.put("/api/v1/nodes/n2/config", headers=admin, json={**GARDEN_CFG, "uplink": {"type": "mqtt"}})
    assert r.status_code == 200
    _, peers, _ = gw.expect("luma/gateways/n1/peers", pred=lambda v: v is not None and v.get("peers") == [])
    roles = c.portal.call(ctx.dynsec.client_roles, "n1")
    assert "node-n2" not in roles and "gateway-n1" in roles
    gw.close()


def test_wled_command_confirmed_by_state(mclient: TestClient, broker: dict[str, Any]) -> None:
    c = mclient
    admin = setup_admin(c)
    wled = SyncClient(broker["host"], broker["port"], broker["username"], broker["password"])
    wled.subscribe("luma/led/api")
    wled.publish("luma/led/status", "online", retain=False)
    wait_for(lambda: c.get("/api/v1/devices/led", headers=admin).json()["online"])

    r = c.post("/api/v1/devices/led/commands", headers=admin, json={"capability": "brightness", "value": 70})
    cid = r.json()["command_id"]
    _, payload, _ = wled.expect("luma/led/api")
    assert payload == {"bri": 178}
    assert c.get(f"/api/v1/commands/{cid}", headers=admin).json()["status"] == "sent"
    wled.publish("luma/led/g", "178")
    wait_for(lambda: c.get(f"/api/v1/commands/{cid}", headers=admin).json()["status"] == "confirmed")
    assert c.get("/api/v1/devices/led", headers=admin).json()["state"]["brightness"] == 70

    r = c.post("/api/v1/devices/led/commands", headers=admin, json={"capability": "color", "value": [255, 122, 0]})
    cid = r.json()["command_id"]
    _, payload, _ = wled.expect("luma/led/api")
    assert payload == {"seg": [{"col": [[255, 122, 0]]}]}
    wled.publish("luma/led/c", "#FF7A00")
    wait_for(lambda: c.get(f"/api/v1/commands/{cid}", headers=admin).json()["status"] == "confirmed")

    r = c.post("/api/v1/devices/led/commands", headers=admin, json={"capability": "effect", "value": "onda"})
    cid = r.json()["command_id"]
    _, payload, _ = wled.expect("luma/led/api")
    assert payload == {"on": True, "seg": [{"fx": 67}]}
    wled.publish(
        "luma/led/v", "<?xml version='1.0'?><vs><ac>178</ac><cl>255</cl><cl>122</cl><cl>0</cl><fx>67</fx></vs>"
    )
    wait_for(lambda: c.get(f"/api/v1/commands/{cid}", headers=admin).json()["status"] == "confirmed")
    assert c.get("/api/v1/devices/led", headers=admin).json()["state"]["effect"] == "onda"

    # nessuna risposta da WLED: il comando scade
    r = c.post("/api/v1/devices/led/commands", headers=admin, json={"capability": "switch", "value": False})
    cid = r.json()["command_id"]
    wait_for(lambda: c.get(f"/api/v1/commands/{cid}", headers=admin).json()["status"] == "expired", timeout=10)
    wled.close()

    # mappa degli effetti configurabile
    r = c.put("/api/v1/devices/led/effects", headers=admin, json={"effects": {"tinta": 0, "pioggia": 43}})
    assert r.json()["effects"] == {"tinta": 0, "pioggia": 43}
    assert c.get("/api/v1/devices/led", headers=admin).json()["options"]["effects"] == ["tinta", "pioggia"]
