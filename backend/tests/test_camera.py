"""Telecamera: clip dal nodo, conservazione, permessi, diretta attraverso go2rtc."""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

import httpx
import pytest
from conftest import create_user, ctx_of, make_settings, run, setup_admin
from fastapi.testclient import TestClient
from luma.app import create_app
from test_nodes import GATEWAY_CFG, approve, enroll

DAY = 86400


@pytest.fixture
def camera(client: TestClient) -> dict[str, Any]:
    """Nodo n1 con telecamera: intestazioni dell'amministratore e del nodo."""
    admin = setup_admin(client)
    claim = enroll(client)
    approve(client, admin, claim, GATEWAY_CFG)
    token = client.get(f"/api/v1/nodes/enroll/{claim}").json()["credentials"]["api_token"]
    return {"admin": admin, "node": {"Authorization": f"Bearer {token}"}}


def send_clip(client: TestClient, node: dict[str, str], at: float | None = None, video: bytes = b"video") -> Any:
    at = at or time.time()
    return client.post(
        "/api/v1/nodes/n1/clips",
        headers=node,
        data={"id": f"n1-{int(at)}", "started_at": at, "duration_s": 12.5},
        files={"video": ("clip.mp4", video), "thumbnail": ("clip.jpg", b"miniatura")},
    )


def clips(client: TestClient, who: dict[str, str]) -> list[dict[str, Any]]:
    r = client.get("/api/v1/camera/n1/clips", headers=who)
    assert r.status_code == 200, r.text
    return r.json()["items"]


def test_clip_from_node(client: TestClient, camera: dict[str, Any]) -> None:
    admin, node = camera["admin"], camera["node"]
    at = time.time() - 60
    assert send_clip(client, admin, at).status_code == 401  # serve il token del nodo
    r = send_clip(client, node, at, b"0123456789")
    assert r.status_code == 201, r.text
    assert send_clip(client, node, at).json() == r.json()  # rimandata: resta la prima
    [clip] = clips(client, admin)
    assert clip["duration_s"] == 12.5 and clip["size_bytes"] == 10
    video = client.get(clip["video_url"], headers={**admin, "Range": "bytes=2-4"})
    assert video.status_code == 206 and video.content == b"234"
    assert client.get(clip["thumbnail_url"], headers=admin).content == b"miniatura"
    state = client.get("/api/v1/devices/n1", headers=admin).json()["state"]
    assert datetime.fromisoformat(state["last_clip_at"]).timestamp() == pytest.approx(at, abs=1)

    guest = create_user(client, admin, "ospite", "guest")
    assert client.get(clip["video_url"], headers=guest).status_code == 404
    assert client.get("/api/v1/camera/n1/clips", headers=guest).status_code == 404
    member = create_user(client, admin, "carla", "member")
    assert client.delete(f"/api/v1/camera/clips/{clip['id']}", headers=member).status_code == 403
    assert client.delete(f"/api/v1/camera/clips/{clip['id']}", headers=admin).status_code == 204
    assert clips(client, admin) == [] and not list(ctx_of(client).clips._folder.iterdir())


def test_node_token_dies_with_the_node(client: TestClient, camera: dict[str, Any]) -> None:
    assert client.delete("/api/v1/nodes/n1", headers=camera["admin"]).status_code == 204
    assert send_clip(client, camera["node"]).status_code == 401
    approve(client, camera["admin"], enroll(client, "222222"), GATEWAY_CFG, "222222")
    assert send_clip(client, camera["node"]).status_code == 401  # nuovo nodo, nuovo token


def test_clips_are_pruned(client: TestClient, camera: dict[str, Any]) -> None:
    admin, node = camera["admin"], camera["node"]
    now = time.time()
    send_clip(client, node, now - 20 * DAY)
    assert clips(client, admin) == []  # oltre i 14 giorni
    for days in (5, 3, 1):
        send_clip(client, node, now - days * DAY)
    r = client.patch("/api/v1/settings", headers=admin, json={"clips_keep_days": 4})
    assert r.json()["clips_keep_days"] == 4 and len(clips(client, admin)) == 2
    ctx_of(client).clips._max_bytes = 12  # due clip da 5 byte e una terza non ci stanno
    send_clip(client, node, now)
    assert [c["id"] for c in clips(client, admin)] == [f"n1-{int(now)}", f"n1-{int(now - DAY)}"]


