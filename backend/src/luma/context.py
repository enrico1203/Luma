"""Costruzione e ciclo di vita dei servizi del backend."""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from luma.agent.service import AgentService
from luma.auth.service import AuthService
from luma.calendar.service import CalendarService
from luma.camera.clips import ClipService
from luma.camera.hub import HubCamera
from luma.camera.service import CameraService
from luma.config import Settings
from luma.connectors.service import ConnectorService
from luma.core.audit import AuditLog
from luma.core.commands import CommandService
from luma.core.events import EventBus
from luma.core.ratelimit import RateLimiter
from luma.core.settings_store import SettingsStore
from luma.core.state import StateStore
from luma.devices.drivers.wled import WledDriver
from luma.devices.registry import DeviceRegistry
from luma.devices.service import DeviceService
from luma.history.service import HistoryService
from luma.home.service import LayoutService, RoomService
from luma.mqtt import MqttManager
from luma.nodes.dynsec import DynSec
from luma.nodes.messages import NodeMessages
from luma.nodes.service import NodeService
from luma.notifications.service import NotificationService
from luma.parcels.service import ParcelService
from luma.personal.service import AlarmService, ListService
from luma.routines.actions import ActionRunner
from luma.routines.engine import RoutineEngine
from luma.routines.service import RoutineService
from luma.setup.service import SetupService
from luma.storage.crypto import KeyRing, load_or_create_master_key
from luma.storage.db import create_engine, run_migrations, session_factory
from luma.system.backup import apply_staged_restore
from luma.system.hostd import HostdClient
from luma.system.service import SystemService
from luma.system.tunnel import TunnelService

log = structlog.get_logger(__name__)

WLED_EFFECTS_SETTING = "wled_effects"


