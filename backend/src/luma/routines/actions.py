"""Esecuzione delle azioni di una routine. Un'azione che fallisce non ferma le successive."""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import structlog

from luma.camera.clips import ClipService
from luma.connectors.service import ConnectorService
from luma.core.permissions import Principal, Role
from luma.core.state import StateStore
from luma.devices.capabilities import CAPABILITIES
from luma.devices.service import DeviceService
from luma.errors import LumaError
from luma.nodes.service import NodeService
from luma.notifications.service import NotificationService

log = structlog.get_logger(__name__)

HUB_CAMERA = "hub"
CLIP_WAIT_S = 180  # una clip di movimento dura al massimo 90 secondi, poi va salvata
CLIP_POLL_S = 2
PLACEHOLDER = re.compile(r"\{([\w-]+(?:\.\w+)?)\}")

Cause = dict[str, Any]


class ActionRunner:
    def __init__(
        self,
        state: StateStore,
        devices: DeviceService,
        nodes: NodeService,
        connectors: ConnectorService,
        notifications: NotificationService,
        timezone: str,
        clips: ClipService | None = None,
    ) -> None:
        self._state = state
        self._clips = clips
        # registrazione con la webcam dell'hub; la imposta il contesto quando la webcam c'è
        self.hub_record: Callable[[Principal, int], Awaitable[Any]] | None = None
        self._devices = devices
        self._nodes = nodes
        self._connectors = connectors
        self._notifications = notifications
        self._tz = ZoneInfo(timezone)
        self._handlers: dict[str, Callable[[str, dict[str, Any], Cause], Awaitable[str]]] = {
            "device_command": self._device_command,
            "node_command": self._node_command,
            "notify": self._notify,
            "telegram": self._telegram,
            "music": self._music,
            "record": self._record,
            "wait": self._wait,
        }

    async def run(self, routine: str, action: dict[str, Any], cause: Cause) -> dict[str, Any]:
        """Restituisce l'azione con l'esito: sent, confirmed, done oppure failed. `cause` è l'evento di partenza."""
        try:
            status = await self._handlers[action["type"]](routine, action["params"], cause)
            return {**action, "status": status}
        except LumaError as exc:
            return {**action, "status": "failed", "error": exc.message}
        except Exception as exc:
            log.exception("routine_action_failed", action=action["type"])
            return {**action, "status": "failed", "error": str(exc) or type(exc).__name__}

    @staticmethod
    def _principal(routine: str) -> Principal:
        return Principal(user_id="routine", username=f"routine {routine}"[:64], role=Role.admin, kind="routine")

    async def _device_command(self, routine: str, p: dict[str, Any], cause: Cause) -> str:
        view = await self._devices.command(self._principal(routine), p["device_id"], p["capability"], p["value"], None)
        return self._command_status(view)

    async def _node_command(self, routine: str, p: dict[str, Any], cause: Cause) -> str:
        view = await self._nodes.command(self._principal(routine), p["node_id"], p["command"], p["args"], None)
        return self._command_status(view)

    @staticmethod
    def _command_status(view: Any) -> str:
        if view.status == "failed":
            raise RuntimeError(view.detail or "comando non riuscito")
        return view.status

    async def _notify(self, routine: str, p: dict[str, Any], cause: Cause) -> str:
        await self._notifications.notify(self.fill(p["text"], cause), title=routine, source="routine")
        return "done"

    async def _telegram(self, routine: str, p: dict[str, Any], cause: Cause) -> str:
        bots = [p["connector_id"]] if p.get("connector_id") else self._connectors.active_of("telegram")
        if not bots:
            raise RuntimeError("Nessun bot Telegram attivo")
        params: dict[str, Any] = {"text": self.fill(p["text"], cause), "chat_id": p.get("chat_id")}
        action = "send_message"
        if p["photo"]:
            action = "send_photo"
            params["camera_id"] = p.get("camera_id")
        if p.get("video"):
            action = "send_video"
            params["clip_id"] = await self._event_clip(routine, p.get("camera_id") or HUB_CAMERA, p["video_seconds"])
        for bot in bots:
            await self._connectors.run_action(bot, action, params)
        return "done"

    async def _music(self, routine: str, p: dict[str, Any], cause: Cause) -> str:
        await self._connectors.run_action("spotify", "command", {"action": p["action"], "uri": p["uri"]})
        return "done"

    async def _record(self, routine: str, p: dict[str, Any], cause: Cause) -> str:
        return self._command_status(await self._start_recording(routine, p["device_id"], p["seconds"]))

    async def _start_recording(self, routine: str, device_id: str | None, seconds: int) -> Any:
        if device_id == HUB_CAMERA:
            if self.hub_record is None:
                raise LumaError("camera_unavailable", "La webcam dell'hub non è configurata")
            return await self.hub_record(self._principal(routine), seconds)
        return await self._nodes.record(self._principal(routine), device_id, seconds)

    async def _event_clip(self, routine: str, device_id: str, seconds: int) -> str:
        """La clip dell'evento in corso. Se la telecamera sta già registrando il movimento si aspetta
        quella; altrimenti se ne chiede una di `seconds` secondi. Restituisce l'id appena è salvata."""
        if self._clips is None:
            raise RuntimeError("Clip non disponibili")
        known = {c.id for c in await self._clips.list(device_id, 20, 0)}
        state = self._state.get(f"devices/{device_id}/state") or {}
        if not (state.get("record_motion") and state.get("motion")):
            self._command_status(await self._start_recording(routine, device_id, seconds))
        deadline = time.monotonic() + CLIP_WAIT_S
        while time.monotonic() < deadline:
            await asyncio.sleep(CLIP_POLL_S)
            new = [c for c in await self._clips.list(device_id, 5, 0) if c.id not in known]
            if new:
                return new[-1].id  # la più vecchia tra le nuove: quella dell'evento
        raise RuntimeError("La telecamera non ha salvato il video in tempo")

    async def _wait(self, routine: str, p: dict[str, Any], cause: Cause) -> str:
        await asyncio.sleep(p["seconds"])
        return "done"

    # --- testi -------------------------------------------------------------

    def fill(self, text: str, cause: Cause | None = None) -> str:
        """Sostituisce i segnaposto: {meteo}, {dispositivo}, {n2.temperature}... Quelli sconosciuti restano."""
        cause = cause or {}
        values: dict[str, Callable[[], str]] = {
            "meteo": self._weather,
            "impegni": self._events,
            "rifiuti": self._waste,
            "ora": lambda: f"{datetime.now(self._tz):%H:%M}",
            "dispositivo": lambda: self._device_name(cause.get("device_id")),
            "valore": lambda: self._measure(cause.get("device_id"), cause.get("capability")),
            "messaggio": lambda: str(cause.get("text", "")),
        }

        def replace(match: re.Match[str]) -> str:
            name = match[1]
            if "." in name:
                device_id, capability = name.split(".")
                return self._measure(device_id, capability) if capability in CAPABILITIES else match[0]
            return values[name]() if name in values else match[0]

        return PLACEHOLDER.sub(replace, text)

    def _device_name(self, device_id: str | None) -> str:
        return self._state.get(f"devices/{device_id}/name") or "un dispositivo"

    def _measure(self, device_id: str | None, name: str | None) -> str:
        """ "21,4 °C", oppure "sì" e "no" per le capacità vere o false."""
        capability = CAPABILITIES.get(name or "")
        value = self._state.get(f"devices/{device_id}/state/{capability.state_key}") if capability else None
        if capability is None or value is None:
            return "non disponibile"
        if isinstance(value, bool):
            return "sì" if value else "no"
        text = f"{value:.1f}".removesuffix(".0").replace(".", ",") if isinstance(value, float) else str(value)
        return f"{text} {capability.unit}" if capability.unit else text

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
            for e in self._state.get("calendar/events") or []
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
