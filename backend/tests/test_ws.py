"""WebSocket: fotografia, patch numerate, ripresa, filtri per ruolo."""

import pytest
from conftest import create_user, ctx_of, make_settings, setup_admin
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect


def token_of(headers: dict[str, str]) -> str:
    return headers["Authorization"].split()[1]


def receive_until(ws, pred, limit: int = 50):  # noqa: ANN001
    for _ in range(limit):
        msg = ws.receive_json()
        if pred(msg):
            return msg
    raise AssertionError("messaggio non arrivato")


def test_requires_auth(client: TestClient) -> None:
    with client.websocket_connect("/api/v1/ws") as ws:
        try:
            ws.receive_json()
        except Exception as exc:  # WebSocketDisconnect
            assert getattr(exc, "code", None) == 4401
        else:
            raise AssertionError("doveva chiudere")


def test_snapshot_patch_and_resume(client: TestClient) -> None:
    admin = setup_admin(client)
    t = token_of(admin)
    with client.websocket_connect(f"/api/v1/ws?token={t}") as ws:
        snap = ws.receive_json()
        assert snap["type"] == "snapshot"
        assert set(snap["state"]) >= {
            "devices",
            "rooms",
            "nodes",
            "connectors",
            "routines",
            "system",
            "media",
            "alarms",
        }
        assert "led" in snap["state"]["devices"]
        client.post("/api/v1/rooms", headers=admin, json={"name": "Cucina"})
        msg = receive_until(ws, lambda m: m["type"] == "patch" and m["path"] == "rooms/cucina")
        assert msg["value"]["name"] == "Cucina"
        last = msg["seq"]
        assert last > snap["seq"]
    # modifiche mentre il client è scollegato
    client.post("/api/v1/rooms", headers=admin, json={"name": "Bagno"})
    client.patch("/api/v1/rooms/cucina", headers=admin, json={"name": "Cucina grande"})
    with client.websocket_connect(f"/api/v1/ws?token={t}&resume={last}") as ws:
        first = ws.receive_json()
        assert first["type"] == "patch", "con resume non deve arrivare una fotografia"
        got = [first]
        while len(got) < 2:
            got.append(ws.receive_json())
        paths = {m["path"]: m for m in got}
        assert paths["rooms/bagno"]["value"]["name"] == "Bagno"
        assert paths["rooms/cucina"]["value"]["name"] == "Cucina grande"
        assert all(m["seq"] > last for m in got)
        # resume chiesto con un messaggio: già aggiornato, nessun invio; poi ping
        ws.send_json({"type": "resume", "seq": ctx_of(client).state.seq})
        ws.send_json({"type": "ping"})
        pong = ws.receive_json()
        assert pong["type"] == "pong" and pong["seq"] == ctx_of(client).state.seq


def test_resume_too_old_gets_snapshot(tmp_path) -> None:  # noqa: ANN001
    from luma.app import create_app

    app = create_app(make_settings(tmp_path, ws_buffer_size=5), configure_logs=False)
    with TestClient(app) as client:
        admin = setup_admin(client)
        for i in range(10):
            client.post("/api/v1/rooms", headers=admin, json={"name": f"Stanza {i}"})
        with client.websocket_connect(f"/api/v1/ws?token={token_of(admin)}&resume=1") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "snapshot"
            assert "stanza-9" in msg["state"]["rooms"]


def test_patches_are_coalesced(client: TestClient) -> None:
    admin = setup_admin(client)
    ctx = ctx_of(client)
    ctx.settings.ws_batch_ms = 200
    with client.websocket_connect(f"/api/v1/ws?token={token_of(admin)}") as ws:
        ws.receive_json()

        async def burst() -> None:
            for v in range(20):
                ctx.state.set("system/test_counter", v)
            ctx.state.set("system/marker", True)

        client.portal.call(burst)
        got = []
        while True:
            m = ws.receive_json()
            got.append(m)
            if m.get("path") == "system/marker":
                break
        counters = [m for m in got if m.get("path") == "system/test_counter"]
        assert len(counters) == 1 and counters[0]["value"] == 19


def test_guest_snapshot_is_filtered(client: TestClient) -> None:
    admin = setup_admin(client)
    guest = create_user(client, admin, "ospite", "guest")
    with client.websocket_connect(f"/api/v1/ws?token={token_of(guest)}") as ws:
        snap = ws.receive_json()
        assert snap["state"]["devices"] == {}
        assert snap["state"]["nodes"] == {}
        assert snap["state"]["system"] == {}
        ctx_of(client)
        client.post("/api/v1/rooms", headers=admin, json={"name": "Sala"})
        msg = receive_until(ws, lambda m: m["type"] == "patch")
        assert msg["path"] == "rooms/sala"


def test_cookie_websocket_checks_origin(client: TestClient) -> None:
    setup_admin(client)
    r = client.post(
        "/api/v1/auth/login", json={"username": "anna", "password": "password-lunga-1", "use_cookies": True}
    )
    # Il client di test non passa i cookie al WebSocket: li mandiamo come farebbe il browser.
    cookie = f"luma_access={r.cookies['luma_access']}"
    with client.websocket_connect(
        "ws://hub.test/api/v1/ws", headers={"Origin": "http://hub.test", "Cookie": cookie}
    ) as ws:
        assert ws.receive_json()["type"] == "snapshot"
    # Il rifiuto può arrivare all'apertura o alla prima lettura, secondo la versione di Starlette.
    with pytest.raises(WebSocketDisconnect) as rifiuto:
        with client.websocket_connect(
            "ws://hub.test/api/v1/ws", headers={"Origin": "https://malevolo.example", "Cookie": cookie}
        ) as ws:
            ws.receive_json()
    assert rifiuto.value.code == 4403


def test_resume_preserves_changes_during_send() -> None:
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from luma.api.routes.ws import _Conn
    from luma.core.permissions import Principal, Role
    from luma.core.state import StateStore

    async def prova() -> None:
        state = StateStore()
        principal = Principal(user_id="display", username="display", role=Role.display, kind="kiosk")
        ws = AsyncMock()
        conn = _Conn(ws, SimpleNamespace(state=state), principal)
        state.set("devices/led/state/on", True)
        ultimo = state.seq

        async def durante_invio(_: str) -> None:
            state.set("devices/led/state/on", False)

        ws.send_text.side_effect = durante_invio
        await conn.resume(0)
        assert conn.last_seq == ultimo
        assert conn.sub.queue.get_nowait().seq == ultimo + 1

    asyncio.run(prova())