@dataclass
class AppContext:
    settings: Settings
    keys: KeyRing
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    store: SettingsStore
    state: StateStore
    bus: EventBus
    ratelimit: RateLimiter
    audit: AuditLog
    commands: CommandService
    mqtt: MqttManager
    dynsec: DynSec
    registry: DeviceRegistry
    devices: DeviceService
    history: HistoryService
    nodes: NodeService
    node_messages: NodeMessages
    auth: AuthService
    setup: SetupService
    rooms: RoomService
    layouts: LayoutService
    scheduler: AsyncIOScheduler
    lists: ListService
    alarms: AlarmService
    calendar: CalendarService
    hostd: HostdClient
    tunnel: TunnelService
    system: SystemService
    connectors: ConnectorService
    routines: RoutineService
    notifications: NotificationService
    parcels: ParcelService
    camera: CameraService
    clips: ClipService
    agent: AgentService = field(init=False)
    hub_camera: HubCamera = field(init=False)
    wled: WledDriver | None = None

    @classmethod
    async def build(cls, settings: Settings) -> AppContext:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        keys = KeyRing(load_or_create_master_key(settings.secret_key_file, fallback_dir=settings.data_dir))
        engine = create_engine(settings.effective_database_url)
        await apply_staged_restore(engine, settings.effective_database_url, keys, settings.data_dir)
        await run_migrations(engine)
        sessions = session_factory(engine)
        store = SettingsStore(sessions)
        await store.load()
        state = StateStore(settings.ws_buffer_size)
        bus = EventBus()
        commands = CommandService(sessions, state, bus)
        mqtt = MqttManager(
            settings.mqtt_host,
            settings.mqtt_port,
            settings.mqtt_username,
            settings.mqtt_secret(),
            settings.mqtt_client_id,
            dynsec=settings.mqtt_dynsec,
        )
        dynsec = DynSec(mqtt, settings.mqtt_dynsec)
        registry = DeviceRegistry(sessions, state)
        devices = DeviceService(registry, commands, settings.device_command_timeout_s)
        history = HistoryService(
            sessions,
            flush_s=settings.history_flush_s,
            flush_max=settings.history_flush_max,
            raw_days=settings.history_raw_days,
            m15_days=settings.history_15m_days,
        )
        nodes = NodeService(sessions, settings, keys, mqtt, dynsec, registry, commands, state, bus)
        node_messages = NodeMessages(nodes, mqtt, registry, commands, state, bus, history, settings.motion_clear_s)
        auth = AuthService(sessions, keys, settings, store)
        tunnel = TunnelService(settings.tunnel_token_file, settings.cloudflared_metrics_url)
        setup = SetupService(store, auth, tunnel, state)
        scheduler = AsyncIOScheduler(timezone=settings.timezone)
        hostd = HostdClient(settings.hostd_socket, settings.hostd_timeout_s)
        notifications = NotificationService(sessions, state, bus)
        camera = CameraService(registry, settings.media_url)
        clips = ClipService(sessions, store, registry, settings.data_dir / "clips", settings.clips_max_mb * 1_000_000)
        connectors = ConnectorService(
            sessions,
            keys.box,
            state,
            bus,
            store,
            camera.frame,
            settings.timezone,
            settings.public_url,
            clip_video=clips.video,
        )
        actions = ActionRunner(state, devices, nodes, connectors, notifications, settings.timezone, clips)
        routine_engine = RoutineEngine(sessions, state, bus, registry, store, actions, settings.timezone)
        ctx = cls(
            settings=settings,
            keys=keys,
            engine=engine,
            sessions=sessions,
            store=store,
            state=state,
            bus=bus,
            ratelimit=RateLimiter(),
            audit=AuditLog(sessions),
            commands=commands,
            mqtt=mqtt,
            dynsec=dynsec,
            registry=registry,
            devices=devices,
            history=history,
            nodes=nodes,
            node_messages=node_messages,
            auth=auth,
            setup=setup,
            rooms=RoomService(sessions, state, registry),
            layouts=LayoutService(sessions, state),
            scheduler=scheduler,
            lists=ListService(sessions, bus),
            alarms=AlarmService(sessions, scheduler, state, bus, settings.timezone),
            calendar=CalendarService(sessions, state, connectors, scheduler, settings.timezone),
            hostd=hostd,
            tunnel=tunnel,
            system=SystemService(hostd, tunnel, state, mqtt, settings.hostd_poll_s),
            connectors=connectors,
            routines=RoutineService(sessions, state, routine_engine),
            notifications=notifications,
            parcels=ParcelService(sessions, connectors),
            camera=camera,
            clips=clips,
        )
        ctx.agent = AgentService(ctx)
        ctx.hub_camera = HubCamera(ctx)
        if settings.hub_camera:
            actions.hub_record = ctx.hub_camera.record
        if settings.wled_enabled:
            effects = store.get(WLED_EFFECTS_SETTING) or settings.wled_effects
            ctx.wled = WledDriver(
                mqtt,
                registry,
                commands,
                topic=settings.wled_topic,
                device_id=settings.wled_device_id,
                device_name=settings.wled_device_name,
                effects=effects,
            )
        return ctx

    async def start(self) -> None:
        s = self.settings
        await self.commands.recover()
        await self.registry.load()
        if self.wled is not None:
            await self.wled.ensure_device()
        await self.nodes.load()
        await self.hub_camera.start()
        await self.setup.load()
        await self.rooms.load()
        self.scheduler.start()
        await self.alarms.load()
        await self.calendar.load()
        self.scheduler.add_job(
            self._daily_maintenance,
            "cron",
            hour=3,
            minute=17,
            id="maintenance",
            replace_existing=True,
            misfire_grace_time=3600,
            coalesce=True,
        )
        self.commands.start()
        self.registry.start()
        self.history.start()
        self.nodes.start()
        self.state.set("system/version", self.system.version()["version"])
        self.state.set("system/display", self.store.display().model_dump())
        self.state.set("system/display_pin_set", self.auth.pin_set)
        self.state.set("system/mqtt", {"connected": False})
        self.state.set("media", None)
        self.system.start()
        await self.connectors.start()
        await self.routines.start()
        if s.mqtt_enabled:
            self.mqtt.on_connect(self._mqtt_up)
            self.mqtt.start()
        log.info("backend_started", version=self.system.version()["version"])

    async def _mqtt_up(self) -> None:
        self.state.set("system/mqtt", {"connected": True})

    async def _daily_maintenance(self) -> None:
        try:
            pruned = await self.history.prune()
            seen = await self.nodes.seen.prune()
            await self.routines.engine.prune()
            await self.notifications.prune()
            clips = await self.clips.prune()
            log.info("maintenance_done", history=pruned, seen=seen, clips=clips)
        except Exception:
            log.exception("maintenance_failed")

    async def stop(self) -> None:
        for step in (
            self.agent.stop,
            self.hub_camera.stop,
            self.routines.stop,
            self.calendar.stop,
            self.connectors.stop,
            self.system.stop,
            self.mqtt.stop,
            self.node_messages.stop,
            self.nodes.stop,
            self.history.stop,
            self.registry.stop,
            self.commands.stop,
        ):
            try:
                await step()
            except Exception:
                log.exception("shutdown_step_failed", step=getattr(step, "__qualname__", str(step)))
        with contextlib.suppress(Exception):
            self.scheduler.shutdown(wait=False)
        await self.bus.drain()
        await self.engine.dispose()

    async def set_wled_effects(self, effects: dict[str, int]) -> None:
        await self.store.set(WLED_EFFECTS_SETTING, effects)
        if self.wled is not None:
            self.wled.set_effects(effects)
            await self.wled.ensure_device()
