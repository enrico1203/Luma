"""Nodi abbinati: configurazione a revisioni, ponti LoRa, comandi. I messaggi in arrivo sono in messages.py.

Topic e contenuti come contracts/mqtt.md. Il backend non decodifica LoRa: i
nodi LoRa arrivano già tradotti dal ponte sugli stessi topic dei nodi WiFi.
"""

from __future__ import annotations

import asyncio
import base64
import copy
import hmac
import secrets
from datetime import datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.config import Settings
from luma.core.commands import CONFIRMED, SENT, CommandService, CommandView
from luma.core.events import EventBus
from luma.core.permissions import Principal
from luma.core.state import StateStore
from luma.devices.capabilities import SENSOR_METRICS
from luma.devices.registry import DeviceRecord, DeviceRegistry, iso
from luma.errors import LumaError
from luma.mqtt import MqttManager
from luma.nodes.commands import check_command
from luma.nodes.config import NodeConfig, NodeConfigBody, camera_enabled, dump_config, enabled_sensors, is_gateway
from luma.nodes.dynsec import DynSec
from luma.nodes.enrollment import Enrollment
from luma.nodes.seen import SeenMessages
from luma.storage.crypto import KeyRing
from luma.storage.db import utcnow
from luma.storage.models import Node, NodeConfigRevision

log = structlog.get_logger(__name__)


