"""Nodi: abbinamento, configurazione a revisioni, telemetria, stato, comandi.

Topic e contenuti come contracts/mqtt.md. Il backend non decodifica LoRa: i
nodi LoRa arrivano già tradotti dal ponte sugli stessi topic dei nodi WiFi.
"""

from __future__ import annotations

import asyncio
import base64
import copy
import hashlib
import hmac
import secrets
import time
from collections import deque
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from luma.config import Settings
from luma.core.commands import CONFIRMED, FAILED, SENT, CommandService, CommandView
from luma.core.events import EventBus
from luma.core.permissions import Principal
from luma.core.state import StateStore
from luma.devices.capabilities import SENSOR_METRICS
from luma.devices.registry import DeviceRecord, DeviceRegistry, iso
from luma.errors import LumaError
from luma.history.service import HistoryService
from luma.mqtt import Incoming, MqttManager
from luma.nodes.config import NodeConfig, NodeConfigBody, camera_enabled, dump_config, enabled_sensors, is_gateway
from luma.nodes.dynsec import DynSec
from luma.storage.crypto import KeyRing
from luma.storage.db import utcnow
from luma.storage.models import EnrollmentClaim, Node, NodeConfigRevision, SeenSeq

log = structlog.get_logger(__name__)

COMMANDS: dict[str, dict[str, Any]] = {
    "eink_page": {"page": ("normal", "debug", "pairing", "error")},
    "eink_refresh": {},
    "reboot": {},
    "wifi_window": {"minutes": (1, 60)},
    "read_now": {},
    "camera_record": {"seconds": (5, 60)},
}

MAX_PENDING_CLAIMS = 20
MAX_CODE_ATTEMPTS = 5
SEEN_WINDOW = 4096
SEEN_KEEP_DAYS = 7
POLL_AFTER_S = 3


def _now_ts() -> float:
    return time.time()


