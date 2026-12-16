"""Routine "SE ... ALLORA ...".

Qui ci sono solo le interfacce e la gestione dei dati: il motore vero
(trigger, condizioni, azioni, protezioni) si implementa in una fase
successiva come sottoclasse di `RoutineEngine`. Finché non c'è, il backend
usa `NullEngine`: le routine si salvano e si leggono, ma non partono.
"""

from luma.routines.engine import NullEngine, RoutineEngine, TestReport
from luma.routines.goals import Goal, goals, register_goal
from luma.routines.models import Action, Condition, RoutineDefinition, RoutineOptions, Trigger

__all__ = [
    "Action",
    "Condition",
    "Goal",
    "NullEngine",
    "RoutineDefinition",
    "RoutineEngine",
    "RoutineOptions",
    "TestReport",
    "Trigger",
    "goals",
    "register_goal",
]
