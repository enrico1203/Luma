"""Routine da obiettivo: l'utente sceglie cosa vuole ottenere e LUMA compila una routine normale."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Goal:
    id: str
    name: str
    description: str
    # capacità o tipi di connettore necessari
    requires: tuple[str, ...] = ()
    params_schema: dict[str, Any] = field(default_factory=lambda: {"type": "object"})
    # costruisce la definizione della routine dai parametri scelti
    build: Callable[[dict[str, Any]], dict[str, Any]] | None = None

    def describe(self, available: set[str]) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "requires": list(self.requires),
            "missing": [r for r in self.requires if r not in available],
            "params_schema": self.params_schema,
        }


_GOALS: dict[str, Goal] = {}


def register_goal(goal: Goal) -> Goal:
    _GOALS[goal.id] = goal
    return goal


def goals() -> list[Goal]:
    return [g for _, g in sorted(_GOALS.items())]
