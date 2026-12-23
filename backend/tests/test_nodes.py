"""Abbinamento, configurazione a revisioni, telemetria con deduplica (senza broker)."""

import json
import time

from conftest import ctx_of, run, setup_admin
from fastapi.testclient import TestClient
from luma.mqtt import Incoming

GATEWAY_CFG = {
    "name": "Ingresso",
    "uplink": {"type": "mqtt"},
    "modules": {
        "lora_gateway": {"enabled": True},
        "eink": {"enabled": True, "page": "normal"},
        "camera": {"enabled": True},
    },
}
GARDEN_CFG = {
    "name": "Giardino",
    "uplink": {"type": "lora", "gateway": "n1"},
    "modules": {
        "env_hat": {"enabled": True, "sensors": ["temperature", "humidity"], "interval_s": 60},
        "eink": {"enabled": True},
    },
}


def enroll(client: TestClient, code: str = "123456") -> str:
    r = client.post(
        "/api/v1/nodes/enroll",
        json={"code": code, "hardware": "Raspberry Pi Zero 2 W", "version": "0.1.0", "mac_hint": "aa:bb"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["poll_after_s"] > 0
    return r.json()["claim_id"]


def approve(client: TestClient, admin: dict, claim: str, cfg: dict, code: str = "123456") -> dict:
    r = client.post(f"/api/v1/nodes/enrollments/{claim}/approve", headers=admin, json={**cfg, "code": code})
    assert r.status_code == 201, r.text
    return r.json()


def feed(client: TestClient, topic: str, payload: dict | None) -> None:
    ctx = ctx_of(client)
    msg = Incoming(topic, json.dumps(payload).encode() if payload is not None else b"", False)

    async def go() -> None:
        await ctx.mqtt.dispatch_incoming(msg)

    run(client, go)


def test_enrollment_flow(client: TestClient) -> None:
    admin = setup_admin(client)
    claim = enroll(client)
    assert client.get(f"/api/v1/nodes/enroll/{claim}").json() == {"status": "pending"}
    pending = client.get("/api/v1/nodes/enrollments", headers=admin).json()["items"]
    assert pending[0]["claim_id"] == claim and pending[0]["hardware"] == "Raspberry Pi Zero 2 W"
    r = client.post(f"/api/v1/nodes/enrollments/{claim}/approve", headers=admin, json={**GATEWAY_CFG, "code": "000000"})
    assert r.status_code == 422 and r.json()["error"]["details"]["attempts_left"] == 4
    node = approve(client, admin, claim, GATEWAY_CFG)
    assert node["id"] == "n1" and node["is_gateway"] is True and node["config_status"] == "pending"
    st = client.get(f"/api/v1/nodes/enroll/{claim}").json()
    assert st["status"] == "approved"
    creds = st["credentials"]
    assert creds["node_id"] == "n1" and creds["mqtt"]["username"] == "n1" and len(creds["mqtt"]["password"]) >= 24
    assert creds["lora"] is None
    assert creds["config"]["rev"] == 1 and creds["config"]["modules"]["lora_gateway"]["enabled"] is True
    r = client.post(f"/api/v1/nodes/enrollments/{claim}/approve", headers=admin, json={**GATEWAY_CFG, "code": "123456"})
    assert r.json()["error"]["code"] == "enrollment_not_pending"
    # nodo LoRa servito dal ponte n1
    claim2 = enroll(client, "654321")
    n2 = approve(client, admin, claim2, GARDEN_CFG, "654321")
    assert n2["id"] == "n2" and n2["uplink"] == "lora" and n2["gateway"] == "n1" and n2["lora_addr"] == 2
    lora = client.get(f"/api/v1/nodes/enroll/{claim2}").json()["credentials"]["lora"]
    assert lora["network"] == 1 and lora["addr"] == 2
    ctx = ctx_of(client)
    peers = ctx.nodes.peers_payload("n1")
    assert peers["peers"][0]["id"] == "n2" and peers["peers"][0]["key"] == lora["key_b64"]
    assert client.get("/api/v1/nodes/n1", headers=admin).json()["peers"] == ["n2"]
    # il nodo diventa un dispositivo con le capacità dei sensori attivi
    dev = client.get("/api/v1/devices/n2", headers=admin).json()
    assert dev["capabilities"] == ["temperature", "humidity"]


def test_wrong_code_rejects_after_attempts(client: TestClient) -> None:
    admin = setup_admin(client)
    claim = enroll(client)
    for _ in range(5):
        client.post(f"/api/v1/nodes/enrollments/{claim}/approve", headers=admin, json={**GATEWAY_CFG, "code": "999999"})
    assert client.get(f"/api/v1/nodes/enroll/{claim}").json() == {"status": "rejected"}


def test_lora_uplink_needs_a_gateway(client: TestClient) -> None:
    admin = setup_admin(client)
    claim = enroll(client)
    r = client.post(f"/api/v1/nodes/enrollments/{claim}/approve", headers=admin, json={**GARDEN_CFG, "code": "123456"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "gateway_invalid"


def test_enroll_is_rate_limited(client: TestClient) -> None:
    codes = [
        client.post("/api/v1/nodes/enroll", json={"code": "111111", "hardware": "x", "version": "1"}).status_code
        for _ in range(11)
    ]
    assert codes[:10] == [201] * 10 and codes[10] == 429
    assert client.get("/api/v1/nodes/enroll/sconosciuto").status_code == 404


def test_config_revisions_and_applied(client: TestClient) -> None:
    admin = setup_admin(client)
    approve(client, admin, enroll(client), GATEWAY_CFG)
    approve(client, admin, enroll(client, "222222"), GARDEN_CFG, "222222")
    cfg = {**GARDEN_CFG, "modules": {"env_hat": {"enabled": True, "sensors": ["temperature", "pressure"]}}}
    r = client.put("/api/v1/nodes/n2/config", headers=admin, json=cfg)
    assert r.status_code == 200
    assert r.json()["desired_rev"] == 2 and r.json()["config_status"] == "pending"
    revs = client.get("/api/v1/nodes/n2/config/revisions", headers=admin).json()["items"]
    assert [(x["rev"], x["status"]) for x in revs] == [(2, "pending"), (1, "superseded")]
    feed(client, "luma/nodes/n2/config/applied", {"rev": 2, "ok": True})
    node = client.get("/api/v1/nodes/n2", headers=admin).json()
    assert node["applied_rev"] == 2 and node["config_status"] == "applied"
    assert client.get("/api/v1/devices/n2", headers=admin).json()["capabilities"] == ["temperature", "pressure"]
    # una revisione che il nodo non riesce ad applicare
    client.put("/api/v1/nodes/n2/config", headers=admin, json=GARDEN_CFG)
    feed(client, "luma/nodes/n2/config/applied", {"rev": 2, "ok": False, "failed_rev": 3, "error": "env_hat: I2C"})
    node = client.get("/api/v1/nodes/n2", headers=admin).json()
    assert node["config_status"] == "failed" and node["config_error"] == "env_hat: I2C" and node["applied_rev"] == 2
    # campo sconosciuto: rifiutato come lo schema
    bad = {**GARDEN_CFG, "modules": {"env_hat": {"enabled": True, "colore": "rosso"}}}
    assert client.put("/api/v1/nodes/n2/config", headers=admin, json=bad).status_code == 422
    # il ponte non si può spegnere finché serve n2
    r = client.put("/api/v1/nodes/n1/config", headers=admin, json={**GATEWAY_CFG, "modules": {}})
    assert r.status_code == 422 and r.json()["error"]["details"]["peers"] == ["n2"]


def test_telemetry_dedup_and_state(client: TestClient) -> None:
    admin = setup_admin(client)
    approve(client, admin, enroll(client), GATEWAY_CFG)
    approve(client, admin, enroll(client, "222222"), GARDEN_CFG, "222222")
    now = time.time()
    msg = {
        "ts": now,
        "seq": 41,
        "values": {"temperature": 7.5, "humidity": 80.2},
        "via": {"gateway": "n1", "rssi": -92, "snr": 6.5},
    }
    feed(client, "luma/nodes/n2/telemetry", msg)
    feed(client, "luma/nodes/n2/telemetry", msg)  # ritrasmissione del ponte
    feed(client, "luma/nodes/n2/telemetry", {**msg, "seq": 40, "ts": now - 60, "values": {"temperature": 7.1}})
    ctx = ctx_of(client)
    assert ctx.nodes.seen.duplicates == 1
    dev = client.get("/api/v1/devices/n2", headers=admin).json()
    assert dev["state"]["temperature"] == 7.5, "una lettura arretrata non sovrascrive lo stato"
    assert dev["online"] is True
    node = client.get("/api/v1/nodes/n2", headers=admin).json()
    assert node["online"] is True and node["via"]["gateway"] == "n1"
    hist = client.get(
        "/api/v1/history", headers=admin, params={"device_id": "n2", "metric": "temperature", "resolution": "raw"}
    ).json()
    assert [p["value"] for p in hist["points"]] == [7.1, 7.5]
    # dopo un riavvio la deduplica continua dal database
    run(client, ctx.nodes.flush)
    run(client, ctx.nodes.load)
    feed(client, "luma/nodes/n2/telemetry", msg)
    assert ctx.nodes.seen.duplicates == 2


def test_state_lwt_and_events(client: TestClient) -> None:
    admin = setup_admin(client)
    approve(client, admin, enroll(client), GATEWAY_CFG)
    feed(
        client,
        "luma/nodes/n1/state",
        {
            "online": True,
            "ts": time.time(),
            "version": "0.2.0",
            "rev": 1,
            "uplink": "mqtt",
            "ip": "192.0.2.10",
            "uptime_s": 12,
            "modules": {"eink": "ok", "camera": "ok"},
        },
    )
    node = client.get("/api/v1/nodes/n1", headers=admin).json()
    assert node["online"] and node["version"] == "0.2.0" and node["ip"] == "192.0.2.10"
    assert node["modules"]["camera"] == "ok"
    feed(client, "luma/nodes/n1/event", {"ts": time.time(), "seq": 5, "type": "motion", "data": {"score": 0.4}})
    assert client.get("/api/v1/devices/n1", headers=admin).json()["state"]["motion"] is True
    feed(client, "luma/nodes/n1/state", {"online": False})
    assert client.get("/api/v1/nodes/n1", headers=admin).json()["online"] is False
    assert client.get("/api/v1/devices/n1", headers=admin).json()["online"] is False
    feed(
        client,
        "luma/gateways/n1/stats",
        {"ts": time.time(), "airtime_s_last_hour": 4.2, "rx": 10, "tx": 3, "crc_errors": 0, "replays": 1},
    )
    assert client.get("/api/v1/nodes/n1", headers=admin).json()["gateway_stats"]["airtime_s_last_hour"] == 4.2


def test_unknown_node_ignored(client: TestClient) -> None:
    admin = setup_admin(client)
    feed(client, "luma/nodes/n7/telemetry", {"ts": time.time(), "seq": 1, "values": {"temperature": 20}})
    assert client.get("/api/v1/nodes", headers=admin).json()["items"] == []


def test_node_command_validation(client: TestClient) -> None:
    admin = setup_admin(client)
    approve(client, admin, enroll(client), GATEWAY_CFG)
    r = client.post("/api/v1/nodes/n1/commands", headers=admin, json={"name": "eink_page", "args": {"page": "xx"}})
    assert r.status_code == 422
    r = client.post("/api/v1/nodes/n1/commands", headers=admin, json={"name": "wifi_window", "args": {"minutes": 15}})
    assert r.status_code == 422, "wifi_window vale solo per i nodi LoRa"
    r = client.post("/api/v1/nodes/n1/commands", headers=admin, json={"name": "reboot"})
    assert r.status_code == 202 and r.json()["status"] == "failed"  # broker assente


def test_delete_node(client: TestClient) -> None:
    admin = setup_admin(client)
    approve(client, admin, enroll(client), GATEWAY_CFG)
    approve(client, admin, enroll(client, "222222"), GARDEN_CFG, "222222")
    assert client.delete("/api/v1/nodes/n1", headers=admin).status_code == 409
    assert client.delete("/api/v1/nodes/n2", headers=admin).status_code == 204
    assert client.get("/api/v1/nodes/n2", headers=admin).status_code == 404
    assert client.get("/api/v1/devices/n2", headers=admin).status_code == 404
    assert ctx_of(client).nodes.peers_payload("n1")["peers"] == []


def test_node_asks_for_radio_credentials(client: TestClient) -> None:
    """Un nodo abbinato via WiFi passa a LoRa: riceve indirizzo e chiave solo con il suo token."""
    admin = setup_admin(client)
    approve(client, admin, enroll(client), GATEWAY_CFG)
    claim = enroll(client, code="222222")
    approve(client, admin, claim, {"name": "Orto", "uplink": {"type": "mqtt"}, "modules": {}}, code="222222")
    token = client.get(f"/api/v1/nodes/enroll/{claim}").json()["credentials"]["api_token"]
    node = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/nodes/n2/radio", headers=node).status_code == 404
    body = {"name": "Orto", "uplink": {"type": "lora", "gateway": "n1"}, "modules": {}}
    assert client.put("/api/v1/nodes/n2/config", headers=admin, json=body).status_code == 200
    r = client.get("/api/v1/nodes/n2/radio", headers=node)
    assert r.status_code == 200 and r.json()["addr"] == 2 and len(r.json()["key_b64"]) == 24
    assert client.get("/api/v1/nodes/n2/radio", headers=admin).status_code == 401
    assert client.get("/api/v1/nodes/n1/radio", headers=node).status_code == 401


def test_renaming_a_node_renames_its_device(client: TestClient) -> None:
    admin = setup_admin(client)
    modules = {"env_hat": {"enabled": True, "sensors": ["temperature"]}}
    cfg = {"name": "Nuovo nodo", "uplink": {"type": "mqtt"}, "modules": modules}
    approve(client, admin, enroll(client), cfg)
    assert client.get("/api/v1/devices/n1", headers=admin).json()["name"] == "Nuovo nodo"
    r = client.put("/api/v1/nodes/n1/config", headers=admin, json={**cfg, "name": "Giardino"})
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/devices/n1", headers=admin).json()["name"] == "Giardino"
