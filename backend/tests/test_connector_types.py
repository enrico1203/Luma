"""I connettori concreti, con le risposte dei servizi simulate."""

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from conftest import ctx_of, setup_admin, wait_for
from fastapi.testclient import TestClient
from luma.connectors.base import ConnectorContext
from luma.connectors.types import spotify, telegram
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
        self.inbox: list[tuple[str, dict[str, Any]]] = []
        self.sent: list[tuple[str, str]] = []
        self.to: list[Any] = []
        # chat che il bot può vedere con getChat
        self.known = {"-1001": {"id": -1001, "type": "supergroup", "title": "Famiglia"}}
        self.known["@luma_casa"] = {"id": -1002, "type": "channel", "title": "Casa"}

    def receive(self, chat_id: int, text: str, kind: str = "message", title: str | None = None) -> None:
        chat = {"id": chat_id, "title": title} if title else {"id": chat_id, "first_name": "Anna"}
        self.inbox.append((kind, {"chat": chat, "text": text}))

    async def call(self, _: Any, method: str, data: Any = None, files: Any = None) -> Any:
        import asyncio

        if method == "getMe":
            return {"username": "luma_bot"}
        if method == "getUpdates":
            await asyncio.sleep(0.02)
            offset = data["offset"]
            return [{"update_id": i, kind: m} for i, (kind, m) in enumerate(self.inbox) if i >= offset]
        if method == "getChat":
            if data["chat_id"] not in self.known:
                raise RuntimeError("Telegram: Bad Request: chat not found")
            return self.known[data["chat_id"]]
        self.sent.append((method, data.get("text") or data.get("caption")))
        self.to.append(data["chat_id"])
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


