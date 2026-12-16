from typing import Any

import pytest
from conftest import ctx_of, run, setup_admin, wait_for
from fastapi.testclient import TestClient
from luma.connectors import Connector, ConnectorHealth, ConnectorManifest, register_connector_type
from luma.connectors import service as connector_service
from luma.connectors.registry import unregister_connector_type
from luma.storage.models import ConnectorInstance
from sqlalchemy import select

SECRET = "token-segretissimo-123"


class EchoConnector(Connector):
    manifest = ConnectorManifest(
        type="prova",
        name="Connettore di prova",
        description="Usato solo dai test",
        config_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "city": {"type": "string", "minLength": 2},
                "interval": {"type": "integer", "minimum": 1, "default": 5},
            },
            "required": ["city"],
        },
        secret_fields=("token",),
        refresh_interval_s=0.1,
    )
    started = 0

    async def start(self) -> None:
        type(self).started += 1
        if self.config["city"] == "rotta":
            raise RuntimeError("servizio non raggiungibile")

    async def stop(self) -> None:
        return None

    async def refresh(self) -> None:
        self.ctx.publish({"city": self.config["city"], "has_token": bool(self.secrets.get("token"))})

    async def health(self) -> ConnectorHealth:
        return ConnectorHealth("ok")


@pytest.fixture(autouse=True)
def _register(monkeypatch: pytest.MonkeyPatch) -> Any:
    register_connector_type(EchoConnector)
    monkeypatch.setattr(connector_service, "BACKOFF_START_S", 0.1)
    yield
    unregister_connector_type("prova")


def test_connector_lifecycle_and_secrets(client: TestClient) -> None:
    admin = setup_admin(client)
    catalog = client.get("/api/v1/connectors/catalog", headers=admin).json()
    assert catalog[0]["type"] == "prova" and catalog[0]["secret_fields"] == ["token"]
    r = client.post("/api/v1/connectors", headers=admin, json={"type": "prova", "config": {"city": "x"}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "connector_config_invalid"
    r = client.post(
        "/api/v1/connectors",
        headers=admin,
        json={"type": "prova", "config": {"city": "Milano"}, "secrets": {"token": SECRET}},
    )
    assert r.status_code == 201, r.text
    conn = r.json()
    assert conn["config"] == {"city": "Milano", "interval": 5}
    assert conn["secrets_set"] == ["token"]
    assert SECRET not in r.text
    cid = conn["id"]
    ctx = ctx_of(client)
    wait_for(lambda: ctx.state.get(f"connectors/{cid}/data"))
    assert ctx.state.get(f"connectors/{cid}/data") == {"city": "Milano", "has_token": True}
    assert SECRET not in client.get(f"/api/v1/connectors/{cid}", headers=admin).text

    # nel database il segreto è cifrato
    async def read_blob() -> bytes:
        async with ctx.sessions() as s:
            return (await s.execute(select(ConnectorInstance.secrets_enc))).scalar_one()

    blob = run(client, read_blob)
    assert SECRET.encode() not in blob
    r = client.put(f"/api/v1/connectors/{cid}/secrets", headers=admin, json={"secrets": {"token": None}})
    assert r.json()["secrets_set"] == []
    r = client.put(f"/api/v1/connectors/{cid}/secrets", headers=admin, json={"secrets": {"altro": "x"}})
    assert r.status_code == 422
    assert (
        client.post("/api/v1/connectors", headers=admin, json={"type": "prova", "config": {"city": "Roma"}}).status_code
        == 409
    )
    assert (
        client.post("/api/v1/connectors", headers=admin, json={"type": "boh"}).json()["error"]["code"]
        == "connector_type_unknown"
    )
    assert client.delete(f"/api/v1/connectors/{cid}", headers=admin).status_code == 204


def test_failing_connector_retries_with_backoff(client: TestClient) -> None:
    admin = setup_admin(client)
    EchoConnector.started = 0
    cid = client.post("/api/v1/connectors", headers=admin, json={"type": "prova", "config": {"city": "rotta"}}).json()[
        "id"
    ]
    wait_for(lambda: EchoConnector.started >= 3, timeout=5)
    view = client.get(f"/api/v1/connectors/{cid}", headers=admin).json()
    assert view["status"] in ("error", "starting")
    assert view["last_error"] == "servizio non raggiungibile" and view["failures"] >= 2
    # la riconfigurazione lo rimette in piedi
    client.patch(f"/api/v1/connectors/{cid}", headers=admin, json={"config": {"city": "Torino"}})
    wait_for(lambda: client.get(f"/api/v1/connectors/{cid}", headers=admin).json()["status"] == "ok")


def test_member_cannot_manage_connectors(client: TestClient) -> None:
    from conftest import create_user

    admin = setup_admin(client)
    member = create_user(client, admin, "marco", "member")
    assert client.get("/api/v1/connectors", headers=member).status_code == 200
    r = client.post("/api/v1/connectors", headers=member, json={"type": "prova", "config": {"city": "Milano"}})
    assert r.status_code == 403


ROUTINE = {
    "name": "Luce al buio",
    "definition": {
        "triggers": [{"type": "sensor_value", "params": {"device_id": "n2", "metric": "illuminance", "below": 20}}],
        "conditions": [{"type": "time_range", "params": {"from": "17:00", "to": "23:00"}}],
        "actions": [{"type": "device_command", "params": {"device_id": "led", "capability": "switch", "value": True}}],
        "options": {"cooldown_s": 600},
    },
}


def test_routines_crud_without_engine(client: TestClient) -> None:
    admin = setup_admin(client)
    assert client.get("/api/v1/routines/engine", headers=admin).json() == {"available": False}
    r = client.post("/api/v1/routines", headers=admin, json=ROUTINE)
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert r.json()["definition"]["options"]["cooldown_s"] == 600
    assert (
        client.post(
            "/api/v1/routines", headers=admin, json={**ROUTINE, "definition": {"triggers": [], "actions": []}}
        ).status_code
        == 422
    )
    assert client.patch(f"/api/v1/routines/{rid}", headers=admin, json={"enabled": False}).json()["enabled"] is False
    r = client.post(f"/api/v1/routines/{rid}/test", headers=admin)
    assert r.status_code == 409 and r.json()["error"]["code"] == "routine_engine_unavailable"
    assert client.get(f"/api/v1/routines/{rid}/runs", headers=admin).json() == []
    assert client.get("/api/v1/routines/goals", headers=admin).json() == []
    assert ctx_of(client).state.get(f"routines/{rid}")["enabled"] is False
    assert client.delete(f"/api/v1/routines/{rid}", headers=admin).status_code == 204
