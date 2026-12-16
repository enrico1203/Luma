"""Uplink MQTT (contracts/mqtt.md).

Le letture e gli eventi passano dalla coda in uscita: se il broker non
risponde restano lì e partono, in ordine, quando torna. Ognuno ha il suo
``seq``, quindi una ripetizione dopo una conferma persa viene scartata
dall'hub.
"""

from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from typing import TYPE_CHECKING, Any

from luma_proto import topics

from ..outbox import Outbox
from .mqtt_client import Message, MqttClient, NotConnected, PahoMqttClient

if TYPE_CHECKING:  # pragma: no cover
    from ..runtime import NodeRuntime

log = logging.getLogger(__name__)

__all__ = ["MqttUplink", "default_mqtt_factory"]


def default_mqtt_factory(runtime: "NodeRuntime", will: tuple[str, Any, bool]) -> MqttClient:
    creds = runtime.identity.mqtt
    assert creds is not None
    return PahoMqttClient(
        creds.host,
        creds.port,
        creds.username or None,
        creds.password or None,
        client_id=f"luma-node-{runtime.node_id}",
        will=will,
    )


class MqttUplink:
    kind = "mqtt"

    def __init__(self, runtime: "NodeRuntime"):
        self.rt = runtime
        self.node_id = runtime.node_id
        will = (topics.state(self.node_id), {"online": False}, True)
        factory = runtime.mqtt_factory or default_mqtt_factory
        self.client: MqttClient = factory(runtime, will)
        self.outbox = Outbox(runtime.data.outbox)
        self._wake = asyncio.Event()
        self._state_dirty = asyncio.Event()
        self._tasks: list[asyncio.Task] = []
        self._cmd_results: OrderedDict[str, dict[str, Any]] = OrderedDict()

    async def start(self) -> None:
        self.client.on_connect.append(self._on_connect)
        await self.client.subscribe(topics.config_set(self.node_id), self._on_config)
        await self.client.subscribe(topics.cmd(self.node_id), self._on_cmd)
        await self.client.start()
        self._tasks = [asyncio.create_task(self._sender()), asyncio.create_task(self._state_loop())]

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass
        if self.client.connected:
            try:
                await self.client.publish(topics.state(self.node_id), {"online": False}, retain=True, timeout=3)
            except NotConnected:
                pass
        await self.client.stop()
        self.outbox.flush()

    async def _on_connect(self) -> None:
        self.rt.uplink_confirmed()
        self._state_dirty.set()
        self._wake.set()

    # --- uscita ---------------------------------------------------------------

    async def send_telemetry(self, rec: dict[str, Any]) -> None:
        self.outbox.add(rec)
        self._wake.set()

    async def send_event(self, rec: dict[str, Any]) -> None:
        self.outbox.add(rec)
        self._wake.set()

    def pending_count(self) -> int:
        return len(self.outbox)

    def state_changed(self) -> None:
        self._state_dirty.set()

    async def radio_params_changed(self) -> None:  # nessuna radio sull'uplink MQTT
        self._state_dirty.set()

    @staticmethod
    def message_for(rec: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        if rec["kind"] == "event":
            return "event", {"ts": rec["ts"], "seq": rec["seq"], "type": rec["type"], "data": rec.get("data", {})}
        return "telemetry", {"ts": rec["ts"], "seq": rec["seq"], "values": rec["values"]}

    async def _sender(self) -> None:
        while True:
            await self._wake.wait()
            self._wake.clear()
            if not self.client.connected:
                continue
            for rec in self.outbox.ordered():
                leaf, payload = self.message_for(rec)
                try:
                    await self.client.publish(topics.node(self.node_id, leaf), payload, qos=1)
                except NotConnected:
                    log.info("broker non raggiungibile: %d messaggi in attesa", len(self.outbox))
                    break
                self.outbox.remove([rec["seq"]])
                self.rt.note_sent()
            self.outbox.maybe_save()

    async def _state_loop(self) -> None:
        interval = max(0.5, self.rt.timing.state_interval_s * self.rt.settings.interval_scale)
        while True:
            try:
                await asyncio.wait_for(self._state_dirty.wait(), interval)
            except TimeoutError:
                pass
            self._state_dirty.clear()
            await asyncio.sleep(0.05)  # raggruppa le modifiche vicine
            if self.client.connected:
                try:
                    await self.client.publish(topics.state(self.node_id), self.rt.state_message(), retain=True)
                except NotConnected:
                    pass

    # --- ingresso -------------------------------------------------------------

    async def _on_config(self, msg: Message) -> None:
        if not msg.payload:
            return  # retained cancellato
        try:
            raw = msg.json()
        except ValueError:
            log.error("configurazione non in JSON su %s", msg.topic)
            await self._publish_applied(
                {"rev": self.rt.config.rev, "ok": False, "failed_rev": None, "error": "configurazione non in JSON"}
            )
            return
        result = await self.rt.apply_config(raw)
        await self._publish_applied(result.applied_message())
        if result.restart:
            self.rt.request_restart("uplink cambiato dalla configurazione")

    async def _publish_applied(self, body: dict[str, Any]) -> None:
        try:
            await self.client.publish(topics.config_applied(self.node_id), body, retain=True)
        except NotConnected:
            log.warning("esito della configurazione non pubblicato: broker non raggiungibile")
        self._state_dirty.set()

    async def _on_cmd(self, msg: Message) -> None:
        try:
            cmd = msg.json()
            cmd_id = str(cmd["id"])
            name = str(cmd["name"])
        except (ValueError, KeyError, TypeError):
            log.error("comando malformato su %s", msg.topic)
            return
        if cmd_id in self._cmd_results:  # ripetizione QoS 1: non si esegue due volte
            result = self._cmd_results[cmd_id]
        else:
            expires = cmd.get("expires_ts")
            if isinstance(expires, (int, float)) and self.rt.clock() > expires:
                status, detail = "rejected", "comando scaduto"
            else:
                status, detail = await self.rt.handle_command(name, cmd.get("args") or {})
            result = {"id": cmd_id, "status": status}
            if detail:
                result["detail"] = detail
            self._cmd_results[cmd_id] = result
            while len(self._cmd_results) > 200:
                self._cmd_results.popitem(last=False)
        try:
            await self.client.publish(topics.cmd_result(self.node_id), result)
        except NotConnected:
            log.warning("esito del comando %s non pubblicato", cmd_id)