class NodeService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        settings: Settings,
        keys: KeyRing,
        mqtt: MqttManager,
        dynsec: DynSec,
        registry: DeviceRegistry,
        commands: CommandService,
        state: StateStore,
        bus: EventBus,
    ) -> None:
        self._sessions = sessions
        self._settings = settings
        self._keys = keys
        self._mqtt = mqtt
        self._dynsec = dynsec
        self._registry = registry
        self._commands = commands
        self._state = state
        self._bus = bus
        self.enrollment = Enrollment(sessions, keys, state, settings.enroll_ttl_s)
        self.seen = SeenMessages(sessions)
        self._nodes: dict[str, Node] = {}
        self._desired: dict[str, dict[str, Any]] = {}
        self._rev_status: dict[str, tuple[int, str, str | None]] = {}  # ultima revisione: (rev, stato, errore)
        self._dirty: set[str] = set()
        registry.register_driver("node", self)
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        mqtt.on_connect(self._republish_all)

    # --- ciclo di vita -----------------------------------------------------

    async def load(self) -> None:
        async with self._sessions() as s:
            nodes = (await s.execute(select(Node))).scalars().all()
            revs = (
                (
                    await s.execute(
                        select(NodeConfigRevision).order_by(NodeConfigRevision.node_id, NodeConfigRevision.rev)
                    )
                )
                .scalars()
                .all()
            )
        for node in nodes:
            node.online = False
            self._nodes[node.id] = node
        for rev in revs:
            owner = self._nodes.get(rev.node_id)
            if owner is None:
                continue
            if rev.rev == owner.desired_rev:
                self._desired[owner.id] = {**rev.config, "rev": rev.rev}
            self._rev_status[owner.id] = (rev.rev, rev.status, rev.error)
        for node in self._nodes.values():
            await self._sync_device(node.id)
            self._publish(node.id)
        await self.seen.load()
        await self.enrollment.publish()

    def start(self) -> None:
        self._task = asyncio.create_task(self._maintenance_loop(), name="nodes-maintenance")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        await self.flush()

    async def _maintenance_loop(self) -> None:
        while True:
            await asyncio.sleep(5)
            try:
                await self.flush()
                self._check_stale()
                await self.enrollment.expire()
            except Exception:
                log.exception("nodes_maintenance_failed")

    async def flush(self) -> None:
        await self.seen.flush()
        dirty, self._dirty = self._dirty, set()
        if not dirty:
            return
        async with self._sessions() as s:
            for node_id in dirty:
                node = self._nodes.get(node_id)
                if node is None:
                    continue
                row = await s.get(Node, node_id)
                if row is None:
                    continue
                row.online = node.online
                row.last_seen = node.last_seen
                row.last_seq = node.last_seq
                row.last_state = dict(node.last_state or {})
                row.version = node.version
                row.applied_rev = node.applied_rev
                row.gateway_stats = dict(node.gateway_stats or {})
            await s.commit()

    def _check_stale(self) -> None:
        limit = utcnow() - timedelta(seconds=self._settings.node_stale_s)
        for node in self._nodes.values():
            if node.online and node.last_seen and node.last_seen < limit:
                log.info("node_stale", node_id=node.id)
                self.set_online(node, False)

    # --- lettura -----------------------------------------------------------

    def get(self, node_id: str) -> Node:
        node = self._nodes.get(node_id)
        if node is None:
            raise LumaError("node_not_found", details={"node_id": node_id})
        return node

    def find(self, node_id: str) -> Node | None:
        return self._nodes.get(node_id)

    def all(self) -> list[Node]:
        return sorted(self._nodes.values(), key=lambda n: (len(n.id), n.id))

    def desired(self, node_id: str) -> dict[str, Any]:
        return dict(self._desired.get(node_id) or {})

    def uplink(self, node_id: str) -> dict[str, Any]:
        return dict((self._desired.get(node_id) or {}).get("uplink") or {"type": "mqtt"})

    def config_status(self, node_id: str) -> str:
        node = self.get(node_id)
        last = self._rev_status.get(node_id)
        if node.applied_rev is not None and node.applied_rev == node.desired_rev:
            return "applied"
        if last and last[0] == node.desired_rev and last[1] == "failed":
            return "failed"
        return "pending"

    def summary(self, node_id: str) -> dict[str, Any]:
        node = self.get(node_id)
        desired = self._desired.get(node_id) or {}
        st = node.last_state or {}
        uplink = desired.get("uplink") or {"type": "mqtt"}
        last = self._rev_status.get(node_id)
        return {
            "id": node.id,
            "name": node.name,
            "hardware": node.hardware,
            "version": node.version,
            "online": node.online,
            "uplink": uplink.get("type", "mqtt"),
            "gateway": uplink.get("gateway"),
            "is_gateway": is_gateway(desired),
            "lora_addr": node.lora_addr,
            "desired_rev": node.desired_rev,
            "applied_rev": node.applied_rev,
            "config_status": self.config_status(node_id),
            "config_error": last[2] if last and last[1] == "failed" else None,
            "last_seen": iso(node.last_seen),
            "ip": st.get("ip"),
            "rssi": st.get("rssi"),
            "snr": st.get("snr"),
            "uptime_s": st.get("uptime_s"),
            "last_error": st.get("last_error"),
            "modules": st.get("modules") or {},
            "via": st.get("via"),
            "gateway_stats": node.gateway_stats or None,
            "device_id": node.id if self._registry.find(node.id) else None,
            "created_at": iso(node.created_at),
        }

    async def revisions(self, node_id: str, limit: int = 50) -> list[dict[str, Any]]:
        self.get(node_id)
        async with self._sessions() as s:
            rows = (
                (
                    await s.execute(
                        select(NodeConfigRevision)
                        .where(NodeConfigRevision.node_id == node_id)
                        .order_by(NodeConfigRevision.rev.desc())
                        .limit(limit)
                    )
                )
                .scalars()
                .all()
            )
        return [
            {
                "rev": r.rev,
                "status": r.status,
                "error": r.error,
                "config": {**r.config, "rev": r.rev},
                "created_by": r.created_by,
                "created_at": iso(r.created_at),
                "applied_at": iso(r.applied_at),
            }
            for r in rows
        ]

    def _publish(self, node_id: str) -> None:
        self._state.set(f"nodes/{node_id}", self.summary(node_id))

    # --- abbinamento -------------------------------------------------------

    async def approve(self, claim_id: str, code: str, body: NodeConfigBody, principal: Principal | None) -> Node:
        async with self._lock:
            return await self._approve(claim_id, code, body, principal)

    async def _approve(self, claim_id: str, code: str, body: NodeConfigBody, principal: Principal | None) -> Node:
        claim = await self.enrollment.check_code(claim_id, code)
        self._validate_uplink(body, node_id=None)
        node_id = self._next_node_id()
        lora_key: bytes | None = None
        lora_addr: int | None = None
        if body.uplink.type == "lora":
            lora_addr = self._next_lora_addr(node_id)
            lora_key = secrets.token_bytes(16)
        password = secrets.token_urlsafe(24)
        config = NodeConfig(rev=1, **body.model_dump(exclude_none=True))
        config_json = dump_config(config)

        # prima il broker: se rifiuta, l'abbinamento non avviene
        await self._dynsec.create_node(node_id, node_id, password, gateway=is_gateway(config_json))

        node = Node(
            id=node_id,
            name=body.name,
            hardware=claim.hardware,
            version=claim.version,
            mac_hint=claim.mac_hint,
            mqtt_username=node_id,
            lora_addr=lora_addr,
            lora_key_enc=self._keys.box.encrypt(lora_key, aad=node_id.encode()) if lora_key else None,
            desired_rev=1,
            applied_rev=None,
            online=False,
            last_state={},
            gateway_stats={},
            created_at=utcnow(),
        )
        credentials = {
            "node_id": node_id,
            "mqtt": {
                "host": self._settings.mqtt_public_host,
                "port": self._settings.mqtt_public_port,
                "username": node_id,
                "password": password,
            },
            "lora": (
                {
                    "network": self._lora_network(config_json),
                    "addr": lora_addr,
                    "key_b64": base64.b64encode(lora_key).decode(),
                }
                if lora_key
                else None
            ),
            "config": config_json,
            "api_token": self._api_token(node),
        }
        async with self._sessions() as s:
            s.add(node)
            s.add(
                NodeConfigRevision(
                    node_id=node_id,
                    rev=1,
                    config={k: v for k, v in config_json.items() if k != "rev"},
                    status="pending",
                    created_by=principal.user_id if principal else None,
                )
            )
            await self.enrollment.approve(s, claim_id, node_id, credentials)
            await s.commit()
        self._nodes[node_id] = node
        self._desired[node_id] = config_json
        self._rev_status[node_id] = (1, "pending", None)
        await self._sync_device(node_id)
        self._publish(node_id)
        await self.enrollment.publish()
        await self._publish_config(node_id)
        if body.uplink.type == "lora":
            await self._update_gateway(body.uplink.gateway)
        log.info("node_enrolled", node_id=node_id, uplink=body.uplink.type)
        self._bus.publish("node_added", {"node_id": node_id})
        return node

    def _lora_network(self, config: dict[str, Any]) -> int:
        radio = config.get("radio") or {}
        return int(radio.get("network", self._settings.lora_network))

    def _next_node_id(self) -> str:
        used = set(self._nodes)
        k = 1
        while f"n{k}" in used:
            k += 1
        return f"n{k}"

    def _next_lora_addr(self, node_id: str) -> int:
        used = {n.lora_addr for n in self._nodes.values() if n.lora_addr is not None}
        preferred = int(node_id[1:]) if node_id[1:].isdigit() else 0
        if 1 <= preferred <= 254 and preferred not in used:
            return preferred
        for addr in range(1, 255):
            if addr not in used:
                return addr
        raise LumaError("lora_address_exhausted")

    def _validate_uplink(self, body: NodeConfigBody, node_id: str | None) -> None:
        if body.uplink.type != "lora":
            return
        gw = body.uplink.gateway
        if gw == node_id or gw not in self._nodes or not is_gateway(self._desired.get(gw) or {}):
            raise LumaError("gateway_invalid", details={"gateway": gw})

    # --- configurazione ----------------------------------------------------

    async def set_config(self, node_id: str, body: NodeConfigBody, principal: Principal | None) -> dict[str, Any]:
        async with self._lock:
            node = self.get(node_id)
            old = self._desired.get(node_id) or {}
            self._validate_uplink(body, node_id)
            rev = node.desired_rev + 1
            config_json = dump_config(NodeConfig(rev=rev, **body.model_dump(exclude_none=True)))
            if is_gateway(old) and not is_gateway(config_json) and self.peers_of(node_id):
                raise LumaError(
                    "node_config_invalid",
                    "Il nodo fa da ponte per altri nodi: spostali prima",
                    details={"peers": self.peers_of(node_id)},
                )
            if body.uplink.type == "lora" and node.lora_addr is None:
                node.lora_addr = self._next_lora_addr(node_id)
                node.lora_key_enc = self._keys.box.encrypt(secrets.token_bytes(16), aad=node_id.encode())
            async with self._sessions() as s:
                prev = (
                    (
                        await s.execute(
                            select(NodeConfigRevision).where(
                                NodeConfigRevision.node_id == node_id, NodeConfigRevision.status == "pending"
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                for p in prev:
                    p.status = "superseded"
                s.add(
                    NodeConfigRevision(
                        node_id=node_id,
                        rev=rev,
                        config={k: v for k, v in config_json.items() if k != "rev"},
                        status="pending",
                        created_by=principal.user_id if principal else None,
                    )
                )
                row = await s.get(Node, node_id)
                assert row is not None
                row.desired_rev = rev
                row.name = body.name
                row.lora_addr = node.lora_addr
                row.lora_key_enc = node.lora_key_enc
                await s.commit()
            node.desired_rev = rev
            renamed = node.name != body.name
            node.name = body.name
            self._desired[node_id] = config_json
            self._rev_status[node_id] = (rev, "pending", None)
            if is_gateway(old) != is_gateway(config_json):
                await self._dynsec.set_gateway(node_id, node.mqtt_username, is_gateway(config_json))
            await self._sync_device(node_id)
            if renamed and self._registry.find(node_id):
                await self._registry.edit(node_id, name=body.name)
            self._publish(node_id)
            await self._publish_config(node_id)
            old_gw = (old.get("uplink") or {}).get("gateway")
            new_gw = body.uplink.gateway if body.uplink.type == "lora" else None
            for gw in {gw for gw in (old_gw, new_gw) if gw}:
                await self._update_gateway(gw)
            if is_gateway(config_json) and not is_gateway(old):
                await self._update_gateway(node_id)
            return config_json

    async def _publish_config(self, node_id: str) -> None:
        cfg = self._desired.get(node_id)
        if not cfg:
            return
        try:
            await self._mqtt.publish(f"luma/nodes/{node_id}/config/set", cfg, retain=True)
        except LumaError:
            log.info("config_publish_deferred", node_id=node_id)

    def peers_of(self, gateway_id: str) -> list[str]:
        out = []
        for nid, cfg in self._desired.items():
            up = cfg.get("uplink") or {}
            if up.get("type") == "lora" and up.get("gateway") == gateway_id:
                out.append(nid)
        return sorted(out)

    def peers_payload(self, gateway_id: str) -> dict[str, Any]:
        peers = []
        for nid in self.peers_of(gateway_id):
            node = self._nodes[nid]
            if node.lora_addr is None or node.lora_key_enc is None:
                continue
            key = self._keys.box.decrypt(node.lora_key_enc, aad=nid.encode())
            peers.append({"id": nid, "addr": node.lora_addr, "key": base64.b64encode(key).decode()})
        network = self._lora_network(self._desired.get(gateway_id) or {})
        return {"network": network, "peers": peers}

    async def _update_gateway(self, gateway_id: str) -> None:
        gw = self._nodes.get(gateway_id)
        if gw is None:
            return
        wanted = set(self.peers_of(gateway_id))
        try:
            if self._dynsec.enabled and self._mqtt.connected:
                roles = await self._dynsec.client_roles(gw.mqtt_username)
                current = {r[len("node-") :] for r in roles if r.startswith("node-") and r != f"node-{gateway_id}"}
                await self._dynsec.set_peers(gw.mqtt_username, current, wanted)
            await self._mqtt.publish(f"luma/gateways/{gateway_id}/peers", self.peers_payload(gateway_id), retain=True)
        except LumaError as exc:
            log.warning("gateway_update_deferred", gateway=gateway_id, error=exc.code)

    async def _republish_all(self) -> None:
        for node_id in list(self._nodes):
            await self._publish_config(node_id)
        for node_id, cfg in list(self._desired.items()):
            if is_gateway(cfg):
                await self._update_gateway(node_id)

    async def _sync_device(self, node_id: str) -> None:
        """Il nodo diventa un dispositivo con le capacità dei moduli attivi."""
        node = self._nodes[node_id]
        cfg = self._desired.get(node_id) or {}
        caps = [m for m in enabled_sensors(cfg) if m in SENSOR_METRICS]
        if camera_enabled(cfg):
            caps += ["motion", "camera"]
        existing = self._registry.find(node_id)
        if not caps:
            if existing is not None:
                await self._registry.remove(node_id)
            return
        kind = "sensor" if any(c in SENSOR_METRICS for c in caps) else "camera"
        await self._registry.upsert(
            node_id,
            name=node.name,
            kind=kind,
            source={"type": "node", "node_id": node_id},
            capabilities=caps,
        )
        self._registry.set_online(node_id, node.online)
        if camera_enabled(cfg):
            self._registry.update_state(node_id, {"record_motion": cfg["modules"]["camera"].get("record_motion", True)})

    async def delete(self, node_id: str) -> None:
        async with self._lock:
            node = self.get(node_id)
            if self.peers_of(node_id):
                raise LumaError(
                    "conflict",
                    "Il nodo fa da ponte per altri nodi: spostali prima",
                    details={"peers": self.peers_of(node_id)},
                )
            gw = self.uplink(node_id).get("gateway")
            try:
                await self._dynsec.delete_node(node_id, node.mqtt_username)
            except LumaError as exc:
                if exc.code != "mqtt_unavailable":
                    raise
                log.warning("node_delete_dynsec_skipped", node_id=node_id)
            for leaf in ("config/set", "state", "config/applied"):
                try:
                    await self._mqtt.publish(f"luma/nodes/{node_id}/{leaf}", None, retain=True)
                except LumaError:
                    pass
            if is_gateway(self._desired.get(node_id) or {}):
                try:
                    await self._mqtt.publish(f"luma/gateways/{node_id}/peers", None, retain=True)
                except LumaError:
                    pass
            async with self._sessions() as s:
                row = await s.get(Node, node_id)
                if row is not None:
                    await s.delete(row)
                await s.execute(delete(NodeConfigRevision).where(NodeConfigRevision.node_id == node_id))
                await s.commit()
            self._nodes.pop(node_id, None)
            self._desired.pop(node_id, None)
            self._rev_status.pop(node_id, None)
            await self.seen.forget(node_id)
            self._dirty.discard(node_id)
            if self._registry.find(node_id):
                await self._registry.remove(node_id)
            self._state.remove(f"nodes/{node_id}")
            if gw:
                await self._update_gateway(gw)

    # --- comandi -----------------------------------------------------------

    async def command(
        self, principal: Principal | None, node_id: str, name: str, args: dict[str, Any], idempotency_key: str | None
    ) -> CommandView:
        self.get(node_id)
        uplink = self.uplink(node_id).get("type", "mqtt")
        check_command(name, args, uplink)
        timeout = (
            self._settings.node_lora_command_timeout_s if uplink == "lora" else self._settings.node_command_timeout_s
        )

        async def dispatch(command_id: str, expires_at: datetime) -> str:
            await self._mqtt.publish(
                f"luma/nodes/{node_id}/cmd",
                {"id": command_id, "name": name, "args": args, "expires_ts": expires_at.timestamp()},
                qos=1,
            )
            return SENT

        return await self._commands.submit(
            principal,
            target_type="node",
            target_id=node_id,
            name=name,
            value=args,
            timeout_s=timeout,
            dispatch=dispatch,
            idempotency_key=idempotency_key,
        )

    # --- telecamera --------------------------------------------------------

    def _api_token(self, node: Node) -> str:
        """Token del nodo per video e clip: si ricava dalla chiave dell'hub e vale finché il nodo esiste."""
        return self._keys.hash_token(f"node:{node.id}:{node.created_at.timestamp()}")

    def radio_credentials(self, node_id: str) -> dict[str, Any]:
        """Indirizzo e chiave radio, per un nodo abbinato via WiFi che passa a LoRa."""
        node = self.get(node_id)
        if node.lora_addr is None or node.lora_key_enc is None:
            raise LumaError("node_not_found", "Questo nodo non usa la radio")
        gateway = (self._desired[node_id].get("uplink") or {}).get("gateway") or ""
        key = self._keys.box.decrypt(node.lora_key_enc, aad=node_id.encode())
        return {
            "network": self._lora_network(self._desired.get(gateway) or self._desired[node_id]),
            "addr": node.lora_addr,
            "key_b64": base64.b64encode(key).decode(),
        }

    def check_api_token(self, node_id: str, token: str) -> bool:
        node = self._nodes.get(node_id)
        return node is not None and hmac.compare_digest(self._api_token(node).encode(), token.encode())

    async def record(self, principal: Principal, device_id: str | None, seconds: int) -> CommandView:
        """Registra una clip con la telecamera indicata, oppure con la prima."""
        if device_id is None:
            device_id = next((n for n, cfg in self._desired.items() if camera_enabled(cfg)), None)
            if device_id is None:
                raise LumaError("camera_unavailable", "Nessuna telecamera collegata")
        return await self.command(principal, device_id, "camera_record", {"seconds": seconds}, None)

    async def execute(
        self, device: DeviceRecord, capability: str, value: Any, command_id: str, expires_at: datetime
    ) -> str:
        """Comando al dispositivo del nodo. Solo la telecamera ne ha: la registrazione dei movimenti."""
        record = value.get("record_motion")
        if set(value) != {"record_motion"} or not isinstance(record, bool):
            raise LumaError("invalid_value", details={"capability": capability, "reason": "atteso record_motion"})
        config = copy.deepcopy(self.desired(device.id))
        config.pop("rev")
        config["modules"]["camera"]["record_motion"] = record
        await self.set_config(device.id, NodeConfigBody(**config), None)
        return CONFIRMED

    # --- notizie dai nodi (messages.py) ------------------------------------

    def changed(self, node: Node) -> None:
        """Lo stato del nodo è cambiato: si mostra subito e si salva al prossimo giro."""
        self._dirty.add(node.id)
        self._publish(node.id)

    def heard(self, node: Node) -> None:
        """Il nodo si è fatto sentire."""
        node.last_seen = utcnow()
        if not node.online:
            self.set_online(node, True)
        self.changed(node)

    def set_online(self, node: Node, online: bool) -> None:
        node.online = online
        self._dirty.add(node.id)
        self._registry.set_online(node.id, online)
        self._state.set(f"nodes/{node.id}/online", online)
        self._bus.publish("node_online" if online else "node_offline", {"node_id": node.id})

    async def config_applied(self, node: Node, rev: int) -> None:
        """Il nodo usa la revisione indicata: quelle precedenti ancora in attesa sono superate."""
        revisions = update(NodeConfigRevision).where(NodeConfigRevision.node_id == node.id)
        async with self._sessions() as s:
            await s.execute(
                revisions.where(NodeConfigRevision.rev == rev, NodeConfigRevision.status != "applied").values(
                    status="applied", applied_at=utcnow(), error=None
                )
            )
            await s.execute(
                revisions.where(NodeConfigRevision.rev < rev, NodeConfigRevision.status == "pending").values(
                    status="superseded"
                )
            )
            await s.commit()
        if rev == node.desired_rev:
            self._rev_status[node.id] = (rev, "applied", None)

    async def config_failed(self, node: Node, rev: int | None, error: str) -> None:
        """Il nodo ha rifiutato la revisione indicata e tiene quella di prima."""
        async with self._sessions() as s:
            await s.execute(
                update(NodeConfigRevision)
                .where(NodeConfigRevision.node_id == node.id, NodeConfigRevision.rev == rev)
                .values(status="failed", error=error)
            )
            await s.commit()
        if rev == node.desired_rev:
            self._rev_status[node.id] = (rev, "failed", error)
        self._state.event("node_config_failed", {"node_id": node.id, "rev": rev, "error": error})
