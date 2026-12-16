"""Telecamera: clip dal nodo, conservazione, permessi, diretta attraverso go2rtc."""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

import httpx
import pytest
from conftest import create_user, ctx_of, setup_admin
from fastapi.testclient import TestClient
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
