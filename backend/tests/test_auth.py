from conftest import ADMIN, bearer, create_user, ctx_of, setup_admin
from fastapi.testclient import TestClient


def test_health_and_error_format(client: TestClient) -> None:
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    r = client.get("/api/v1/non-esiste")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"
    r = client.get("/api/v1/devices")
    assert r.status_code == 401
    assert r.json() == {"error": {"code": "auth_required", "message": "Accesso richiesto", "details": {}}}
    r = client.post("/api/v1/auth/login", json={"username": "x"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


def test_setup_creates_admin_only_once(client: TestClient) -> None:
    s = client.get("/api/v1/setup").json()
    assert s["has_admin"] is False and s["completed"] is False
    admin = setup_admin(client)
    r = client.post("/api/v1/setup/admin", json={"username": "altro", "password": "password-lunga-2"})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "setup_already_done"
    r = client.put("/api/v1/setup/location", headers=admin, json={"name": "Casa", "latitude": 45.0, "longitude": 9.0})
    assert r.status_code == 200 and r.json()["steps"]["location"] is True
    r = client.post("/api/v1/setup/complete", headers=admin)
    assert r.json()["completed"] is True
    assert client.get("/api/v1/health").json()["setup_completed"] is True


def test_guest_cannot_change_settings(client: TestClient) -> None:
    admin = setup_admin(client)
    guest = create_user(client, admin, "ospite", "guest")
    member = create_user(client, admin, "marco", "member")
    body = {"home_name": "Casa al mare"}
    r = client.patch("/api/v1/settings", headers=guest, json=body)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "forbidden"
    assert client.patch("/api/v1/settings", headers=member, json=body).status_code == 403
    assert client.put("/api/v1/settings/display-pin", headers=guest, json={"pin": "1234"}).status_code == 403
    assert client.get("/api/v1/users", headers=guest).status_code == 403
    assert client.get("/api/v1/users", headers=member).status_code == 403
    assert client.post("/api/v1/rooms", headers=guest, json={"name": "Bagno"}).status_code == 403
    assert client.get("/api/v1/system/audit", headers=member).status_code == 403
    r = client.patch("/api/v1/settings", headers=admin, json=body)
    assert r.status_code == 200 and r.json()["home_name"] == "Casa al mare"
    audit = client.get("/api/v1/system/audit", headers=admin, params={"action": "settings."}).json()["items"]
    assert audit[0]["actor"] == ADMIN["username"]


def test_guest_sees_only_allowed_devices(client: TestClient) -> None:
    admin = setup_admin(client)
    guest = create_user(client, admin, "ospite", "guest", allowed_device_ids=[])
    assert client.get("/api/v1/devices", headers=admin).json()["items"][0]["id"] == "led"
    assert client.get("/api/v1/devices", headers=guest).json()["items"] == []
    assert client.get("/api/v1/devices/led", headers=guest).status_code == 404
    r = client.post("/api/v1/devices/led/commands", headers=guest, json={"capability": "switch", "value": True})
    assert r.status_code == 404
    uid = client.get("/api/v1/users", headers=admin).json()["items"][1]["id"]
    client.patch(f"/api/v1/users/{uid}", headers=admin, json={"allowed_device_ids": ["led"]})
    assert [d["id"] for d in client.get("/api/v1/devices", headers=guest).json()["items"]] == ["led"]


def test_refresh_rotation_and_reuse_detection(client: TestClient) -> None:
    setup_admin(client)
    r = client.post("/api/v1/auth/login", json={**ADMIN, "device_name": "iPhone di prova"})
    first = r.json()
    assert first["access_token"] and first["refresh_token"].startswith("lr_")
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert r.status_code == 200
    second = r.json()
    assert second["refresh_token"] != first["refresh_token"]
    assert second["session_id"] == first["session_id"]
    assert client.get("/api/v1/auth/me", headers=bearer(second["access_token"])).status_code == 200
    # il token vecchio riusato: qualcuno l'ha copiato, la sessione si revoca
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_revoked"
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": second["refresh_token"]})
    assert r.status_code == 401
    r = client.get("/api/v1/auth/me", headers=bearer(second["access_token"]))
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_revoked"


def test_sessions_are_per_device_and_revocable(client: TestClient) -> None:
    setup_admin(client)
    a = client.post("/api/v1/auth/login", json={**ADMIN, "device_name": "Mac"}).json()
    b = client.post("/api/v1/auth/login", json={**ADMIN, "device_name": "iPhone"}).json()
    sessions = client.get("/api/v1/sessions", headers=bearer(a["access_token"])).json()["items"]
    names = {s["device_name"] for s in sessions}
    assert {"Mac", "iPhone"} <= names
    r = client.delete(f"/api/v1/sessions/{b['session_id']}", headers=bearer(a["access_token"]))
    assert r.status_code == 204
    assert client.get("/api/v1/auth/me", headers=bearer(b["access_token"])).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": b["refresh_token"]}).status_code == 401
    assert client.post("/api/v1/auth/logout", headers=bearer(a["access_token"])).status_code == 204
    assert client.get("/api/v1/auth/me", headers=bearer(a["access_token"])).status_code == 401


def test_cookie_login_requires_csrf(client: TestClient) -> None:
    setup_admin(client)
    r = client.post("/api/v1/auth/login", json={**ADMIN, "use_cookies": True})
    body = r.json()
    assert body["access_token"] is None and body["refresh_token"] is None
    csrf = body["csrf_token"]
    set_cookie = r.headers.get_list("set-cookie")
    access = [c for c in set_cookie if c.startswith("luma_access=")][0].lower()
    assert "httponly" in access and "samesite=strict" in access and "path=/api" in access
    assert client.cookies.get("luma_csrf") == csrf
    # lettura senza CSRF: va
    assert client.get("/api/v1/rooms").status_code == 200
    # modifica senza intestazione: rifiutata
    r = client.post("/api/v1/rooms", json={"name": "Cucina"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"
    r = client.post("/api/v1/rooms", json={"name": "Cucina"}, headers={"X-CSRF-Token": "sbagliato"})
    assert r.status_code == 403
    r = client.post("/api/v1/rooms", json={"name": "Cucina"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 201
    # rinnovo con il cookie: anche lui chiede il CSRF
    assert client.post("/api/v1/auth/refresh", json={}).status_code == 403
    r = client.post("/api/v1/auth/refresh", json={}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200 and r.json()["csrf_token"] == csrf
    r = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 204
    assert client.get("/api/v1/rooms").status_code == 401


def test_kiosk_header_and_pin(client: TestClient) -> None:
    admin = setup_admin(client)
    client.post("/api/v1/setup/complete", headers=admin)
    kiosk = {"X-Luma-Listener": "kiosk"}
    me = client.get("/api/v1/auth/me", headers=kiosk).json()
    assert me["role"] == "display" and me["kind"] == "kiosk" and me["unlocked"] is False
    assert client.get("/api/v1/devices", headers=kiosk).status_code == 200
    assert client.patch("/api/v1/settings", headers=kiosk, json={"home_name": "x"}).status_code == 403
    r = client.post("/api/v1/auth/kiosk/unlock", headers=kiosk, json={"pin": "1234"})
    assert r.json()["error"]["code"] == "pin_not_set"
    client.put("/api/v1/settings/display-pin", headers=admin, json={"pin": "2468"})
    r = client.post("/api/v1/auth/kiosk/unlock", headers=kiosk, json={"pin": "1111"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "pin_invalid"
    r = client.post("/api/v1/auth/kiosk/unlock", headers=kiosk, json={"pin": "2468"})
    assert r.status_code == 200 and r.json()["unlocked"] is True
    assert client.patch("/api/v1/settings", headers=kiosk, json={"home_name": "x"}).status_code == 200
    # Una sostituzione del PIN revoca subito lo sblocco precedente.
    pin = "".join(str(i) for i in range(8))
    assert client.put("/api/v1/settings/display-pin", headers=admin, json={"pin": pin}).status_code == 204
    assert client.patch("/api/v1/settings", headers=kiosk, json={"home_name": "y"}).status_code == 403
    assert client.post("/api/v1/auth/kiosk/unlock", headers=kiosk, json={"pin": pin}).status_code == 200
    client.post("/api/v1/auth/kiosk/lock", headers=kiosk)
    assert client.patch("/api/v1/settings", headers=kiosk, json={"home_name": "y"}).status_code == 403
    # un browser non può dichiararsi kiosk se il backend non si fida dell'intestazione
    ctx_of(client).settings.trust_listener_header = False
    assert client.get("/api/v1/devices", headers=kiosk).status_code == 401


def test_kiosk_is_admin_during_first_setup(client: TestClient) -> None:
    kiosk = {"X-Luma-Listener": "kiosk"}
    setup_admin(client)
    r = client.put("/api/v1/setup/location", headers=kiosk, json={"latitude": 45.4, "longitude": 9.2})
    assert r.status_code == 200
    assert client.post("/api/v1/setup/complete", headers=kiosk).status_code == 200
    r = client.put("/api/v1/setup/location", headers=kiosk, json={"latitude": 45.4, "longitude": 9.2})
    assert r.status_code == 403


def test_pin_attempts_are_limited(client: TestClient) -> None:
    admin = setup_admin(client)
    client.post("/api/v1/setup/complete", headers=admin)
    client.put("/api/v1/settings/display-pin", headers=admin, json={"pin": "2468"})
    kiosk = {"X-Luma-Listener": "kiosk"}
    codes = [
        client.post("/api/v1/auth/kiosk/unlock", headers=kiosk, json={"pin": "0000"}).status_code for _ in range(6)
    ]
    assert codes[:5] == [401] * 5 and codes[5] == 429


def test_login_rate_limit(client: TestClient) -> None:
    setup_admin(client)
    codes = [
        client.post("/api/v1/auth/login", json={"username": "anna", "password": "sbagliata"}).status_code
        for _ in range(9)
    ]
    assert codes[:8] == [401] * 8
    assert codes[8] == 429
    r = client.post("/api/v1/auth/login", json=ADMIN)
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_api_key(client: TestClient) -> None:
    admin = setup_admin(client)
    r = client.post("/api/v1/api-keys", headers=admin, json={"name": "script"})
    assert r.status_code == 201
    key = r.json()["key"]
    assert key.startswith("lk_")
    assert client.get("/api/v1/devices", headers=bearer(key)).status_code == 200
    assert client.post("/api/v1/api-keys", headers=bearer(key), json={"name": "altra"}).status_code == 403
    listed = client.get("/api/v1/api-keys", headers=admin).json()["items"]
    assert "key" not in listed[0]
    client.delete(f"/api/v1/api-keys/{r.json()['id']}", headers=admin)
    assert client.get("/api/v1/devices", headers=bearer(key)).status_code == 401


def test_iphone_pairing_code_is_single_use(client: TestClient) -> None:
    admin = setup_admin(client)
    r = client.post("/api/v1/auth/pairing", headers=admin, json={})
    assert r.status_code == 201
    data = r.json()
    assert data["api_url"] == "https://luma.example.test"
    assert data["qr_payload"].startswith("luma://pair?api=https%3A%2F%2Fluma.example.test&code=")
    r = client.post("/api/v1/auth/pairing/redeem", json={"code": data["code"], "device_name": "iPhone di Anna"})
    assert r.status_code == 200
    assert client.get("/api/v1/auth/me", headers=bearer(r.json()["access_token"])).json()["kind"] == "app"
    r = client.post("/api/v1/auth/pairing/redeem", json={"code": data["code"]})
    assert r.status_code == 400 and r.json()["error"]["code"] == "pairing_code_invalid"
    # il display sbloccato può generare il QR per un account preciso
    kiosk = {"X-Luma-Listener": "kiosk"}
    uid = client.get("/api/v1/users/me", headers=admin).json()["id"]
    assert client.post("/api/v1/auth/pairing", headers=kiosk, json={"user_id": uid}).status_code == 201


def test_last_admin_cannot_be_removed(client: TestClient) -> None:
    admin = setup_admin(client)
    uid = client.get("/api/v1/users/me", headers=admin).json()["id"]
    r = client.patch(f"/api/v1/users/{uid}", headers=admin, json={"role": "member"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "last_admin"


def test_password_change_revokes_sessions(client: TestClient) -> None:
    admin = setup_admin(client)
    other = client.post("/api/v1/auth/login", json=ADMIN).json()
    r = client.post(
        "/api/v1/users/me/password",
        headers=admin,
        json={"current_password": ADMIN["password"], "new_password": "nuova-password-1"},
    )
    assert r.status_code == 204
    assert client.get("/api/v1/auth/me", headers=bearer(other["access_token"])).status_code == 401
    assert (
        client.post("/api/v1/auth/login", json={"username": "anna", "password": "nuova-password-1"}).status_code == 200
    )


def test_reset_password_from_command_line(client: TestClient, settings, monkeypatch) -> None:
    import luma.config
    from luma.__main__ import main

    admin = setup_admin(client)
    monkeypatch.setattr(luma.config, "Settings", lambda: settings)
    monkeypatch.setattr("getpass.getpass", lambda prompt="": "password-nuova-1")
    assert main(["reset-password", "nessuno"]) == 1
    assert main(["reset-password", ADMIN["username"]]) == 0

    assert client.get("/api/v1/auth/me", headers=admin).status_code == 401
    r = client.post("/api/v1/auth/login", json=ADMIN)
    assert r.json()["error"]["code"] == "invalid_credentials"
    r = client.post("/api/v1/auth/login", json={"username": ADMIN["username"], "password": "password-nuova-1"})
    assert r.status_code == 200
