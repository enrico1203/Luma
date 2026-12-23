"""Interfacce dei connettori."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, ClassVar, Literal
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

HealthStatus = Literal["ok", "degraded", "error", "stopped", "starting"]


@dataclass(frozen=True, slots=True)
class TriggerSpec:
    """Un evento che il connettore offre alle routine (per esempio "messaggio Telegram")."""

    id: str
    name: str
    params_schema: dict[str, Any] = field(default_factory=lambda: {"type": "object"})
    description: str = ""


@dataclass(frozen=True, slots=True)
class ActionSpec:
    """Un'azione che le routine possono chiedere al connettore (per esempio "invia messaggio")."""

    id: str
    name: str
    params_schema: dict[str, Any] = field(default_factory=lambda: {"type": "object"})
    description: str = ""


@dataclass(frozen=True, slots=True)
class ConnectorManifest:
    type: str
    name: str
    description: str
    version: str = "1"
    # JSON Schema della configurazione non segreta, usato anche dalla console per generare il modulo
    config_schema: dict[str, Any] = field(default_factory=lambda: {"type": "object", "properties": {}})
    # campi segreti: si scrivono dalla console ma non si rileggono mai
    secret_fields: tuple[str, ...] = ()
    capabilities: tuple[str, ...] = ()
    triggers: tuple[TriggerSpec, ...] = ()
    actions: tuple[ActionSpec, ...] = ()
    # intervallo di aggiornamento periodico; None = nessun aggiornamento automatico
    refresh_interval_s: float | None = None
    # più istanze dello stesso tipo (per esempio due calendari)
    multiple: bool = False
    requires_internet: bool = True

    def describe(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "config_schema": self.config_schema,
            "secret_fields": list(self.secret_fields),
            "capabilities": list(self.capabilities),
            "triggers": [
                {"id": t.id, "name": t.name, "description": t.description, "params_schema": t.params_schema}
                for t in self.triggers
            ],
            "actions": [
                {"id": a.id, "name": a.name, "description": a.description, "params_schema": a.params_schema}
                for a in self.actions
            ],
            "refresh_interval_s": self.refresh_interval_s,
            "multiple": self.multiple,
            "requires_internet": self.requires_internet,
        }


@dataclass(slots=True)
class ConnectorHealth:
    status: HealthStatus
    detail: str | None = None


@dataclass
class ConnectorContext:
    """Ciò che il motore mette a disposizione di un connettore."""

    instance_id: str
    # pubblica dati nello stato condiviso, sotto connectors/<id>/data
    publish: Callable[[dict[str, Any]], None]
    # musica in riproduzione, nello stato condiviso sotto media; None = niente
    publish_media: Callable[[dict[str, Any] | None], None]
    # segnala un trigger alle routine: emit(trigger_id, dati)
    emit: Callable[[str, dict[str, Any]], None]
    # legge e salva dati propri del connettore (per esempio le chat abbinate)
    load: Callable[[], dict[str, Any]]
    save: Callable[[dict[str, Any]], Awaitable[None]]
    # sostituisce dei segreti senza riavviare il connettore (per esempio un accesso rinnovato)
    save_secrets: Callable[[dict[str, str]], Awaitable[None]]
    # ascolta gli eventi interni; restituisce la funzione per smettere
    subscribe: Callable[[str, Callable[[Any], Awaitable[None]]], Callable[[], None]]
    # fotogramma JPEG della telecamera
    camera_frame: Callable[[str | None], Awaitable[bytes]]
    sessions: async_sessionmaker[AsyncSession]
    timezone: ZoneInfo
    # indirizzo della console da fuori casa
    public_url: str
    location: dict[str, Any] | None = None
    http_timeout_s: float = 15.0
    # file MP4 di una clip della telecamera
    clip_video: Callable[[str], Awaitable[bytes]] | None = None

    def http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self.http_timeout_s, headers={"User-Agent": "LUMA-hub"})


class Connector(ABC):
    """Classe base. Le sottoclassi definiscono `manifest` e implementano i metodi astratti.

    Ogni metodo può sollevare eccezioni: il motore le registra come ultimo
    errore del connettore e riprova più tardi, senza toccare gli altri.
    """

    manifest: ClassVar[ConnectorManifest]

    def __init__(self, config: dict[str, Any], secrets: dict[str, str], ctx: ConnectorContext) -> None:
        self.config = config
        self.secrets = secrets
        self.ctx = ctx

    @abstractmethod
    async def start(self) -> None:
        """Apre le risorse. Viene richiamato anche dopo un errore, con attese crescenti."""

    @abstractmethod
    async def stop(self) -> None:
        """Chiude le risorse. Non deve sollevare eccezioni."""

    async def health(self) -> ConnectorHealth:
        return ConnectorHealth("ok")

    async def refresh(self) -> None:  # noqa: B027 - facoltativo, di solito vuoto
        """Aggiornamento periodico (manifest.refresh_interval_s) o richiesto dalla console."""

    async def run_action(self, action: str, params: dict[str, Any]) -> dict[str, Any] | None:
        raise NotImplementedError(action)