def test_record_motion_changes_the_node_configuration(client: TestClient, camera: dict[str, Any]) -> None:
    admin = camera["admin"]
    assert client.get("/api/v1/devices/n1", headers=admin).json()["state"]["record_motion"] is True
    body = {"capability": "camera", "value": {"record_motion": False}}
    r = client.post("/api/v1/devices/n1/commands", headers=admin, json=body)
    assert r.json()["status"] == "confirmed", r.text
    assert client.get("/api/v1/devices/n1", headers=admin).json()["state"]["record_motion"] is False
    node = client.get("/api/v1/nodes/n1", headers=admin).json()
    assert node["desired_rev"] == 2 and node["desired_config"]["modules"]["camera"]["record_motion"] is False
    body["value"] = {"altro": 1}
    r = client.post("/api/v1/devices/n1/commands", headers=admin, json=body)
    assert r.json()["status"] == "failed"


def test_record_on_request(client: TestClient, camera: dict[str, Any]) -> None:
    r = client.post("/api/v1/camera/n1/record", headers=camera["admin"], json={"seconds": 20})
    assert r.status_code == 202, r.text
    [command, *_] = client.get("/api/v1/commands", headers=camera["admin"]).json()["items"]
    assert command["name"] == "camera_record" and command["value"] == {"seconds": 20}


def test_live_video_goes_through_go2rtc(client: TestClient, camera: dict[str, Any], monkeypatch) -> None:
    seen: list[tuple[str, str, bytes]] = []

    async def media(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url.raw_path, "ascii"), await request.aread()))
        if request.url.path == "/api/webrtc":
            return httpx.Response(200, json={"type": "answer", "sdp": "risposta"})
        return httpx.Response(200, content=b"\xff\xd8\xff")

    real = httpx.AsyncClient
    monkeypatch.setattr(
        "luma.camera.service.httpx.AsyncClient", lambda **kw: real(transport=httpx.MockTransport(media), **kw)
    )
    admin = camera["admin"]
    r = client.get("/api/v1/camera/n1/frame", headers=admin)
    assert r.headers["content-type"] == "image/jpeg" and r.content == b"\xff\xd8\xff"
    r = client.post("/api/v1/camera/n1/webrtc", headers=admin, json={"sdp": "offerta"})
    assert r.json() == {"sdp": "risposta"}
    assert client.post("/api/v1/nodes/n1/video", headers=camera["node"], content=b"ts").status_code == 204
    assert client.post("/api/v1/nodes/n1/video", headers=admin, content=b"ts").status_code == 401
    assert [(m, p) for m, p, _ in seen] == [
        ("GET", "/api/frame.jpeg?src=camera_n1"),
        ("POST", "/api/webrtc?src=camera_n1"),
        ("POST", "/api/stream.ts?dst=camera_n1"),
    ]
    assert seen[2][2] == b"ts"


