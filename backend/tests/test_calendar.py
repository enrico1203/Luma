"""Calendario dell'hub: eventi locali e calendari collegati (Google e Microsoft insieme)."""

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from conftest import create_user, ctx_of, setup_admin, wait_for
from fastapi.testclient import TestClient
from luma.connectors.base import ConnectorContext

ROME = ZoneInfo("Europe/Rome")
BASE = "/api/v1/calendar"


def tomorrow(hour: int) -> datetime:
    return (datetime.now(ROME) + timedelta(days=1)).replace(hour=hour, minute=0, second=0, microsecond=0)


def test_local_events(client: TestClient) -> None:
    admin = setup_admin(client)
    ctx = ctx_of(client)
    listing = client.get(f"{BASE}/events", headers=admin).json()
    assert listing == {"calendars": [listing["calendars"][0]], "items": []}
    assert listing["calendars"][0]["id"] == "local" and listing["calendars"][0]["writable"] is True

    body = {
        "title": "Dentista",
        "start": tomorrow(9).isoformat(),
        "end": tomorrow(10).isoformat(),
        "location": "Via Roma",
    }
    r = client.post(f"{BASE}/events", headers=admin, json=body)
    assert r.status_code == 201, r.text
    event = r.json()
    assert event["calendar"] == "local" and event["editable"] and event["location"] == "Via Roma"
    assert ctx.state.get("calendar/events")[0]["title"] == "Dentista"

    # un giorno intero: la fine è la mezzanotte del giorno dopo
    day = tomorrow(0)
    whole = {"title": "Ferie", "start": day.isoformat(), "end": (day + timedelta(days=2)).isoformat(), "all_day": True}
    assert client.post(f"{BASE}/events", headers=admin, json=whole).status_code == 201

    wrong = {**body, "end": tomorrow(8).isoformat()}
    assert client.post(f"{BASE}/events", headers=admin, json=wrong).json()["error"]["code"] == "calendar_range_invalid"
    assert client.post(f"{BASE}/events", headers=admin, json={**body, "calendar": "altro"}).status_code == 404

    r = client.patch(f"{BASE}/local/events/{event['id']}", headers=admin, json={"title": "Dentista, controllo"})
    assert r.status_code == 200 and r.json()["title"] == "Dentista, controllo"
    assert (
        client.patch(
            f"{BASE}/local/events/{event['id']}", headers=admin, json={"end": tomorrow(7).isoformat()}
        ).status_code
        == 422
    )

    # filtro per periodo
    later = client.get(f"{BASE}/events", headers=admin, params={"start": tomorrow(11).isoformat()}).json()["items"]
    assert [e["title"] for e in later] == ["Ferie"]

    assert client.delete(f"{BASE}/local/events/{event['id']}", headers=admin).status_code == 204
    assert client.delete(f"{BASE}/local/events/{event['id']}", headers=admin).status_code == 404
    assert [e["title"] for e in ctx.state.get("calendar/events")] == ["Ferie"]


def test_calendar_roles(client: TestClient) -> None:
    admin = setup_admin(client)
    guest = create_user(client, admin, "ospite", "guest")
    member = create_user(client, admin, "marco", "member")
    assert client.get(f"{BASE}/events", headers=guest).status_code == 403
    body = {"title": "Cena", "start": tomorrow(20).isoformat(), "end": tomorrow(22).isoformat()}
    assert client.post(f"{BASE}/events", headers=guest, json=body).status_code == 403
    assert client.post(f"{BASE}/events", headers=member, json=body).status_code == 201


class FakeClouds:
    """Google e Microsoft insieme: token, elenco, creazione, modifica ed eliminazione."""

    def __init__(self) -> None:
        start = tomorrow(18)
        self.google: dict[str, dict[str, Any]] = {
            "g1": {
                "id": "g1",
                "summary": "Palestra",
                "start": {"dateTime": start.isoformat()},
                "end": {"dateTime": (start + timedelta(hours=1)).isoformat()},
            },
            "g2": {
                "id": "g2",
                "summary": "Compleanno",
                "start": {"date": start.date().isoformat()},
                "end": {"date": (start.date() + timedelta(days=1)).isoformat()},
            },
        }
        utc = (start + timedelta(hours=2)).astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S.0000000")
        self.microsoft: dict[str, dict[str, Any]] = {
            "m1": {
                "id": "m1",
                "subject": "Riunione",
                "isAllDay": False,
                "location": {"displayName": "Ufficio"},
                "start": {"dateTime": utc, "timeZone": "UTC"},
                "end": {"dateTime": utc, "timeZone": "UTC"},
            },
        }
        self.calls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url, method = request.url, request.method
        self.calls.append(f"{method} {url.host}{url.path}")
        if url.path.endswith("/token"):
            form = dict(httpx.QueryParams(request.content.decode()))
            if form.get("code") == "scaduto":
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600, "refresh_token": "r"})
        if url.host == "www.googleapis.com":
            store, key = self.google, url.path.rsplit("/", 1)[-1]
            if method == "GET":
                return httpx.Response(200, json={"items": list(store.values())})
            if method == "POST":
                item = {"id": "g3", **httpx.Response(200, content=request.content).json()}
                store["g3"] = item
                return httpx.Response(200, json=item)
            if key not in store:
                return httpx.Response(404)
            if method == "PATCH":
                store[key] = {**store[key], **httpx.Response(200, content=request.content).json()}
                return httpx.Response(200, json=store[key])
            del store[key]
            return httpx.Response(204)
        if url.host == "graph.microsoft.com":
            assert request.headers["Prefer"] == 'outlook.timezone="UTC"' or method == "DELETE"
            if url.path.endswith("/calendarView"):
                return httpx.Response(200, json={"value": list(self.microsoft.values())})
            if method == "POST":
                body = httpx.Response(200, content=request.content).json()
                utc = {"dateTime": "2030-01-01T00:00:00", "timeZone": "UTC"}
                item = {"id": "m2", **body, "start": utc, "end": utc}
                self.microsoft["m2"] = item
                return httpx.Response(201, json=item)
        return httpx.Response(404)


