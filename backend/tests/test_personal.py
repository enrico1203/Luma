from fastapi.testclient import TestClient

from conftest import create_user, ctx_of, run, setup_admin


def test_lists_crud(client: TestClient) -> None:
    admin = setup_admin(client)
    member = create_user(client, admin, "marco", "member")
    lst = client.post("/api/v1/lists", headers=member, json={"name": "Spesa", "kind": "shopping"}).json()
    item = client.post(f"/api/v1/lists/{lst['id']}/items", headers=member, json={"text": "Latte"}).json()
    client.post(f"/api/v1/lists/{lst['id']}/items", headers=member, json={"text": "Pane"})
    client.patch(f"/api/v1/lists/{lst['id']}/items/{item['id']}", headers=member, json={"done": True})
    items = client.get(f"/api/v1/lists/{lst['id']}/items", headers=member).json()["items"]
    assert [i["text"] for i in items] == ["Pane", "Latte"]
    summary = client.get("/api/v1/lists", headers=member).json()["items"][0]
    assert summary["items"] == 2 and summary["open_items"] == 1
    kiosk = {"X-Luma-Listener": "kiosk"}
    assert client.post(f"/api/v1/lists/{lst['id']}/items", headers=kiosk, json={"text": "Uova"}).status_code == 201
    assert client.delete(f"/api/v1/lists/{lst['id']}", headers=member).status_code == 204
    assert client.get(f"/api/v1/lists/{lst['id']}/items", headers=member).status_code == 404


def test_alarm_rings_and_dismiss(client: TestClient) -> None:
    admin = setup_admin(client)
    r = client.post("/api/v1/alarms", headers=admin, json={"label": "Sveglia", "time": "07:30", "days": [0, 1, 2, 3, 4]})
    assert r.status_code == 201
    alarm = r.json()
    assert alarm["next_at"] is not None
    assert client.post("/api/v1/alarms", headers=admin, json={"time": "25:00"}).status_code == 422
    assert client.post("/api/v1/alarms", headers=admin, json={"time": "07:00", "days": [7]}).status_code == 422
    token = admin["Authorization"].split()[1]
    with client.websocket_connect(f"/api/v1/ws?token={token}") as ws:
        snap = ws.receive_json()
        assert alarm["id"] in snap["state"]["alarms"]["items"]
        assert client.post(f"/api/v1/alarms/{alarm['id']}/test", headers=admin).status_code == 204
        for _ in range(20):
            msg = ws.receive_json()
            if msg["type"] == "event" and msg["event"]["kind"] == "alarm_ringing":
                break
        else:
            raise AssertionError("evento alarm_ringing non arrivato")
    assert ctx_of(client).state.get("alarms/ringing")["alarm_id"] == alarm["id"]
    assert client.get("/api/v1/alarms/ringing", headers=admin).json()["ringing"]["label"] == "Sveglia"
    kiosk = {"X-Luma-Listener": "kiosk"}
    assert client.post("/api/v1/alarms/ringing/dismiss", headers=kiosk).status_code == 204
    assert client.get("/api/v1/alarms/ringing", headers=admin).json()["ringing"] is None
    client.patch(f"/api/v1/alarms/{alarm['id']}", headers=admin, json={"enabled": False})
    assert client.get(f"/api/v1/alarms/{alarm['id']}", headers=admin).json()["next_at"] is None


def test_one_shot_alarm_disables_itself(client: TestClient) -> None:
    admin = setup_admin(client)
    alarm = client.post("/api/v1/alarms", headers=admin, json={"time": "06:00"}).json()
    run(client, ctx_of(client).alarms.ring_now, alarm["id"])
    assert client.get(f"/api/v1/alarms/{alarm['id']}", headers=admin).json()["enabled"] is False
    r = client.post("/api/v1/alarms/ringing/snooze", headers=admin, json={"minutes": 5})
    assert r.status_code == 200 and r.json()["until"]


def test_reminders(client: TestClient) -> None:
    admin = setup_admin(client)
    r = client.post("/api/v1/reminders", headers=admin, json={"text": "Portare fuori la carta",
                                                              "due_at": "2020-01-01T18:00:00Z"})
    rid = r.json()["id"]
    import time

    for _ in range(40):
        rem = client.get("/api/v1/reminders", headers=admin).json()["items"][0]
        if rem["notified_at"]:
            break
        time.sleep(0.05)
    assert rem["notified_at"], "un promemoria scaduto parte subito"
    client.patch(f"/api/v1/reminders/{rid}", headers=admin, json={"done": True})
    assert client.get("/api/v1/reminders", headers=admin).json()["items"] == []
    assert len(client.get("/api/v1/reminders", headers=admin, params={"include_done": True}).json()["items"]) == 1


def test_rooms_and_layouts(client: TestClient) -> None:
    admin = setup_admin(client)
    room = client.post("/api/v1/rooms", headers=admin, json={"name": "Soggiorno"}).json()
    assert room["id"] == "soggiorno"
    assert client.post("/api/v1/rooms", headers=admin, json={"name": "Soggiorno"}).json()["id"] == "soggiorno-2"
    assert client.patch("/api/v1/devices/led", headers=admin, json={"room_id": "soggiorno"}).json()["room_id"] == "soggiorno"
    assert client.patch("/api/v1/devices/led", headers=admin, json={"room_id": "nessuna"}).status_code == 404
    client.delete("/api/v1/rooms/soggiorno", headers=admin)
    assert client.get("/api/v1/devices/led", headers=admin).json()["room_id"] is None
    kiosk = {"X-Luma-Listener": "kiosk"}
    data = {"pages": [{"cards": [{"device": "led", "size": "m"}]}]}
    a = client.put("/api/v1/layouts/home", headers=kiosk, json={"data": data})
    assert a.status_code == 200 and a.json()["version"] == 1
    b = client.put("/api/v1/layouts/home", headers=kiosk, json={"data": data, "version": 1})
    assert b.json()["version"] == 2
    c = client.put("/api/v1/layouts/home", headers=kiosk, json={"data": data, "version": 1})
    assert c.status_code == 409 and c.json()["error"]["details"]["version"] == 2
