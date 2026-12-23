"""Ogni operazione dell'API provata con ogni ruolo.

Le richieste hanno un corpo vuoto e identificativi inesistenti: chi ha il
permesso riceve 404, 422 o altro, chi non ce l'ha riceve sempre 401 o 403.
Una rotta nuova senza controllo fa fallire la prova.
"""

from __future__ import annotations

import re

from conftest import create_user, ctx_of, setup_admin
from fastapi.testclient import TestClient

Operation = tuple[str, str]

# Operazioni aperte a chiunque: si proteggono da sole o non dicono niente di riservato.
PUBLIC: set[Operation] = {
    ("POST", "/auth/login"),
    ("POST", "/auth/pairing/redeem"),
    ("GET", "/health"),
    ("POST", "/nodes/enroll"),
    ("GET", "/nodes/enroll/{claim_id}"),
    ("GET", "/setup"),
    ("POST", "/setup/admin"),
}

# Quello che può fare un ospite, oltre alle operazioni pubbliche.
GUEST: set[Operation] = {
    ("GET", "/api-keys"),
    ("POST", "/api-keys"),
    ("DELETE", "/api-keys/{key_id}"),
    ("POST", "/auth/kiosk/unlock"),
    ("POST", "/auth/logout"),
    ("GET", "/auth/me"),
    ("GET", "/camera/clips/{clip_id}/thumbnail"),
    ("GET", "/camera/clips/{clip_id}/video"),
    ("GET", "/camera/{device_id}/clips"),
    ("GET", "/camera/{device_id}/frame"),
    ("POST", "/camera/{device_id}/record"),
    ("POST", "/camera/{device_id}/webrtc"),
    ("POST", "/camera/{device_id}/debug"),
    ("GET", "/camera/{device_id}/stream.mjpeg"),
    ("GET", "/capabilities"),
    ("GET", "/commands"),
    ("GET", "/commands/{command_id}"),
    ("GET", "/devices"),
    ("GET", "/devices/{device_id}"),
    ("POST", "/devices/{device_id}/commands"),
    ("GET", "/devices/{device_id}/effects"),
    ("GET", "/layouts"),
    ("GET", "/layouts/{layout_id}"),
    ("GET", "/rooms"),
    ("GET", "/rooms/{room_id}"),
    ("GET", "/sessions"),
    ("DELETE", "/sessions/{session_id}"),
    ("GET", "/users/me"),
    ("PATCH", "/users/me"),
    ("POST", "/users/me/password"),
}

# Riservate all'amministratore: né una persona di casa né il display senza PIN.
ADMIN: set[Operation] = {
    ("GET", "/agent/config"),
    ("PUT", "/agent/config"),
    ("PUT", "/agent/key"),
    ("GET", "/agent/models"),
    ("DELETE", "/camera/clips/{clip_id}"),
    ("POST", "/connectors"),
    ("DELETE", "/connectors/{connector_id}"),
    ("PATCH", "/connectors/{connector_id}"),
    ("POST", "/connectors/{connector_id}/actions/{action}"),
    ("POST", "/connectors/{connector_id}/refresh"),
    ("PUT", "/connectors/{connector_id}/secrets"),
    ("PATCH", "/devices/{device_id}"),
    ("PUT", "/devices/{device_id}/effects"),
    ("GET", "/nodes/enrollments"),
    ("POST", "/nodes/enrollments/{claim_id}/approve"),
    ("POST", "/nodes/enrollments/{claim_id}/reject"),
    ("DELETE", "/nodes/{node_id}"),
    ("POST", "/nodes/{node_id}/commands"),
    ("PUT", "/nodes/{node_id}/config"),
    ("POST", "/nodes/{node_id}/eink"),
    ("POST", "/rooms"),
    ("DELETE", "/rooms/{room_id}"),
    ("PATCH", "/rooms/{room_id}"),
    ("PATCH", "/settings"),
    ("DELETE", "/settings/display-pin"),
    ("PUT", "/settings/display-pin"),
    ("POST", "/setup/complete"),
    ("PUT", "/setup/general"),
    ("PUT", "/setup/location"),
    ("GET", "/setup/places"),
    ("PUT", "/setup/tunnel"),
    ("GET", "/system/audit"),
    ("POST", "/system/backup"),
    ("PUT", "/system/display/brightness"),
    ("POST", "/system/display/kiosk/restart"),
    ("PUT", "/system/display/power"),
    ("GET", "/system/network/wifi"),
    ("POST", "/system/network/wifi/connect"),
    ("POST", "/system/network/wifi/forget"),
    ("POST", "/system/reboot"),
    ("POST", "/system/restore"),
    ("POST", "/system/services/{name}/restart"),
    ("POST", "/system/shutdown"),
    ("DELETE", "/system/tunnel"),
    ("PUT", "/system/tunnel"),
    ("GET", "/system/updates"),
    ("POST", "/system/updates/apply"),
    ("GET", "/users"),
    ("POST", "/users"),
    ("DELETE", "/users/{user_id}"),
    ("GET", "/users/{user_id}"),
    ("PATCH", "/users/{user_id}"),
}

# Entrano con un token proprio: quello di rinnovo oppure quello del nodo.
OWN_TOKEN: set[Operation] = {
    ("POST", "/auth/refresh"),
    ("GET", "/nodes/{node_id}/radio"),
    ("POST", "/nodes/{node_id}/clips"),
    ("POST", "/nodes/{node_id}/video"),
}


def operations(client: TestClient) -> list[Operation]:
    paths = client.app.openapi()["paths"]  # type: ignore[attr-defined]
    found = sorted((method.upper(), path.removeprefix("/api/v1")) for path, item in paths.items() for method in item)
    # L'uscita va per ultima, altrimenti le richieste successive non hanno più una sessione.
    return sorted(found, key=lambda operation: operation == ("POST", "/auth/logout"))


def allowed(client: TestClient, headers: dict[str, str]) -> set[Operation]:
    """Operazioni che superano il controllo dei permessi."""
    found = set()
    for method, path in operations(client):
        ctx_of(client).ratelimit.clear()
        url = "/api/v1" + re.sub(r"\{\w+\}", "inesistente", path)
        if client.request(method, url, headers=headers, json={}).status_code not in (401, 403):
            found.add((method, path))
    return found


def test_every_operation_checks_the_role(client: TestClient) -> None:
    admin = setup_admin(client)
    client.post("/api/v1/setup/complete", headers=admin)
    everything = set(operations(client))

    assert allowed(client, {}) == PUBLIC
    assert allowed(client, create_user(client, admin, "olga", "guest")) == PUBLIC | GUEST
    member = allowed(client, create_user(client, admin, "marco", "member"))
    display = allowed(client, {"X-Luma-Listener": "kiosk"})
    assert everything - member - display == ADMIN | OWN_TOKEN
    assert member & ADMIN == display & ADMIN == set()
    # Il display non tocca gli account e non crea sveglie senza PIN. Le routine sono libere.
    assert not {("PATCH", "/users/me"), ("POST", "/api-keys"), ("POST", "/alarms")} & display
    assert {("POST", "/routines"), ("DELETE", "/routines/{routine_id}")} <= display


def test_guest_does_not_see_media(client: TestClient) -> None:
    admin = setup_admin(client)
    guest = create_user(client, admin, "olga", "guest")
    ctx_of(client).state.set("media", {"playing": True})
    for headers, expected in ((admin, {"playing": True}), (guest, {})):
        token = headers["Authorization"].removeprefix("Bearer ")
        with client.websocket_connect(f"/api/v1/ws?token={token}") as ws:
            assert ws.receive_json()["state"]["media"] == expected
