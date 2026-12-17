"""Esecuzione delle azioni di una routine. Un'azione che fallisce non ferma le successive."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import structlog

from luma.connectors.service import ConnectorService
from luma.core.permissions import Principal, Role
from luma.core.state import StateStore
from luma.devices.service import DeviceService
from luma.errors import LumaError
from luma.nodes.service import NodeService
from luma.notifications.service import NotificationService

log = structlog.get_logger(__name__)


class ActionRunner:
    def __init__(
        self,
        state: StateStore,
        devices: DeviceService,
        nodes: NodeService,
        connectors: ConnectorService,
        notifications: NotificationService,
        timezone: str,
    ) -> None:
        self._state = state
        self._devices = devices
        self._nodes = nodes
        self._connectors = connectors
        self._notifications = notifications
        self._tz = ZoneInfo(timezone)
        self._handlers: dict[str, Callable[[str, dict[str, Any]], Awaitable[str]]] = {
            "device_command": self._device_command,
            "node_command": self._node_command,
            "notify": self._notify,
            "telegram": self._telegram,
            "music": self._music,
            "record": self._record,
            "wait": self._wait,
        }

    async def run(self, routine: str, action: dict[str, Any]) -> dict[str, Any]:
        """Restituisce l'azione con l'esito: sent, confirmed, done oppure failed."""
        try:
            status = await self._handlers[action["type"]](routine, action["params"])
            return {**action, "status": status}
        except LumaError as exc:
            return {**action, "status": "failed", "error": exc.message}
        except Exception as exc:
            log.exception("routine_action_failed", action=action["type"])
            return {**action, "status": "failed", "error": str(exc) or type(exc).__name__}

    @staticmethod
    def _principal(routine: str) -> Principal:
        return Principal(user_id="routine", username=f"routine {routine}"[:64], role=Role.admin, kind="routine")

    async def _device_command(self, routine: str, p: dict[str, Any]) -> str:
        view = await self._devices.command(self._principal(routine), p["device_id"], p["capability"], p["value"], None)
        return self._command_status(view)

    async def _node_command(self, routine: str, p: dict[str, Any]) -> str:
        view = await self._nodes.command(self._principal(routine), p["node_id"], p["command"], p["args"], None)
        return self._command_status(view)

    @staticmethod
    def _command_status(view: Any) -> str:
        if view.status == "failed":
            raise RuntimeError(view.detail or "comando non riuscito")
        return view.status

    async def _notify(self, routine: str, p: dict[str, Any]) -> str:
        await self._notifications.notify(self.fill(p["text"]), title=routine, source="routine")
        return "done"

    async def _telegram(self, routine: str, p: dict[str, Any]) -> str:
        action = "send_photo" if p["photo"] else "send_message"
        await self._connectors.run_action("telegram", action, {"text": self.fill(p["text"])})
        return "done"

    async def _music(self, routine: str, p: dict[str, Any]) -> str:
        await self._connectors.run_action("spotify", "command", {"action": p["action"], "uri": p["uri"]})
        return "done"

    async def _record(self, routine: str, p: dict[str, Any]) -> str:
        view = await self._nodes.record(self._principal(routine), p["device_id"], p["seconds"])
        return self._command_status(view)

    async def _wait(self, routine: str, p: dict[str, Any]) -> str:
        await asyncio.sleep(p["seconds"])
        return "done"

    # --- testi -------------------------------------------------------------

    def fill(self, text: str) -> str:
        """Sostituisce {meteo}, {impegni} e {rifiuti} con i dati dei connettori."""
        for name, value in (("{meteo}", self._weather), ("{impegni}", self._events), ("{rifiuti}", self._waste)):
            if name in text:
                text = text.replace(name, value())
        return text

    def _data(self, connector_id: str) -> dict[str, Any]:
        return self._state.get(f"connectors/{connector_id}/data") or {}

    def _weather(self) -> str:
        data = self._data("weather")
        if not data:
            return "meteo non disponibile"
        text = f"{round(data['temperature_c'])}°, {data['condition']}"
        if today := next(iter(data.get("days", [])), None):
            text += f", massima {round(today['max_c'])}°"
        return text

    def _events(self) -> str:
        today = datetime.now(self._tz).date()
        events = [
            (datetime.fromisoformat(e["start"]).astimezone(self._tz), e)
            for e in self._data("calendar").get("events", [])
        ]
        lines = [
            e["title"] if e.get("all_day") else f"{start:%H:%M} {e['title']}"
            for start, e in events
            if start.date() == today
        ]
        return ", ".join(lines) or "nessun impegno"

    def _waste(self) -> str:
        tomorrow = (datetime.now(self._tz).date() + timedelta(days=1)).isoformat()
        types = [t for c in self._data("waste").get("next", []) if c["date"] == tomorrow for t in c["types"]]
        return ", ".join(types) or "nessuna raccolta"
