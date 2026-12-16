import asyncio
import base64
import json
import os
import stat
import threading
from pathlib import Path

import pytest
from conftest import ctx_of, make_settings, run, setup_admin
from fastapi.testclient import TestClient
from luma.app import create_app
from luma.errors import LumaError
from luma.system.hostd import HostdClient
from luma.system.tunnel import validate_token

FAKE_TOKEN = base64.b64encode(
    json.dumps(
        {
            "a": "account-tag-di-prova",
            "t": "11111111-2222-3333-4444-555555555555",
            "s": "c2VncmV0by1kaS1wcm92YS1sdW5nbw==",
        }
    ).encode()
).decode()


class FakeHostd:
    """Server di prova sullo stesso protocollo JSON a righe di luma-hostd."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.requests: list[dict] = []
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        line = await reader.readline()
        req = json.loads(line)
        self.requests.append(req)
        cmd, args = req["cmd"], req.get("args") or {}
        if cmd == "network_status":
            resp = {"id": req["id"], "ok": True, "result": {"state": "online", "link": "ethernet", "internet": True}}
        elif cmd == "wifi_connect" and args.get("password") != "giusta-123":
            resp = {"id": req["id"], "ok": False, "error": {"code": "wrong_password", "message": "Password errata"}}
        else:
            resp = {"id": req["id"], "ok": True, "result": {"cmd": cmd, "args": args}}
        writer.write((json.dumps(resp) + "\n").encode())
        await writer.drain()
        writer.close()

    def __enter__(self) -> "FakeHostd":
        self.thread.start()
        fut = asyncio.run_coroutine_threadsafe(asyncio.start_unix_server(self._handle, path=str(self.path)), self.loop)
        self.server = fut.result(5)
        return self

    def __exit__(self, *exc: object) -> None:
        self.loop.call_soon_threadsafe(self.server.close)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)


def test_hostd_commands(tmp_path: Path) -> None:
    sock = tmp_path / "h.sock"
    app = create_app(make_settings(tmp_path, hostd_socket=sock), configure_logs=False)
    with FakeHostd(sock) as fake, TestClient(app) as client:
        admin = setup_admin(client)
        r = client.get("/api/v1/system/network", headers=admin)
        assert r.status_code == 200 and r.json()["result"]["state"] == "online"
        r = client.post(
            "/api/v1/system/network/wifi/connect", headers=admin, json={"ssid": "Casa", "password": "sbagliata1"}
        )
        assert r.status_code == 422 and r.json()["error"]["code"] == "wifi_wrong_password"
        r = client.post(
            "/api/v1/system/network/wifi/connect",
            headers=admin,
            json={"ssid": "Casa", "password": "giusta-123", "hidden": True},
        )
        assert r.status_code == 200
        assert client.put("/api/v1/system/display/brightness", headers=admin, json={"percent": 40}).status_code == 200
        assert client.post("/api/v1/system/services/mqtt/restart", headers=admin).status_code == 200
        assert client.post("/api/v1/system/services/sshd/restart", headers=admin).status_code == 422
        cmds = [r["cmd"] for r in fake.requests]
        assert {"network_status", "wifi_connect", "display_brightness", "service_restart"} <= set(cmds)
        assert fake.requests[-1]["args"] == {"name": "mqtt"}
        # la password non finisce nel registro
        audit = client.get("/api/v1/system/audit", headers=admin).text
        assert "giusta-123" not in audit
        run(client, ctx_of(client).system.refresh)
        assert ctx_of(client).state.get("system/network")["available"] is True


def test_hostd_unavailable(client: TestClient) -> None:
    admin = setup_admin(client)
    r = client.get("/api/v1/system/network", headers=admin)
    assert r.status_code == 503 and r.json()["error"]["code"] == "hostd_unavailable"
    with pytest.raises(LumaError):
        asyncio.run(HostdClient(Path("/nonexistent.sock"), 1).call("host_info"))


def test_tunnel_token(client: TestClient, settings) -> None:  # noqa: ANN001
    admin = setup_admin(client)
    assert validate_token(FAKE_TOKEN)["tunnel_id"].startswith("1111")
    r = client.put("/api/v1/system/tunnel", headers=admin, json={"token": "x" * 60})
    assert r.status_code == 422 and r.json()["error"]["code"] == "tunnel_token_invalid"
    r = client.put("/api/v1/system/tunnel", headers=admin, json={"token": FAKE_TOKEN})
    assert r.status_code == 200 and r.json()["configured"] is True and r.json()["connected"] is False
    path = settings.tunnel_token_file
    assert path.read_text().strip() == FAKE_TOKEN
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o640
    assert client.get("/api/v1/setup").json()["tunnel_configured"] is True
    assert client.delete("/api/v1/system/tunnel", headers=admin).json()["configured"] is False


def test_backup_and_restore(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    app = create_app(settings, configure_logs=False)
    with TestClient(app) as client:
        admin = setup_admin(client)
        client.post("/api/v1/rooms", headers=admin, json={"name": "Studio"})
        r = client.post("/api/v1/system/backup", headers=admin, json={"passphrase": "frase-di-prova"})
        assert r.status_code == 200 and r.content.startswith(b"LUMABK1\n")
        blob = r.content
        client.post("/api/v1/rooms", headers=admin, json={"name": "Dopo il backup"})
        bad = client.post(
            "/api/v1/system/restore", headers={**admin, "X-Luma-Backup-Passphrase": "sbagliata!!"}, content=blob
        )
        assert bad.status_code == 422 and bad.json()["error"]["code"] == "backup_passphrase_wrong"
        junk = client.post(
            "/api/v1/system/restore", headers={**admin, "X-Luma-Backup-Passphrase": "frase-di-prova"}, content=b"nulla"
        )
        assert junk.json()["error"]["code"] == "backup_invalid"
        ok = client.post(
            "/api/v1/system/restore", headers={**admin, "X-Luma-Backup-Passphrase": "frase-di-prova"}, content=blob
        )
        assert ok.status_code == 200 and ok.json()["staged"] is True and ok.json()["restart_requested"] is False
    # al riavvio il database torna quello del backup
    with TestClient(create_app(settings, configure_logs=False)) as client:
        r = client.post("/api/v1/auth/login", json={"username": "anna", "password": "password-lunga-1"})
        token = {"Authorization": "Bearer " + r.json()["access_token"]}
        rooms = [x["id"] for x in client.get("/api/v1/rooms", headers=token).json()["items"]]
        assert rooms == ["studio"]


def test_restore_on_new_hub_reencrypts_secrets(tmp_path: Path) -> None:
    """Il backup porta con sé la chiave vecchia: i segreti si ricifrano con quella del nuovo hub."""
    from luma.storage.crypto import KeyRing
    from luma.system import backup

    old = make_settings(tmp_path / "vecchio")
    with TestClient(create_app(old, configure_logs=False)) as client:
        admin = setup_admin(client)
        from tests_helpers import approve_lora_pair

        approve_lora_pair(client, admin)
        key_before = ctx_of(client).nodes.peers_payload("n1")["peers"][0]["key"]
        blob = client.post("/api/v1/system/backup", headers=admin, json={"passphrase": "frase-di-prova"}).content
    new = make_settings(tmp_path / "nuovo")
    new.data_dir.mkdir(parents=True)
    new_keys = KeyRing(os.urandom(32))
    backup.stage_restore(blob, "frase-di-prova", new.data_dir)
    new.secret_key_file.parent.mkdir(parents=True)
    new.secret_key_file.write_bytes(base64.b64encode(new_keys.master))
    with TestClient(create_app(new, configure_logs=False)) as client:
        assert ctx_of(client).nodes.peers_payload("n1")["peers"][0]["key"] == key_before
