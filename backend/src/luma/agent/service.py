"""Conversazioni con l'agente: dialogo col modello, strumenti, conferme, limite giornaliero.

Una risposta è una sequenza di eventi:
- text     {"text"}                     un pezzo della risposta
- tool     {"summary", "status"}        una chiamata all'API: running, done oppure failed
- confirm  {"id", ...descrizione}       serve una conferma; la conversazione resta in attesa
- error    {"code", "message"}
- done     {}

Il lavoro continua anche se il client chiude la connessione: così un'azione già
partita finisce sempre nella conversazione.
"""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

import structlog
from pydantic import BaseModel, Field
from sqlalchemy import select

from luma.agent import prompt
from luma.agent.llm import ChatModel
from luma.agent.tools import TOOLS, ApiCall, ApiTools, ToolError, parse_arguments
from luma.agent.voice import VoiceLink
from luma.core.permissions import Principal
from luma.errors import LumaError
from luma.storage.db import utcnow
from luma.storage.models import AgentConversation

if TYPE_CHECKING:
    from fastapi import FastAPI

    from luma.context import AppContext

log = structlog.get_logger(__name__)

CONFIG_KEY, SECRET_KEY, USAGE_KEY = "agent", "agent_key", "agent_usage"
KEY_AAD = b"agent:key"
MAX_STEPS = 15
MAX_HISTORY = 40

AgentEvent = dict[str, Any]


class AgentConfig(BaseModel):
    enabled: bool = False
    base_url: str = Field("https://api.deepseek.com", pattern=r"^https?://", max_length=200)
    model: str = Field("", max_length=100)
    daily_limit: int = Field(200, ge=1, le=10000, description="Richieste al modello in un giorno")
    voice_enabled: bool = Field(False, description='Ascolta "Hey Luma" dal microfono dell\'hub')
    display_user_id: str | None = Field(
        None, description="Account con cui l'agente agisce sul display, a voce o con la tastiera. Vuoto = display"
    )


