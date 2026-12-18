"""Connettori: servizi esterni o interni che espongono dati, trigger e azioni alle routine.

Un connettore è un modulo di `connectors/types/` con un manifest e una classe
derivata da `Connector`. Si registra con `register_connector_type`. Il motore
che li gestisce (`ConnectorService`) li isola: un errore ferma solo quel
connettore, che riprova con attese crescenti.
"""

from luma.connectors.base import (
    ActionSpec,
    Connector,
    ConnectorContext,
    ConnectorHealth,
    ConnectorManifest,
    TriggerSpec,
)
from luma.connectors.registry import connector_types, get_connector_type, register_connector_type
from luma.connectors.types import (  # noqa: F401 - si registrano
    calendar,
    cloud_calendar,
    news,
    parcels,
    speedtest,
    spotify,
    telegram,
    waste,
    weather,
)

__all__ = [
    "ActionSpec",
    "Connector",
    "ConnectorContext",
    "ConnectorHealth",
    "ConnectorManifest",
    "TriggerSpec",
    "connector_types",
    "get_connector_type",
    "register_connector_type",
]
