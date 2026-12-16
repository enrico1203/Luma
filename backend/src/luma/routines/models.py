"""Struttura di una routine. I parametri di ogni blocco dipendono dal tipo e li valida il motore."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

# Tipi previsti dal piano (sezione 8). I connettori possono aggiungerne altri
# nella forma "<tipo connettore>.<id trigger o azione>".
TRIGGER_TYPES = (
    "sensor_value",
    "motion",
    "time",
    "sun",
    "calendar_event",
    "telegram_message",
    "device_unreachable",
    "device_state",
)
CONDITION_TYPES = ("time_range", "device_state", "presence", "sensor_value")
ACTION_TYPES = ("device_command", "notify", "telegram", "music", "record", "wait", "node_command")


class _Block(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str = Field(min_length=1, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)


class Trigger(_Block):
    pass


class Condition(_Block):
    pass


class Action(_Block):
    pass


class RoutineOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cooldown_s: int = Field(60, ge=0, le=86400, description="Tempo minimo tra due esecuzioni")
    hysteresis: float | None = Field(None, ge=0, description="Margine della soglia per non scattare a ripetizione")


class RoutineDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    triggers: list[Trigger] = Field(min_length=1, max_length=10)
    conditions: list[Condition] = Field(default_factory=list, max_length=20)
    actions: list[Action] = Field(min_length=1, max_length=20)
    options: RoutineOptions = Field(default_factory=RoutineOptions)
    goal: str | None = Field(None, description="Obiettivo da cui è stata generata, se c'è")
