"""WebSocket /api/v1/ws: fotografia, poi solo le differenze con numero progressivo.

Messaggi del server:
- {"type":"snapshot","seq":N,"state":{...}} alla connessione e quando serve ripartire;
- {"type":"patch","seq":N,"path":"devices/led/state/on","value":true} (con "op":"remove" se il percorso sparisce);
- {"type":"event","seq":N,"event":{"kind":...}};
- {"type":"pong","seq":N} in risposta a {"type":"ping"}.

Il client può mandare {"type":"resume","seq":N} (o collegarsi con ?resume=N):
se il server ha ancora le modifiche successive le rimanda, altrimenti manda una
nuova fotografia. Le patch ravvicinate sullo stesso percorso vengono raggruppate
(LUMA_WS_BATCH_MS): conta solo l'ultimo valore, quindi i numeri possono saltare.

Chiusure: 4401 accesso mancante o scaduto, 4403 origine non consentita.
"""

import asyncio
import contextlib
import copy
import json
import time
from typing import Any

import structlog
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from luma.api.deps import ACCESS_COOKIE, LISTENER_HEADER
from luma.auth import tokens
from luma.context import AppContext
from luma.core.permissions import P, Principal
from luma.core.state import Message, coalesce
from luma.errors import LumaError

log = structlog.get_logger(__name__)

router = APIRouter()

TOP_PERMS: dict[str, P] = {
    "devices": P.devices_read,
    "rooms": P.rooms_read,
    "nodes": P.nodes_read,
    "connectors": P.connectors_read,
    "routines": P.routines_read,
    "system": P.system_read,
    "media": P.media,
    "alarms": P.alarms_read,
    "calendar": P.calendar_read,
}

EVENT_PERMS: dict[str, P] = {
    "command_result": P.devices_read,
    "node_event": P.nodes_read,
    "node_config_failed": P.nodes_read,
    "node_enrollment": P.nodes_manage,
    "alarm_ringing": P.alarms_read,
    "alarm_dismissed": P.alarms_read,
    "alarm_snoozed": P.alarms_read,
    "reminder_due": P.reminders_read,
    "layout_changed": P.layouts_read,
    "display_locked": P.system_read,
    "notification": P.notifications,
    "notifications_read": P.notifications,
}


