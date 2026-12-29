"""Istanze dei connettori: configurazione, segreti cifrati, avvio isolato con attese crescenti."""

from __future__ import annotations

import asyncio
import builtins
import contextlib
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.connectors.base import Connector, ConnectorContext
from luma.connectors.registry import connector_types, get_connector_type
from luma.core.events import EventBus
from luma.core.jsonschema_lite import apply_defaults, iter_errors
from luma.core.settings_store import SettingsStore
from luma.core.state import StateStore
from luma.devices.registry import iso
from luma.errors import LumaError
from luma.storage.crypto import SecretBox
from luma.storage.db import utcnow
from luma.storage.models import ConnectorInstance

log = structlog.get_logger(__name__)

BACKOFF_START_S = 5.0
BACKOFF_MAX_S = 900.0


def _aad(instance_id: str) -> bytes:
    return f"connector:{instance_id}".encode()


@dataclass
class Runtime:
    instance_id: str
    status: str = "stopped"
    last_error: str | None = None
    last_error_at: datetime | None = None
    last_refresh_at: datetime | None = None
    failures: int = 0
    next_retry_at: datetime | None = None
    connector: Connector | None = None
    task: asyncio.Task[None] | None = None
    wake: asyncio.Event = field(default_factory=asyncio.Event)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "last_error": self.last_error,
            "last_error_at": iso(self.last_error_at),
            "last_refresh_at": iso(self.last_refresh_at),
            "failures": self.failures,
            "next_retry_at": iso(self.next_retry_at),
        }


