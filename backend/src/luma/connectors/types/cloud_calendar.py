"""Google Calendar e calendario Microsoft (Outlook, Microsoft 365), in lettura e scrittura.

Entrambi usano OAuth con PKCE: si crea un'app sul sito di Google o di Microsoft,
si aggiunge l'indirizzo di ritorno della console e si incolla l'ID client (e, per
Google, la chiave segreta). Si apre `login_url`, si accetta e il servizio rimanda
alla console, che passa l'indirizzo di ritorno all'azione `connect`.

Il parametro `state` comincia con l'id del connettore e un punto: così la
console sa a quale connettore restituire l'accesso. Si possono collegare tutti e
due: il servizio del calendario dell'hub ne unisce gli eventi.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from abc import abstractmethod
from datetime import UTC, date, datetime, timedelta
from typing import Any, ClassVar
from urllib.parse import parse_qs, urlencode, urlsplit

from luma.connectors.base import ActionSpec, Connector, ConnectorHealth, ConnectorManifest
from luma.connectors.registry import register_connector_type

PAGES = 4
EVENT_PARAMS = {
    "type": "object",
    "properties": {
        "id": {"type": "string", "maxLength": 1024},
        "title": {"type": "string", "minLength": 1, "maxLength": 200},
        "start": {"type": "string", "format": "date-time"},
        "end": {"type": "string", "format": "date-time"},
        "all_day": {"type": "boolean"},
        "location": {"type": ["string", "null"], "maxLength": 200},
        "notes": {"type": ["string", "null"], "maxLength": 2000},
    },
}
ACTIONS = (
    ActionSpec(
        "connect",
        "Completa l’accesso",
        {"type": "object", "required": ["url"], "properties": {"url": {"type": "string", "maxLength": 2000}}},
    ),
    # usate dal calendario dell'hub, che ne controlla i parametri
    ActionSpec("create_event", "Crea un evento", {**EVENT_PARAMS, "required": ["title", "start", "end"]}),
    ActionSpec("update_event", "Modifica un evento", {**EVENT_PARAMS, "required": ["id"]}),
    ActionSpec("delete_event", "Elimina un evento", {**EVENT_PARAMS, "required": ["id"]}),
)


def _client_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["client_id"],
        "properties": {"client_id": {"type": "string", "title": "ID client", "minLength": 8, "maxLength": 200}},
    }


class CloudCalendar(Connector):
    """Accesso OAuth e cache degli eventi; le sottoclassi parlano con il proprio servizio."""

    AUTHORIZE: ClassVar[str]
    TOKEN: ClassVar[str]
    SCOPES: ClassVar[str]
    EXTRA_AUTH: ClassVar[dict[str, str]] = {}
    NAME: ClassVar[str]

    async def start(self) -> None:
        self._http = self.ctx.http()
        self._token, self._token_until = "", 0.0
        self._events: list[dict[str, Any]] = []
        self._publish()

    async def stop(self) -> None:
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

    def _publish(self) -> None:
        data: dict[str, Any] = {
            "name": self.NAME,
            "connected": self.connected,
            "redirect_uri": self._redirect_uri,
            "login_url": None,
            "events": self._events,
        }
        if not self.connected:
            self._state = f"{self.ctx.instance_id}.{secrets.token_urlsafe(16)}"
            self._verifier = secrets.token_urlsafe(64)
            digest = hashlib.sha256(self._verifier.encode()).digest()
            query = {
                "client_id": self.config["client_id"],
                "response_type": "code",
                "redirect_uri": self._redirect_uri,
                "state": self._state,
                "scope": self.SCOPES,
                "code_challenge_method": "S256",
                "code_challenge": base64.urlsafe_b64encode(digest).decode().rstrip("="),
                **self.EXTRA_AUTH,
            }
            data["login_url"] = f"{self.AUTHORIZE}?{urlencode(query)}"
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
        await self.refresh()

    async def _request_token(self, **form: str) -> None:
        form = {**form, "client_id": self.config["client_id"]}
        if self.secrets.get("client_secret"):
            form["client_secret"] = self.secrets["client_secret"]
        response = await self._http.post(self.TOKEN, data=form)
        if response.status_code in (400, 401):  # codice o accesso scaduti, o revocati
            self.secrets["refresh_token"] = ""
            await self.ctx.save_secrets({"refresh_token": ""})
            self._events = []
            self._publish()
            raise RuntimeError(f"{self.NAME} ha rifiutato l’accesso: ripetilo dalla console")
        response.raise_for_status()
        body = response.json()
        self._token = body["access_token"]
        self._token_until = time.monotonic() + body.get("expires_in", 3600) - 60
        if body.get("refresh_token"):
            self.secrets["refresh_token"] = body["refresh_token"]
            await self.ctx.save_secrets({"refresh_token": body["refresh_token"]})

    async def _call(self, method: str, url: str, **kwargs: Any) -> Any:
        if not self.connected:
            raise RuntimeError(f"{self.NAME} non è collegato")
        if time.monotonic() >= self._token_until:
            await self._request_token(grant_type="refresh_token", refresh_token=self.secrets["refresh_token"])
        headers = {"Authorization": f"Bearer {self._token}", **kwargs.pop("headers", {})}
        response = await self._http.request(method, url, headers=headers, **kwargs)
        if response.status_code == 401:
            self._token_until = 0
        if response.status_code == 404:
            raise RuntimeError("Evento non trovato")
        if response.is_error:
            raise RuntimeError(f"{self.NAME} risponde con errore {response.status_code}")
        return response.json() if response.content else None

    # --- eventi ------------------------------------------------------------

    async def refresh(self) -> None:
        if not self.connected:
            return
        from luma.calendar.service import window

        start, end = window(self.ctx.timezone)
        self._events = sorted(await self._list(start, end), key=lambda e: e["start"])
        self._publish()

    async def run_action(self, action: str, params: dict[str, Any]) -> dict[str, Any] | None:
        if action == "connect":
            await self._connect(params["url"])
            return {"connected": True}
        if action == "create_event":
            event = await self._create(params)
        elif action == "update_event":
            event = await self._update(params["id"], params)
        elif action == "delete_event":
            await self._delete(params["id"])
            self._events = [e for e in self._events if e["id"] != params["id"]]
            self._publish()
            return {}
        else:
            raise NotImplementedError(action)
        self._events = sorted([*(e for e in self._events if e["id"] != event["id"]), event], key=lambda e: e["start"])
        self._publish()
        return event

    def _local(self, value: str) -> datetime:
        return datetime.fromisoformat(value).astimezone(self.ctx.timezone)

    def _day(self, value: str) -> date:
        return self._local(value).date()

    @abstractmethod
    async def _list(self, start: datetime, end: datetime) -> list[dict[str, Any]]: ...

    @abstractmethod
    async def _create(self, fields: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    async def _update(self, event_id: str, fields: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    async def _delete(self, event_id: str) -> None: ...


# --- Google ------------------------------------------------------------------

GOOGLE_API = "https://www.googleapis.com/calendar/v3/calendars/primary/events"


@register_connector_type
class GoogleCalendar(CloudCalendar):
    AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN = "https://oauth2.googleapis.com/token"
    SCOPES = "https://www.googleapis.com/auth/calendar.events"
    EXTRA_AUTH = {"access_type": "offline", "prompt": "consent"}
    NAME = "Google"

    manifest = ConnectorManifest(
        type="google_calendar",
        name="Google Calendar",
        description="Legge e modifica il calendario principale del tuo account Google. Su console.cloud.google.com "
        "attiva Google Calendar API, crea un ID client OAuth di tipo «Applicazione web» con l’indirizzo di ritorno "
        "della console e incolla ID client e chiave segreta.",
        config_schema=_client_schema(),
        secret_fields=("client_secret", "refresh_token"),
        actions=ACTIONS,
        refresh_interval_s=600,
    )

    async def start(self) -> None:
        if not self.secrets.get("client_secret"):
            raise RuntimeError("Manca la chiave segreta del client Google")
        await super().start()

    def _from_google(self, item: dict[str, Any]) -> dict[str, Any]:
        all_day = bool(item["start"].get("date"))
        if all_day:
            start = datetime.fromisoformat(item["start"]["date"]).replace(tzinfo=self.ctx.timezone)
            end = datetime.fromisoformat(item["end"]["date"]).replace(tzinfo=self.ctx.timezone)
        else:
            start, end = self._local(item["start"]["dateTime"]), self._local(item["end"]["dateTime"])
        return {
            "id": item["id"],
            "title": item.get("summary") or "Senza titolo",
            "start": start.isoformat(),
            "end": end.isoformat(),
            "all_day": all_day,
            "location": item.get("location"),
            "notes": item.get("description"),
        }

    def _to_google(self, fields: dict[str, Any]) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if "title" in fields:
            body["summary"] = fields["title"]
        if "location" in fields:
            body["location"] = fields["location"] or ""
        if "notes" in fields:
            body["description"] = fields["notes"] or ""
        if "start" in fields and "end" in fields:
            if fields.get("all_day"):
                body["start"] = {"date": self._day(fields["start"]).isoformat(), "dateTime": None}
                body["end"] = {"date": self._day(fields["end"]).isoformat(), "dateTime": None}
            else:
                body["start"] = {"dateTime": self._local(fields["start"]).isoformat(), "date": None}
                body["end"] = {"dateTime": self._local(fields["end"]).isoformat(), "date": None}
        return body

    async def _list(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        params: dict[str, Any] = {
            "timeMin": start.isoformat(),
            "timeMax": end.isoformat(),
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": 250,
        }
        for _ in range(PAGES):
            body = await self._call("GET", GOOGLE_API, params=params)
            out += [self._from_google(i) for i in body.get("items", []) if i.get("status") != "cancelled"]
            if not body.get("nextPageToken"):
                break
            params["pageToken"] = body["nextPageToken"]
        return out

    async def _create(self, fields: dict[str, Any]) -> dict[str, Any]:
        return self._from_google(await self._call("POST", GOOGLE_API, json=self._to_google(fields)))

    async def _update(self, event_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        item = await self._call("PATCH", f"{GOOGLE_API}/{event_id}", json=self._to_google(fields))
        return self._from_google(item)

    async def _delete(self, event_id: str) -> None:
        await self._call("DELETE", f"{GOOGLE_API}/{event_id}")


# --- Microsoft ---------------------------------------------------------------

GRAPH = "https://graph.microsoft.com/v1.0/me"
UTC_HEADER = {"Prefer": 'outlook.timezone="UTC"'}


def _graph_time(value: dict[str, str]) -> datetime:
    """Graph scrive fino a sette decimali e senza fuso: con l'intestazione Prefer è UTC."""
    text = value["dateTime"]
    if "." in text:
        head, frac = text.split(".", 1)
        text = f"{head}.{frac[:6]}"
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