def filter_state(principal: Principal, state: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in state.items():
        perm = TOP_PERMS.get(key)
        if perm is not None and not principal.has(perm):
            out[key] = {}
            continue
        out[key] = value
    if principal.is_guest:
        out["devices"] = {k: v for k, v in out.get("devices", {}).items() if principal.can_see_device(k)}
    if not principal.has(P.nodes_manage) and isinstance(out.get("system"), dict):
        out["system"] = {k: v for k, v in out["system"].items() if k != "enrollments"}
    return out


def visible(principal: Principal, msg: Message) -> bool:
    if msg.audience is not None and msg.audience != principal.user_id:
        return False
    body = msg.body
    if body.get("type") == "patch":
        parts = str(body.get("path", "")).split("/")
        perm = TOP_PERMS.get(parts[0])
        if perm is not None and not principal.has(perm):
            return False
        if parts[0] == "devices" and len(parts) > 1 and not principal.can_see_device(parts[1]):
            return False
        if parts[0] == "system" and len(parts) > 1 and parts[1] == "enrollments":
            return principal.has(P.nodes_manage)
        return True
    if body.get("type") == "event":
        event = body.get("event") or {}
        perm = EVENT_PERMS.get(event.get("kind", ""))
        if perm is not None and not principal.has(perm):
            return False
        if event.get("kind") == "command_result" and event.get("target_type") == "device":
            return principal.can_see_device(str(event.get("target_id")))
        return True
    return True


async def _authenticate(ws: WebSocket, ctx: AppContext) -> tuple[Principal | None, bool]:
    """Restituisce (principal, via_cookie)."""
    if ctx.settings.trust_listener_header and ws.headers.get(LISTENER_HEADER, "").lower() == "kiosk":
        return ctx.auth.kiosk_principal(setup_mode=not ctx.setup.completed), False
    token = ws.query_params.get("token")
    auth = ws.headers.get("authorization", "")
    if not token and auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    try:
        if token:
            if token.startswith(tokens.API_KEY_PREFIX):
                return await ctx.auth.principal_from_api_key(token), False
            return await ctx.auth.principal_from_access(token), False
        cookie = ws.cookies.get(ACCESS_COOKIE)
        if cookie:
            return await ctx.auth.principal_from_access(cookie, via_cookie=True), True
    except LumaError:
        return None, False
    return None, False


def _origin_allowed(ws: WebSocket, ctx: AppContext) -> bool:
    """Con i cookie il browser li manda anche da altri siti: si accetta solo la stessa origine."""
    origin = ws.headers.get("origin")
    if not origin:
        return True
    host = ws.headers.get("x-forwarded-host") or ws.headers.get("host", "")
    allowed = {
        f"https://{host}",
        f"http://{host}",
        *ctx.settings.allowed_origins,
        ctx.settings.public_url.rstrip("/"),
    }
    return origin.rstrip("/") in allowed


class _Conn:
    def __init__(self, ws: WebSocket, ctx: AppContext, principal: Principal) -> None:
        self.ws = ws
        self.ctx = ctx
        self.principal = principal
        self.last_seq = 0
        self.lock = asyncio.Lock()
        self.sub = ctx.state.subscribe()

    async def send(self, body: dict[str, Any]) -> None:
        await self.ws.send_text(json.dumps(body, separators=(",", ":"), ensure_ascii=False, default=str))

    async def snapshot(self) -> None:
        async with self.lock:
            # svuota la coda: la fotografia contiene già tutto
            while not self.sub.queue.empty():
                self.sub.queue.get_nowait()
            self.sub.overflow = False
            seq, state = self.ctx.state.snapshot()
            await self.send({"type": "snapshot", "seq": seq, "state": filter_state(self.principal, state)})
            self.last_seq = seq

    async def resume(self, seq: int) -> None:
        async with self.lock:
            msgs = self.ctx.state.since(seq)
            if msgs is not None:
                # Congela il limite prima del primo await. I nuovi messaggi
                # restano in coda per writer anche durante un invio lento.
                limite = self.ctx.state.seq
                while not self.sub.queue.empty():
                    self.sub.queue.get_nowait()
                for m in coalesce(msgs):
                    if visible(self.principal, m):
                        await self.send(m.body)
                self.last_seq = limite
                return
        await self.snapshot()

    async def writer(self) -> None:
        batch_s = self.ctx.settings.ws_batch_ms / 1000
        while True:
            first = await self.sub.queue.get()
            if batch_s > 0:
                await asyncio.sleep(batch_s)
            pending = [first]
            while not self.sub.queue.empty():
                pending.append(self.sub.queue.get_nowait())
            if self.sub.overflow:
                await self.snapshot()
                continue
            async with self.lock:
                for m in coalesce(pending):
                    if m.seq <= self.last_seq:
                        continue
                    if visible(self.principal, m):
                        await self.send(m.body)
                    self.last_seq = m.seq

    async def reader(self) -> None:
        while True:
            raw = await self.ws.receive_text()
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            kind = msg.get("type")
            if kind == "resume" and isinstance(msg.get("seq"), int):
                await self.resume(msg["seq"])
            elif kind == "ping":
                async with self.lock:
                    await self.send({"type": "pong", "seq": self.ctx.state.seq})
            elif kind == "snapshot":
                await self.snapshot()

    async def expiry(self) -> None:
        exp = self.principal.token_exp
        if exp is None:
            await asyncio.Event().wait()
            return
        await asyncio.sleep(max(0.0, exp - time.time()))


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    ctx: AppContext = ws.app.state.ctx
    principal, via_cookie = await _authenticate(ws, ctx)
    await ws.accept()
    if principal is None:
        await ws.close(code=4401, reason="accesso richiesto")
        return
    if via_cookie and not _origin_allowed(ws, ctx):
        await ws.close(code=4403, reason="origine non consentita")
        return
    conn = _Conn(ws, ctx, principal)
    try:
        resume = ws.query_params.get("resume")
        if resume is not None and resume.isdigit():
            await conn.resume(int(resume))
        else:
            await conn.snapshot()
        tasks = [
            asyncio.create_task(conn.writer()),
            asyncio.create_task(conn.reader()),
            asyncio.create_task(conn.expiry()),
        ]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()
        for t in pending:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await t
        expired = tasks[2] in done
        for t in done:
            exc = t.exception() if not t.cancelled() else None
            if exc is not None and not isinstance(exc, WebSocketDisconnect):
                log.debug("ws_task_ended", error=repr(exc))
        if expired:
            with contextlib.suppress(Exception):
                await ws.close(code=4401, reason="token scaduto")
    except WebSocketDisconnect:
        pass
    finally:
        ctx.state.unsubscribe(conn.sub)


__all__ = ["router", "filter_state", "visible", "copy"]