def test_google_and_microsoft_together(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeClouds()
    transport = httpx.MockTransport(fake)
    monkeypatch.setattr(ConnectorContext, "http", lambda self: httpx.AsyncClient(transport=transport))
    admin = setup_admin(client)
    ctx = ctx_of(client)

    def connect(type_id: str, **body: Any) -> None:
        r = client.post(
            "/api/v1/connectors", headers=admin, json={"type": type_id, "config": {"client_id": "id-di-prova"}, **body}
        )
        assert r.status_code == 201, r.text
        data = wait_for(
            lambda: (
                client.get(f"/api/v1/connectors/{type_id}/data", headers=admin).json().get("login_url")
                and client.get(f"/api/v1/connectors/{type_id}/data", headers=admin).json()
            )
        )
        state = httpx.URL(data["login_url"]).params["state"]
        assert state.startswith(f"{type_id}.")  # la console capisce a chi restituire l'accesso
        url = f"{data['redirect_uri']}?code=c1&state={state}"
        r = client.post(f"/api/v1/connectors/{type_id}/actions/connect", headers=admin, json={"params": {"url": url}})
        assert r.status_code == 200, r.text

    connect("google_calendar", secrets={"client_secret": "segreta"})
    connect("microsoft_calendar")

    def titles() -> list[str]:
        return [e["title"] for e in ctx.state.get("calendar/events") or []]

    wait_for(lambda: {"Palestra", "Compleanno", "Riunione"} <= set(titles()))
    listing = client.get(f"{BASE}/events", headers=admin).json()
    assert [c["id"] for c in listing["calendars"]] == ["local", "google_calendar", "microsoft_calendar"]
    assert all(c["writable"] for c in listing["calendars"])
    by_title = {e["title"]: e for e in listing["items"]}
    assert by_title["Compleanno"]["all_day"] and by_title["Riunione"]["location"] == "Ufficio"
    assert by_title["Palestra"]["calendar"] == "google_calendar"

    # creare su Google, modificare, eliminare
    body = {
        "calendar": "google_calendar",
        "title": "Cena",
        "start": tomorrow(20).isoformat(),
        "end": tomorrow(22).isoformat(),
    }
    r = client.post(f"{BASE}/events", headers=admin, json=body)
    assert r.status_code == 201, r.text
    assert r.json()["id"] == "g3" and r.json()["calendar"] == "google_calendar"
    assert fake.google["g3"]["start"]["dateTime"].startswith(tomorrow(20).isoformat()[:16])
    r = client.patch(f"{BASE}/google_calendar/events/g3", headers=admin, json={"title": "Cena da Luca"})
    assert r.status_code == 200 and r.json()["title"] == "Cena da Luca"
    assert client.delete(f"{BASE}/google_calendar/events/g1", headers=admin).status_code == 204
    wait_for(lambda: "Palestra" not in titles() and "Cena da Luca" in titles())

    # su Microsoft
    day = tomorrow(0)
    whole = {
        "calendar": "microsoft_calendar",
        "title": "Ferie",
        "start": day.isoformat(),
        "end": (day + timedelta(days=1)).isoformat(),
        "all_day": True,
    }
    assert client.post(f"{BASE}/events", headers=admin, json=whole).status_code == 201
    sent = fake.microsoft["m2"]
    assert sent["isAllDay"] is True and sent["subject"] == "Ferie"
    assert any(c.startswith("POST graph.microsoft.com") for c in fake.calls)


def test_ical_is_read_only(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    ics = b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:p\r\nEND:VCALENDAR\r\n"
    transport = httpx.MockTransport(lambda r: httpx.Response(200, content=ics))
    monkeypatch.setattr(ConnectorContext, "http", lambda self: httpx.AsyncClient(transport=transport))
    admin = setup_admin(client)
    body = {"type": "calendar", "secrets": {"ical_urls": "https://cal.test/a.ics"}}
    assert client.post("/api/v1/connectors", headers=admin, json=body).status_code == 201
    cal = wait_for(
        lambda: next(
            (c for c in client.get(f"{BASE}/events", headers=admin).json()["calendars"] if c["id"] == "calendar"), None
        )
    )
    assert cal["writable"] is False
    event = {"calendar": "calendar", "title": "x", "start": tomorrow(9).isoformat(), "end": tomorrow(10).isoformat()}
    assert client.post(f"{BASE}/events", headers=admin, json=event).json()["error"]["code"] == "calendar_read_only"
