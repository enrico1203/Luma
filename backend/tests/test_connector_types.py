"""I connettori concreti, con le risposte dei servizi simulate."""

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from conftest import ctx_of, setup_admin, wait_for
from fastapi.testclient import TestClient
from luma.connectors.base import ConnectorContext
from luma.connectors.types import telegram
from luma.connectors.types.news import parse_feed
from luma.connectors.types.parcels import parse_track17
from luma.connectors.types.waste import collections

ROME = ZoneInfo("Europe/Rome")

FORECAST = {
    "timezone": "Europe/Rome",
    "current": {"temperature_2m": 8.2, "relative_humidity_2m": 71, "weather_code": 3, "wind_speed_10m": 5.0},
    "daily": {
        "time": ["2026-12-17", "2026-12-18"],
        "weather_code": [3, 61],
        "temperature_2m_max": [10.1, 7.0],
        "temperature_2m_min": [1.0, 2.0],
        "precipitation_probability_max": [5, 90],
        "uv_index_max": [1.2, 0.4],
        "sunrise": ["2026-12-17T07:41", "2026-12-18T07:42"],
        "sunset": ["2026-12-17T16:24", "2026-12-18T16:24"],
    },
}
RSS = b"""<?xml version="1.0"?><rss><channel><title>Prova</title>
<item><title>Vecchia</title><link>https://n.test/1</link><pubDate>Wed, 16 Dec 2026 08:00:00 +0100</pubDate></item>
<item><title>Nuova</title><link>https://n.test/2</link><pubDate>Thu, 17 Dec 2026 08:00:00 +0100</pubDate></item>
</channel></rss>"""


def ics() -> bytes:
    start = datetime.now(ROME).replace(hour=18, minute=30, second=0, microsecond=0)
    return f"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:prova
BEGIN:VEVENT
UID:a
SUMMARY:Palestra
DTSTART;TZID=Europe/Rome:{start:%Y%m%dT%H%M%S}
DTEND;TZID=Europe/Rome:{start + timedelta(hours=1):%Y%m%dT%H%M%S}
RRULE:FREQ=DAILY;COUNT=3
END:VEVENT
BEGIN:VEVENT
UID:b
SUMMARY:Compleanno
DTSTART;VALUE=DATE:{start:%Y%m%d}
END:VEVENT
END:VCALENDAR
""".replace("\n", "\r\n").encode()


def answer(request: httpx.Request) -> httpx.Response:
    match request.url.host:
        case "api.open-meteo.com":
            return httpx.Response(200, json=FORECAST)
        case "air-quality-api.open-meteo.com":
            return httpx.Response(503)
        case "n.test":
            return httpx.Response(200, content=RSS)
        case "calendar.test":
            return httpx.Response(200, content=ics())
    return httpx.Response(404)


@pytest.fixture(autouse=True)
def _offline(monkeypatch: pytest.MonkeyPatch) -> None:
    transport = httpx.MockTransport(answer)
    monkeypatch.setattr(ConnectorContext, "http", lambda self: httpx.AsyncClient(transport=transport))


def add(client: TestClient, admin: dict[str, str], type_id: str, **body: Any) -> dict[str, Any]:
    r = client.post("/api/v1/connectors", headers=admin, json={"type": type_id, **body})
    assert r.status_code == 201, r.text
    return wait_for(lambda: client.get(f"/api/v1/connectors/{type_id}/data", headers=admin).json())


def test_weather_without_pollen(client: TestClient) -> None:
    admin = setup_admin(client)
    location = {"name": "Codroipo", "latitude": 45.96, "longitude": 12.98}
    client.patch("/api/v1/settings", headers=admin, json={"location": location})
    data = add(client, admin, "weather")
    assert data["place"] == "Codroipo" and data["temperature_c"] == 8.2 and data["condition"] == "nuvoloso"
    assert data["sunset"] == "2026-12-17T16:24:00+01:00"
    assert data["days"][1]["condition"] == "pioggia" and data["pollen"] == []


def test_setup_creates_weather(client: TestClient) -> None:
    admin = setup_admin(client)
    client.put("/api/v1/setup/location", headers=admin, json={"name": "Udine", "latitude": 46.06, "longitude": 13.24})
    client.post("/api/v1/setup/complete", headers=admin)
    wait_for(lambda: ctx_of(client).state.get("connectors/weather/data/place") == "Udine")


def test_news_sorted_and_calendar_expanded(client: TestClient) -> None:
    admin = setup_admin(client)
    news = add(client, admin, "news", config={"feeds": ["https://n.test/rss"]})
    assert [i["title"] for i in news["items"]] == ["Nuova", "Vecchia"]
    secret = "https://calendar.test/segreto.ics"
    events = add(client, admin, "calendar", secrets={"ical_urls": secret})["events"]
    assert [e["title"] for e in events].count("Palestra") == 3
    birthday = next(e for e in events if e["title"] == "Compleanno")
    assert birthday["all_day"] is True
    assert "segreto" not in client.get("/api/v1/connectors/calendar", headers=admin).text


def test_atom_feed() -> None:
    atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><title>A</title><entry><title>Uno</title>
    <link href="https://a.test/1"/><updated>2026-12-17T10:00:00Z</updated></entry></feed>"""
    assert parse_feed(atom)[0] == {
        "title": "Uno",
        "url": "https://a.test/1",
        "source": "A",
        "published_at": "2026-12-17T10:00:00+00:00",
    }