def test_hub_webcam(tmp_path, monkeypatch) -> None:
    """Webcam dell'hub: diretta da go2rtc, comandi e clip attraverso vision, gesti che fanno partire le routine."""
    seen: list[str] = []

    async def services(request: httpx.Request) -> httpx.Response:
        seen.append(f"{request.method} {request.url.host}{str(request.url.raw_path, 'ascii')}")
        if request.url.path == "/events":
            return httpx.Response(200, content=b'{"type": "ready"}\n')
        if request.url.path.endswith(".mp4"):
            return httpx.Response(200, content=b"video")
        if request.url.path == "/api/stream.mjpeg":
            return httpx.Response(200, stream=httpx.ByteStream(b"\xff\xd8\xff"))
        return httpx.Response(200, content=b"\xff\xd8\xff")

    real = httpx.AsyncClient
    fake = lambda **kw: real(transport=httpx.MockTransport(services), **kw)  # noqa: E731
    monkeypatch.setattr("luma.camera.service.httpx.AsyncClient", fake)
    monkeypatch.setattr("luma.camera.hub.httpx.AsyncClient", fake)
    app = create_app(make_settings(tmp_path, hub_camera="/dev/video0"), configure_logs=False)
    with TestClient(app, base_url="http://hub.test") as client:
        admin = setup_admin(client)
        hub = client.get("/api/v1/devices/hub", headers=admin).json()
        assert hub["capabilities"] == ["camera", "motion", "room_dark"] and hub["state"]["record_motion"] is True
        assert client.get("/api/v1/camera/hub/frame", headers=admin).status_code == 200
        r = client.get("/api/v1/camera/hub/stream.mjpeg", headers=admin)
        assert r.status_code == 200 and r.content == b"\xff\xd8\xff"
        assert "GET media/api/stream.mjpeg?src=camera_hub" in seen

        r = client.post("/api/v1/camera/hub/record", headers=admin, json={"seconds": 10})
        assert r.status_code == 202 and r.json()["status"] == "confirmed"
        command = {"capability": "camera", "value": {"record_motion": False}}
        r = client.post("/api/v1/devices/hub/commands", headers=admin, json=command)
        assert r.json()["status"] == "confirmed"
        # l'audio delle clip è spento finché non lo si accende
        assert hub["state"]["record_audio"] is False
        command = {"capability": "camera", "value": {"record_audio": True}}
        assert client.post("/api/v1/devices/hub/commands", headers=admin, json=command).json()["status"] == "confirmed"
        assert "POST vision/record-audio?on=1" in seen
        run(client, ctx_of(client).hub_camera.handle, {"type": "audio", "error": "Il microfono non risponde"})
        state = client.get("/api/v1/devices/hub", headers=admin).json()["state"]
        assert state["record_audio"] is True and state["audio_error"] == "Il microfono non risponde"
        assert client.post("/api/v1/camera/hub/debug", headers=admin, json={"seconds": 30}).status_code == 204
        assert "POST vision/record?seconds=10" in seen
        assert "POST vision/record-motion?on=0" in seen
        assert "POST vision/analyze?seconds=30" in seen

        body = {
            "name": "Pollice",
            "definition": {
                "triggers": [{"type": "gesture", "params": {"gesture": "pollice_su"}}],
                "actions": [{"type": "notify", "params": {"text": "visto"}}],
                "options": {"cooldown_s": 0},
            },
        }
        routine = client.post("/api/v1/routines", headers=admin, json=body).json()["id"]
        hub_camera = ctx_of(client).hub_camera
        run(client, hub_camera.handle, {"type": "motion", "active": True})
        run(client, hub_camera.handle, {"type": "gesture", "name": "pollice_su"})
        run(client, hub_camera.handle, {"type": "clip", "id": "hub-1", "started_at": time.time(), "duration_s": 6.0})
        state = client.get("/api/v1/devices/hub", headers=admin).json()["state"]
        assert state["motion"] is True and state["gesture"] == "pollice_su" and state["last_clip_at"]
        for _ in range(50):
            if client.get(f"/api/v1/routines/{routine}/runs", headers=admin).json():
                break
            time.sleep(0.1)
        assert client.get(f"/api/v1/routines/{routine}/runs", headers=admin).json()
        [clip] = client.get("/api/v1/camera/hub/clips", headers=admin).json()["items"]
        assert clip["id"] == "hub-1" and "DELETE vision/clips/hub-1" in seen

        # luce della stanza, smorzata: buia sotto 25, di nuovo chiara solo sopra 40
        def hub_state() -> dict[str, Any]:
            return client.get("/api/v1/devices/hub", headers=admin).json()["state"]

        run(client, hub_camera.handle, {"type": "light", "level": 80})
        assert hub_state()["ambient_light"] == 80 and hub_state()["room_dark"] is False
        for _ in range(4):  # 80 → 56 → 39 → 27 → 19
            run(client, hub_camera.handle, {"type": "light", "level": 0})
        assert hub_state()["room_dark"] is True
        run(client, hub_camera.handle, {"type": "light", "level": 70})  # 19 → 34: resta buia
        assert hub_state()["room_dark"] is True
        run(client, hub_camera.handle, {"type": "light", "level": 70})  # 34 → 45
        assert hub_state()["room_dark"] is False

        # senza la variabile, al prossimo avvio la webcam sparisce
        ctx_of(client).settings.hub_camera = ""
        run(client, hub_camera.start)
        assert client.get("/api/v1/devices/hub", headers=admin).status_code == 404