@register_connector_type
class MicrosoftCalendar(CloudCalendar):
    AUTHORIZE = "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
    TOKEN = "https://login.microsoftonline.com/common/oauth2/v2.0/token"
    SCOPES = "offline_access Calendars.ReadWrite"
    NAME = "Microsoft"

    manifest = ConnectorManifest(
        type="microsoft_calendar",
        name="Calendario Microsoft",
        description="Legge e modifica il calendario di Outlook o Microsoft 365. Su entra.microsoft.com registra "
        "un’app per account personali e aziendali, aggiungi la piattaforma «App per dispositivi mobili e desktop» "
        "con l’indirizzo di ritorno della console e incolla l’ID applicazione (client).",
        config_schema=_client_schema(),
        secret_fields=("client_secret", "refresh_token"),
        actions=ACTIONS,
        refresh_interval_s=600,
    )

    def _from_graph(self, item: dict[str, Any]) -> dict[str, Any]:
        all_day = bool(item.get("isAllDay"))
        start, end = _graph_time(item["start"]), _graph_time(item["end"])
        if all_day:  # mezzanotti del fuso dell'evento: si tengono come giorni
            start = datetime.combine(start.date(), datetime.min.time(), self.ctx.timezone)
            end = datetime.combine(end.date(), datetime.min.time(), self.ctx.timezone)
        location = (item.get("location") or {}).get("displayName") or None
        return {
            "id": item["id"],
            "title": item.get("subject") or "Senza titolo",
            "start": start.astimezone(self.ctx.timezone).isoformat(),
            "end": end.astimezone(self.ctx.timezone).isoformat(),
            "all_day": all_day,
            "location": location,
            "notes": item.get("bodyPreview") or None,
        }

    def _to_graph(self, fields: dict[str, Any]) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if "title" in fields:
            body["subject"] = fields["title"]
        if "location" in fields:
            body["location"] = {"displayName": fields["location"] or ""}
        if "notes" in fields:
            body["body"] = {"contentType": "text", "content": fields["notes"] or ""}
        if "start" in fields and "end" in fields:
            all_day = bool(fields.get("all_day"))
            zone = str(self.ctx.timezone)
            if all_day:
                first, last = self._day(fields["start"]), self._day(fields["end"])
                if last <= first:
                    last = first + timedelta(days=1)
                body["start"] = {"dateTime": f"{first.isoformat()}T00:00:00", "timeZone": zone}
                body["end"] = {"dateTime": f"{last.isoformat()}T00:00:00", "timeZone": zone}
            else:
                fmt = "%Y-%m-%dT%H:%M:%S"
                body["start"] = {"dateTime": self._local(fields["start"]).strftime(fmt), "timeZone": zone}
                body["end"] = {"dateTime": self._local(fields["end"]).strftime(fmt), "timeZone": zone}
            body["isAllDay"] = all_day
        return body

    async def _list(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        url: str | None = f"{GRAPH}/calendarView"
        params: dict[str, Any] | None = {
            "startDateTime": start.astimezone(UTC).isoformat(),
            "endDateTime": end.astimezone(UTC).isoformat(),
            "$top": 250,
            "$select": "id,subject,start,end,isAllDay,location,bodyPreview,isCancelled",
        }
        for _ in range(PAGES):
            if url is None:
                break
            body = await self._call("GET", url, params=params, headers=UTC_HEADER)
            out += [self._from_graph(i) for i in body.get("value", []) if not i.get("isCancelled")]
            url, params = body.get("@odata.nextLink"), None  # il link porta già i parametri
        return out

    async def _create(self, fields: dict[str, Any]) -> dict[str, Any]:
        item = await self._call("POST", f"{GRAPH}/events", json=self._to_graph(fields), headers=UTC_HEADER)
        return self._from_graph(item)

    async def _update(self, event_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        item = await self._call("PATCH", f"{GRAPH}/events/{event_id}", json=self._to_graph(fields), headers=UTC_HEADER)
        return self._from_graph(item)

    async def _delete(self, event_id: str) -> None:
        await self._call("DELETE", f"{GRAPH}/events/{event_id}")
