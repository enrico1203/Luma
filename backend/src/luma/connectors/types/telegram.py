"""Bot Telegram. Interroga i server di Telegram, quindi non serve un indirizzo pubblico.

Una chat si collega in due modi: scrivendo al bot il codice mostrato in console
(in privato, in un gruppo con /abbina <codice>, o come post di un canale), oppure
indicandone l'ID o il @nome dalla console. I messaggi delle chat non collegate
vengono ignorati. Si possono configurare più bot: il primo ha id "telegram".
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import secrets
from typing import Any

import httpx
import structlog

from luma.connectors.base import ActionSpec, Connector, ConnectorHealth, ConnectorManifest, TriggerSpec
from luma.connectors.registry import register_connector_type

log = structlog.get_logger(__name__)

API_URL = "https://api.telegram.org"
POLL_S = 50
MAX_WRONG_CODES = 5

# ID numerico (i gruppi e i canali iniziano con -100) oppure @nome di un canale pubblico
CHAT_REF = r"^(-?\d{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31})$"

SEND_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["text"],
    "properties": {
        "text": {"type": "string", "title": "Testo", "minLength": 1, "maxLength": 1000},
        "chat_id": {
            "anyOf": [{"type": "integer"}, {"type": "null"}],
            "title": "Chat",
            "description": "Vuoto = tutte le chat collegate al bot",
            "default": None,
        },
    },
}


@register_connector_type
class TelegramConnector(Connector):
    manifest = ConnectorManifest(
        type="telegram",
        name="Telegram",
        description="Riceve notifiche e fotogrammi sul telefono, in un gruppo o in un canale. Crea un bot con "
        "@BotFather e incolla qui il token. Poi scrivi al bot il codice di abbinamento, oppure aggiungi la chat "
        "con il suo ID. Si possono collegare più bot.",
        multiple=True,
        config_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "forward_notifications": {
                    "type": "boolean",
                    "title": "Manda su Telegram tutte le notifiche",
                    "default": False,
                }
            },
        },
        secret_fields=("bot_token",),
        triggers=(TriggerSpec("telegram_message", "Messaggio ricevuto"),),
        actions=(
            ActionSpec("send_message", "Manda un messaggio", SEND_SCHEMA),
            ActionSpec(
                "send_photo",
                "Manda il fotogramma della telecamera",
                {
                    **SEND_SCHEMA,
                    "properties": {
                        **SEND_SCHEMA["properties"],
                        "camera_id": {
                            "type": ["string", "null"],
                            "title": "Telecamera",
                            "description": "Vuoto = la prima",
                            "maxLength": 32,
                            "default": None,
                        },
                    },
                },
            ),
            ActionSpec(
                "send_video",
                "Manda una clip della telecamera",
                {
                    **SEND_SCHEMA,
                    "required": ["text", "clip_id"],
                    "properties": {
                        **SEND_SCHEMA["properties"],
                        "clip_id": {"type": "string", "title": "Clip", "minLength": 1, "maxLength": 40},
                    },
                },
            ),
            ActionSpec(
                "add_chat",
                "Collega una chat con il suo ID",
                {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["chat"],
                    "properties": {
                        "chat": {
                            "type": "string",
                            "title": "ID della chat o @nome del canale",
                            "pattern": CHAT_REF,
                        }
                    },
                },
            ),
            ActionSpec(
                "forget_chat",
                "Scollega una chat",
                {"type": "object", "required": ["chat_id"], "properties": {"chat_id": {"type": "integer"}}},
            ),
        ),
    )

    async def start(self) -> None:
        token = self.secrets.get("bot_token")
        if not token:
            raise RuntimeError("Manca il token del bot")
        self._http = httpx.AsyncClient(base_url=f"{API_URL}/bot{token}/", timeout=POLL_S + 10)
        self._chats: list[dict[str, Any]] = self.ctx.load().get("chats", [])
        self._new_code()
        self._username = (await self._call("getMe"))["username"]
        self._publish()
        self._unsubscribe = self.ctx.subscribe("notification", self._on_notification)
        self._poll_task = asyncio.create_task(self._poll(), name="telegram-poll")

    async def stop(self) -> None:
        if hasattr(self, "_poll_task"):
            self._unsubscribe()
            self._poll_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._poll_task
        if hasattr(self, "_http"):
            await self._http.aclose()

    async def health(self) -> ConnectorHealth:
        if self._poll_task.done():
            return ConnectorHealth("error", "La lettura dei messaggi si è fermata")
        return ConnectorHealth("ok")

    async def _call(self, method: str, data: dict[str, Any] | None = None, files: Any = None) -> Any:
        try:
            response = await self._http.post(method, data=data, files=files)
        except httpx.HTTPError as exc:  # il messaggio originale contiene il token
            raise RuntimeError(f"Telegram non raggiungibile ({type(exc).__name__})") from None
        body = response.json()
        if not body.get("ok"):
            raise RuntimeError(f"Telegram: {body.get('description', response.status_code)}")
        return body["result"]

    # --- messaggi in arrivo ------------------------------------------------

    async def _poll(self) -> None:
        offset = 0
        while True:
            try:
                updates = await self._call("getUpdates", {"timeout": POLL_S, "offset": offset})
            except (RuntimeError, ValueError, KeyError) as exc:
                log.warning("telegram_poll_failed", error=str(exc))
                await asyncio.sleep(10)
                continue
            for update in updates:
                offset = update["update_id"] + 1
                # nei canali i messaggi arrivano come channel_post
                message = update.get("message") or update.get("channel_post") or {}
                if message.get("text"):
                    await self._on_message(message["chat"], message["text"].strip())

    async def _on_message(self, chat: dict[str, Any], text: str) -> None:
        if any(c["id"] == chat["id"] for c in self._chats):
            self.ctx.emit("telegram_message", {"text": text, "chat_id": chat["id"]})
            return
        if not hmac.compare_digest(_pair_text(text).encode(), self._code.encode()):
            self._wrong_codes += 1
            if self._wrong_codes >= MAX_WRONG_CODES:
                self._new_code()
                self._publish()
            return
        self._chats.append({"id": chat["id"], "name": _chat_name(chat)})
        self._new_code()
        await self._save_chats()
        await self._call("sendMessage", {"chat_id": chat["id"], "text": "Chat abbinata a LUMA."})

    async def _add_chat(self, ref: str) -> dict[str, Any]:
        try:
            info = await self._call("getChat", {"chat_id": ref})
        except RuntimeError as exc:
            if "not found" in str(exc).lower():
                raise RuntimeError(
                    "Chat non trovata: aggiungi il bot al gruppo, o come amministratore al canale, e riprova"
                ) from None
            raise
        chat = {"id": info["id"], "name": _chat_name(info)}
        if not any(c["id"] == chat["id"] for c in self._chats):
            self._chats.append(chat)
            await self._save_chats()
        return chat

    def _new_code(self) -> None:
        self._code = f"{secrets.randbelow(10**8):08d}"
        self._wrong_codes = 0

    async def _save_chats(self) -> None:
        await self.ctx.save({"chats": self._chats})
        self._publish()

    def _publish(self) -> None:
        self.ctx.publish({"bot": self._username, "pair_code": self._code, "chats": self._chats})

    # --- messaggi in uscita ------------------------------------------------

    async def _on_notification(self, event: Any) -> None:
        if self.config["forward_notifications"] and self._chats:
            title = event.data["title"]
            await self._send(f"{title}: {event.data['text']}" if title else event.data["text"])

    async def _send(
        self, text: str, photo: bytes | None = None, chat_id: int | None = None, video: bytes | None = None
    ) -> None:
        if not self._chats:
            raise RuntimeError("Nessuna chat abbinata al bot")
        chats = [c for c in self._chats if chat_id is None or c["id"] == chat_id]
        if not chats:
            raise RuntimeError("Questa chat non è collegata al bot")
        for chat in chats:
            if video is not None:
                await self._call(
                    "sendVideo",
                    {"chat_id": chat["id"], "caption": text, "supports_streaming": "true"},
                    files={"video": ("luma.mp4", video, "video/mp4")},
                )
            elif photo is None:
                await self._call("sendMessage", {"chat_id": chat["id"], "text": text})
            else:
                await self._call(
                    "sendPhoto", {"chat_id": chat["id"], "caption": text}, files={"photo": ("luma.jpg", photo)}
                )

    async def run_action(self, action: str, params: dict[str, Any]) -> dict[str, Any] | None:
        match action:
            case "send_message":
                await self._send(params["text"], chat_id=params["chat_id"])
            case "send_photo":
                photo = await self.ctx.camera_frame(params["camera_id"])
                await self._send(params["text"], photo, params["chat_id"])
            case "send_video":
                if self.ctx.clip_video is None:
                    raise RuntimeError("Clip non disponibili")
                video = await self.ctx.clip_video(params["clip_id"])
                await self._send(params["text"], chat_id=params["chat_id"], video=video)
            case "add_chat":
                return {"chat": await self._add_chat(params["chat"])}
            case "forget_chat":
                self._chats = [c for c in self._chats if c["id"] != params["chat_id"]]
                await self._save_chats()
        return None


def _chat_name(chat: dict[str, Any]) -> str:
    return str(chat.get("title") or chat.get("first_name") or chat.get("username") or chat["id"])


def _pair_text(text: str) -> str:
    """Il codice da solo, oppure dopo un comando: "/abbina 123", "/abbina@luma_bot 123", "/start 123"."""
    parts = text.split()
    if len(parts) == 2 and parts[0].split("@")[0] in ("/abbina", "/start"):
        return parts[1]
    return text
