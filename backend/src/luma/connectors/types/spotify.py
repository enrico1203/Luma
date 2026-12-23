"""Spotify: cosa suona, comandi, coda, dispositivi e ricerca, con la Web API.

L'accesso usa OAuth con PKCE e non richiede la chiave segreta dell'app. Si apre
`login_url`, si accetta e Spotify rimanda alla console, che passa l'indirizzo di
ritorno all'azione `connect`. L'accesso dura sei mesi, poi va ripetuto.

Il brano in riproduzione sta nello stato condiviso, sotto `media`.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import re
import secrets
import time
from typing import Any, NoReturn
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from luma.connectors.base import ActionSpec, Connector, ConnectorHealth, ConnectorManifest
from luma.connectors.registry import register_connector_type
from luma.storage.db import utcnow

API = "https://api.spotify.com/v1"
ACCOUNTS = "https://accounts.spotify.com"
SCOPES = "user-read-playback-state user-modify-playback-state user-library-read user-library-modify"
REFRESH_S = 10
IDLE_REFRESH_S = 60
SETTLE_S = 0.6
SEARCH_LIMIT = 5

ERRORS = {
    "NO_ACTIVE_DEVICE": "Nessun dispositivo Spotify acceso",
    "PREMIUM_REQUIRED": "Serve un account Spotify Premium",
    "QUOTA_EXCEEDED": "Troppe richieste a Spotify, riprova più tardi",
}
ANY_OBJECT = {"type": "object"}


@register_connector_type
class SpotifyConnector(Connector):
    manifest = ConnectorManifest(
        type="spotify",
        name="Spotify",
        description="Controlla la musica sui tuoi dispositivi Spotify. Serve un account Premium. Crea un’app su "
        "developer.spotify.com, aggiungi l’indirizzo di ritorno e incolla il Client ID.",
        config_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["client_id"],
            "properties": {
                "client_id": {"type": "string", "title": "Client ID", "pattern": "^[0-9a-f]{32}$"},
                "default_output": {
                    "type": "string",
                    "title": "Dispositivo da usare se nessuno è attivo (nome, vuoto = il primo)",
                    "default": "",
                    "maxLength": 100,
                },
            },
        },
        secret_fields=("refresh_token",),
        actions=(
            ActionSpec(
                "connect",
                "Completa l’accesso",
                {"type": "object", "required": ["url"], "properties": {"url": {"type": "string", "maxLength": 2000}}},
            ),
            # usate da /media, che ne controlla i parametri
            ActionSpec("command", "Comando al lettore", ANY_OBJECT),
            ActionSpec("queue", "Prossimi brani", ANY_OBJECT),
            ActionSpec("outputs", "Dispositivi", ANY_OBJECT),
            ActionSpec("search", "Cerca", ANY_OBJECT),
        ),
        refresh_interval_s=REFRESH_S,
    )

    async def start(self) -> None:
        self._http = self.ctx.http()
        self._token, self._token_until = "", 0.0
        self._next_refresh = 0.0
        self._track_uri = self._context_uri = ""
        self._extra: dict[str, Any] = {}
        self._source: dict[str, str] | None = None
        self._publish_access()

    async def stop(self) -> None:
        self.ctx.publish_media(None)
        await self._http.aclose()

    async def health(self) -> ConnectorHealth:
        return ConnectorHealth("ok" if self.connected else "degraded")

    # --- accesso -----------------------------------------------------------

    @property
    def connected(self) -> bool:
        return bool(self.secrets.get("refresh_token"))

    @property
    def _redirect_uri(self) -> str:
        return f"{self.ctx.public_url.rstrip('/')}/"

    def _publish_access(self) -> None:
        data: dict[str, Any] = {"connected": self.connected, "redirect_uri": self._redirect_uri, "login_url": None}
        if not self.connected:
            self._state, self._verifier = secrets.token_urlsafe(16), secrets.token_urlsafe(64)
            digest = hashlib.sha256(self._verifier.encode()).digest()
            query = {
                "client_id": self.config["client_id"],
                "response_type": "code",
                "redirect_uri": self._redirect_uri,
                "state": self._state,
                "scope": SCOPES,
                "code_challenge_method": "S256",
                "code_challenge": base64.urlsafe_b64encode(digest).decode().rstrip("="),
            }
            data["login_url"] = f"{ACCOUNTS}/authorize?{urlencode(query)}"
        self.ctx.publish(data)

    async def _connect(self, url: str) -> None:
        query = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        if self.connected or query.get("state") != self._state or "code" not in query:
            raise RuntimeError("Accesso non completato: ripetilo dall’inizio")
        await self._request_token(
            grant_type="authorization_code",
            code=query["code"],
            redirect_uri=self._redirect_uri,
            code_verifier=self._verifier,
        )
        self._publish_access()

    async def _request_token(self, **form: str) -> None:
        response = await self._http.post(f"{ACCOUNTS}/api/token", data={**form, "client_id": self.config["client_id"]})
        if response.status_code == 400:  # codice o accesso scaduti
            await self._save_refresh_token("")
            self._publish_access()
            self.ctx.publish_media(None)
            raise RuntimeError("Spotify ha rifiutato l’accesso: ripetilo dalla console")
        response.raise_for_status()
        body = response.json()
        self._token = body["access_token"]
        self._token_until = time.monotonic() + body["expires_in"] - 60
        if body.get("refresh_token"):  # non arriva sempre: se manca vale quello di prima
            await self._save_refresh_token(body["refresh_token"])

    async def _save_refresh_token(self, value: str) -> None:
        self.secrets["refresh_token"] = value
        await self.ctx.save_secrets({"refresh_token": value})

    async def _call(self, method: str, path: str, *, json: Any = None, **query: Any) -> Any:
        if not self.connected:
            raise RuntimeError("Spotify non è collegato")
        if time.monotonic() >= self._token_until:
            await self._request_token(grant_type="refresh_token", refresh_token=self.secrets["refresh_token"])
        response = await self._http.request(
            method,
            f"{API}{path}",
            params={k: v for k, v in query.items() if v is not None},
            json=json,
            headers={"Authorization": f"Bearer {self._token}"},
        )
        if response.status_code == 401:
            self._token_until = 0
        if response.is_error:
            _fail(response)
        return response.json() if response.content and method == "GET" else None

    # --- stato -------------------------------------------------------------

    async def refresh(self) -> None:
        if not self.connected or time.monotonic() < self._next_refresh:
            return
        player = await self._call("GET", "/me/player", additional_types="track,episode")
        playing = bool(player and player["is_playing"])
        self._next_refresh = 0 if playing else time.monotonic() + IDLE_REFRESH_S
        if not player or not player.get("item"):
            self.ctx.publish_media(None)
            return
        item, context = player["item"], player.get("context")
        if item["uri"] != self._track_uri:
            liked = await self._call("GET", "/me/library/contains", uris=item["uri"])
            self._extra = {"liked": liked[0], "queue_length": len(await self._queue())}
            self._track_uri = item["uri"]
        if (context_uri := context["uri"] if context else "") != self._context_uri:
            self._source = await self._read_source(context_uri)
            self._context_uri = context_uri
        device = player["device"]
        self.ctx.publish_media(
            {
                "playing": playing,
                "track": {**_track(item), "duration_ms": item["duration_ms"]},
                "position_ms": player["progress_ms"] or 0,
                "position_at": utcnow().isoformat(),
                "shuffle": player["shuffle_state"],
                "repeat": player["repeat_state"],
                "volume": device["volume_percent"] or 0,
                "source": self._source,
                "output_name": device["name"],
                **self._extra,
            }
        )

    async def _read_source(self, uri: str) -> dict[str, str] | None:
        """Nome della playlist o dell'album da cui arriva il brano."""
        kind, _, item_id = uri.removeprefix("spotify:").partition(":")
        if kind not in ("playlist", "album"):
            return None
        try:
            name = (await self._call("GET", f"/{kind}s/{item_id}"))["name"]
        except RuntimeError:  # alcune playlist di Spotify non si possono leggere
            return None
        return {"kind": kind, "name": name, "service": "Spotify"}

    # --- azioni ------------------------------------------------------------

    async def run_action(self, action: str, params: dict[str, Any]) -> dict[str, Any] | None:
        match action:
            case "connect":
                await self._connect(params["url"])
            case "command":
                await self._command(params)
            case "queue":
                return {"items": await self._queue()}
            case "outputs":
                return {"items": await self._outputs()}
            case "search":
                return {"items": await self._search(params["q"])}
        return None

    async def _command(self, c: dict[str, Any]) -> None:
        match c["action"]:
            case "play":
                await self._play(c.get("uri"), c.get("output_id"), c.get("volume"))
            case "pause":
                await self._call("PUT", "/me/player/pause")
            case "next" | "previous":
                await self._call("POST", f"/me/player/{c['action']}")
            case "seek":
                await self._call("PUT", "/me/player/seek", position_ms=c["position_ms"])
            case "volume":
                await self._call("PUT", "/me/player/volume", volume_percent=c["volume"])
            case "shuffle":
                await self._call("PUT", "/me/player/shuffle", state=c["shuffle"])
            case "repeat":
                await self._call("PUT", "/me/player/repeat", state=c["repeat"])
            case "transfer":
                await self._call("PUT", "/me/player", json={"device_ids": [c["output_id"]]})
            case "like":
                if not self._track_uri:
                    raise RuntimeError("Niente in riproduzione")
                await self._call("PUT" if c["liked"] else "DELETE", "/me/library", uris=self._track_uri)
                self._extra["liked"] = c["liked"]
        # lo stato di Spotify cambia un attimo dopo il comando: letto subito sarebbe quello di prima
        await asyncio.sleep(SETTLE_S)
        self._next_refresh = 0

    async def _play(self, address: str | None, output_id: str | None = None, volume: int | None = None) -> None:
        body: dict[str, Any] = {}
        if address:
            uri = to_uri(address)
            body = {"uris": [uri]} if uri.startswith(("spotify:track:", "spotify:episode:")) else {"context_uri": uri}
        outputs = await self._outputs()
        device_id = output_id
        if output_id:
            await self._prepare(output_id, volume)
        elif not any(o["active"] for o in outputs):
            if not outputs:
                raise RuntimeError(ERRORS["NO_ACTIVE_DEVICE"])
            wanted = self.config["default_output"].casefold()
            device_id = next((o for o in outputs if o["name"].casefold() == wanted), outputs[0])["id"]
        await self._call("PUT", "/me/player/play", json=body, device_id=device_id)

    async def _prepare(self, output_id: str, volume: int | None) -> None:
        """Sposta la musica, ferma, sul dispositivo e regola il volume: così non parte forte."""
        player = await self._call("GET", "/me/player")
        if player and player["is_playing"]:
            await self._call("PUT", "/me/player/pause")
        await self._call("PUT", "/me/player", json={"device_ids": [output_id], "play": False})
        devices = (await self._call("GET", "/me/player/devices"))["devices"]
        if volume is not None and any(d["id"] == output_id and d.get("supports_volume", True) for d in devices):
            await asyncio.sleep(SETTLE_S)
            await self._call("PUT", "/me/player/volume", volume_percent=volume, device_id=output_id)

    async def _queue(self) -> list[dict[str, Any]]:
        return [_track(item) for item in (await self._call("GET", "/me/player/queue"))["queue"]]

    async def _outputs(self) -> list[dict[str, Any]]:
        devices = (await self._call("GET", "/me/player/devices"))["devices"]
        return [{"id": d["id"], "name": d["name"], "active": d["is_active"]} for d in devices if d["id"]]

    async def _search(self, text: str) -> list[dict[str, Any]]:
        found = await self._call("GET", "/search", q=text, type="track,album,playlist", limit=SEARCH_LIMIT)
        out = []
        for kind in ("track", "album", "playlist"):
            # nelle playlist Spotify lascia vuoti i posti di quelle che non si possono leggere
            for item in filter(None, found[f"{kind}s"]["items"]):
                out.append({"kind": kind, "uri": item["uri"], **_track(item)})
        return out


