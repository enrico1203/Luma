"""Driver della striscia LED con WLED via MQTT (contracts/mqtt.md).

Comandi su `<base>/api` con il JSON dell'API di WLED; stato letto da
`<base>/status`, `<base>/g`, `<base>/c` e `<base>/v`. Un comando è
confermato quando lo stato pubblicato da WLED corrisponde al valore chiesto.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

import structlog

from luma.core.commands import CONFIRMED, SENT
from luma.mqtt import Incoming, MqttManager

if TYPE_CHECKING:
    from luma.core.commands import CommandService
    from luma.devices.registry import DeviceRecord, DeviceRegistry

log = structlog.get_logger(__name__)

CAPS = ["switch", "brightness", "color", "effect"]


def pct_to_bri(pct: int) -> int:
    return round(pct * 255 / 100)


def bri_to_pct(bri: int) -> int:
    return round(bri * 100 / 255)


@dataclass(slots=True)
class Expectation:
    command_id: str
    capability: str
    value: Any


class WledDriver:
    source_type = "wled"

    def __init__(
        self,
        mqtt: MqttManager,
        registry: DeviceRegistry,
        commands: CommandService,
        *,
        topic: str,
        device_id: str,
        device_name: str,
        effects: dict[str, int],
    ) -> None:
        self._mqtt = mqtt
        self._registry = registry
        self._commands = commands
        self._topic = topic.rstrip("/")
        self._device_id = device_id
        self._device_name = device_name
        self._effects = dict(effects)
        self._fx_to_name = {v: k for k, v in self._effects.items()}
        self._expect: list[Expectation] = []
        mqtt.route(f"{self._topic}/status", self._on_status)
        mqtt.route(f"{self._topic}/g", self._on_brightness)
        mqtt.route(f"{self._topic}/c", self._on_color)
        mqtt.route(f"{self._topic}/v", self._on_xml)

    async def ensure_device(self) -> None:
        await self._registry.upsert(
            self._device_id,
            name=self._device_name,
            kind="light",
            source={"type": "wled", "topic": self._topic},
            capabilities=CAPS,
            options={"effects": list(self._effects)},
        )
        self._registry.register_driver(self.source_type, self)

    @property
    def effects(self) -> dict[str, int]:
        return dict(self._effects)

    @property
    def device_id(self) -> str:
        return self._device_id

    def set_effects(self, effects: dict[str, int]) -> None:
        self._effects = dict(effects)
        self._fx_to_name = {v: k for k, v in self._effects.items()}

    def build_payload(self, capability: str, value: Any) -> dict[str, Any]:
        match capability:
            case "switch":
                return {"on": bool(value)}
            case "brightness":
                return {"bri": pct_to_bri(int(value))}
            case "color":
                return {"seg": [{"col": [list(value)]}]}
            case "effect":
                # scegliere un'animazione accende la striscia se è spenta
                return {"on": True, "seg": [{"fx": self._effects[value]}]}
        raise ValueError(capability)

    async def execute(
        self, device: DeviceRecord, capability: str, value: Any, command_id: str, expires_at: datetime
    ) -> str:
        payload = self.build_payload(capability, value)
        self._expect.append(Expectation(command_id, capability, value))
        try:
            await self._mqtt.publish(f"{self._topic}/api", payload)
        except Exception:
            self._expect = [e for e in self._expect if e.command_id != command_id]
            raise
        return SENT

    # --- stato da WLED -----------------------------------------------------

    async def _on_status(self, msg: Incoming) -> None:
        self._registry.set_online(self._device_id, msg.text().strip() == "online")

    async def _on_brightness(self, msg: Incoming) -> None:
        try:
            bri = int(msg.text().strip())
        except ValueError:
            return
        values: dict[str, Any] = {"on": bri > 0}
        if bri > 0:
            values["brightness"] = bri_to_pct(bri)
        self._registry.set_online(self._device_id, True)
        self._registry.update_state(self._device_id, values)
        await self._check(fallback_effect=True)

    async def _on_color(self, msg: Incoming) -> None:
        text = msg.text().strip().lstrip("#")
        if len(text) < 6:
            return
        try:
            # WLED può mandare #WWRRGGBB con il bianco: prendiamo gli ultimi 6
            rgb = [int(text[-6:][i : i + 2], 16) for i in (0, 2, 4)]
        except ValueError:
            return
        self._registry.update_state(self._device_id, {"color": rgb})
        await self._check()

    async def _on_xml(self, msg: Incoming) -> None:
        text = msg.text()
        values: dict[str, Any] = {}
        ac = re.search(r"<ac>(\d+)</ac>", text)
        if ac:
            bri = int(ac.group(1))
            values["on"] = bri > 0
            if bri > 0:
                values["brightness"] = bri_to_pct(bri)
        cl = re.findall(r"<cl>(\d+)</cl>", text)
        if len(cl) >= 3:
            values["color"] = [int(c) for c in cl[:3]]
        fx = re.search(r"<fx>(\d+)</fx>", text)
        if fx:
            fx_id = int(fx.group(1))
            values["effect"] = self._fx_to_name.get(fx_id, f"fx{fx_id}")
        if values:
            self._registry.update_state(self._device_id, values)
            await self._check()

    async def _check(self, fallback_effect: bool = False) -> None:
        rec = self._registry.find(self._device_id)
        if rec is None or not self._expect:
            return
        state = rec.state
        remaining = []
        for exp in self._expect:
            if not self._commands.is_pending(exp.command_id):
                continue
            ok = False
            match exp.capability:
                case "switch":
                    ok = state.get("on") == bool(exp.value)
                case "brightness":
                    if int(exp.value) == 0:
                        ok = state.get("on") is False
                    else:
                        ok = abs(int(state.get("brightness", -99)) - int(exp.value)) <= 1
                case "color":
                    ok = state.get("color") == list(exp.value)
                case "effect":
                    ok = state.get("effect") == exp.value or (fallback_effect and state.get("on") is True)
            if ok:
                await self._commands.resolve(exp.command_id, CONFIRMED)
            else:
                remaining.append(exp)
        self._expect = remaining

    def drop(self, command_id: str) -> None:
        self._expect = [e for e in self._expect if e.command_id != command_id]


def effect_list(effects: dict[str, int]) -> list[dict[str, Any]]:
    return [{"name": k, "fx": v} for k, v in effects.items()]
