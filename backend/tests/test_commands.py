"""Comandi con esito e idempotenza, con un driver finto (senza broker)."""

from datetime import datetime
from typing import Any

from conftest import ctx_of, run, setup_admin, wait_for
from fastapi.testclient import TestClient
from luma.core.commands import CONFIRMED, FAILED, SENT


class FakeDriver:
    source_type = "fake"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Any, str]] = []

    async def execute(self, device: Any, capability: str, value: Any, command_id: str, expires_at: datetime) -> str:
        self.calls.append((device.id, capability, value, command_id))
        return SENT


def add_fake_device(client: TestClient, timeout_s: float = 10.0) -> FakeDriver:
    ctx = ctx_of(client)
    driver = FakeDriver()
    ctx.registry.register_driver("fake", driver)
    run(
        client,
        lambda: ctx.registry.upsert(
            "lampada", name="Lampada", kind="light", source={"type": "fake"}, capabilities=["switch", "brightness"]
        ),
    )
    ctx.devices._timeout_s = timeout_s
    return driver


def test_command_confirmed(client: TestClient) -> None:
    admin = setup_admin(client)
    driver = add_fake_device(client)
    r = client.post("/api/v1/devices/lampada/commands", headers=admin, json={"capability": "brightness", "value": 70})
    assert r.status_code == 202, r.text
    cmd = r.json()
    assert cmd["status"] == "sent"
    assert r.headers["Location"] == f"/api/v1/commands/{cmd['command_id']}"
    assert driver.calls == [("lampada", "brightness", 70, cmd["command_id"])]
    ctx = ctx_of(client)
    assert run(client, ctx.commands.resolve, cmd["command_id"], CONFIRMED) is True
    r = client.get(f"/api/v1/commands/{cmd['command_id']}", headers=admin)
    assert r.json()["status"] == "confirmed"
    # un esito arrivato dopo non cambia nulla
    assert run(client, ctx.commands.resolve, cmd["command_id"], FAILED) is False


def test_command_expires(client: TestClient) -> None:
    admin = setup_admin(client)
    add_fake_device(client, timeout_s=0.3)
    cmd = client.post(
        "/api/v1/devices/lampada/commands", headers=admin, json={"capability": "switch", "value": True}
    ).json()
    wait_for(
        lambda: client.get(f"/api/v1/commands/{cmd['command_id']}", headers=admin).json()["status"] == "expired",
        timeout=5,
    )


def test_command_validation(client: TestClient) -> None:
    admin = setup_admin(client)
    add_fake_device(client)
    r = client.post("/api/v1/devices/lampada/commands", headers=admin, json={"capability": "brightness", "value": 140})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_value"
    r = client.post("/api/v1/devices/lampada/commands", headers=admin, json={"capability": "color", "value": [1, 2, 3]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "capability_not_supported"
    r = client.post("/api/v1/devices/nessuno/commands", headers=admin, json={"capability": "switch", "value": True})
    assert r.status_code == 404 and r.json()["error"]["code"] == "device_not_found"


def test_idempotency_key(client: TestClient) -> None:
    admin = setup_admin(client)
    driver = add_fake_device(client)
    h = {**admin, "Idempotency-Key": "tocco-1"}
    body = {"capability": "switch", "value": True}
    a = client.post("/api/v1/devices/lampada/commands", headers=h, json=body).json()
    b = client.post("/api/v1/devices/lampada/commands", headers=h, json=body).json()
    assert a["command_id"] == b["command_id"]
    assert len(driver.calls) == 1
    r = client.post("/api/v1/devices/lampada/commands", headers=h, json={"capability": "switch", "value": False})
    assert r.status_code == 409 and r.json()["error"]["code"] == "idempotency_conflict"
    c = client.post(
        "/api/v1/devices/lampada/commands", headers={**admin, "Idempotency-Key": "tocco-2"}, json=body
    ).json()
    assert c["command_id"] != a["command_id"]
    assert len(driver.calls) == 2


def test_command_failure_when_broker_missing(client: TestClient) -> None:
    """WLED senza broker: il comando fallisce subito con il codice del broker."""
    admin = setup_admin(client)
    r = client.post("/api/v1/devices/led/commands", headers=admin, json={"capability": "switch", "value": True})
    assert r.status_code == 202
    assert r.json()["status"] == "failed"
    detail = client.get(f"/api/v1/commands/{r.json()['command_id']}", headers=admin).json()
    assert detail["detail"] == "Broker MQTT non raggiungibile"


def test_command_result_reaches_websocket(client: TestClient) -> None:
    admin = setup_admin(client)
    add_fake_device(client)
    token = admin["Authorization"].split()[1]
    with client.websocket_connect(f"/api/v1/ws?token={token}") as ws:
        snap = ws.receive_json()
        assert snap["type"] == "snapshot"
        cmd = client.post(
            "/api/v1/devices/lampada/commands", headers=admin, json={"capability": "switch", "value": True}
        ).json()
        run(client, ctx_of(client).commands.resolve, cmd["command_id"], CONFIRMED)
        while True:
            msg = ws.receive_json()
            if msg["type"] == "event" and msg["event"]["kind"] == "command_result":
                break
        assert msg["event"]["command_id"] == cmd["command_id"]
        assert msg["event"]["status"] == "confirmed"
        assert msg["seq"] > snap["seq"]
