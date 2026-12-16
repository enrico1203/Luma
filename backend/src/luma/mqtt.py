"""Collegamento al broker Mosquitto con riconnessione automatica.

Il backend parte anche se il broker non c'è: il ciclo riprova con attese
crescenti e, a ogni riconnessione, richiama i gestori `on_connect` (che
ripubblicano per esempio le configurazioni retained).
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import aiomqtt
import structlog

from luma.errors import LumaError

log = structlog.get_logger(__name__)

DYNSEC_TOPIC = "$CONTROL/dynamic-security/v1"
DYNSEC_RESPONSE = DYNSEC_TOPIC + "/response"


@dataclass(slots=True)
class Incoming:
    topic: str
    payload: bytes
    retain: bool

    def json(self) -> Any:
        if not self.payload:
            return None
        return json.loads(self.payload.decode("utf-8"))

    def text(self) -> str:
        return self.payload.decode("utf-8", errors="replace")


MessageHandler = Callable[[Incoming], Awaitable[None]]
ConnectHandler = Callable[[], Awaitable[None]]


def topic_matches(pattern: str, topic: str) -> bool:
    p_parts = pattern.split("/")
    t_parts = topic.split("/")
    for i, p in enumerate(p_parts):
        if p == "#":
            return True
        if i >= len(t_parts):
            return False
        if p != "+" and p != t_parts[i]:
            return False
    return len(p_parts) == len(t_parts)


class MqttManager:
    def __init__(
        self,
        host: str,
        port: int,
        username: str | None,
        password: str | None,
        client_id: str,
        *,
        dynsec: bool = False,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._client_id = client_id
        self._dynsec = dynsec
        self._client: aiomqtt.Client | None = None
        self._handlers: list[tuple[str, MessageHandler]] = []
        self._on_connect: list[ConnectHandler] = []
        self._task: asyncio.Task[None] | None = None
        self._connected = asyncio.Event()
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._stopping = False

    # --- registrazione -----------------------------------------------------

    def route(self, pattern: str, handler: MessageHandler) -> None:
        self._handlers.append((pattern, handler))

    def on_connect(self, handler: ConnectHandler) -> None:
        self._on_connect.append(handler)

    @property
    def connected(self) -> bool:
        return self._connected.is_set()

    async def wait_connected(self, timeout: float) -> bool:
        try:
            await asyncio.wait_for(self._connected.wait(), timeout)
            return True
        except TimeoutError:
            return False

    # --- ciclo -------------------------------------------------------------

    def start(self) -> None:
        self._stopping = False
        self._task = asyncio.create_task(self._run(), name="mqtt")

    async def stop(self) -> None:
        self._stopping = True
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
        self._connected.clear()

    async def _run(self) -> None:
        backoff = 1.0
        while not self._stopping:
            try:
                async with aiomqtt.Client(
                    self._host,
                    self._port,
                    username=self._username,
                    password=self._password,
                    identifier=self._client_id,
                    keepalive=30,
                ) as client:
                    self._client = client
                    patterns = {p for p, _ in self._handlers}
                    if self._dynsec:
                        patterns.add(DYNSEC_RESPONSE)
                    for pattern in sorted(patterns):
                        await client.subscribe(pattern, qos=1)
                    self._connected.set()
                    backoff = 1.0
                    log.info("mqtt_connected", host=self._host, port=self._port)
                    for cb in self._on_connect:
                        asyncio.create_task(self._guard_connect(cb))
                    async for message in client.messages:
                        await self._dispatch(message)
            except asyncio.CancelledError:
                raise
            except aiomqtt.MqttError as exc:
                log.warning("mqtt_disconnected", error=str(exc), retry_in_s=backoff)
            except Exception:
                log.exception("mqtt_loop_error")
            finally:
                self._client = None
                self._connected.clear()
                for fut in self._pending.values():
                    if not fut.done():
                        fut.set_exception(LumaError("mqtt_unavailable"))
                self._pending.clear()
            if self._stopping:
                break
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30.0)

    async def _guard_connect(self, cb: ConnectHandler) -> None:
        try:
            await cb()
        except Exception:
            log.exception("mqtt_on_connect_failed")

    async def _dispatch(self, message: aiomqtt.Message) -> None:
        topic = str(message.topic)
        payload = message.payload if isinstance(message.payload, bytes) else str(message.payload or "").encode()
        await self.dispatch_incoming(Incoming(topic, payload, bool(message.retain)))

    async def dispatch_incoming(self, incoming: Incoming) -> None:
        """Smista un messaggio ai gestori (usato anche dai test, senza broker)."""
        topic = incoming.topic
        if topic == DYNSEC_RESPONSE:
            self._dynsec_response(incoming)
            return
        for pattern, handler in self._handlers:
            if topic_matches(pattern, topic):
                try:
                    await handler(incoming)
                except Exception:
                    log.exception("mqtt_handler_failed", topic=topic)

    # --- pubblicazione -----------------------------------------------------

    async def publish(self, topic: str, payload: Any, *, retain: bool = False, qos: int = 1) -> None:
        client = self._client
        if client is None or not self.connected:
            raise LumaError("mqtt_unavailable")
        if isinstance(payload, (dict, list)):
            data: bytes | str = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        elif payload is None:
            data = b""
        else:
            data = payload
        try:
            await client.publish(topic, data, qos=qos, retain=retain)
        except aiomqtt.MqttError as exc:
            raise LumaError("mqtt_unavailable", details={"reason": str(exc)}) from exc

    # --- Dynamic Security --------------------------------------------------

    async def dynsec(self, commands: list[dict[str, Any]], timeout: float = 5.0) -> list[dict[str, Any]]:
        """Invia comandi al plugin Dynamic Security e restituisce le risposte, nello stesso ordine."""
        loop = asyncio.get_running_loop()
        futures = []
        for cmd in commands:
            corr = uuid.uuid4().hex
            cmd["correlationData"] = corr
            fut: asyncio.Future[dict[str, Any]] = loop.create_future()
            self._pending[corr] = fut
            futures.append((corr, fut))
        try:
            await self.publish(DYNSEC_TOPIC, {"commands": commands}, qos=1)
            results = []
            for _corr, fut in futures:
                results.append(await asyncio.wait_for(fut, timeout))
            return results
        except TimeoutError as exc:
            raise LumaError("mqtt_dynsec_failed", details={"reason": "timeout"}) from exc
        finally:
            for corr, _ in futures:
                self._pending.pop(corr, None)

    def _dynsec_response(self, incoming: Incoming) -> None:
        try:
            data = incoming.json() or {}
        except ValueError:
            return
        for resp in data.get("responses", []):
            corr = resp.get("correlationData")
            fut = self._pending.get(corr)
            if fut and not fut.done():
                fut.set_result(resp)
