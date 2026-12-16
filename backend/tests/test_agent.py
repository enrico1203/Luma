"""Luma Agent con il modello finto di simulators/sim_llm."""

import json
import threading
from collections.abc import Iterator
from typing import Any

import pytest
import sim_llm
from conftest import create_user, ctx_of, setup_admin
from fastapi.testclient import TestClient
from luma.agent.tools import ApiTools, ToolError

KEY = "sk-segretissima"


@pytest.fixture
def provider() -> Iterator[str]:
    server = sim_llm.serve(0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture
def admin(client: TestClient, provider: str) -> dict[str, str]:
    headers = setup_admin(client)
    config = {"enabled": True, "base_url": provider, "model": sim_llm.MODEL}
    r = client.put("/api/v1/agent/config", headers=headers, json=config)
    assert r.status_code == 200, r.text
    assert client.put("/api/v1/agent/key", headers=headers, json={"key": KEY}).status_code == 204
    return headers


def conversation(client: TestClient, who: dict[str, str]) -> str:
    return client.post("/api/v1/agent/conversations", headers=who).json()["id"]


def events(response: Any) -> list[dict[str, Any]]:
    assert response.status_code == 200, response.text
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def say(client: TestClient, who: dict[str, str], cid: str, text: str) -> list[dict[str, Any]]:
    return events(client.post(f"/api/v1/agent/conversations/{cid}/messages", headers=who, json={"text": text}))


def confirm(
    client: TestClient, who: dict[str, str], cid: str, confirmation: str, approve: bool
) -> list[dict[str, Any]]:
    body = {"confirmation_id": confirmation, "approve": approve}
    return events(client.post(f"/api/v1/agent/conversations/{cid}/confirm", headers=who, json=body))


def test_config_hides_key(client: TestClient, admin: dict[str, str]) -> None:
    r = client.get("/api/v1/agent/config", headers=admin)
    assert r.json()["key_set"] is True and KEY not in r.text
    assert KEY not in json.dumps(ctx_of(client).store._cache)
    assert client.get("/api/v1/agent/models", headers=admin).json() == {"models": [sim_llm.MODEL]}
    # con un altro indirizzo la chiave si cancella
    client.put("/api/v1/agent/config", headers=admin, json={"enabled": True, "base_url": "http://altro", "model": "x"})
    assert client.get("/api/v1/agent/config", headers=admin).json()["key_set"] is False


def test_text_answer_streams(client: TestClient, admin: dict[str, str]) -> None:
    cid = conversation(client, admin)
    out = say(client, admin, cid, "ciao")
    assert out[-1] == {"type": "done"} and len([e for e in out if e["type"] == "text"]) > 3
    conv = client.get(f"/api/v1/agent/conversations/{cid}", headers=admin).json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant"] and conv["title"] == "ciao"


def test_device_command_runs_at_once_and_is_audited(client: TestClient, admin: dict[str, str]) -> None:
    out = say(client, admin, conversation(client, admin), "Accendi la striscia LED")
    assert [e["type"] for e in out if e["type"] != "text"] == ["tool", "tool", "done"]
    command = client.get("/api/v1/commands", headers=admin).json()["items"][0]
    assert command["target_id"] == "led" and command["value"] is True
    entry = client.get("/api/v1/system/audit?action=agent", headers=admin).json()["items"][0]
    assert entry["actor"] == "anna (Luma Agent)" and entry["details"]["phrase"] == "Accendi la striscia LED"


def test_routine_and_setting_need_confirmation(client: TestClient, admin: dict[str, str]) -> None:
    cid = conversation(client, admin)
    ask = say(client, admin, cid, "Crea una routine per la notte")[-2]
    assert ask["type"] == "confirm" and ask["path"] == "/routines"
    assert client.get("/api/v1/routines", headers=admin).json()["items"] == []
    out = confirm(client, admin, cid, ask["id"], True)
    assert out[-1]["type"] == "done"
    assert client.get("/api/v1/routines", headers=admin).json()["items"][0]["name"] == "Buonanotte"

    ask = say(client, admin, cid, "Metti il tema scuro")[-2]
    confirm(client, admin, cid, ask["id"], False)
    assert client.get("/api/v1/settings", headers=admin).json()["display"]["theme"] == "auto"
    ask = say(client, admin, cid, "Metti il tema scuro")[-2]
    confirm(client, admin, cid, ask["id"], True)
    assert client.get("/api/v1/settings", headers=admin).json()["display"]["theme"] == "dark"
    r = client.post(
        f"/api/v1/agent/conversations/{cid}/confirm",
        headers=admin,
        json={"confirmation_id": ask["id"], "approve": True},
    )
    assert r.json()["error"]["code"] == "agent_confirmation_expired"


def test_new_message_cancels_pending(client: TestClient, admin: dict[str, str]) -> None:
    cid = conversation(client, admin)
    say(client, admin, cid, "Crea una routine")
    assert say(client, admin, cid, "ciao")[-1] == {"type": "done"}
    assert client.get(f"/api/v1/agent/conversations/{cid}", headers=admin).json()["pending"] is None
    assert client.get("/api/v1/routines", headers=admin).json()["items"] == []


def test_agent_has_only_the_permissions_of_who_speaks(client: TestClient, admin: dict[str, str]) -> None:
    member = create_user(client, admin, "marco", "member")
    cid = conversation(client, member)
    assert client.get(f"/api/v1/agent/conversations/{cid}", headers=admin).status_code == 404
    ask = say(client, member, cid, "Metti il tema scuro")[-2]
    out = confirm(client, member, cid, ask["id"], True)
    assert {"type": "tool", "summary": "Imposto il tema scuro", "status": "failed"} in out
    assert client.get("/api/v1/settings", headers=admin).json()["display"]["theme"] == "auto"
    guest = create_user(client, admin, "ospite", "guest", allowed_device_ids=["led"])
    assert client.post("/api/v1/agent/conversations", headers=guest).status_code == 403


def test_daily_limit_and_unreachable_provider(client: TestClient, admin: dict[str, str], provider: str) -> None:
    config = {"enabled": True, "base_url": provider, "model": "m", "daily_limit": 1}
    client.put("/api/v1/agent/config", headers=admin, json=config)
    cid = conversation(client, admin)
    say(client, admin, cid, "ciao")
    assert say(client, admin, cid, "ciao")[-1]["code"] == "agent_daily_limit"
    config = {"enabled": True, "base_url": "http://127.0.0.1:9", "model": "m"}
    client.put("/api/v1/agent/config", headers=admin, json=config)
    assert say(client, admin, cid, "ciao")[-1]["code"] == "agent_provider_unreachable"
    client.put("/api/v1/agent/config", headers=admin, json={**config, "enabled": False})
    r = client.post(f"/api/v1/agent/conversations/{cid}/messages", headers=admin, json={"text": "ciao"})
    assert r.json()["error"]["code"] == "agent_disabled"


def test_tools_exclude_credentials_and_resolve_schemas(client: TestClient) -> None:
    tools = ApiTools(client.app)
    for method, path in (
        ("POST", "/auth/login"),
        ("POST", "/api-keys"),
        ("PUT", "/connectors/telegram/secrets"),
        ("PUT", "/settings/display-pin"),
        ("POST", "/system/backup"),
        ("PUT", "/agent/config"),
        ("GET", "/devices/../auth/me"),
    ):
        with pytest.raises(ToolError):
            tools.parse_call({"method": method, "path": path})
    body = tools.details(["POST /routines"])["POST /routines"]["body"]
    assert "triggers" in body["properties"]["definition"]["properties"]
    assert "$ref" not in json.dumps(body)
    ringing = tools.parse_call({"method": "GET", "path": "/alarms/ringing"})
    assert ringing.operation.path == "/alarms/ringing"
    assert not tools.parse_call({"method": "POST", "path": "/lists"}).needs_confirmation
    assert tools.parse_call({"method": "DELETE", "path": "/lists/x"}).needs_confirmation
    assert tools.parse_call({"method": "POST", "path": "/system/reboot"}).needs_confirmation