def test_telegram_chat_ids_channels_and_more_bots(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeTelegram()

    async def call(self: Any, method: str, data: Any = None, files: Any = None) -> Any:
        return await fake.call(self, method, data, files)

    monkeypatch.setattr(telegram.TelegramConnector, "_call", call)
    admin = setup_admin(client)
    data = add(client, admin, "telegram", secrets={"bot_token": "1:segreto"})
    actions = "/api/v1/connectors/telegram/actions"

    # chat aggiunta con l'ID e canale con il @nome; una chat che il bot non vede viene rifiutata
    r = client.post(f"{actions}/add_chat", headers=admin, json={"params": {"chat": "-1001"}})
    assert r.status_code == 200 and r.json()["chat"] == {"id": -1001, "name": "Famiglia"}
    client.post(f"{actions}/add_chat", headers=admin, json={"params": {"chat": "@luma_casa"}})
    r = client.post(f"{actions}/add_chat", headers=admin, json={"params": {"chat": "-1009"}})
    assert r.status_code == 502 and "aggiungi il bot" in r.json()["error"]["message"]
    assert client.post(f"{actions}/add_chat", headers=admin, json={"params": {"chat": "ciao"}}).status_code == 422

    # abbinamento con il codice in un gruppo (/abbina) e in un canale (channel_post)
    fake.receive(-1003, f"/abbina@luma_bot {data['pair_code']}", title="Vicini")
    wait_for(lambda: -1003 in fake.to)
    code = client.get("/api/v1/connectors/telegram/data", headers=admin).json()["pair_code"]
    fake.receive(-1004, code, kind="channel_post", title="Avvisi")
    wait_for(lambda: -1004 in fake.to)
    chats = client.get("/api/v1/connectors/telegram/data", headers=admin).json()["chats"]
    assert [c["id"] for c in chats] == [-1001, -1002, -1003, -1004]

    # a una sola chat, poi a tutte
    fake.to.clear()
    client.post(f"{actions}/send_message", headers=admin, json={"params": {"text": "uno", "chat_id": -1002}})
    assert fake.to == [-1002]
    r = client.post(f"{actions}/send_message", headers=admin, json={"params": {"text": "x", "chat_id": 5}})
    assert r.status_code == 502
    fake.to.clear()
    client.post(f"{actions}/send_message", headers=admin, json={"params": {"text": "tutti"}})
    assert fake.to == [-1001, -1002, -1003, -1004]

    # secondo bot: id generato, il primo resta "telegram"
    r = client.post("/api/v1/connectors", headers=admin, json={"type": "telegram", "secrets": {"bot_token": "2:altro"}})
    assert r.status_code == 201, r.text
    second = r.json()["id"]
    assert second != "telegram"
    wait_for(lambda: client.get(f"/api/v1/connectors/{second}/data", headers=admin).status_code == 200)
    client.post(
        f"/api/v1/connectors/{second}/actions/add_chat", headers=admin, json={"params": {"chat": "-1001"}}
    )

    # routine: solo il secondo bot, solo la chat del gruppo
    body = {
        "name": "Solo il secondo",
        "definition": {
            "triggers": [{"type": "telegram_message", "params": {"contains": "prova", "connector_id": "telegram"}}],
            "actions": [
                {"type": "telegram", "params": {"text": "dal secondo", "connector_id": second, "chat_id": -1001}}
            ],
        },
    }
    assert client.post("/api/v1/routines", headers=admin, json=body).status_code == 201
    fake.to.clear()
    fake.receive(-1001, "una prova", title="Famiglia")
    wait_for(lambda: ("sendMessage", "dal secondo") in fake.sent)
    assert fake.to == [-1001]


class FakeSpotify:
    """Web API con un brano in riproduzione, un telefono e una cassa."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.refresh_token = "uno"
        self.active = True
        self.playing = True
        self.track = "t1"
        self.liked = False

    def item(self, track: str) -> dict[str, Any]:
        return {
            "uri": f"spotify:track:{track}",
            "name": f"Brano {track}",
            "duration_ms": 200_000,
            "artists": [{"name": "Anna"}, {"name": "Bruno"}],
            "album": {"name": "Disco", "images": [{"url": "https://i.scdn.co/image/a"}]},
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, query = request.url.path, dict(request.url.params)
        if path == "/api/token":
            form = dict(httpx.QueryParams(request.content.decode()))
            ok = form.get("refresh_token") == self.refresh_token or (form.get("code") == "c1" and form["code_verifier"])
            if not ok:
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.refresh_token += "+"
            body = {"access_token": "a", "expires_in": 3600, "refresh_token": self.refresh_token}
            return httpx.Response(200, json=body)
        assert request.headers["authorization"] == "Bearer a"
        path = path.removeprefix("/v1")
        if request.method != "GET":
            self.calls.append(f"{request.method} {path} {query or ''} {request.content.decode()}".strip())
            match path:
                case "/me/player/next":
                    self.track = "t2"
                case "/me/player/pause":
                    self.playing = False
                case "/me/library":
                    self.liked = request.method == "PUT"
            return httpx.Response(204)
        devices = [
            {"id": "d1", "name": "Telefono", "is_active": self.active, "volume_percent": 40},
            {"id": "d2", "name": "Salotto", "is_active": False, "volume_percent": 20},
        ]
        match path:
            case "/me/player":
                player = {
                    "is_playing": self.playing,
                    "progress_ms": 1000,
                    "item": self.item(self.track),
                    "context": {"uri": "spotify:playlist:p1"},
                    "device": devices[0],
                    "shuffle_state": False,
                    "repeat_state": "off",
                }
                return httpx.Response(200, json=player)
            case "/me/library/contains":
                return httpx.Response(200, json=[self.liked])
            case "/me/player/queue":
                return httpx.Response(
                    200, json={"currently_playing": None, "queue": [self.item("t2"), self.item("t3")]}
                )
            case "/me/player/devices":
                return httpx.Response(200, json={"devices": devices})
            case "/playlists/p1":
                return httpx.Response(200, json={"name": "Sera"})
            case "/search":
                playlist = {
                    "uri": "spotify:playlist:p1",
                    "name": "Sera",
                    "owner": {"display_name": "Anna"},
                    "images": None,
                }
                found = {
                    "tracks": {"items": [self.item("t1")]},
                    "albums": {"items": []},
                    "playlists": {"items": [None, playlist]},
                }
                return httpx.Response(200, json=found)
        return httpx.Response(404, json={"error": {"message": "Not found"}})


def test_spotify_login_player_and_commands(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeSpotify()
    transport = httpx.MockTransport(fake)
    monkeypatch.setattr(ConnectorContext, "http", lambda self: httpx.AsyncClient(transport=transport))
    monkeypatch.setattr(spotify, "SETTLE_S", 0)
    admin = setup_admin(client)
    ctx = ctx_of(client)
    base = "/api/v1/connectors/spotify"

    def media() -> Any:
        return ctx.state.get("media")

    def command(**body: Any) -> None:
        r = client.post("/api/v1/media/command", headers=admin, json=body)
        assert r.status_code == 204, r.text

    # accesso: l'indirizzo di ritorno vale solo con lo stato giusto
    data = add(client, admin, "spotify", config={"client_id": "0" * 32})
    wait_for(lambda: client.get(base, headers=admin).json()["status"] == "degraded")
    login = httpx.URL(data["login_url"])
    assert login.params["code_challenge_method"] == "S256" and login.params["redirect_uri"] == data["redirect_uri"]
    wrong = {"params": {"url": f"{data['redirect_uri']}?code=c1&state=altro"}}
    assert client.post(f"{base}/actions/connect", headers=admin, json=wrong).status_code == 502
    right = {"params": {"url": f"{data['redirect_uri']}?code=c1&state={login.params['state']}"}}
    assert client.post(f"{base}/actions/connect", headers=admin, json=right).status_code == 200
    wait_for(lambda: media() is not None)
    assert client.get(base, headers=admin).json()["secrets_set"] == ["refresh_token"]

    playing = media()
    assert playing["track"]["title"] == "Brano t1" and playing["track"]["artist"] == "Anna, Bruno"
    assert playing["source"] == {"kind": "playlist", "name": "Sera", "service": "Spotify"}
    assert (playing["queue_length"], playing["volume"], playing["liked"]) == (2, 40, False)

    command(action="next")
    wait_for(lambda: media()["track"]["title"] == "Brano t2")
    command(action="like", liked=True)
    wait_for(lambda: media()["liked"] is True)
    command(action="volume", volume=15)
    command(action="transfer", output_id="d2")
    command(action="pause")
    wait_for(lambda: media()["playing"] is False)
    # nessun dispositivo attivo: si usa il primo dell'elenco
    fake.active = False
    command(action="play", uri="https://open.spotify.com/intl-it/playlist/p1?si=x")
    assert fake.calls == [
        "POST /me/player/next",
        "PUT /me/library {'uris': 'spotify:track:t2'}",
        "PUT /me/player/volume {'volume_percent': '15'}",
        'PUT /me/player  {"device_ids":["d2"]}',
        "PUT /me/player/pause",
        "PUT /me/player/play {'device_id': 'd1'} {\"context_uri\":\"spotify:playlist:p1\"}",
    ]
    # dispositivo scelto: la musica si ferma, si sposta e il volume si abbassa prima del play
    fake.playing, fake.calls = True, []
    command(action="play", output_id="d2", volume=30)
    assert fake.calls == [
        "PUT /me/player/pause",
        'PUT /me/player  {"device_ids":["d2"],"play":false}',
        "PUT /me/player/volume {'volume_percent': '30', 'device_id': 'd2'}",
        "PUT /me/player/play {'device_id': 'd2'} {}",
    ]
    found = client.get("/api/v1/media/search?q=sera", headers=admin).json()
    assert [(f["kind"], f["title"], f["artist"]) for f in found] == [
        ("track", "Brano t1", "Anna, Bruno"),
        ("playlist", "Sera", "Anna"),
    ]
    assert [o["name"] for o in client.get("/api/v1/media/outputs", headers=admin).json()] == ["Telefono", "Salotto"]
    assert len(client.get("/api/v1/media/queue", headers=admin).json()) == 2
    assert client.post("/api/v1/media/command", headers=admin, json={"action": "volume"}).status_code == 422

    # accesso scaduto: si torna al collegamento da rifare e la musica sparisce
    fake.refresh_token = "altro"
    connector = ctx.connectors._runtime["spotify"].connector
    connector._token_until = connector._next_refresh = 0
    client.post(f"{base}/refresh", headers=admin)
    wait_for(lambda: media() is None)
    wait_for(lambda: client.get(f"{base}/data", headers=admin).json()["login_url"])
    assert client.get(base, headers=admin).json()["secrets_set"] == []


def test_speedtest_measures_and_keeps_history(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from luma.connectors.types import speedtest

    seen: list[str] = []

    async def cloudflare(request: httpx.Request) -> httpx.Response:
        seen.append(f"{request.method} {request.url.path}")
        if request.url.path == "/__down":
            return httpx.Response(200, stream=httpx.ByteStream(bytes(int(request.url.params["bytes"]))))
        if request.url.path == "/__up":
            await request.aread()
            return httpx.Response(200)
        return httpx.Response(404)

    transport = httpx.MockTransport(cloudflare)
    monkeypatch.setattr(ConnectorContext, "http", lambda self: httpx.AsyncClient(transport=transport))
    monkeypatch.setattr(speedtest, "FIRST_DELAY_S", 0)
    monkeypatch.setattr(speedtest, "DOWNLOAD_BYTES", 2_000_000)
    monkeypatch.setattr(speedtest, "UPLOAD_BYTES", 1_000_000)
    admin = setup_admin(client)
    add(client, admin, "speedtest")

    def measured() -> Any:
        data = client.get("/api/v1/connectors/speedtest/data", headers=admin).json()
        return data if data.get("history") else None

    data = wait_for(measured)
    assert data["download_mbps"] > 0 and data["upload_mbps"] > 0 and data["ping_ms"] >= 0
    assert data["running"] is False and len(data["history"]) == 1
    assert seen.count("GET /__down") == speedtest.PINGS + 1 and "POST /__up" in seen
    # la storia resta salvata: al riavvio del connettore riappare subito
    assert ctx_of(client).store.get("connector_data:speedtest")["history"][0]["download_mbps"] == data["download_mbps"]
