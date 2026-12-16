"""Client MQTT asincrono: paho-mqtt in un thread, più un broker in memoria per i test.

paho-mqtt è nei pacchetti di Raspberry Pi OS (``python3-paho-mqtt``), quindi il
nodo non ha bisogno di librerie fuori da apt.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)

__all__ = [
    "Message",
    "MqttClient",
    "PahoMqttClient",
    "MemoryBroker",
    "MemoryMqttClient",
    "topic_matches",
    "NotConnected",
]

Handler = Callable[["Message"], Awaitable[None] | None]


class NotConnected(ConnectionError):
    pass


@dataclass(frozen=True)
class Message:
    topic: str
    payload: bytes
    retain: bool = False

    def json(self) -> Any:
        return json.loads(self.payload.decode("utf-8")) if self.payload else None


def topic_matches(pattern: str, topic: str) -> bool:
    p = pattern.split("/")
    t = topic.split("/")
    for i, part in enumerate(p):
        if part == "#":
            return True
        if i >= len(t):
            return False
        if part != "+" and part != t[i]:
            return False
    return len(p) == len(t)


def _encode(payload: Any) -> bytes:
    if isinstance(payload, bytes):
        return payload
    if isinstance(payload, str):
        return payload.encode("utf-8")
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class MqttClient:
    """Interfaccia comune. ``connected_event`` è impostato quando il broker risponde."""

    def __init__(self) -> None:
        self.connected = False
        self.connected_event = asyncio.Event()
        self._subs: dict[str, Handler] = {}
        self.on_connect: list[Callable[[], Awaitable[None] | None]] = []
        self.on_disconnect: list[Callable[[], Awaitable[None] | None]] = []
        # i messaggi in arrivo si gestiscono uno alla volta, nell'ordine di arrivo
        self._inbox: asyncio.Queue[tuple[str | None, Message]] = asyncio.Queue()
        self._worker: asyncio.Task | None = None

    def _ensure_worker(self) -> None:
        if self._worker is None or self._worker.done():
            self._worker = asyncio.get_running_loop().create_task(self._work())

    async def _work(self) -> None:
        while True:
            pattern, msg = await self._inbox.get()
            if pattern is None:
                await self._dispatch(msg)
            else:
                handler = self._subs.get(pattern)
                if handler is not None:
                    await self._call(handler, msg)

    def _enqueue(self, msg: Message, pattern: str | None = None) -> None:
        self._inbox.put_nowait((pattern, msg))

    async def _call(self, handler: Handler, msg: Message) -> None:
        try:
            res = handler(msg)
            if asyncio.iscoroutine(res):
                await res
        except Exception:
            log.exception("errore gestendo %s", msg.topic)

    def _stop_worker(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            self._worker = None

    async def start(self) -> None:  # pragma: no cover - interfaccia
        raise NotImplementedError

    async def stop(self) -> None:  # pragma: no cover
        raise NotImplementedError

    async def publish(
        self, topic: str, payload: Any, qos: int = 1, retain: bool = False, timeout: float = 10.0
    ) -> None:
        raise NotImplementedError  # pragma: no cover

    async def subscribe(self, pattern: str, handler: Handler) -> None:
        raise NotImplementedError  # pragma: no cover

    async def unsubscribe(self, pattern: str) -> None:
        raise NotImplementedError  # pragma: no cover

    async def _dispatch(self, msg: Message) -> None:
        for pattern, handler in list(self._subs.items()):
            if topic_matches(pattern, msg.topic):
                await self._call(handler, msg)

    async def _fire(self, callbacks) -> None:
        for cb in list(callbacks):
            try:
                res = cb()
                if asyncio.iscoroutine(res):
                    await res
            except Exception:
                log.exception("errore nella richiamata MQTT")


class PahoMqttClient(MqttClient):
    def __init__(
        self,
        host: str,
        port: int = 1883,
        username: str | None = None,
        password: str | None = None,
        client_id: str | None = None,
        will: tuple[str, Any, bool] | None = None,
        keepalive: int = 30,
    ):
        super().__init__()
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.client_id = client_id or f"luma-{uuid.uuid4().hex[:8]}"
        self.will = will
        self.keepalive = keepalive
        self._client = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._acks: dict[int, asyncio.Future] = {}

    async def start(self) -> None:
        import paho.mqtt.client as mqtt  # type: ignore[import-not-found]

        self._loop = asyncio.get_running_loop()
        self._ensure_worker()
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=self.client_id, clean_session=True)
        if self.username:
            c.username_pw_set(self.username, self.password)
        if self.will:
            topic, payload, retain = self.will
            c.will_set(topic, _encode(payload), qos=1, retain=retain)
        c.reconnect_delay_set(1, 30)
        c.on_connect = self._on_connect
        c.on_disconnect = self._on_disconnect
        c.on_message = self._on_message
        c.on_publish = self._on_publish
        self._client = c
        c.connect_async(self.host, self.port, self.keepalive)
        c.loop_start()

    async def stop(self) -> None:
        if self._client is not None:
            c = self._client
            self._client = None
            await asyncio.to_thread(c.disconnect)
            await asyncio.to_thread(c.loop_stop)
        self._stop_worker()
        self.connected = False
        self.connected_event.clear()

    # richiamate dal thread di paho
    def _on_connect(self, client, userdata, flags, reason_code, properties=None) -> None:
        if getattr(reason_code, "is_failure", False):
            log.warning("broker MQTT rifiuta la connessione: %s", reason_code)
            return
        assert self._loop is not None
        self._loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._connected()))

    async def _connected(self) -> None:
        self.connected = True
        self.connected_event.set()
        log.info("collegato al broker %s:%s", self.host, self.port)
        for pattern in list(self._subs):
            if self._client is not None:
                self._client.subscribe(pattern, qos=1)
        await self._fire(self.on_connect)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None) -> None:
        assert self._loop is not None
        self._loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._disconnected()))

    async def _disconnected(self) -> None:
        was = self.connected
        self.connected = False
        self.connected_event.clear()
        for fut in self._acks.values():
            if not fut.done():
                fut.set_exception(NotConnected("connessione MQTT persa"))
        self._acks.clear()
        if was:
            log.warning("connessione al broker persa")
            await self._fire(self.on_disconnect)

    def _on_message(self, client, userdata, message) -> None:
        msg = Message(message.topic, bytes(message.payload), bool(message.retain))
        assert self._loop is not None
        self._loop.call_soon_threadsafe(self._enqueue, msg)

    def _on_publish(self, client, userdata, mid, reason_code=None, properties=None) -> None:
        assert self._loop is not None

        def done() -> None:
            fut = self._acks.pop(mid, None)
            if fut and not fut.done():
                fut.set_result(None)

        self._loop.call_soon_threadsafe(done)

    async def publish(
        self, topic: str, payload: Any, qos: int = 1, retain: bool = False, timeout: float = 10.0
    ) -> None:
        if self._client is None or not self.connected:
            raise NotConnected("broker MQTT non collegato")
        fut = asyncio.get_running_loop().create_future()
        info = self._client.publish(topic, _encode(payload), qos=qos, retain=retain)
        if info.rc != 0:
            raise NotConnected(f"pubblicazione rifiutata ({info.rc})")
        if qos == 0:
            return
        if info.is_published():
            return
        self._acks[info.mid] = fut
        if info.is_published():  # la conferma può arrivare prima della registrazione
            self._acks.pop(info.mid, None)
            return
        try:
            await asyncio.wait_for(fut, timeout)
        except TimeoutError as exc:
            self._acks.pop(info.mid, None)
            raise NotConnected("conferma del broker non arrivata") from exc

    async def subscribe(self, pattern: str, handler: Handler) -> None:
        self._subs[pattern] = handler
        if self._client is not None and self.connected:
            self._client.subscribe(pattern, qos=1)

    async def unsubscribe(self, pattern: str) -> None:
        self._subs.pop(pattern, None)
        if self._client is not None and self.connected:
            self._client.unsubscribe(pattern)


# --- broker in memoria per i test --------------------------------------------


class MemoryBroker:
    def __init__(self) -> None:
        self.clients: list[MemoryMqttClient] = []
        self.retained: dict[str, bytes] = {}
        self.log: list[Message] = []
        self.up = True

    async def route(self, msg: Message) -> None:
        self.log.append(msg)
        if msg.retain:
            if msg.payload:
                self.retained[msg.topic] = msg.payload
            else:
                self.retained.pop(msg.topic, None)
        for c in list(self.clients):
            if c.connected:
                c._enqueue(Message(msg.topic, msg.payload, False))

    def messages(self, pattern: str) -> list[Message]:
        return [m for m in self.log if topic_matches(pattern, m.topic)]

    async def set_up(self, up: bool) -> None:
        """Simula il broker che si ferma e riparte."""
        self.up = up
        for c in list(self.clients):
            if up:
                await c._do_connect()
            else:
                await c._drop(send_will=True)


class MemoryMqttClient(MqttClient):
    def __init__(self, broker: MemoryBroker, client_id: str = "", will: tuple[str, Any, bool] | None = None):
        super().__init__()
        self.broker = broker
        self.client_id = client_id
        self.will = will

    async def start(self) -> None:
        self._ensure_worker()
        self.broker.clients.append(self)
        if self.broker.up:
            await self._do_connect()

    async def _do_connect(self) -> None:
        if self.connected:
            return
        self.connected = True
        self.connected_event.set()
        for pattern in list(self._subs):
            await self._send_retained(pattern)
        await self._fire(self.on_connect)

    async def _drop(self, send_will: bool) -> None:
        if not self.connected:
            return
        self.connected = False
        self.connected_event.clear()
        if send_will and self.will:
            topic, payload, retain = self.will
            await self.broker.route(Message(topic, _encode(payload), retain))
        await self._fire(self.on_disconnect)

    async def stop(self) -> None:
        await self._drop(send_will=False)
        if self in self.broker.clients:
            self.broker.clients.remove(self)
        self._stop_worker()

    async def crash(self) -> None:
        await self._drop(send_will=True)
        if self in self.broker.clients:
            self.broker.clients.remove(self)

    async def _send_retained(self, pattern: str) -> None:
        for topic, payload in list(self.broker.retained.items()):
            if topic_matches(pattern, topic):
                self._enqueue(Message(topic, payload, True), pattern)

    async def publish(
        self, topic: str, payload: Any, qos: int = 1, retain: bool = False, timeout: float = 10.0
    ) -> None:
        if not self.connected:
            raise NotConnected("broker in memoria non collegato")
        await self.broker.route(Message(topic, _encode(payload), retain))

    async def subscribe(self, pattern: str, handler: Handler) -> None:
        self._subs[pattern] = handler
        if self.connected:
            await self._send_retained(pattern)

    async def unsubscribe(self, pattern: str) -> None:
        self._subs.pop(pattern, None)
