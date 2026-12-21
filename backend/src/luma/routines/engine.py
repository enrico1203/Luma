"""Motore delle routine: ascolta la casa, controlla le condizioni, esegue le azioni.

Tre sorgenti fanno scattare una routine:
- le modifiche dello stato dei dispositivi (sensori, movimento, collegamento);
- l'orologio, una volta al minuto (orari, sole, calendario, raccolta);
- i messaggi Telegram, che arrivano dal bus degli eventi.

Protezioni: margine sulle soglie, tempo minimo tra due esecuzioni, una sola
esecuzione alla volta per routine e blocco dei cicli. Un ciclo si riconosce
perché la modifica che fa scattare la routine viene da un comando della stessa
routine, anche attraverso altre.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.core.events import Event, EventBus
from luma.core.settings_store import SettingsStore
from luma.core.state import Message, StateStore
from luma.devices.capabilities import CAPABILITIES
from luma.devices.registry import DeviceRegistry
from luma.routines.actions import ActionRunner
from luma.routines.sun import sun_times
from luma.storage.db import utcnow
from luma.storage.models import RoutineRun

log = structlog.get_logger(__name__)

# Dopo un comando di una routine, le modifiche di quel dispositivo contano
# come causate dalla routine per questo tempo.
CAUSE_WINDOW_S = 10.0
RUNS_KEPT_DAYS = 30
MAX_MISSED_MINUTES = 5

DEFAULT_HYSTERESIS = {"temperature": 0.3, "humidity": 2, "pressure": 1, "uv_index": 0.5, "voc_index": 5}

Chain = frozenset[str]


@dataclass
class Active:
    """Una routine attiva e ciò che il motore ricorda di lei."""

    id: str
    name: str
    definition: dict[str, Any]
    last_run: float = 0.0
    # indice del trigger -> la soglia è già superata
    holding: dict[int, bool] = field(default_factory=dict)
    # la soglia è superata ma le condizioni non sono vere: si riprova alla lettura dopo
    waiting: bool = False
    task: asyncio.Task[None] | None = None

    @property
    def triggers(self) -> list[dict[str, Any]]:
        return self.definition["triggers"]

    @property
    def options(self) -> dict[str, Any]:
        return self.definition.get("options") or {}


def beyond(value: float, params: dict[str, Any]) -> bool:
    return value < params["value"] if params["op"] == "lt" else value > params["value"]


def margin(params: dict[str, Any], configured: float | None) -> float:
    if configured is not None:
        return configured
    if params["capability"] == "illuminance":
        return abs(params["value"]) * 0.1
    return DEFAULT_HYSTERESIS.get(params["capability"], 0)


def released(value: float, params: dict[str, Any], hysteresis: float) -> bool:
    """La misura è tornata indietro oltre il margine: la soglia può scattare di nuovo."""
    if params["op"] == "lt":
        return value >= params["value"] + hysteresis
    return value <= params["value"] - hysteresis


def in_time_range(now: datetime, params: dict[str, Any]) -> bool:
    if params.get("days") and now.weekday() not in params["days"]:
        return False
    current = now.strftime("%H:%M")
    after, before = params.get("after"), params.get("before")
    if after and before and after > before:  # la fascia passa la mezzanotte
        return current >= after or current < before
    return (not after or current >= after) and (not before or current < before)


class RoutineEngine:
    available = True

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        state: StateStore,
        bus: EventBus,
        registry: DeviceRegistry,
        store: SettingsStore,
        actions: ActionRunner,
        timezone: str,
    ) -> None:
        self._sessions = sessions
        self._state = state
        self._registry = registry
        self._store = store
        self._actions = actions
        self._tz = ZoneInfo(timezone)
        self._active: dict[str, Active] = {}
        self._caused: dict[str, tuple[float, Chain]] = {}
        self._tasks: list[asyncio.Task[None]] = []
        bus.subscribe("connector_trigger", self._on_connector)

    # --- ciclo di vita -----------------------------------------------------

    async def start(self, routines: list[dict[str, Any]]) -> None:
        async with self._sessions() as s:
            query = (
                select(RoutineRun.routine_id, func.max(RoutineRun.ts))
                .where(RoutineRun.status == "done")
                .group_by(RoutineRun.routine_id)
            )
            last_runs = {rid: ts.timestamp() for rid, ts in (await s.execute(query)).all()}
        for routine in routines:
            self.reload(routine, routine["id"])
            if active := self._active.get(routine["id"]):
                active.last_run = last_runs.get(active.id, 0.0)
        self._tasks = [
            asyncio.create_task(self._watch(), name="routines-watch"),
            asyncio.create_task(self._clock(), name="routines-clock"),
        ]

    async def stop(self) -> None:
        tasks = [*self._tasks, *(a.task for a in self._active.values() if a.task)]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks = []

    def reload(self, routine: dict[str, Any] | None, routine_id: str) -> None:
        """Una routine è cambiata (None = cancellata)."""
        old = self._active.pop(routine_id, None)
        if old and old.task:
            old.task.cancel()
        if routine is None or not routine["enabled"]:
            return
        active = Active(routine_id, routine["name"], routine["definition"], last_run=old.last_run if old else 0.0)
        for i, trigger in enumerate(active.triggers):
            if trigger["type"] == "sensor_value":
                value = self._read(trigger["params"]["device_id"], trigger["params"]["capability"])
                active.holding[i] = value is not None and beyond(value, trigger["params"])
        self._active[routine_id] = active

    # --- dispositivi -------------------------------------------------------

    async def _watch(self) -> None:
        sub = self._state.subscribe()
        try:
            while True:
                message = await sub.queue.get()
                try:
                    self._on_patch(message)
                except Exception:
                    log.exception("routine_patch_failed", path=message.path)
        finally:
            self._state.unsubscribe(sub)

    def _on_patch(self, message: Message) -> None:
        parts = (message.path or "").split("/")
        if parts[0] != "devices" or len(parts) < 3:
            return
        device_id, value = parts[1], message.body.get("value")
        if parts[2] == "online" and value is False:
            self._match("device_unreachable", device_id, lambda a, i, p: p["device_id"] in (None, device_id))
        elif parts[2] == "state" and len(parts) == 4:
            key = parts[3]
            if key == "motion" and value is True:
                self._match("motion", device_id, lambda a, i, p: p["device_id"] in (None, device_id))
            if key == "gesture" and value:
                self._match("gesture", device_id, lambda a, i, p: p["gesture"] == value)
            if key == "detected" and value:
                self._match("camera_detection", device_id, lambda a, i, p: p["object"] == value)
            self._match("sensor_value", device_id, lambda a, i, p: self._crossed(a, i, p, device_id, key, value))
            self._match(
                "device_state",
                device_id,
                lambda a, i, p: (
                    p["device_id"] == device_id
                    and CAPABILITIES[p["capability"]].state_key == key
                    and p["value"] == value
                ),
            )

    def _match(self, kind: str, device_id: str, matches: Any) -> None:
        """Fa partire le routine con un trigger di questo tipo che corrisponde."""
        deadline, chain = self._caused.get(device_id, (0.0, frozenset()))
        if deadline < time.monotonic():
            chain = frozenset()
        for active in list(self._active.values()):
            for i, trigger in enumerate(active.triggers):
                if trigger["type"] == kind and matches(active, i, trigger["params"]):
                    self._fire(active, i, chain, {"device_id": device_id})

    @staticmethod
    def _crossed(active: Active, i: int, params: dict[str, Any], device_id: str, key: str, value: Any) -> bool:
        if params["device_id"] != device_id or params["capability"] != key or not isinstance(value, (int, float)):
            return False
        if active.holding.get(i):
            hysteresis = margin(params, active.options.get("hysteresis"))
            active.holding[i] = not released(value, params, hysteresis)
            return False
        active.holding[i] = beyond(value, params)
        return active.holding[i]

    # --- orologio ----------------------------------------------------------

    async def _clock(self) -> None:
        last = datetime.now(UTC).replace(second=0, microsecond=0)
        while True:
            await asyncio.sleep(60 - time.time() % 60 + 0.05)
            now = datetime.now(UTC).replace(second=0, microsecond=0)
            last = max(last, now - timedelta(minutes=MAX_MISSED_MINUTES))
            while last < now:
                last += timedelta(minutes=1)
                try:
                    self.tick(last.astimezone(self._tz))
                except Exception:
                    log.exception("routine_tick_failed")

    def tick(self, minute: datetime) -> None:
        """Controlla i trigger legati all'ora, per il minuto indicato (ora locale)."""
        for active in list(self._active.values()):
            for i, trigger in enumerate(active.triggers):
                if self._due(trigger["type"], trigger["params"], minute):
                    self._fire(active, i, frozenset(), {"at": minute.isoformat()})

    def _due(self, kind: str, params: dict[str, Any], minute: datetime) -> bool:
        hhmm = minute.strftime("%H:%M")
        match kind:
            case "time":
                return params["at"] == hhmm and (not params["days"] or minute.weekday() in params["days"])
            case "sun":
                location = self._store.get("location")
                if not location:
                    return False
                moment = sun_times(location, minute.date(), self._tz).get(params["event"])
                return moment is not None and _same_minute(moment + timedelta(minutes=params["offset_min"]), minute)
            case "calendar_event":
                shift = timedelta(minutes=params["before_min"])
                return any(
                    params["contains"].lower() in event["title"].lower()
                    and _same_minute(datetime.fromisoformat(event["start"]) - shift, minute)
                    for event in self._state.get("calendar/events") or []
                )
            case "waste":
                tomorrow = (minute.date() + timedelta(days=1)).isoformat()
                collections = self._connector_data("waste").get("next", [])
                return params["at"] == hhmm and any(c["date"] == tomorrow for c in collections)
        return False

    # --- Telegram ----------------------------------------------------------

    def _on_connector(self, event: Event) -> None:
        if event.data["trigger"] != "telegram_message":
            return
        text = str(event.data["data"].get("text", ""))
        bot = event.data.get("connector_id")
        for active in list(self._active.values()):
            for i, trigger in enumerate(active.triggers):
                if trigger["type"] != "telegram_message":
                    continue
                p = trigger["params"]
                if p.get("connector_id") not in (None, bot):
                    continue
                if p["contains"].lower() in text.lower():
                    self._fire(active, i, frozenset(), {"text": text[:200]})

    # --- esecuzione --------------------------------------------------------

    def _fire(self, active: Active, i: int, chain: Chain, cause: dict[str, Any]) -> None:
        if active.id in chain:
            log.warning("routine_cycle_blocked", routine_id=active.id)
            return
        if active.task and not active.task.done():
            return
        if time.time() - active.last_run < active.options.get("cooldown_s", 60):
            return
        active.task = asyncio.create_task(self._run(active, i, chain, cause), name=f"routine-{active.id}")

    async def _run(self, active: Active, i: int, chain: Chain, cause: dict[str, Any]) -> None:
        trigger = active.triggers[i]
        conditions = self.check_conditions(active.definition)
        met = all(c["met"] for c in conditions)
        results: list[dict[str, Any]] = []
        if met:
            active.waiting = False
            active.last_run = time.time()
            results = await self._execute(active.id, active.name, active.definition, chain)
        elif trigger["type"] == "sensor_value":
            # "sotto 20 lux" e "dopo le 16": se fa buio alle 15:50 parte alle 16.
            active.holding[i] = False
            if active.waiting:
                return  # già in cronologia
            active.waiting = True
        failed = any(r["status"] == "failed" for r in results)
        status = "skipped" if not met else "failed" if failed else "done"
        log.info("routine_run", routine_id=active.id, trigger=trigger["type"], status=status)
        await self._save_run(active.id, {"type": trigger["type"], **cause}, status, conditions, results)

    async def _execute(
        self, routine_id: str, name: str, definition: dict[str, Any], chain: Chain, *, skip_waits: bool = False
    ) -> list[dict[str, Any]]:
        results = []
        for action in definition["actions"]:
            device_id = action["params"].get("device_id")
            if device_id:
                self._caused[device_id] = (time.monotonic() + CAUSE_WINDOW_S, chain | {routine_id})
            if action["type"] == "wait" and skip_waits:
                continue
            results.append(await self._actions.run(name, action))
        return results

    async def test(self, routine: dict[str, Any]) -> dict[str, Any]:
        """Esegue subito le azioni, senza le attese, e dice quali condizioni sarebbero state vere."""
        conditions = self.check_conditions(routine["definition"])
        results = await self._execute(
            routine["id"], routine["name"], routine["definition"], frozenset(), skip_waits=True
        )
        await self._save_run(routine["id"], {"type": "test"}, "test", conditions, results)
        return {"actions": results, "conditions": conditions}

    # --- condizioni --------------------------------------------------------

    def check_conditions(self, definition: dict[str, Any]) -> list[dict[str, Any]]:
        return [{**c, "met": self._met(c["type"], c["params"])} for c in definition.get("conditions", [])]

    def _met(self, kind: str, params: dict[str, Any]) -> bool:
        match kind:
            case "time_range":
                return in_time_range(datetime.now(self._tz), params)
            case "device_state":
                return self._read(params["device_id"], params["capability"]) == params["value"]
            case "sensor_value":
                value = self._read(params["device_id"], params["capability"])
                return value is not None and beyond(value, params)
            case "presence":
                return self._motion_within(params["minutes"]) == params["present"]
        return False

    def _read(self, device_id: str, capability: str) -> Any:
        device = self._registry.find(device_id)
        return device.state.get(CAPABILITIES[capability].state_key) if device else None

    def _motion_within(self, minutes: int) -> bool:
        limit = utcnow() - timedelta(minutes=minutes)
        seen = (d.state.get("last_motion_at") for d in self._registry.all())
        return any(datetime.fromisoformat(at) >= limit for at in seen if at)

    def _connector_data(self, connector_id: str) -> dict[str, Any]:
        return self._state.get(f"connectors/{connector_id}/data") or {}

    # --- cronologia --------------------------------------------------------

    async def _save_run(
        self,
        routine_id: str,
        trigger: dict[str, Any],
        status: str,
        conditions: list[dict[str, Any]],
        actions: list[dict[str, Any]],
    ) -> None:
        run = RoutineRun(routine_id=routine_id, trigger=trigger, status=status, conditions=conditions, actions=actions)
        async with self._sessions() as s:
            s.add(run)
            await s.commit()

    async def runs(self, routine_id: str, limit: int) -> list[dict[str, Any]]:
        async with self._sessions() as s:
            query = (
                select(RoutineRun)
                .where(RoutineRun.routine_id == routine_id)
                .order_by(RoutineRun.id.desc())
                .limit(limit)
            )
            rows = (await s.execute(query)).scalars().all()
        return [
            {
                "id": r.id,
                "ts": r.ts,
                "trigger": r.trigger,
                "status": r.status,
                "conditions": r.conditions,
                "actions": r.actions,
            }
            for r in rows
        ]

    async def prune(self) -> None:
        async with self._sessions() as s:
            await s.execute(delete(RoutineRun).where(RoutineRun.ts < utcnow() - timedelta(days=RUNS_KEPT_DAYS)))
            await s.commit()


def _same_minute(a: datetime, b: datetime) -> bool:
    return a.astimezone(UTC).replace(second=0, microsecond=0) == b.astimezone(UTC).replace(second=0, microsecond=0)