def test_waste_rules_and_exceptions() -> None:
    config = {
        "rules": [
            {"type": "umido", "days": ["lunedì", "giovedì"], "every_weeks": 1},
            {"type": "plastica", "days": ["giovedì"], "every_weeks": 2, "from": "2026-12-10"},
        ],
        "exceptions": [{"date": "2026-12-24", "types": []}, {"date": "2026-12-26", "types": ["plastica"]}],
    }
    out = collections(config, date(2026, 12, 14), 14)
    assert out == {
        date(2026, 12, 14): ["umido"],
        date(2026, 12, 17): ["umido"],
        date(2026, 12, 21): ["umido"],
        date(2026, 12, 26): ["plastica"],
    }


def test_parcels(client: TestClient) -> None:
    admin = setup_admin(client)
    r = client.post("/api/v1/parcels", headers=admin, json={"code": "AB123", "label": "Cavo", "eta": "2026-12-18"})
    assert r.status_code == 201, r.text
    assert client.post("/api/v1/parcels", headers=admin, json={"code": "AB123"}).status_code == 409
    assert add(client, admin, "parcels")["items"][0]["label"] == "Cavo"
    client.patch(f"/api/v1/parcels/{r.json()['id']}", headers=admin, json={"status": "consegnato"})
    wait_for(lambda: ctx_of(client).state.get("connectors/parcels/data")["items"][0]["status"] == "consegnato")
    info = {
        "track_info": {
            "latest_status": {"status": "OutForDelivery"},
            "time_metrics": {"estimated_delivery_date": {"to": "2026-12-18T20:00:00Z"}},
            "tracking": {"providers": [{"provider": {"name": "BRT"}}]},
        }
    }
    assert parse_track17(info) == {"status": "in_consegna", "eta": "2026-12-18", "carrier": "BRT"}
    assert parse_track17({})["status"] == "in_transito"


class FakeTelegram:
    """Server di Telegram finto: una coda di messaggi in arrivo, un elenco di quelli mandati."""

    def __init__(self) -> None:
        self.inbox: list[dict[str, Any]] = []
        self.sent: list[tuple[str, str]] = []

    def receive(self, chat_id: int, text: str) -> None:
        self.inbox.append({"chat": {"id": chat_id, "first_name": "Anna"}, "text": text})

    async def call(self, _: Any, method: str, data: Any = None, files: Any = None) -> Any:
        import asyncio

        if method == "getMe":
            return {"username": "luma_bot"}
        if method == "getUpdates":
            await asyncio.sleep(0.02)
            offset = data["offset"]
            return [{"update_id": i, "message": m} for i, m in enumerate(self.inbox) if i >= offset]
        self.sent.append((method, data.get("text") or data.get("caption")))
        return {}


def test_telegram_pairing_messages_and_routines(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeTelegram()

    async def call(self: Any, method: str, data: Any = None, files: Any = None) -> Any:
        return await fake.call(self, method, data, files)

    monkeypatch.setattr(telegram.TelegramConnector, "_call", call)
    admin = setup_admin(client)
    data = add(client, admin, "telegram", secrets={"bot_token": "1:segreto"}, config={"forward_notifications": True})
    send = "/api/v1/connectors/telegram/actions/send_message"
    assert client.post(send, headers=admin, json={"params": {"text": "ciao"}}).status_code == 502
    body = {
        "name": "Risposta",
        "definition": {
            "triggers": [{"type": "telegram_message", "params": {"contains": "luce"}}],
            "actions": [{"type": "notify", "params": {"text": "Richiesta da Telegram"}}],
        },
    }
    client.post("/api/v1/routines", headers=admin, json=body)
    fake.receive(7, "accendi la luce")  # chat non abbinata: ignorata
    fake.receive(7, data["pair_code"])
    wait_for(lambda: ("sendMessage", "Chat abbinata a LUMA.") in fake.sent)
    chats = client.get("/api/v1/connectors/telegram/data", headers=admin).json()
    assert chats["chats"] == [{"id": 7, "name": "Anna"}] and chats["pair_code"] != data["pair_code"]
    assert client.post(send, headers=admin, json={"params": {"text": "ciao"}}).status_code == 200
    assert fake.sent[-1] == ("sendMessage", "ciao")
    fake.receive(7, "accendi la LUCE")
    wait_for(lambda: ("sendMessage", "Risposta: Richiesta da Telegram") in fake.sent)
    assert fake.sent.count(("sendMessage", "Risposta: Richiesta da Telegram")) == 1
