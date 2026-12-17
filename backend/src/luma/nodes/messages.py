"""Messaggi MQTT dei nodi: stato, letture, eventi, esiti. I nodi non abbinati si ignorano."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from luma.core.commands import CONFIRMED, FAILED, CommandService
from luma.core.events import EventBus
from luma.core.state import StateStore
from luma.devices.registry import DeviceRegistry, iso
from luma.history.service import HistoryService
from luma.mqtt import Incoming, MqttManager
from luma.nodes.service import NodeService
from luma.storage.db import utcnow
from luma.storage.models import Node

STATE_FIELDS = (
    "version", "rev", "uplink", "ip", "uptime_s", "rssi", "snr", "last_error", "modules", "ts", "via",
)  # fmt: skip
GATEWAY_FIELDS = ("ts", "airtime_s_last_hour", "rx", "tx", "crc_errors", "replays")

Handler = Callable[[Node, dict[str, Any]], Awaitable[None]]


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _time_of(data: dict[str, Any]) -> float:
    """Istante della lettura secondo il nodo. Se manca o non ha senso vale adesso."""
    try:
        datetime.fromtimestamp(data["ts"], UTC)
        return float(data["ts"])
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return time.time()


class NodeMessages:
    def __init__(
        self,
        nodes: NodeService,
        mqtt: MqttManager,
        registry: DeviceRegistry,
        commands: CommandService,
        state: StateStore,
        bus: EventBus,
        history: HistoryService,
        motion_clear_s: float,
    ) -> None:
        self._nodes = nodes
        self._registry = registry
        self._commands = commands
        self._state = state
        self._bus = bus
        self._history = history
        self._motion_clear_s = motion_clear_s
        self._last_reading: dict[tuple[str, str], float] = {}
        self._motion_timers: dict[str, asyncio.TimerHandle] = {}
        for topic, handler in {
            "luma/nodes/+/state": self._on_state,
            "luma/nodes/+/telemetry": self._on_telemetry,
            "luma/nodes/+/event": self._on_event,
            "luma/nodes/+/config/applied": self._on_applied,
            "luma/nodes/+/cmd/result": self._on_command_result,
            "luma/gateways/+/stats": self._on_gateway_stats,
        }.items():
            mqtt.route(topic, self._from_known_node(handler))

    async def stop(self) -> None:
        for timer in self._motion_timers.values():
            timer.cancel()

    def _from_known_node(self, handler: Handler) -> Callable[[Incoming], Awaitable[None]]:
        """Passa al gestore il nodo e il contenuto, e scarta quello che non si può leggere."""

        async def receive(msg: Incoming) -> None:
            node = self._nodes.find(msg.topic.split("/")[2])
            try:
                data = msg.json()
            except ValueError:
                return
            if node is not None and isinstance(data, dict):
                await handler(node, data)

        return receive

    def _is_new(self, node: Node, data: dict[str, Any]) -> bool:
        seq = data.get("seq")
        if type(seq) is not int or seq < 0:
            return True  # senza numero non si può sapere
        if not self._nodes.seen.is_new(node.id, seq, utcnow()):
            return False
        node.last_seq = max(seq, node.last_seq or 0)
        return True

    async def _on_state(self, node: Node, data: dict[str, Any]) -> None:
        online = bool(data.get("online"))
        if online:
            node.last_state = {**(node.last_state or {}), **{k: data[k] for k in STATE_FIELDS if k in data}}
            node.last_seen = utcnow()
            if isinstance(data.get("version"), str):
                node.version = data["version"][:32]
            if isinstance(data.get("rev"), int) and node.applied_rev is None:
                node.applied_rev = data["rev"]
        if node.online != online:
            self._nodes.set_online(node, online)
        self._nodes.changed(node)

    async def _on_telemetry(self, node: Node, data: dict[str, Any]) -> None:
        if not isinstance(data.get("values"), dict) or not self._is_new(node, data):
            return
        ts = _time_of(data)
        if isinstance(data.get("via"), dict):
            node.last_state = {**(node.last_state or {}), "via": data["via"]}
        values = {k: v for k, v in data["values"].items() if _is_number(v)}
        for metric, value in values.items():
            self._history.record(node.id, metric, ts, value)
        self._nodes.heard(node)
        self._show(node, values, ts)
        self._bus.publish("telemetry", {"node_id": node.id, "ts": ts, "values": values})

    def _show(self, node: Node, values: dict[str, Any], ts: float) -> None:
        """Aggiorna il dispositivo. Una lettura recuperata in ritardo va solo nello storico."""
        if self._registry.find(node.id) is None:
            return
        fresh = {k: v for k, v in values.items() if ts >= self._last_reading.get((node.id, k), 0)}
        self._last_reading |= {(node.id, k): ts for k in fresh}
        if fresh:
            self._registry.update_state(node.id, fresh, ts=datetime.fromtimestamp(ts, UTC))
        self._registry.set_online(node.id, True)

    async def _on_event(self, node: Node, data: dict[str, Any]) -> None:
        if not self._is_new(node, data):
            return
        kind = str(data.get("type", ""))
        payload = data["data"] if isinstance(data.get("data"), dict) else {}
        at = datetime.fromtimestamp(_time_of(data), UTC)
        if kind == "motion" and self._registry.find(node.id):
            self._registry.update_state(node.id, {"motion": True, "last_motion_at": iso(at)}, ts=at)
            self._clear_motion_later(node.id)
        elif kind == "sensor_error":
            node.last_state = {**(node.last_state or {}), "last_error": payload.get("error") or payload}
        self._nodes.heard(node)
        event = {"node_id": node.id, "type": kind, "data": payload, "ts": at.isoformat()}
        self._state.event("node_event", event)
        self._bus.publish("node_event", event)

    def _clear_motion_later(self, device_id: str) -> None:
        if timer := self._motion_timers.pop(device_id, None):
            timer.cancel()
        self._motion_timers[device_id] = asyncio.get_running_loop().call_later(
            self._motion_clear_s, self._registry.update_state, device_id, {"motion": False}
        )

    async def _on_applied(self, node: Node, data: dict[str, Any]) -> None:
        if not isinstance(data.get("rev"), int):
            return
        if data.get("ok"):
            await self._nodes.config_applied(node, data["rev"])
        else:
            error = str(data.get("error") or "errore sconosciuto")[:500]
            failed = data.get("failed_rev")
            await self._nodes.config_failed(node, failed if isinstance(failed, int) else None, error)
        node.applied_rev = data["rev"]
        self._nodes.changed(node)

    async def _on_command_result(self, node: Node, data: dict[str, Any]) -> None:
        row = await self._commands.get_row(data["id"]) if isinstance(data.get("id"), str) else None
        if row is None or row.target_type != "node" or row.target_id != node.id:
            return
        status = data.get("status")
        detail = data["detail"] if isinstance(data.get("detail"), str) else None
        if status == "done":
            await self._commands.resolve(row.id, CONFIRMED, detail)
        elif status in ("failed", "rejected"):
            reason = "rifiutato dal nodo" if status == "rejected" else "fallito"
            await self._commands.resolve(row.id, FAILED, detail or reason, code=f"node_{status}")
        self._nodes.heard(node)

    async def _on_gateway_stats(self, node: Node, data: dict[str, Any]) -> None:
        node.gateway_stats = {k: data[k] for k in GATEWAY_FIELDS if k in data}
        self._nodes.heard(node)