def test_hub_detection_sends_the_event_video_on_telegram(tmp_path, monkeypatch) -> None:
    """La webcam riconosce una mano: la routine registra una clip e la manda su Telegram."""
    from luma.connectors.types import telegram
    from luma.routines import actions
    from test_connector_types import FakeTelegram

    async def services(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/events":
            return httpx.Response(200, content=b'{"type": "ready"}\n')
        if request.url.path.endswith(".mp4"):
            return httpx.Response(200, content=b"video-mano")
        return httpx.Response(200, content=b"\xff\xd8\xff")

    real = httpx.AsyncClient
    fake_http = lambda **kw: real(transport=httpx.MockTransport(services), **kw)  # noqa: E731
    monkeypatch.setattr("luma.camera.hub.httpx.AsyncClient", fake_http)
    fake = FakeTelegram()
    videos: list[bytes] = []

    async def call(self: Any, method: str, data: Any = None, files: Any = None) -> Any:
        if method == "sendVideo":
            videos.append(files["video"][1])
        return await fake.call(self, method, data, files)

    monkeypatch.setattr(telegram.TelegramConnector, "_call", call)
    monkeypatch.setattr(actions, "CLIP_POLL_S", 0.1)
    app = create_app(make_settings(tmp_path, hub_camera="/dev/video0"), configure_logs=False)
    with TestClient(app, base_url="http://hub.test") as client:
        admin = setup_admin(client)
        r = client.post("/api/v1/connectors", headers=admin, json={"type": "telegram", "secrets": {"bot_token": "1:x"}})
        assert r.status_code == 201
        for _ in range(50):
            r = client.post(
                "/api/v1/connectors/telegram/actions/add_chat", headers=admin, json={"params": {"chat": "-1001"}}
            )
            if r.status_code == 200:
                break
            time.sleep(0.1)
        blocks = client.get("/api/v1/routines/blocks", headers=admin).json()
        assert "camera_detection" in [b["type"] for b in blocks["triggers"]]
        body = {
            "name": "Mano",
            "definition": {
                "triggers": [{"type": "camera_detection", "params": {"object": "mano"}}],
                "actions": [{"type": "telegram", "params": {"text": "Una mano", "video": True, "video_seconds": 5}}],
                "options": {"cooldown_s": 0},
            },
        }
        assert client.post("/api/v1/routines", headers=admin, json=body).status_code == 201
        hub_camera = ctx_of(client).hub_camera
        run(client, hub_camera.handle, {"type": "presence", "people": 1})  # una persona: non è la mano
        state = client.get("/api/v1/devices/hub", headers=admin).json()["state"]
        assert state["detected"] == "persona"
        run(client, hub_camera.handle, {"type": "hand"})
        time.sleep(0.5)  # la routine chiede una clip di 5 secondi e aspetta che venga salvata
        assert not videos
        run(client, hub_camera.handle, {"type": "clip", "id": "hub-2", "started_at": time.time(), "duration_s": 5.0})
        for _ in range(50):
            if videos:
                break
            time.sleep(0.1)
        assert videos == [b"video-mano"] and ("sendVideo", "Una mano") in fake.sent and fake.to[-1] == -1001