def conversation_dict(row: AgentConversation) -> dict[str, Any]:
    return {
        "id": row.id,
        "title": row.title,
        "messages": visible_messages(row.messages),
        "pending": row.pending,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def visible_messages(messages: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Solo il dialogo: le chiamate agli strumenti restano interne."""
    return [
        {"role": m["role"], "text": m["content"]}
        for m in messages
        if m["role"] in ("user", "assistant") and m.get("content")
    ]


class AgentService:
    def __init__(self, ctx: AppContext) -> None:
        self._ctx = ctx
        self._tools: ApiTools | None = None
        self._busy: set[str] = set()
        self._tasks: set[asyncio.Task[None]] = set()
        self._voice = VoiceLink(ctx)

    async def start(self, app: FastAPI) -> None:
        self._tools = ApiTools(app)
        await self._apply()

    async def stop(self) -> None:
        await self._voice.stop()
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    # --- configurazione ----------------------------------------------------

    @property
    def config(self) -> AgentConfig:
        return AgentConfig(**self._ctx.store.get(CONFIG_KEY, {}))

    @property
    def key_set(self) -> bool:
        return self._ctx.store.get(SECRET_KEY) is not None

    async def set_config(self, config: AgentConfig) -> None:
        if config.display_user_id:
            await self._ctx.auth.get_user(config.display_user_id)
        if config.base_url != self.config.base_url:
            # una chiave vale per un solo provider: non va mandata a un altro indirizzo
            await self.set_key(None)
        await self._ctx.store.set(CONFIG_KEY, config.model_dump())
        await self._apply()

    async def set_key(self, key: str | None) -> None:
        if key:
            blob = self._ctx.keys.box.encrypt(key.encode(), KEY_AAD)
            await self._ctx.store.set(SECRET_KEY, base64.b64encode(blob).decode())
        else:
            await self._ctx.store.delete(SECRET_KEY)

    def model(self) -> ChatModel:
        config = self.config
        stored = self._ctx.store.get(SECRET_KEY)
        key = self._ctx.keys.box.decrypt(base64.b64decode(stored), KEY_AAD).decode() if stored else ""
        return ChatModel(config.base_url, key, config.model)

    def requests_today(self) -> int:
        usage = self._ctx.store.get(USAGE_KEY, {})
        return usage.get("requests", 0) if usage.get("date") == self._today() else 0

    @staticmethod
    def _today() -> str:
        return utcnow().date().isoformat()

    async def _count_request(self) -> None:
        count = self.requests_today()
        if count >= self.config.daily_limit:
            raise LumaError("agent_daily_limit")
        await self._ctx.store.set(USAGE_KEY, {"date": self._today(), "requests": count + 1})

    async def _apply(self) -> None:
        config = self.config
        active = config.enabled and bool(config.model)
        self._ctx.state.set("system/agent", {"enabled": active})
        await self._voice.set_enabled(active and config.voice_enabled)

    async def speaker(self, principal: Principal) -> Principal:
        """Chi parla con l'agente: dal display può essere un account scelto nelle impostazioni."""
        user_id = self.config.display_user_id
        if principal.kind != "kiosk" or not user_id:
            return principal
        return await self._ctx.auth.principal_for_user(user_id)

    # --- conversazioni -----------------------------------------------------

    async def list(self, user_id: str) -> list[dict[str, Any]]:
        async with self._ctx.sessions() as s:
            query = (
                select(AgentConversation)
                .where(AgentConversation.user_id == user_id)
                .order_by(AgentConversation.updated_at.desc())
            )
            rows = (await s.execute(query)).scalars().all()
        return [{"id": r.id, "title": r.title, "updated_at": r.updated_at} for r in rows]

    async def create(self, user_id: str) -> dict[str, Any]:
        row = AgentConversation(user_id=user_id)
        async with self._ctx.sessions() as s:
            s.add(row)
            await s.commit()
        return conversation_dict(row)

    async def get(self, user_id: str, conversation_id: str) -> AgentConversation:
        async with self._ctx.sessions() as s:
            row = await s.get(AgentConversation, conversation_id)
        if row is None or row.user_id != user_id:
            raise LumaError("conversation_not_found")
        return row

    async def delete(self, user_id: str, conversation_id: str) -> None:
        row = await self.get(user_id, conversation_id)
        async with self._ctx.sessions() as s:
            await s.delete(row)
            await s.commit()

    async def _save(self, conv: AgentConversation) -> None:
        async with self._ctx.sessions() as s:
            row = await s.get(AgentConversation, conv.id)
            if row is None:  # cancellata durante la risposta
                return
            row.title = conv.title
            row.messages = list(conv.messages)
            row.pending = conv.pending
            row.updated_at = utcnow()
            await s.commit()

    # --- dialogo -----------------------------------------------------------

    async def send(self, principal: Principal, conversation_id: str, text: str) -> AsyncIterator[AgentEvent]:
        conv = await self._open(principal, conversation_id)
        for call in unanswered(conv.messages):
            answer(conv, call, "Annullata: la persona ha scritto altro invece di confermare.")
        conv.pending = None
        conv.messages = [*conv.messages, {"role": "user", "content": text}]
        conv.title = conv.title or text[:80]
        return self._stream(conv, principal)

    async def decide(
        self, principal: Principal, conversation_id: str, confirmation_id: str, approve: bool
    ) -> AsyncIterator[AgentEvent]:
        conv = await self._open(principal, conversation_id)
        if conv.pending is None or conv.pending["id"] != confirmation_id:
            raise LumaError("agent_confirmation_expired")
        conv.pending = None
        if not approve:
            for call in unanswered(conv.messages):
                answer(conv, call, "La persona ha rifiutato.")
        return self._stream(conv, principal, approved=confirmation_id if approve else None)

    async def _open(self, principal: Principal, conversation_id: str) -> AgentConversation:
        config = self.config
        if not config.enabled or not config.model:
            raise LumaError("agent_disabled")
        conv = await self.get(principal.user_id, conversation_id)
        if conv.id in self._busy:
            raise LumaError("conflict", "L’agente sta ancora rispondendo")
        return conv

    async def _stream(
        self, conv: AgentConversation, principal: Principal, approved: str | None = None
    ) -> AsyncIterator[AgentEvent]:
        queue: asyncio.Queue[AgentEvent | None] = asyncio.Queue()
        self._busy.add(conv.id)

        async def work() -> None:
            try:
                await self._save(conv)
                async for event in self._converse(conv, principal, approved):
                    queue.put_nowait(event)
                queue.put_nowait({"type": "done"})
            except LumaError as exc:
                queue.put_nowait({"type": "error", "code": exc.code, "message": exc.message})
            except Exception:
                log.exception("agent_failed", conversation_id=conv.id)
                queue.put_nowait({"type": "error", "code": "internal_error", "message": "Errore interno"})
            finally:
                self._busy.discard(conv.id)
                queue.put_nowait(None)

        task = asyncio.create_task(work(), name=f"agent-{conv.id}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        while (event := await queue.get()) is not None:
            yield event

    async def _converse(
        self, conv: AgentConversation, principal: Principal, approved: str | None
    ) -> AsyncIterator[AgentEvent]:
        """Alterna modello e strumenti finché il modello risponde senza chiedere altro."""
        assert self._tools is not None
        model = self.model()
        for _ in range(MAX_STEPS):
            for call in unanswered(conv.messages):
                async for event in self._handle(conv, principal, call, approved):
                    yield event
                await self._save(conv)
                if conv.pending:
                    return
            if conv.messages[-1]["role"] == "assistant":
                return
            await self._count_request()
            system = {"role": "system", "content": prompt.build(self._ctx, self._tools, principal)}
            async for item in model.stream([system, *recent(conv.messages)], TOOLS):
                if isinstance(item, str):
                    yield {"type": "text", "text": item}
                else:
                    conv.messages = [*conv.messages, item]
            await self._save(conv)
        raise LumaError("agent_too_many_steps")

    async def _handle(
        self, conv: AgentConversation, principal: Principal, call: dict[str, Any], approved: str | None
    ) -> AsyncIterator[AgentEvent]:
        """Esegue una chiamata a uno strumento, oppure mette la conversazione in attesa di conferma."""
        assert self._tools is not None
        try:
            args = parse_arguments(call["function"]["arguments"])
            if call["function"]["name"] == "api_details":
                details = self._tools.details([str(o) for o in args.get("operations", [])][:10])
                answer(conv, call, json.dumps(details, ensure_ascii=False))
                return
            if call["function"]["name"] != "api_call":
                raise ToolError("Strumento sconosciuto")
            api_call = self._tools.parse_call(args)
        except ToolError as exc:
            answer(conv, call, str(exc))
            return
        if api_call.needs_confirmation and call["id"] != approved:
            conv.pending = {"id": call["id"], **api_call.describe()}
            yield {"type": "confirm", **conv.pending}
            return
        summary = api_call.summary or api_call.operation.summary
        yield {"type": "tool", "summary": summary, "status": "running"}
        status, text = await self._tools.execute(api_call, principal)
        answer(conv, call, f"HTTP {status}: {text}")
        if api_call.operation.method != "GET":
            await self._record(principal, conv, api_call, status)
        yield {"type": "tool", "summary": summary, "status": "done" if status < 400 else "failed"}

    async def _record(self, principal: Principal, conv: AgentConversation, call: ApiCall, status: int) -> None:
        phrase = next((m["content"] for m in reversed(conv.messages) if m["role"] == "user"), "")
        await self._ctx.audit.record(
            principal,
            "agent.call",
            f"{call.operation.method} {call.path}"[:128],
            {"phrase": phrase[:300], "status": status},
            actor=f"{principal.actor} (Luma Agent)"[:64],
        )


def unanswered(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Chiamate dell'ultimo messaggio del modello che non hanno ancora una risposta."""
    done = set()
    for message in reversed(messages):
        if message["role"] == "tool":
            done.add(message["tool_call_id"])
        else:
            return [c for c in message.get("tool_calls", []) if c["id"] not in done]
    return []


def answer(conv: AgentConversation, call: dict[str, Any], text: str) -> None:
    conv.messages = [*conv.messages, {"role": "tool", "tool_call_id": call["id"], "content": text}]


def recent(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Gli ultimi messaggi, a partire da una frase della persona: una chiamata non va separata dalla sua risposta."""
    starts = [i for i, m in enumerate(messages) if m["role"] == "user"]
    start = next((i for i in starts if i >= len(messages) - MAX_HISTORY), starts[-1])
    return messages[start:]
