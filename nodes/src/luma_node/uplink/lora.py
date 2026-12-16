"""Uplink LoRa di un nodo senza WiFi (nodo 2), verso il ponte (indirizzo 0).

Affidabilità della telemetria:

- ogni lettura resta nella coda in uscita finché il ponte non la conferma;
- la telemetria ordinaria chiede conferma ogni ``ack_every`` pacchetti; la
  conferma contiene la finestra dei ``seq`` ricevuti dal ponte (32), così il
  nodo sa quali letture sono andate perse e le rimanda;
- le letture da recuperare partono insieme, fino a riempire un pacchetto, con
  ``seq`` consecutivi e lo scarto in secondi dalla più recente;
- dopo ``ack_retries`` conferme mancate il nodo considera il ponte assente:
  smette di trasmettere a ogni lettura e manda solo una prova ogni tanto, con
  attesa crescente. Quando il ponte risponde recupera tutto, sempre dentro il
  limite dell'1% (``LoraLink`` aspetta se serve).

Eventi: partono subito e chiedono sempre conferma. ``extreme`` e ``motion``
sono urgenti e passano anche oltre il limite dell'1%.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from typing import TYPE_CHECKING, Any

from luma_proto.compact import CompactError
from luma_proto.config_diff import apply as apply_diff
from luma_proto.config_diff import decode_config_payload
from luma_proto.counter import PersistentCounter
from luma_proto.packet import ADDR_GATEWAY, MAX_PAYLOAD, PacketType
from luma_proto.payloads import (
    Ack,
    AckStatus,
    Event,
    EventType,
    PayloadError,
    Presence,
    Reading,
    RxWindow,
    Telemetry,
    decode_command,
    encode_event,
    encode_presence,
    encode_telemetry,
    max_readings_per_packet,
)
from luma_proto.replay import ReplayGuard

from ..drivers.radio import RadioError, RadioParams
from ..lora_link import LoraLink, Received
from ..outbox import Outbox

if TYPE_CHECKING:  # pragma: no cover
    from ..runtime import NodeRuntime

log = logging.getLogger(__name__)

__all__ = ["LoraUplink"]

URGENT_EVENTS = {"extreme", "motion"}
STATUS_FROM_RESULT = {"done": AckStatus.OK, "failed": AckStatus.FAILED, "rejected": AckStatus.REJECTED}


class LoraUplink:
    kind = "lora"

    def __init__(self, runtime: NodeRuntime):
        self.rt = runtime
        creds = runtime.identity.lora
        if creds is None:
            raise RadioError("credenziali radio mancanti")
        self.key = creds.key
        self.addr = creds.addr
        data = runtime.data
        self.link = LoraLink(
            runtime.drivers.radio(runtime.node_id),
            addr=creds.addr,
            network=runtime.config.radio.network,
            keys=lambda src: self.key if src == ADDR_GATEWAY else None,
            counter=PersistentCounter(data.tx_counter, block=64),
            replay=ReplayGuard(data.replay),
            handler=self._on_packet,
            clock=runtime.clock,
        )
        self.outbox = Outbox(data.outbox)
        for item in self.outbox.items.values():
            item["_need"] = True
        self.timing = runtime.timing
        self.scale = runtime.settings.interval_scale
        self.online: bool | None = None
        self.failures = 0
        self.sends_since_ack = 0
        self.probe_delay = self.timing.offline_probe_min_s * self.scale
        self.next_probe_at = 0.0
        self.presence_due = True
        self.probe_flag = False
        self._wake = asyncio.Event()
        self._tasks: list[asyncio.Task] = []
        self._cmd_cache: OrderedDict[int, tuple[AckStatus, bytes]] = OrderedDict()
        self.probing = False
        self.radio_ok = False
        # cambia a ogni cambio di parametri: una conferma vale per la prova solo se
        # il pacchetto confermato è partito con i parametri attuali
        self.radio_epoch = 0

    # --- ciclo di vita --------------------------------------------------------

    async def start(self) -> None:
        try:
            await self.link.start(RadioParams.from_config(self.rt.config.radio))
            self.radio_ok = True
        except RadioError as exc:
            # senza radio il nodo continua a leggere e conserva i dati; si riprova più avanti
            self.rt.note_error(f"radio: {exc}")
        self._tasks = [asyncio.create_task(self._sender()), asyncio.create_task(self._presence_loop())]
        if not self.radio_ok:
            self._tasks.append(asyncio.create_task(self._reopen_radio()))

    async def _reopen_radio(self) -> None:
        delay = 5.0
        while not self.radio_ok:
            await asyncio.sleep(delay)
            try:
                await self.link.start(RadioParams.from_config(self.rt.config.radio))
                self.radio_ok = True
                self._wake.set()
            except RadioError as exc:
                log.warning("radio ancora assente: %s", exc)
                delay = min(delay * 2, 300)

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass
        await self.link.stop()
        self.outbox.flush()

    # --- interfaccia verso il runtime ------------------------------------------

    async def send_telemetry(self, rec: dict[str, Any]) -> None:
        rec["_need"] = True
        self.outbox.add(rec)
        self._wake.set()

    async def send_event(self, rec: dict[str, Any]) -> None:
        rec["_need"] = True
        self.outbox.add(rec)
        self._wake.set()

    def pending_count(self) -> int:
        return len(self.outbox)

    def state_changed(self) -> None:
        # la revisione attiva o i moduli sono cambiati: il ponte lo saprà con la prossima presenza
        self.presence_due = True
        self._wake.set()

    async def radio_params_changed(self) -> None:
        """Dopo un ritorno ai parametri precedenti (prova non confermata)."""
        self.probing = False
        self.radio_epoch += 1
        await self.link.reconfigure(RadioParams.from_config(self.rt.config.radio))
        self.presence_due = True
        self._wake.set()

    # --- trasmissione -----------------------------------------------------------

    def _now(self) -> float:
        return time.monotonic()

    async def _presence_loop(self) -> None:
        interval = max(0.2, self.timing.presence_interval_s * self.scale)
        while True:
            await asyncio.sleep(interval)
            self.presence_due = True
            self._wake.set()

    async def _sender(self) -> None:
        while True:
            if not self.radio_ok:
                await asyncio.sleep(0.5)
                continue
            job = self._next_job()
            if job is None:
                self._wake.clear()
                timeout = None
                if self.online is False and self._has_work():
                    timeout = max(0.0, self.next_probe_at - self._now())
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout)
                except TimeoutError:
                    pass
                continue
            try:
                await job()
            except RadioError as exc:
                self.rt.note_error(f"radio: {exc}")
                await asyncio.sleep(1)

    def _has_work(self) -> bool:
        return self.presence_due or any(i.get("_need") for i in self.outbox.items.values())

    def _probe_allowed(self, urgent: bool = False) -> bool:
        if self.online is not False:
            return True
        return self._now() >= self.next_probe_at

    def _next_job(self):
        events = [i for i in self.outbox.ordered() if i["kind"] == "event" and i.get("_need")]
        if events:
            ev = events[0]
            if self._probe_allowed(urgent=ev["type"] in URGENT_EVENTS):
                return lambda: self._send_event(ev)
            return None
        readings = [i for i in self.outbox.ordered() if i["kind"] == "telemetry" and i.get("_need")]
        if readings and self._probe_allowed():
            return lambda: self._send_readings(readings)
        if self.presence_due and self._probe_allowed():
            return self._send_presence
        return None

    def _build_run(self, needing: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """La lettura più recente da mandare più quelle precedenti con ``seq`` consecutivi."""
        newest = needing[-1]
        keys = set(newest["values"])
        limit = max_readings_per_packet(keys, MAX_PAYLOAD)
        run = [newest]
        while len(run) < limit:
            prev = self.outbox.get(run[-1]["seq"] - 1)
            if (
                prev is None
                or prev["kind"] != "telemetry"
                or not prev.get("_need")
                or set(prev["values"]) != keys
                or newest["ts"] - prev["ts"] > 0xFFFF
                or newest["ts"] - prev["ts"] < 0
            ):
                break
            run.append(prev)
        return run

    async def _send_readings(self, needing: list[dict[str, Any]]) -> None:
        run = self._build_run(needing)
        newest = run[0]
        now = self.rt.clock()
        resend = any(r.get("_sent") for r in run)
        ack_request = (
            len(run) > 1 or resend or self.online is not True or self.sends_since_ack + 1 >= self.timing.ack_every
        )
        t = Telemetry(
            seq=newest["seq"],
            readings=[Reading(r["values"], int(round(newest["ts"] - r["ts"]))) for r in run],
            age_s=max(0, int(round(now - newest["ts"]))),
            ack_request=ack_request,
        )
        payload = encode_telemetry(t)
        for r in run:
            r["_need"] = False
            r["_sent"] = r.get("_sent", 0) + 1
        if not ack_request:
            await self.link.send(PacketType.TELEMETRY, ADDR_GATEWAY, payload, self.key)
            self.sends_since_ack += 1
            self.rt.note_sent()
            return
        epoch = self.radio_epoch
        res = await self.link.request(PacketType.TELEMETRY, ADDR_GATEWAY, payload, self.key, self._ack_timeout())
        self.rt.note_sent()
        if res is None:
            for r in run:
                r["_need"] = True
            self._ack_missed()
            return
        ack, rx = res
        self._ack_ok(rx, epoch)
        self.sends_since_ack = 0
        try:
            window = RxWindow.unpack(ack.detail)
        except PayloadError:
            window = None
        self._apply_window(newest["seq"], window, {r["seq"] for r in run} if ack.status == AckStatus.OK else set())

    def _apply_window(self, upto: int, window: RxWindow | None, fallback_ok: set[int]) -> None:
        confirmed = []
        for item in list(self.outbox.items.values()):
            if item["kind"] != "telemetry" or item["seq"] > upto or not item.get("_sent"):
                continue
            got = window.received(item["seq"]) if window is not None else (True if item["seq"] in fallback_ok else None)
            if got:
                confirmed.append(item["seq"])
            elif not item.get("_need"):
                item["_need"] = True  # persa: si rimanda
        self.outbox.remove(confirmed)
        self.outbox.maybe_save()

    async def _send_event(self, ev: dict[str, Any]) -> None:
        etype = EventType.from_name(ev["type"])
        payload = encode_event(
            Event(seq=ev["seq"], type=etype, data=ev.get("data", {}), age_s=max(0, int(self.rt.clock() - ev["ts"])))
        )
        if len(payload) > MAX_PAYLOAD:
            payload = encode_event(Event(seq=ev["seq"], type=etype, data={}, age_s=0))
        urgent = ev["type"] in URGENT_EVENTS
        epoch = self.radio_epoch
        ev["_need"] = False
        ev["_sent"] = ev.get("_sent", 0) + 1
        res = await self.link.request(
            PacketType.EVENT, ADDR_GATEWAY, payload, self.key, self._ack_timeout(), urgent=urgent
        )
        self.rt.note_sent()
        if res is None:
            ev["_need"] = True
            self._ack_missed()
            return
        ack, rx = res
        self._ack_ok(rx, epoch)
        if ack.status in (AckStatus.OK, AckStatus.DUPLICATE):
            self.outbox.remove([ev["seq"]])
        else:
            log.warning("il ponte rifiuta l'evento %s: %s", ev["seq"], ack.status.name)
            self.outbox.remove([ev["seq"]])

    async def _send_presence(self) -> None:
        self.presence_due = False
        p = Presence(
            seq=self.rt.seq.next(),
            rev=self.rt.config.rev,
            version=self.rt.version,
            uptime_s=self.rt.uptime_s(),
            last_error=self.rt.last_error or "",
            ack_request=True,
            radio_probe=self.probing,
            modules=self.rt.module_states(),
        )
        epoch = self.radio_epoch
        res = await self.link.request(
            PacketType.PRESENCE, ADDR_GATEWAY, encode_presence(p), self.key, self._ack_timeout()
        )
        if res is None:
            self.presence_due = True
            self._ack_missed()
            return
        ack, rx = res
        self._ack_ok(rx, epoch)
        if ack.status == AckStatus.OK:
            try:
                window = RxWindow.unpack(ack.detail)
            except PayloadError:
                # I ponti precedenti confermano solo la presenza.
                return
            self.sends_since_ack = 0
            self._apply_window(p.seq, window, set())

    def _ack_timeout(self) -> float:
        return max(0.2, self.timing.ack_timeout_s * self.scale)

    def _ack_ok(self, rx: Received, epoch: int) -> None:
        was_offline = self.online is False
        self.online = True
        self.failures = 0
        self.probe_delay = self.timing.offline_probe_min_s * self.scale
        current = epoch == self.radio_epoch
        if current:
            self.probing = False
        self.rt.note_ack(rx.rssi, rx.snr, confirm=current)
        if was_offline:
            log.info("ponte di nuovo raggiungibile: %d messaggi da recuperare", len(self.outbox))
            self.presence_due = True

    def _ack_missed(self) -> None:
        self.failures += 1
        if self.online is False:
            self.probe_delay = min(self.probe_delay * 2, self.timing.offline_probe_max_s * self.scale)
            self.next_probe_at = self._now() + self.probe_delay
        elif self.failures >= self.timing.ack_retries:
            log.warning("il ponte non risponde: conservo le letture e riprovo ogni tanto")
            self.online = False
            self.next_probe_at = self._now() + self.probe_delay

    # --- prova dei nuovi parametri radio ------------------------------------------

    async def _switch_radio(self) -> None:
        params = RadioParams.from_config(self.rt.config.radio)
        log.info("passo ai nuovi parametri radio %s: aspetto la conferma del ponte", params)
        self.radio_epoch += 1
        await self.link.reconfigure(params)
        self.probing = True
        self.presence_due = True
        self._wake.set()
        self._tasks.append(asyncio.create_task(self._probe_loop()))

    async def _probe_loop(self) -> None:
        interval = max(0.2, self.timing.radio_probe_s * self.scale)
        while self.probing and self.rt.trial:
            await asyncio.sleep(interval)
            if self.probing and self.rt.trial:
                self.presence_due = True
                self.next_probe_at = 0.0
                self._wake.set()

    # --- ricezione ----------------------------------------------------------------

    async def _on_packet(self, rx: Received) -> None:
        pkt = rx.packet
        if self.probing:
            # qualunque pacchetto valido del ponte sui parametri nuovi conferma la prova
            self.probing = False
            self.rt.note_ack(rx.rssi, rx.snr)
        if pkt.type == PacketType.CONFIG:
            await self._on_config(rx)
        elif pkt.type == PacketType.COMMAND:
            await self._on_command(rx)
        # telemetria, eventi e presenza dal ponte non sono previsti

    async def _on_config(self, rx: Received) -> None:
        pkt = rx.packet
        active = self.rt.config.rev
        try:
            cp = decode_config_payload(pkt.payload)
        except CompactError as exc:
            await self.link.send_ack(
                ADDR_GATEWAY, pkt.counter, self.key, AckStatus.REJECTED, Ack.config_detail(active, str(exc))
            )
            return
        if cp.rev == active:
            await self.link.send_ack(
                ADDR_GATEWAY, pkt.counter, self.key, AckStatus.DUPLICATE, Ack.config_detail(active)
            )
            return
        if cp.base_rev and cp.base_rev != active:
            await self.link.send_ack(
                ADDR_GATEWAY,
                pkt.counter,
                self.key,
                AckStatus.BASE_MISMATCH,
                Ack.config_detail(active, "revisione di partenza diversa"),
            )
            return
        base = self.rt.config.to_dict() if cp.base_rev else None
        try:
            full = apply_diff(base, cp.changes, rev=cp.rev)
        except Exception as exc:  # differenza inapplicabile
            await self.link.send_ack(
                ADDR_GATEWAY, pkt.counter, self.key, AckStatus.REJECTED, Ack.config_detail(active, str(exc))
            )
            return
        result = await self.rt.apply_config(full)
        status = AckStatus.OK if result.ok else AckStatus.FAILED
        await self.link.send_ack(
            ADDR_GATEWAY, pkt.counter, self.key, status, Ack.config_detail(result.rev, result.error or "")
        )
        if result.radio_switch:
            await self._switch_radio()
        if result.restart:
            self.rt.request_restart("uplink cambiato dalla configurazione")

    async def _on_command(self, rx: Received) -> None:
        pkt = rx.packet
        try:
            cmd = decode_command(pkt.payload)
        except PayloadError as exc:
            await self.link.send_ack(
                ADDR_GATEWAY, pkt.counter, self.key, AckStatus.UNSUPPORTED, Ack.text_detail(str(exc))
            )
            return
        cached = self._cmd_cache.get(cmd.short_id)
        if cached is not None:
            status, detail = cached
        else:
            result, text = await self.rt.handle_command(cmd.code.wire_name, cmd.args)
            status = STATUS_FROM_RESULT.get(result, AckStatus.FAILED)
            detail = Ack.text_detail(text or "")
            self._cmd_cache[cmd.short_id] = (status, detail)
            while len(self._cmd_cache) > 64:
                self._cmd_cache.popitem(last=False)
        await self.link.send_ack(ADDR_GATEWAY, pkt.counter, self.key, status, detail)
