"""Ponte LoRa: riceve i nodi LoRa e li ripubblica su MQTT a loro nome (contracts/mqtt.md).

- L'elenco dei nodi da servire arriva retained su ``luma/gateways/<id>/peers``.
- Ogni lettura si pubblica una volta sola: il ponte ricorda i ``seq`` già
  visti per ogni peer (anche dopo un riavvio) e conferma al nodo con la
  finestra dei ``seq`` ricevuti.
- Si conferma al nodo solo ciò che il broker ha accettato: se il broker non
  risponde il nodo tiene i dati e li rimanda.
- La configurazione di un peer scende come differenza rispetto all'ultima
  revisione confermata; i comandi diventano pacchetti con un identificativo
  breve. Entrambi si ritrasmettono finché non arriva la conferma.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import copy
import logging
import random
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from luma_proto import topics
from luma_proto.compact import CompactError
from luma_proto.config import NodeConfig
from luma_proto.config_diff import diff, encode_config_payload
from luma_proto.counter import PersistentCounter
from luma_proto.packet import ADDR_GATEWAY, MAX_PAYLOAD, PacketType
from luma_proto.payloads import (
    AckStatus,
    Command,
    CommandCode,
    PayloadError,
    RxWindow,
    decode_event,
    decode_presence,
    decode_telemetry,
    encode_command,
)
from luma_proto.replay import ReplayGuard
from luma_proto.schema import iter_errors

from ..drivers.radio import RadioError, RadioParams
from ..lora_link import LoraLink, Received
from ..storage import read_json, write_json
from ..uplink.mqtt_client import Message, NotConnected
from . import Module, ModuleError

if TYPE_CHECKING:  # pragma: no cover
    from ..runtime import NodeRuntime

log = logging.getLogger(__name__)

SEEN_KEEP = 4096  # seq ricordati per peer
RESULT_FROM_STATUS = {
    AckStatus.OK: "done",
    AckStatus.DUPLICATE: "done",
    AckStatus.FAILED: "failed",
    AckStatus.REJECTED: "rejected",
    AckStatus.UNSUPPORTED: "rejected",
    AckStatus.BASE_MISMATCH: "failed",
}


@dataclass
class PendingCommand:
    id: str
    code: CommandCode
    args: dict[str, Any]
    expires_ts: float | None
    short_id: int
    attempts: int = 0


@dataclass
class Peer:
    id: str
    addr: int
    key: bytes
    confirmed: dict[str, Any] | None = None
    prev_confirmed: dict[str, Any] | None = None
    failed_rev: int | None = None
    desired: dict[str, Any] | None = None
    seen: set[int] = field(default_factory=set)
    max_seq: int = -1
    last_heard: float | None = None
    offline_sent: bool = False
    commands: list[PendingCommand] = field(default_factory=list)
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None
    config_attempts: int = 0
    values: dict[str, Any] = field(default_factory=dict)  # ultima lettura, per l'e-ink
    rssi: int | None = None
    added: float = field(default_factory=time.monotonic)

    def is_seen(self, seq: int) -> bool:
        return seq in self.seen or seq <= self.max_seq - SEEN_KEEP

    def mark_seen(self, seq: int) -> None:
        self.seen.add(seq)
        if seq > self.max_seq:
            self.max_seq = seq
            floor = seq - SEEN_KEEP
            if len(self.seen) > SEEN_KEEP + 256:
                self.seen = {s for s in self.seen if s > floor}

    @property
    def confirmed_rev(self) -> int:
        return int(self.confirmed["rev"]) if self.confirmed else 0

    def to_json(self) -> dict[str, Any]:
        recent = sorted(self.seen)[-1024:]
        return {
            "addr": self.addr,
            "key_fp": base64.b64encode(self.key[:4]).decode(),
            "confirmed": self.confirmed,
            "prev_confirmed": self.prev_confirmed,
            "failed_rev": self.failed_rev,
            "seen": recent,
            "max_seq": self.max_seq,
        }


class LoraGatewayModule(Module):
    name = "lora_gateway"

    def __init__(self, runtime: NodeRuntime):
        super().__init__(runtime)
        self.link: LoraLink | None = None
        self.peers: dict[str, Peer] = {}
        self.by_addr: dict[int, Peer] = {}
        self.network: int | None = None
        self._tasks: list[asyncio.Task] = []
        self._short_id = random.randrange(0x10000)
        self._state_path = runtime.data.gateway
        self._saved = read_json(self._state_path, {}) or {}
        self._peers_path = runtime.data.path("peers.json")
        self._subscribed: set[str] = set()

    # --- avvio e arresto ------------------------------------------------------

    async def start(self, cfg: NodeConfig) -> None:
        uplink = self.rt.uplink
        if cfg.uplink_type != "mqtt" or uplink is None or getattr(uplink, "kind", None) != "mqtt":
            raise ModuleError("il ponte LoRa richiede l'uplink mqtt")
        self.client = uplink.client
        params = RadioParams.from_config(cfg.radio)
        self.network = params.network
        data = self.rt.data
        try:
            radio = self.rt.drivers.radio(f"{self.rt.node_id}-ponte")
        except RadioError as exc:
            raise ModuleError(str(exc)) from exc
        self.link = LoraLink(
            radio,
            addr=ADDR_GATEWAY,
            network=params.network,
            keys=self._key_for,
            counter=PersistentCounter(data.path("gateway-tx.counter"), block=64),
            replay=ReplayGuard(data.path("gateway-replay.json")),
            handler=self._on_packet,
            clock=self.rt.clock,
        )
        try:
            await self.link.start(params)
        except RadioError as exc:
            self.link = None
            raise ModuleError(f"modulo LoRa: {exc}") from exc
        self.running = True
        self.status = "ok"
        self.error = None
        await self._sub(topics.gateway_peers(self.rt.node_id), self._on_peers)
        # senza hub il ponte riparte dall'ultimo elenco ricevuto
        if saved := read_json(self._peers_path):
            await self._set_peers(saved)
        self._tasks = [asyncio.create_task(self._stats_loop()), asyncio.create_task(self._offline_loop())]

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        for peer in self.peers.values():
            if peer.task:
                peer.task.cancel()
        for t in self._tasks + [p.task for p in self.peers.values() if p.task]:
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass
        self._tasks = []
        for pattern in list(self._subscribed):
            await self.client.unsubscribe(pattern)
        self._subscribed.clear()
        self._save()
        self.peers.clear()
        self.by_addr.clear()
        if self.link is not None:
            await self.link.stop()
            self.link = None
        await super().stop()

    async def _sub(self, pattern: str, handler) -> None:
        self._subscribed.add(pattern)
        await self.client.subscribe(pattern, handler)

    async def _unsub(self, pattern: str) -> None:
        self._subscribed.discard(pattern)
        await self.client.unsubscribe(pattern)

    def _key_for(self, addr: int) -> bytes | None:
        peer = self.by_addr.get(addr)
        return peer.key if peer else None

    def _save(self) -> None:
        data = {pid: p.to_json() for pid, p in self.peers.items()}
        # i peer non più serviti restano nel file: se tornano si riprende da lì
        merged = {**self._saved, **data}
        self._saved = merged
        try:
            write_json(self._state_path, merged)
        except OSError as exc:
            log.error("stato del ponte non salvato: %s", exc)

    # --- elenco dei peer --------------------------------------------------------

    async def _on_peers(self, msg: Message) -> None:
        try:
            body = msg.json() or {}
            await self._set_peers(body)
        except (ValueError, AttributeError):
            log.error("elenco dei peer non valido")
            return
        write_json(self._peers_path, body, private=True)  # contiene le chiavi radio

    async def _set_peers(self, body: dict[str, Any]) -> None:
        items = body.get("peers", [])
        network = body.get("network")
        if network is not None and self.network is not None and int(network) != self.network:
            self.set_error(f"rete dei peer {network} diversa da quella radio {self.network}")
        wanted: dict[str, tuple[int, bytes]] = {}
        for item in items:
            try:
                key = base64.b64decode(str(item["key"]), validate=True)
                addr = int(item["addr"])
                pid = str(item["id"])
            except (KeyError, ValueError, TypeError, binascii.Error):
                log.error("peer non valido: %r", item)
                continue
            if len(key) != 16 or not 1 <= addr <= 254:
                log.error("peer %s: chiave o indirizzo non validi", item.get("id"))
                continue
            wanted[pid] = (addr, key)
        for pid in list(self.peers):
            if pid not in wanted:
                await self._remove_peer(pid)
        for pid, (addr, key) in wanted.items():
            current = self.peers.get(pid)
            if current and current.addr == addr and current.key == key:
                continue
            if current:
                await self._remove_peer(pid)
            await self._add_peer(pid, addr, key)
        self._save()

    async def _add_peer(self, pid: str, addr: int, key: bytes) -> None:
        peer = Peer(pid, addr, key)
        saved = self._saved.get(pid)
        fp = base64.b64encode(key[:4]).decode()
        if saved and saved.get("key_fp") == fp and saved.get("addr") == addr:
            peer.confirmed = saved.get("confirmed")
            peer.prev_confirmed = saved.get("prev_confirmed")
            peer.failed_rev = saved.get("failed_rev")
            peer.seen = set(saved.get("seen", []))
            peer.max_seq = int(saved.get("max_seq", -1))
        elif self.link is not None:
            # chiave nuova: il contatore del nodo può ripartire da capo
            self.link.replay.forget(ReplayGuard.key(self.network or 0, addr))
        self.peers[pid] = peer
        self.by_addr[addr] = peer
        await self._sub(topics.config_set(pid), lambda m, p=peer: self._on_config_set(p, m))
        await self._sub(topics.cmd(pid), lambda m, p=peer: self._on_cmd(p, m))
        peer.task = asyncio.create_task(self._downlink(peer))
        log.info("ponte: servo %s (indirizzo %d)", pid, addr)

    async def _remove_peer(self, pid: str) -> None:
        peer = self.peers.pop(pid, None)
        if not peer:
            return
        self.by_addr.pop(peer.addr, None)
        await self._unsub(topics.config_set(pid))
        await self._unsub(topics.cmd(pid))
        if peer.task:
            peer.task.cancel()

    def peer_status(self) -> list[dict[str, Any]]:
        """Ultimi dati di ogni peer. ``online`` è None se si aspetta ancora il primo pacchetto."""
        now = time.monotonic()
        out = []
        for peer in self.peers.values():
            cfg = peer.desired or peer.confirmed or {}
            env = (cfg.get("modules") or {}).get("env_hat") or {}
            interval = env.get("interval_s", 60) if env.get("enabled") else self.rt.timing.presence_interval_s
            limit = max(self.rt.timing.peer_silent_s, 3 * interval) * self.rt.settings.interval_scale
            if now - (peer.last_heard or peer.added) > limit:
                online = False
            else:
                online = None if peer.last_heard is None else True
            out.append(
                {
                    "name": cfg.get("name") or peer.id,
                    "online": online,
                    "rssi": peer.rssi,
                    "values": peer.values,
                }
            )
        return out

    # --- messaggi dall'hub per i peer --------------------------------------------

    async def _on_config_set(self, peer: Peer, msg: Message) -> None:
        if not msg.payload:
            return
        try:
            raw = msg.json()
        except ValueError:
            raw = None
        errors = iter_errors(raw) if raw is not None else ["non è JSON"]
        if errors:
            rev = raw.get("rev") if isinstance(raw, dict) else None
            await self._publish(
                topics.config_applied(peer.id),
                {
                    "rev": peer.confirmed_rev,
                    "ok": False,
                    "failed_rev": rev,
                    "error": "configurazione non valida: " + "; ".join(errors)[:200],
                },
                retain=True,
            )
            return
        peer.desired = raw
        peer.config_attempts = 0
        if raw["rev"] == peer.confirmed_rev:
            await self._publish(topics.config_applied(peer.id), {"rev": raw["rev"], "ok": True}, retain=True)
        peer.wake.set()

    async def _on_cmd(self, peer: Peer, msg: Message) -> None:
        try:
            body = msg.json()
            cmd_id = str(body["id"])
            code = CommandCode.from_name(str(body["name"]))
        except (ValueError, KeyError, TypeError, PayloadError) as exc:
            try:
                cid = str((msg.json() or {}).get("id"))
            except Exception:
                return
            await self._publish(topics.cmd_result(peer.id), {"id": cid, "status": "rejected", "detail": str(exc)[:100]})
            return
        if any(c.id == cmd_id for c in peer.commands):
            return
        self._short_id = (self._short_id + 1) & 0xFFFF
        expires = body.get("expires_ts")
        peer.commands.append(
            PendingCommand(
                cmd_id, code, body.get("args") or {}, float(expires) if expires is not None else None, self._short_id
            )
        )
        peer.wake.set()

    # --- invio verso i peer ---------------------------------------------------------

    def _timeout(self) -> float:
        return max(0.2, self.rt.timing.ack_timeout_s * self.rt.settings.interval_scale)

    async def _downlink(self, peer: Peer) -> None:
        retry = max(0.2, self.rt.timing.downlink_retry_s * self.rt.settings.interval_scale)
        max_attempts = self.rt.timing.downlink_retries
        while True:
            peer.wake.clear()
            busy = False
            try:
                d = peer.desired
                if d and d["rev"] != peer.confirmed_rev and d["rev"] != peer.failed_rev:
                    if peer.config_attempts < max_attempts:
                        busy = True
                        await self._push_config(peer)
                await self._push_commands(peer)
                if any(c.attempts < max_attempts for c in peer.commands):
                    busy = True
            except asyncio.CancelledError:
                raise
            except RadioError as exc:
                self.set_error(f"radio: {exc}")
            except Exception:
                log.exception("invio al peer %s", peer.id)
            # se ci sono ancora cose da mandare si riprova dopo poco; altrimenti si aspetta il
            # prossimo pacchetto del peer, che dimostra che è in ascolto
            try:
                await asyncio.wait_for(peer.wake.wait(), retry if busy else retry * 8)
            except TimeoutError:
                pass

    async def _push_config(self, peer: Peer) -> None:
        assert self.link is not None and peer.desired is not None
        desired = peer.desired
        base = peer.confirmed
        changes = diff(base, desired)
        try:
            payload = encode_config_payload(desired["rev"], peer.confirmed_rev, changes)
            if len(payload) > MAX_PAYLOAD and base is not None:
                payload = encode_config_payload(desired["rev"], 0, diff(None, desired))
        except CompactError as exc:
            await self._config_failed(
                peer, desired["rev"], peer.confirmed_rev, f"configurazione non codificabile: {exc}"
            )
            return
        if len(payload) > MAX_PAYLOAD:
            await self._config_failed(
                peer, desired["rev"], peer.confirmed_rev, "configurazione troppo grande per la radio"
            )
            return
        peer.config_attempts += 1
        res = await self.link.request(PacketType.CONFIG, peer.addr, payload, peer.key, self._timeout())
        if res is None:
            return
        ack, _rx = res
        active, error = ack.parse_config_detail()
        if ack.status in (AckStatus.OK, AckStatus.DUPLICATE) and active == desired["rev"]:
            await self._config_confirmed(peer, desired)
        elif ack.status == AckStatus.BASE_MISMATCH:
            # il ponte non sa quale revisione ha il nodo: si manda la configurazione completa
            peer.prev_confirmed, peer.confirmed = peer.confirmed, None
            peer.config_attempts = 0
            peer.wake.set()
        else:
            await self._config_failed(peer, desired["rev"], active, error or ack.status.name.lower())

    async def _config_confirmed(self, peer: Peer, cfg: dict[str, Any]) -> None:
        if peer.confirmed and peer.confirmed.get("rev") == cfg["rev"]:
            return
        peer.prev_confirmed = peer.confirmed
        peer.confirmed = copy.deepcopy(cfg)
        peer.failed_rev = None
        peer.config_attempts = 0
        self._save()
        await self._publish(topics.config_applied(peer.id), {"rev": cfg["rev"], "ok": True}, retain=True)
        log.info("ponte: %s ha applicato la revisione %s", peer.id, cfg["rev"])

    async def _config_failed(self, peer: Peer, rev: int, active: int, error: str) -> None:
        peer.failed_rev = rev
        self._save()
        await self._publish(
            topics.config_applied(peer.id),
            {"rev": active, "ok": False, "failed_rev": rev, "error": error[:200]},
            retain=True,
        )

    async def _push_commands(self, peer: Peer) -> None:
        assert self.link is not None
        max_attempts = self.rt.timing.downlink_retries
        for cmd in list(peer.commands):
            if cmd.expires_ts is not None and self.rt.clock() > cmd.expires_ts:
                peer.commands.remove(cmd)  # l'hub segna il comando come scaduto
                continue
            if cmd.attempts >= max_attempts:
                continue
            cmd.attempts += 1
            payload = encode_command(Command(cmd.short_id, cmd.code, cmd.args))
            res = await self.link.request(PacketType.COMMAND, peer.addr, payload, peer.key, self._timeout())
            if res is None:
                return  # il peer non risponde: inutile provare gli altri comandi adesso
            ack, _ = res
            result: dict[str, Any] = {"id": cmd.id, "status": RESULT_FROM_STATUS.get(ack.status, "failed")}
            detail = ack.parse_text_detail()
            if detail:
                result["detail"] = detail
            await self._publish(topics.cmd_result(peer.id), result)
            peer.commands.remove(cmd)

    # --- ricezione dai peer -----------------------------------------------------------

    async def _publish(self, topic: str, payload: Any, retain: bool = False) -> bool:
        try:
            await self.client.publish(topic, payload, retain=retain)
            return True
        except NotConnected:
            return False

    def _via(self, rx: Received) -> dict[str, Any]:
        via: dict[str, Any] = {"gateway": self.rt.node_id}
        if rx.rssi is not None:
            via["rssi"] = rx.rssi
        if rx.snr is not None:
            via["snr"] = rx.snr
        return via

    async def _on_packet(self, rx: Received) -> None:
        peer = self.by_addr.get(rx.packet.src)
        if peer is None:
            return
        peer.last_heard = time.monotonic()
        peer.rssi = rx.rssi
        if peer.offline_sent:
            peer.offline_sent = False
        try:
            match rx.packet.type:
                case PacketType.TELEMETRY:
                    await self._on_telemetry(peer, rx)
                case PacketType.EVENT:
                    await self._on_event(peer, rx)
                case PacketType.PRESENCE:
                    await self._on_presence(peer, rx)
        except PayloadError as exc:
            log.warning("pacchetto di %s non decodificabile: %s", peer.id, exc)
            assert self.link is not None
            self.link.stats.crc_errors += 1
            return
        # il peer è in ascolto: è il momento di mandargli quello che aspetta
        peer.config_attempts = 0
        for c in peer.commands:
            c.attempts = 0
        peer.wake.set()

    async def _on_telemetry(self, peer: Peer, rx: Received) -> None:
        assert self.link is not None
        t = decode_telemetry(rx.packet.payload)
        newest_ts = rx.ts - t.age_s
        delivered = True
        peer.values = dict(t.readings[0].values)
        # dalla più vecchia alla più recente
        for i in range(len(t.readings) - 1, -1, -1):
            seq = t.seq_of(i)
            if peer.is_seen(seq):
                continue
            r = t.readings[i]
            body = {"ts": round(newest_ts - r.offset_s, 3), "seq": seq, "values": r.values, "via": self._via(rx)}
            if not await self._publish(topics.telemetry(peer.id), body):
                delivered = False
                break
            peer.mark_seen(seq)
        self._save_soon()
        if t.ack_request and delivered:
            window = RxWindow.from_seen(t.seq, peer.seen)
            await self.link.send_ack(peer.addr, rx.packet.counter, peer.key, AckStatus.OK, window.pack())

    async def _on_event(self, peer: Peer, rx: Received) -> None:
        assert self.link is not None
        e = decode_event(rx.packet.payload)
        status = AckStatus.DUPLICATE
        if not peer.is_seen(e.seq):
            body = {"ts": round(rx.ts - e.age_s, 3), "seq": e.seq, "type": e.type.wire_name, "data": e.data}
            if not await self._publish(topics.event(peer.id), body):
                return  # niente conferma: il nodo rimanderà
            peer.mark_seen(e.seq)
            self._save_soon()
            status = AckStatus.OK
        await self.link.send_ack(peer.addr, rx.packet.counter, peer.key, status)

    async def _on_presence(self, peer: Peer, rx: Received) -> None:
        assert self.link is not None
        p = decode_presence(rx.packet.payload)
        state: dict[str, Any] = {
            "online": True,
            "ts": round(rx.ts, 3),
            "version": p.version,
            "rev": p.rev,
            "uplink": "lora",
            "uptime_s": p.uptime_s,
            "modules": p.modules,
        }
        if rx.rssi is not None:
            state["rssi"] = rx.rssi
        if rx.snr is not None:
            state["snr"] = rx.snr
        if p.last_error:
            state["last_error"] = p.last_error
        state["via"] = self._via(rx)
        if not await self._publish(topics.state(peer.id), state, retain=True):
            return
        peer.mark_seen(p.seq)
        await self._reconcile_rev(peer, p.rev)
        if p.ack_request:
            # Anche se il sensore si ferma prima della decima lettura, il
            # nodo deve sapere quali campioni sono arrivati e quali mancano.
            window = RxWindow.from_seen(p.seq, peer.seen)
            await self.link.send_ack(peer.addr, rx.packet.counter, peer.key, AckStatus.OK, window.pack())

    async def _reconcile_rev(self, peer: Peer, rev: int) -> None:
        """Confronta la revisione dichiarata dal nodo con quella che il ponte crede confermata."""
        if peer.desired and rev == peer.desired["rev"] and rev != peer.confirmed_rev:
            await self._config_confirmed(peer, peer.desired)  # conferma persa, ma il nodo l'ha applicata
        elif peer.confirmed and rev != peer.confirmed_rev:
            if peer.prev_confirmed and rev == peer.prev_confirmed.get("rev"):
                failed = peer.confirmed_rev
                peer.confirmed, peer.prev_confirmed = peer.prev_confirmed, None
                await self._config_failed(
                    peer,
                    failed,
                    rev,
                    f"il nodo non ha confermato la revisione {failed} via radio ed è tornato alla {rev}",
                )
            else:
                peer.confirmed = None  # stato del nodo sconosciuto: la prossima volta configurazione completa
                self._save()
        elif not peer.confirmed and rev and peer.desired is None:
            pass

    def _save_soon(self) -> None:
        # il salvataggio è leggero (qualche KB) ma non serve a ogni lettura
        now = time.monotonic()
        if now - getattr(self, "_last_save", 0.0) > 10:
            self._last_save = now
            self._save()

    # --- statistiche e peer spariti ------------------------------------------------

    async def _stats_loop(self) -> None:
        interval = max(0.2, self.rt.timing.gateway_stats_s * self.rt.settings.interval_scale)
        while True:
            await asyncio.sleep(interval)
            if self.link is None:
                continue
            s = self.link.stats
            await self._publish(
                topics.gateway_stats(self.rt.node_id),
                {
                    "ts": round(self.rt.clock(), 3),
                    "airtime_s_last_hour": round(self.link.airtime_last_hour(), 3),
                    "rx": s.rx,
                    "tx": s.tx,
                    "crc_errors": s.crc_errors,
                    "replays": s.replays,
                },
            )

    async def _offline_loop(self) -> None:
        limit = max(1.0, self.rt.timing.peer_offline_s * self.rt.settings.interval_scale)
        while True:
            await asyncio.sleep(min(30.0, limit / 4))
            now = time.monotonic()
            for peer in list(self.peers.values()):
                if peer.last_heard is not None and not peer.offline_sent and now - peer.last_heard > limit:
                    if await self._publish(
                        topics.state(peer.id), {"online": False, "ts": round(self.rt.clock(), 3)}, retain=True
                    ):
                        peer.offline_sent = True