def _ts_to_dt(ts: Any) -> datetime:
    try:
        return datetime.fromtimestamp(float(ts), UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        return utcnow()


class _Seen:
    """Ultimi `seq` visti per un nodo."""

    __slots__ = ("order", "values")

    def __init__(self) -> None:
        self.order: deque[int] = deque()
        self.values: set[int] = set()

    def add(self, seq: int) -> bool:
        if seq in self.values:
            return False
        self.values.add(seq)
        self.order.append(seq)
        while len(self.order) > SEEN_WINDOW:
            self.values.discard(self.order.popleft())
        return True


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
        history: HistoryService,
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
        self._history = history
        self._nodes: dict[str, Node] = {}
        self._desired: dict[str, dict[str, Any]] = {}
        self._rev_status: dict[str, tuple[int, str, str | None]] = {}  # ultima revisione: (rev, stato, errore)
        self._seen: dict[str, _Seen] = {}
        self._seen_pending: list[tuple[str, int, datetime]] = []
        self._dirty: set[str] = set()
        self._metric_ts: dict[tuple[str, str], float] = {}
        self._motion_tasks: dict[str, asyncio.Task[None]] = {}
        registry.register_driver("node", self)
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self.duplicates = 0
        mqtt.route("luma/nodes/+/state", self._on_state)
        mqtt.route("luma/nodes/+/telemetry", self._on_telemetry)
        mqtt.route("luma/nodes/+/event", self._on_event)
        mqtt.route("luma/nodes/+/config/applied", self._on_applied)
        mqtt.route("luma/nodes/+/cmd/result", self._on_cmd_result)
        mqtt.route("luma/gateways/+/stats", self._on_gateway_stats)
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
            cutoff = utcnow() - timedelta(days=SEEN_KEEP_DAYS)
            seen = (
                await s.execute(select(SeenSeq.node_id, SeenSeq.seq).where(SeenSeq.ts >= cutoff).order_by(SeenSeq.ts))
            ).all()
        for node in nodes:
            node.online = False
            self._nodes[node.id] = node
        for rev in revs:
            node = self._nodes.get(rev.node_id)
            if node is None:
                continue
            if rev.rev == node.desired_rev:
                self._desired[node.id] = {**rev.config, "rev": rev.rev}
            self._rev_status[node.id] = (rev.rev, rev.status, rev.error)
        for node_id, seq in seen:
            self._seen.setdefault(node_id, _Seen()).add(seq)
        for node in self._nodes.values():
            await self._sync_device(node.id)
            self._publish(node.id)
        await self._publish_claims()

    def start(self) -> None:
        self._task = asyncio.create_task(self._maintenance_loop(), name="nodes-maintenance")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        for t in self._motion_tasks.values():
            t.cancel()
        await self.flush()

    async def _maintenance_loop(self) -> None:
        while True:
            await asyncio.sleep(5)
            try:
                await self.flush()
                self._check_stale()
                await self._expire_claims()
            except Exception:
                log.exception("nodes_maintenance_failed")

    async def flush(self) -> None:
        dirty, self._dirty = self._dirty, set()
        seen, self._seen_pending = self._seen_pending, []
        if not dirty and not seen:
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
            if seen:
                stmt = (
                    pg_insert(SeenSeq)
                    .values([{"node_id": n, "seq": q, "ts": t} for n, q, t in seen])
                    .on_conflict_do_nothing()
                )
                await s.execute(stmt)
            await s.commit()

    async def prune_seen(self) -> int:
        cutoff = utcnow() - timedelta(days=SEEN_KEEP_DAYS)
        async with self._sessions() as s:
            res = await s.execute(delete(SeenSeq).where(SeenSeq.ts < cutoff))
            await s.commit()
        return res.rowcount or 0

    def _check_stale(self) -> None:
        limit = utcnow() - timedelta(seconds=self._settings.node_stale_s)
        for node in self._nodes.values():
            if node.online and node.last_seen and node.last_seen < limit:
                log.info("node_stale", node_id=node.id)
                self._set_online(node, False)

    # --- lettura -----------------------------------------------------------

    def get(self, node_id: str) -> Node:
        node = self._nodes.get(node_id)
        if node is None:
            raise LumaError("node_not_found", details={"node_id": node_id})
        return node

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

    def _code_hash(self, claim_id: str, code: str) -> str:
        return self._keys.hash_token(f"enroll:{claim_id}:{code}")

    async def enroll(
        self, code: str, hardware: str, version: str, mac_hint: str | None, source_ip: str
    ) -> EnrollmentClaim:
        if not (len(code) == 6 and code.isdigit()):
            raise LumaError("validation_error", "Il codice deve avere 6 cifre", details={"field": "code"})
        now = utcnow()
        async with self._sessions() as s:
            pending = (
                (
                    await s.execute(
                        select(EnrollmentClaim).where(
                            EnrollmentClaim.status == "pending", EnrollmentClaim.expires_at > now
                        )
                    )
                )
                .scalars()
                .all()
            )
            if len(pending) >= MAX_PENDING_CLAIMS:
                raise LumaError(
                    "rate_limited",
                    "Troppe richieste di abbinamento in attesa",
                    details={"retry_after_s": 60},
                    headers={"Retry-After": "60"},
                )
            claim = EnrollmentClaim(
                id=secrets.token_urlsafe(18),
                code_hash="",
                hardware=hardware[:64],
                version=version[:32],
                mac_hint=(mac_hint or None) and mac_hint[:32],
                source_ip=source_ip[:64],
                status="pending",
                created_at=now,
                expires_at=now + timedelta(seconds=self._settings.enroll_ttl_s),
            )
            claim.code_hash = self._code_hash(claim.id, code)
            s.add(claim)
            await s.commit()
        log.info("node_enroll_request", claim_id=claim.id, hardware=claim.hardware)
        await self._publish_claims()
        self._state.event("node_enrollment", {"claim_id": claim.id, "hardware": claim.hardware})
        return claim

    async def claim_status(self, claim_id: str) -> dict[str, Any]:
        now = utcnow()
        async with self._sessions() as s:
            claim = await s.get(EnrollmentClaim, claim_id)
            if claim is None or claim.expires_at <= now or claim.status == "expired":
                raise LumaError("enrollment_not_found")
            if claim.status == "pending":
                return {"status": "pending"}
            if claim.status == "rejected":
                return {"status": "rejected"}
            creds = self._keys.box.decrypt_json(claim.credentials_enc or b"", aad=claim.id.encode())
            if claim.delivered_at is None:
                claim.delivered_at = now
                await s.commit()
        return {"status": "approved", "credentials": creds}

    async def list_claims(self) -> list[EnrollmentClaim]:
        async with self._sessions() as s:
            return list(
                (
                    await s.execute(
                        select(EnrollmentClaim)
                        .where(EnrollmentClaim.status == "pending", EnrollmentClaim.expires_at > utcnow())
                        .order_by(EnrollmentClaim.created_at)
                    )
                )
                .scalars()
                .all()
            )

    async def _publish_claims(self) -> None:
        claims = await self.list_claims()
        self._state.set(
            "system/enrollments",
            [
                {
                    "claim_id": c.id,
                    "hardware": c.hardware,
                    "version": c.version,
                    "mac_hint": c.mac_hint,
                    "created_at": iso(c.created_at),
                    "expires_at": iso(c.expires_at),
                }
                for c in claims
            ],
        )

    async def _expire_claims(self) -> None:
        now = utcnow()
        async with self._sessions() as s:
            rows = (
                (
                    await s.execute(
                        select(EnrollmentClaim).where(
                            EnrollmentClaim.expires_at <= now,
                            EnrollmentClaim.status.in_(("pending", "approved", "rejected")),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if not rows:
                return
            for row in rows:
                row.status = "expired"
                row.credentials_enc = None
            await s.commit()
        await self._publish_claims()

    async def reject(self, claim_id: str) -> None:
        async with self._sessions() as s:
            claim = await s.get(EnrollmentClaim, claim_id)
            if claim is None or claim.expires_at <= utcnow():
                raise LumaError("enrollment_not_found")
            if claim.status != "pending":
                raise LumaError("enrollment_not_pending")
            claim.status = "rejected"
            claim.decided_at = utcnow()
            await s.commit()
        await self._publish_claims()

    async def approve(self, claim_id: str, code: str, body: NodeConfigBody, principal: Principal | None) -> Node:
        async with self._lock:
            return await self._approve(claim_id, code, body, principal)

    async def _approve(self, claim_id: str, code: str, body: NodeConfigBody, principal: Principal | None) -> Node:
        now = utcnow()
        async with self._sessions() as s:
            claim = await s.get(EnrollmentClaim, claim_id)
            if claim is None or claim.expires_at <= now:
                raise LumaError("enrollment_not_found")
            if claim.status != "pending":
                raise LumaError("enrollment_not_pending")
            if not hmac.compare_digest(claim.code_hash, self._code_hash(claim.id, code.strip())):
                claim.failed_attempts += 1
                left = MAX_CODE_ATTEMPTS - claim.failed_attempts
                if left <= 0:
                    claim.status = "rejected"
                    claim.decided_at = now
                await s.commit()
                if left <= 0:
                    await self._publish_claims()
                raise LumaError("enrollment_code_mismatch", details={"attempts_left": max(left, 0)})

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
            created_at=now,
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
            claim = await s.get(EnrollmentClaim, claim_id)
            assert claim is not None
            claim.status = "approved"
            claim.node_id = node_id
            claim.decided_at = now
            claim.expires_at = now + timedelta(seconds=self._settings.enroll_ttl_s)
            claim.credentials_enc = self._keys.box.encrypt_json(credentials, aad=claim.id.encode())
            await s.commit()
        self._nodes[node_id] = node
        self._desired[node_id] = config_json
        self._rev_status[node_id] = (1, "pending", None)
        await self._sync_device(node_id)
        self._publish(node_id)
        await self._publish_claims()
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
            if (
                is_gateway(old)
                and not body.modules.lora_gateway
                or (is_gateway(old) and body.modules.lora_gateway and not body.modules.lora_gateway.enabled)
            ):
                if self.peers_of(node_id):
                    raise LumaError(
                        "node_config_invalid",
                        "Il nodo fa da ponte per altri nodi: spostali prima",
                        details={"peers": self.peers_of(node_id)},
                    )
            rev = node.desired_rev + 1
            config_json = dump_config(NodeConfig(rev=rev, **body.model_dump(exclude_none=True)))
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
            node.name = body.name
            self._desired[node_id] = config_json
            self._rev_status[node_id] = (rev, "pending", None)
            if is_gateway(old) != is_gateway(config_json):
                await self._dynsec.set_gateway(node_id, node.mqtt_username, is_gateway(config_json))
            await self._sync_device(node_id)
            self._publish(node_id)
            await self._publish_config(node_id)
            old_gw = (old.get("uplink") or {}).get("gateway")
            new_gw = body.uplink.gateway if body.uplink.type == "lora" else None
            for gw in {old_gw, new_gw} - {None}:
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
                await s.execute(delete(SeenSeq).where(SeenSeq.node_id == node_id))
                await s.commit()
            self._nodes.pop(node_id, None)
            self._desired.pop(node_id, None)
            self._rev_status.pop(node_id, None)
            self._seen.pop(node_id, None)
            self._dirty.discard(node_id)
            if self._registry.find(node_id):
                await self._registry.remove(node_id)
            self._state.remove(f"nodes/{node_id}")
            if gw:
                await self._update_gateway(gw)

    # --- comandi -----------------------------------------------------------

    @staticmethod
    def validate_command(name: str, args: dict[str, Any], uplink: str) -> dict[str, Any]:
        spec = COMMANDS.get(name)
        if spec is None:
            raise LumaError("node_command_unknown", details={"name": name, "allowed": sorted(COMMANDS)})
        extra = set(args) - set(spec)
        if extra:
            raise LumaError("invalid_value", details={"reason": "argomenti non previsti", "fields": sorted(extra)})
        out: dict[str, Any] = {}
        for key, rule in spec.items():
            if key not in args:
                raise LumaError("invalid_value", details={"reason": "argomento mancante", "field": key})
            value = args[key]
            if isinstance(rule, tuple) and rule and isinstance(rule[0], str):
                if value not in rule:
                    raise LumaError("invalid_value", details={"field": key, "allowed": list(rule)})
            elif isinstance(rule, tuple):
                lo, hi = rule
                if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
                    raise LumaError("invalid_value", details={"field": key, "minimum": lo, "maximum": hi})
            out[key] = value
        if name == "wifi_window" and uplink != "lora":
            raise LumaError("invalid_value", "Il comando vale solo per i nodi LoRa", details={"name": name})
        return out

    async def command(
        self, principal: Principal | None, node_id: str, name: str, args: dict[str, Any], idempotency_key: str | None
    ) -> CommandView:
        self.get(node_id)
        uplink = self.uplink(node_id).get("type", "mqtt")
        args = self.validate_command(name, args or {}, uplink)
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

    # --- messaggi dai nodi -------------------------------------------------

    def _node_from_topic(self, topic: str, index: int = 2) -> str | None:
        parts = topic.split("/")
        return parts[index] if len(parts) > index else None

    def _known(self, topic: str) -> Node | None:
        """Il nodo abbinato a cui si riferisce il topic. I messaggi degli altri si scartano."""
        return self._nodes.get(self._node_from_topic(topic) or "")

    def _mark_seen(self, node: Node, ts: datetime | None = None) -> None:
        node.last_seen = utcnow()
        if not node.online:
            self._set_online(node, True)
        self._dirty.add(node.id)

    def _set_online(self, node: Node, online: bool) -> None:
        node.online = online
        self._dirty.add(node.id)
        self._registry.set_online(node.id, online)
        self._state.set(f"nodes/{node.id}/online", online)
        self._bus.publish("node_online" if online else "node_offline", {"node_id": node.id})

    def _dedup(self, node: Node, seq: Any) -> bool:
        """True se il messaggio è nuovo."""
        if isinstance(seq, bool) or not isinstance(seq, int) or seq < 0:
            return True  # senza seq non si può deduplicare
        if not self._seen.setdefault(node.id, _Seen()).add(seq):
            self.duplicates += 1
            return False
        self._seen_pending.append((node.id, seq, utcnow()))
        if node.last_seq is None or seq > node.last_seq:
            node.last_seq = seq
        return True

    async def _on_state(self, msg: Incoming) -> None:
        node = self._known(msg.topic)
        if node is None or not msg.payload:
            return
        try:
            data = msg.json()
        except ValueError:
            return
        if not isinstance(data, dict):
            return
        online = bool(data.get("online"))
        st = dict(node.last_state or {})
        if online:
            for key in ("version", "rev", "uplink", "ip", "uptime_s", "rssi", "snr", "last_error", "modules", "ts"):
                if key in data:
                    st[key] = data[key]
            if "via" in data:
                st["via"] = data["via"]
            node.last_state = st
            if isinstance(data.get("version"), str):
                node.version = data["version"][:32]
            node.last_seen = utcnow()
            if isinstance(data.get("rev"), int) and node.applied_rev is None:
                node.applied_rev = data["rev"]
        if node.online != online:
            self._set_online(node, online)
        self._dirty.add(node.id)
        self._publish(node.id)

    async def _on_telemetry(self, msg: Incoming) -> None:
        node = self._known(msg.topic)
        if node is None:
            return
        try:
            data = msg.json()
        except ValueError:
            return
        if not isinstance(data, dict) or not isinstance(data.get("values"), dict):
            return
        if not self._dedup(node, data.get("seq")):
            return
        ts = float(data["ts"]) if isinstance(data.get("ts"), (int, float)) else _now_ts()
        self._mark_seen(node)
        if isinstance(data.get("via"), dict):
            node.last_state = {**(node.last_state or {}), "via": data["via"]}
        values = {k: v for k, v in data["values"].items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
        for metric, value in values.items():
            self._history.record(node.id, metric, ts, value)
        await self._apply_values(node, values, ts)
        self._bus.publish("telemetry", {"node_id": node.id, "ts": ts, "values": values})
        self._publish(node.id)

    async def _apply_values(self, node: Node, values: dict[str, Any], ts: float) -> None:
        if self._registry.find(node.id) is None:
            return
        fresh = {}
        for key, value in values.items():
            last = self._metric_ts.get((node.id, key), 0.0)
            if ts >= last:
                self._metric_ts[(node.id, key)] = ts
                fresh[key] = value
        if fresh:
            self._registry.update_state(node.id, fresh, ts=_ts_to_dt(ts))
        self._registry.set_online(node.id, True)

    async def _on_event(self, msg: Incoming) -> None:
        node = self._known(msg.topic)
        if node is None:
            return
        try:
            data = msg.json()
        except ValueError:
            return
        if not isinstance(data, dict):
            return
        if not self._dedup(node, data.get("seq")):
            return
        self._mark_seen(node)
        etype = str(data.get("type", ""))
        payload = data.get("data") if isinstance(data.get("data"), dict) else {}
        ts = float(data["ts"]) if isinstance(data.get("ts"), (int, float)) else _now_ts()
        if etype == "motion" and self._registry.find(node.id):
            at = _ts_to_dt(ts)
            self._registry.update_state(node.id, {"motion": True, "last_motion_at": iso(at)}, ts=at)
            self._schedule_motion_clear(node.id)
        elif etype == "sensor_error":
            node.last_state = {**(node.last_state or {}), "last_error": payload.get("error") or payload}
        event = {"node_id": node.id, "type": etype, "data": payload, "ts": datetime.fromtimestamp(ts, UTC).isoformat()}
        self._state.event("node_event", event)
        self._bus.publish("node_event", event)
        self._publish(node.id)

    def _schedule_motion_clear(self, device_id: str) -> None:
        old = self._motion_tasks.pop(device_id, None)
        if old:
            old.cancel()

        async def _clear() -> None:
            await asyncio.sleep(self._settings.motion_clear_s)
            self._registry.update_state(device_id, {"motion": False})

        self._motion_tasks[device_id] = asyncio.create_task(_clear())

    async def _on_applied(self, msg: Incoming) -> None:
        node = self._nodes.get(self._node_from_topic(msg.topic) or "")
        if node is None or not msg.payload:
            return
        try:
            data = msg.json()
        except ValueError:
            return
        if not isinstance(data, dict) or not isinstance(data.get("rev"), int):
            return
        rev = data["rev"]
        ok = bool(data.get("ok"))
        now = utcnow()
        async with self._sessions() as s:
            if ok:
                row = (
                    await s.execute(
                        select(NodeConfigRevision).where(
                            NodeConfigRevision.node_id == node.id, NodeConfigRevision.rev == rev
                        )
                    )
                ).scalar_one_or_none()
                if row is not None and row.status != "applied":
                    row.status = "applied"
                    row.applied_at = now
                    row.error = None
                older = (
                    (
                        await s.execute(
                            select(NodeConfigRevision).where(
                                NodeConfigRevision.node_id == node.id,
                                NodeConfigRevision.rev < rev,
                                NodeConfigRevision.status == "pending",
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                for o in older:
                    o.status = "superseded"
                if rev == node.desired_rev:
                    self._rev_status[node.id] = (rev, "applied", None)
            else:
                failed = data.get("failed_rev")
                error = str(data.get("error") or "errore sconosciuto")[:500]
                if isinstance(failed, int):
                    row = (
                        await s.execute(
                            select(NodeConfigRevision).where(
                                NodeConfigRevision.node_id == node.id, NodeConfigRevision.rev == failed
                            )
                        )
                    ).scalar_one_or_none()
                    if row is not None:
                        row.status = "failed"
                        row.error = error
                    if failed == node.desired_rev:
                        self._rev_status[node.id] = (failed, "failed", error)
                self._state.event("node_config_failed", {"node_id": node.id, "rev": failed, "error": error})
            await s.commit()
        node.applied_rev = rev
        self._dirty.add(node.id)
        self._publish(node.id)

    async def _on_cmd_result(self, msg: Incoming) -> None:
        node_id = self._node_from_topic(msg.topic)
        try:
            data = msg.json()
        except ValueError:
            return
        if not isinstance(data, dict) or not isinstance(data.get("id"), str):
            return
        row = await self._commands.get_row(data["id"])
        if row is None or row.target_type != "node" or row.target_id != node_id:
            return
        status = data.get("status")
        detail = data.get("detail")
        if status == "done":
            await self._commands.resolve(row.id, CONFIRMED, detail if isinstance(detail, str) else None)
        elif status in ("failed", "rejected"):
            text = detail if isinstance(detail, str) else ("rifiutato dal nodo" if status == "rejected" else "fallito")
            await self._commands.resolve(row.id, FAILED, text, code=f"node_{status}")
        node = self._nodes.get(node_id or "")
        if node is not None:
            self._mark_seen(node)

    async def _on_gateway_stats(self, msg: Incoming) -> None:
        gw_id = self._node_from_topic(msg.topic)
        node = self._nodes.get(gw_id or "")
        if node is None:
            return
        try:
            data = msg.json()
        except ValueError:
            return
        if not isinstance(data, dict):
            return
        node.gateway_stats = {
            k: data[k] for k in ("ts", "airtime_s_last_hour", "rx", "tx", "crc_errors", "replays") if k in data
        }
        self._mark_seen(node)
        self._publish(node.id)


def code_fingerprint(code: str) -> str:  # pragma: no cover - utilità per i registri
    return hashlib.sha256(code.encode()).hexdigest()[:8]