def to_uri(address: str) -> str:
    """Accetta `spotify:playlist:…` e l'indirizzo copiato dall'app."""
    if match := re.search(r"open\.spotify\.com/(?:intl-\w+/)?(\w+)/(\w+)", address):
        return f"spotify:{match[1]}:{match[2]}"
    if not re.fullmatch(r"spotify:\w+:\w+", address):
        raise RuntimeError("Indirizzo Spotify non valido")
    return address


def _track(item: dict[str, Any]) -> dict[str, Any]:
    """Titolo, autore e copertina di un brano, di un episodio, di un album o di una playlist."""
    album = item.get("album") or item.get("show") or item
    if "artists" in item:
        artist = ", ".join(a["name"] for a in item["artists"])
    else:
        artist = (item.get("show") or {}).get("name") or (item.get("owner") or {}).get("display_name") or ""
    images = album.get("images") or []
    return {
        "title": item["name"],
        "artist": artist,
        "album": album["name"] if album is not item else None,
        "art_url": images[0]["url"] if images else None,
    }


def _fail(response: httpx.Response) -> NoReturn:
    try:
        error = response.json()["error"]
    except (ValueError, KeyError, TypeError):
        error = {}
    raise RuntimeError(ERRORS.get(error.get("reason")) or f"Spotify: {error.get('message') or response.status_code}")
