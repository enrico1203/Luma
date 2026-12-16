"""Routine da obiettivo (D-16): si sceglie cosa ottenere e LUMA compila una routine normale."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from luma.devices.registry import DeviceRegistry
from luma.routines.models import RoutineDefinition

NAMES = {
    "motion": "una telecamera che rileva il movimento",
    "illuminance": "un sensore di luce",
    "brightness": "una luce regolabile",
    "temperature": "un sensore di temperatura",
    "waste": "il calendario della raccolta",
    "weather": "il meteo",
    "calendar": "il calendario",
}


@dataclass(frozen=True)
class House:
    """Cosa c'è in casa: dispositivi per capacità e connettori attivi."""

    registry: DeviceRegistry
    connectors: frozenset[str]

    def first(self, capability: str) -> str | None:
        found = (d.id for d in self.registry.all() if capability in d.capabilities)
        return next(found, None)

    @property
    def available(self) -> set[str]:
        return {c for d in self.registry.all() for c in d.capabilities} | self.connectors


def block(kind: str, **params: Any) -> dict[str, Any]:
    return {"type": kind, "params": params}


Blocks = dict[str, list[dict[str, Any]]]


def _visitor(house: House) -> Blocks:
    text = "C’è qualcuno all’ingresso"
    actions = [block("notify", text=text)]
    if "telegram" in house.connectors:
        actions.append(block("telegram", text=text, photo=True))
    return {"triggers": [block("motion", device_id=house.first("motion"))], "actions": actions}


def _dark(house: House) -> Blocks:
    light = house.first("brightness")
    return {
        "triggers": [
            block("sensor_value", device_id=house.first("illuminance"), capability="illuminance", op="lt", value=20)
        ],
        "conditions": [block("time_range", after="16:00", before="23:30")],
        "actions": [
            block("device_command", device_id=light, capability="switch", value=True),
            block("device_command", device_id=light, capability="brightness", value=70),
        ],
    }


def _waste(house: House) -> Blocks:
    return {
        "triggers": [block("waste", at="21:30")],
        "actions": [block("notify", text="Da portare fuori stasera: {rifiuti}")],
    }


def _wake_up(house: House) -> Blocks:
    actions = [block("notify", text="Buongiorno. {meteo}. Oggi: {impegni}")]
    if light := house.first("brightness"):
        actions.insert(0, block("device_command", device_id=light, capability="brightness", value=40))
    return {"triggers": [block("time", at="07:00", days=[0, 1, 2, 3, 4])], "actions": actions}


def _frost(house: House) -> Blocks:
    sensor = house.first("temperature")
    return {
        "triggers": [block("sensor_value", device_id=sensor, capability="temperature", op="lt", value=2)],
        "actions": [block("notify", text="In giardino sta per gelare")],
    }


def _silent_device(house: House) -> Blocks:
    return {
        "triggers": [block("device_unreachable")],
        "actions": [block("notify", text="Un dispositivo ha smesso di rispondere")],
    }


@dataclass(frozen=True)
class Goal:
    id: str
    name: str
    description: str
    # capacità o tipi di connettore necessari
    requires: tuple[str, ...]
    build: Callable[[House], Blocks]

    def describe(self, house: House) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "requires": list(self.requires),
            "missing": [NAMES[r] for r in self.requires if r not in house.available],
        }

    def draft(self, house: House) -> dict[str, Any]:
        """Routine pronta da salvare o modificare. Con qualcosa di mancante i blocchi restano vuoti."""
        info = self.describe(house)
        blocks = {} if info["missing"] else self.build(house)
        definition = None
        if blocks:
            definition = RoutineDefinition.model_validate({**blocks, "goal": self.id})
        return {"name": self.name, "missing": info["missing"], "definition": definition}


GOALS: dict[str, Goal] = {
    g.id: g
    for g in (
        Goal("visitor", "Avviso all’ingresso", "Avvisami quando c’è qualcuno all’ingresso", ("motion",), _visitor),
        Goal("dark", "Luce quando fa buio", "Accendi la luce quando fa buio", ("illuminance", "brightness"), _dark),
        Goal("waste", "Raccolta", "Ricordami i rifiuti la sera prima", ("waste",), _waste),
        Goal("wake_up", "Buongiorno", "Svegliami con meteo e calendario", ("weather", "calendar"), _wake_up),
        Goal("frost", "Gelo in giardino", "Avvisami se in giardino sta per gelare", ("temperature",), _frost),
        Goal("silent_device", "Dispositivo fermo", "Avvisami se un nodo smette di rispondere", (), _silent_device),
    )
}