class ConnectorService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        box: SecretBox,
        state: StateStore,
        bus: EventBus,
        store: SettingsStore,
        camera_frame: Callable[[str | None], Awaitable[bytes]],
        timezone: str,
        public_url: str,
        clip_video: Callable[[str], Awaitable[bytes]] | None = None,
    ) -> None:
        self._clip_video = clip_video
        self._sessions = sessions
        self._box = box
        self._state = state
        self._bus = bus
        self._store = store
        self._camera_frame = camera_frame
        self._tz = ZoneInfo(timezone)
        self._public_url = public_url
        self._runtime: dict[str, Runtime] = {}
        self._running = False

    # --- catalogo ----------------------------------------------------------

    @staticmethod
    def catalog() -> list[dict[str, Any]]:
        return [cls.manifest.describe() for cls in connector_types()]

    @staticmethod
    def _type(type_id: str) -> type[Connector]:
        cls = get_connector_type(type_id)
        if cls is None:
            raise LumaError("connector_type_unknown", details={"type": type_id})
        return cls

    @staticmethod
    def _validate(cls: type[Connector], config: dict[str, Any]) -> dict[str, Any]:
        schema = cls.manifest.config_schema
        config = apply_defaults(schema, config)
        errors = iter_errors(schema, config)
        if errors:
            raise LumaError("connector_config_invalid", details={"errors": errors[:20]})
        return config

    # --- istanze -----------------------------------------------------------

    def _view(self, row: ConnectorInstance) -> dict[str, Any]:
        secrets_set: list[str] = []
        if row.secrets_enc:
            try:
                secrets_set = sorted(k for k, v in self._box.decrypt_json(row.secrets_enc, _aad(row.id)).items() if v)
            except Exception:  # chiave cambiata o dato corrotto
                secrets_set = []
        rt = self._runtime.get(row.id) or Runtime(row.id)
        return {
            "id": row.id,
            "type": row.type,
            "name": row.name,
            "enabled": row.enabled,
            "config": row.config,
            "secrets_set": secrets_set,
            "available": get_connector_type(row.type) is not None,
            **rt.to_dict(),
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }

    async def list(self) -> list[dict[str, Any]]:
        async with self._sessions() as s:
            rows = (await s.execute(select(ConnectorInstance).order_by(ConnectorInstance.created_at))).scalars().all()
        return [self._view(r) for r in rows]

    async def _row(self, instance_id: str) -> ConnectorInstance:
        async with self._sessions() as s:
            row = await s.get(ConnectorInstance, instance_id)
        if row is None:
            raise LumaError("connector_not_found")
        return row

    async def get(self, instance_id: str) -> dict[str, Any]:
        return self._view(await self._row(instance_id))

    async def create(
        self, type_id: str, name: str | None, config: dict[str, Any], enabled: bool, secrets: dict[str, str] | None
    ) -> dict[str, Any]:
        cls = self._type(type_id)
        config = self._validate(cls, config)
        async with self._sessions() as s:
            if not cls.manifest.multiple:
                exists = (
                    await s.execute(select(ConnectorInstance.id).where(ConnectorInstance.type == type_id))
                ).first()
                if exists:
                    raise LumaError("conflict", "Questo connettore è già configurato", details={"type": type_id})
            row = ConnectorInstance(type=type_id, name=name or cls.manifest.name, enabled=enabled, config=config)
            # i client trovano il primo nello stato come connectors/<tipo>; con più
            # istanze le altre hanno un id generato
            if not cls.manifest.multiple or await s.get(ConnectorInstance, type_id) is None:
                row.id = type_id
            s.add(row)
            await s.flush()
            if secrets:
                row.secrets_enc = self._box.encrypt_json(self._clean_secrets(cls, secrets), _aad(row.id))
            await s.commit()
        if self._running and row.enabled:
            self._launch(row)
        self._publish(row.id)
        return self._view(row)

    @staticmethod
    def _clean_secrets(cls: type[Connector], secrets: Mapping[str, str | None]) -> dict[str, str]:
        unknown = set(secrets) - set(cls.manifest.secret_fields)
        if unknown:
            raise LumaError("connector_config_invalid", details={"unknown_secrets": sorted(unknown)})
        return {k: v for k, v in secrets.items() if v}

    async def update(self, instance_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        async with self._sessions() as s:
            row = await s.get(ConnectorInstance, instance_id)
            if row is None:
                raise LumaError("connector_not_found")
            cls = self._type(row.type)
            if fields.get("config") is not None:
                row.config = self._validate(cls, fields["config"])
            if fields.get("name") is not None:
                row.name = fields["name"]
            if fields.get("enabled") is not None:
                row.enabled = fields["enabled"]
            row.updated_at = utcnow()
            await s.commit()
        await self._restart(row)
        return self._view(row)

    async def set_secrets(self, instance_id: str, secrets: dict[str, str | None]) -> dict[str, Any]:
        """Sovrascrive i segreti indicati. Un valore vuoto o null cancella il campo."""
        row = await self._save_secrets(instance_id, secrets)
        await self._restart(row)
        return self._view(row)

    async def _save_secrets(self, instance_id: str, secrets: Mapping[str, str | None]) -> ConnectorInstance:
        async with self._sessions() as s:
            row = await s.get(ConnectorInstance, instance_id)
            if row is None:
                raise LumaError("connector_not_found")
            cls = self._type(row.type)
            unknown = set(secrets) - set(cls.manifest.secret_fields)
            if unknown:
                raise LumaError("connector_config_invalid", details={"unknown_secrets": sorted(unknown)})
            current = self._box.decrypt_json(row.secrets_enc, _aad(row.id)) if row.secrets_enc else {}
            for k, v in secrets.items():
                if v:
                    current[k] = v
                else:
                    current.pop(k, None)
            row.secrets_enc = self._box.encrypt_json(current, _aad(row.id)) if current else None
            row.updated_at = utcnow()
            await s.commit()
        return row

    async def delete(self, instance_id: str) -> None:
        await self._halt(instance_id)
        async with self._sessions() as s:
            row = await s.get(ConnectorInstance, instance_id)
            if row is None:
                raise LumaError("connector_not_found")
            await s.delete(row)
            await s.commit()
        self._runtime.pop(instance_id, None)
        await self._store.delete(f"connector_data:{instance_id}")
        self._state.remove(f"connectors/{instance_id}")

    async def refresh(self, instance_id: str) -> dict[str, Any]:
        row = await self._row(instance_id)
        rt = self._runtime.get(instance_id)
        if rt is None or rt.task is None:
            raise LumaError("conflict", "Il connettore non è attivo")
        rt.next_retry_at = None
        rt.wake.set()
        return self._view(row)

    def secrets_for(self, row: ConnectorInstance) -> dict[str, str]:
        if not row.secrets_enc:
            return {}
        return self._box.decrypt_json(row.secrets_enc, _aad(row.id))

    # --- esecuzione --------------------------------------------------------

    async def start(self) -> None:
        self._running = True
        async with self._sessions() as s:
            rows = (await s.execute(select(ConnectorInstance))).scalars().all()
        for row in rows:
            self._runtime.setdefault(row.id, Runtime(row.id))
            if row.enabled:
                self._launch(row)
            self._publish(row.id)

    async def stop(self) -> None:
        self._running = False
        for instance_id in list(self._runtime):
            await self._halt(instance_id)

    async def _restart(self, row: ConnectorInstance) -> None:
        await self._halt(row.id)
        if self._running and row.enabled:
            self._launch(row)
        self._publish(row.id)

    def _launch(self, row: ConnectorInstance) -> None:
        cls = get_connector_type(row.type)
        rt = self._runtime.setdefault(row.id, Runtime(row.id))
        if cls is None:
            rt.status = "error"
            rt.last_error = "tipo di connettore non disponibile in questa versione"
            self._publish(row.id)
            return
        rt.wake = asyncio.Event()
        rt.task = asyncio.create_task(self._supervise(row, cls, rt), name=f"connector-{row.id}")

    async def _halt(self, instance_id: str) -> None:
        rt = self._runtime.get(instance_id)
        if rt is None:
            return
        if rt.task:
            rt.task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await rt.task
            rt.task = None
        if rt.connector is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(rt.connector.stop(), 10)
            rt.connector = None
        rt.status = "stopped"
        self._publish(instance_id)

    def _context(self, row: ConnectorInstance) -> ConnectorContext:
        def publish(data: dict[str, Any]) -> None:
            self._state.set(f"connectors/{row.id}/data", data)

        def publish_media(media: dict[str, Any] | None) -> None:
            self._state.set("media", media)

        def emit(trigger: str, data: dict[str, Any]) -> None:
            self._bus.publish(
                "connector_trigger", {"connector_id": row.id, "type": row.type, "trigger": trigger, "data": data}
            )

        async def save_secrets(secrets: dict[str, str]) -> None:
            await self._save_secrets(row.id, secrets)

        data_key = f"connector_data:{row.id}"
        return ConnectorContext(
            instance_id=row.id,
            publish=publish,
            publish_media=publish_media,
            emit=emit,
            load=lambda: self._store.get(data_key, {}),
            save=lambda data: self._store.set(data_key, data),
            save_secrets=save_secrets,
            subscribe=self._bus.subscribe,
            camera_frame=self._camera_frame,
            sessions=self._sessions,
            timezone=self._tz,
            public_url=self._public_url,
            location=self._store.get("location"),
            clip_video=self._clip_video,
        )

    async def _supervise(self, row: ConnectorInstance, cls: type[Connector], rt: Runtime) -> None:
        """Avvia, aggiorna e, in caso di errore, ferma e riprova con attese crescenti."""
        backoff = BACKOFF_START_S
        interval = cls.manifest.refresh_interval_s
        while True:
            connector: Connector | None = None
            try:
                rt.status = "starting"
                self._publish(row.id)
                row = await self._row(row.id)  # il connettore può avere cambiato i suoi segreti
                connector = cls(dict(row.config or {}), self.secrets_for(row), self._context(row))
                rt.connector = connector
                await connector.start()
                rt.status = "ok"
                rt.failures = 0
                rt.next_retry_at = None
                backoff = BACKOFF_START_S
                self._publish(row.id)
                while True:
                    if interval:
                        await connector.refresh()
                        rt.last_refresh_at = utcnow()
                    health = await connector.health()
                    rt.status = health.status
                    if health.status == "error":
                        raise RuntimeError(health.detail or "controllo di salute fallito")
                    self._publish(row.id)
                    rt.wake.clear()
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(rt.wake.wait(), interval or 3600)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                rt.failures += 1
                rt.status = "error"
                rt.last_error = (str(exc) or type(exc).__name__)[:500]
                rt.last_error_at = utcnow()
                log.warning(
                    "connector_failed", connector_id=row.id, type=row.type, error=rt.last_error, retry_in_s=backoff
                )
                if connector is not None:
                    with contextlib.suppress(Exception):
                        await asyncio.wait_for(connector.stop(), 10)
                rt.connector = None
                rt.next_retry_at = datetime.fromtimestamp(utcnow().timestamp() + backoff, utcnow().tzinfo)
                self._publish(row.id)
                rt.wake.clear()
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(rt.wake.wait(), backoff)
                backoff = min(backoff * 2, BACKOFF_MAX_S)

    async def run_action(self, instance_id: str, action: str, params: dict[str, Any]) -> dict[str, Any]:
        rt = self._runtime.get(instance_id)
        if rt is None or rt.connector is None:
            raise LumaError("connector_inactive", details={"connector_id": instance_id})
        spec = next((a for a in rt.connector.manifest.actions if a.id == action), None)
        if spec is None:
            raise LumaError("bad_request", "Azione sconosciuta per questo connettore", details={"action": action})
        params = apply_defaults(spec.params_schema, params)
        if errors := iter_errors(spec.params_schema, params):
            raise LumaError("validation_error", details={"errors": errors})
        try:
            return await rt.connector.run_action(action, params) or {}
        except httpx.HTTPError as exc:
            raise LumaError("connector_action_failed", details={"reason": type(exc).__name__}) from exc
        except RuntimeError as exc:
            raise LumaError("connector_action_failed", str(exc)) from exc

    def active(self) -> dict[str, str]:
        """Connettori in funzione: id dell'istanza e tipo."""
        return {i: rt.connector.manifest.type for i, rt in self._runtime.items() if rt.connector is not None}

    def active_of(self, type_id: str) -> builtins.list[str]:
        """Id delle istanze attive di un tipo, la prima con l'id uguale al tipo."""
        return sorted((i for i, t in self.active().items() if t == type_id), key=lambda i: (i != type_id, i))

    def active_types(self) -> frozenset[str]:
        return frozenset(rt.connector.manifest.type for rt in self._runtime.values() if rt.connector is not None)

    async def wake(self, instance_id: str) -> None:
        """Aggiorna subito un connettore, se è attivo."""
        if (rt := self._runtime.get(instance_id)) and rt.task:
            rt.wake.set()

    async def restart_all(self) -> None:
        """Dopo un cambio della posizione: i connettori la leggono all'avvio."""
        async with self._sessions() as s:
            rows = (await s.execute(select(ConnectorInstance).where(ConnectorInstance.enabled))).scalars().all()
        for row in rows:
            await self._restart(row)

    def _publish(self, instance_id: str) -> None:
        rt = self._runtime.get(instance_id) or Runtime(instance_id)
        self._state.update(f"connectors/{instance_id}", {"id": instance_id, **rt.to_dict()})
