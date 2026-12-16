"""Livello di collegamento radio comune a ponte e nodo LoRa.

Si occupa di: cifratura e verifica (``luma_proto.packet``), contatore di
trasmissione persistito, scarto delle ripetizioni, limite dell'1% sul tempo
in aria, attesa delle conferme e statistiche.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from luma_proto.airtime import airtime_for_air_rate
from luma_proto.counter import PersistentCounter
from luma_proto.dutycycle import DutyCycle
from luma_proto.packet import (
    ADDR_BROADCAST,
    HEADER_LEN,
    AuthError,
    Packet,
    PacketError,
    PacketType,
    decode_header,
    decode_packet,
    encode_packet,
)
from luma_proto.payloads import Ack, PayloadError, decode_ack, encode_ack
from luma_proto.replay import ReplayGuard

from .drivers.radio import Radio, RadioError, RadioParams, RxFrame

log = logging.getLogger(__name__)

__all__ = ["LoraLink", "Received", "LinkStats", "DutyCycleExceeded"]


class DutyCycleExceeded(RuntimeError):
    pass


@dataclass
class Received:
    packet: Packet
    rssi: int | None
    snr: float | None
    ts: float


@dataclass
class LinkStats:
    rx: int = 0
    tx: int = 0
    crc_errors: int = 0
    replays: int = 0
    unknown: int = 0
    held_back: int = 0


Handler = Callable[[Received], Awaitable[None]]


class LoraLink:
    """``keys``: funzione che dato l'indirizzo del mittente restituisce la chiave (o None)."""

    def __init__(
        self,
        radio: Radio,
        addr: int,
        network: int,
        keys: Callable[[int], bytes | None],
        counter: PersistentCounter,
        replay: ReplayGuard,
        handler: Handler,
        clock: Callable[[], float] = time.time,
        duty_limit: float = 0.01,
    ):
        self.radio = radio
        self.addr = addr
        self.network = network
        self.keys = keys
        self.counter = counter
        self.replay = replay
        self.handler = handler
        self.clock = clock
        self.duty = DutyCycle(limit=duty_limit)
        self.stats = LinkStats()
        self._acks: dict[tuple[int, int], asyncio.Future[tuple[Ack, Received]]] = {}
        self._rx_task: asyncio.Task | None = None
        self._tx_lock = asyncio.Lock()
        self.last_rx: Received | None = None

    @property
    def params(self) -> RadioParams:
        return self.radio.params

    async def start(self, params: RadioParams) -> None:
        self.network = params.network
        await self.radio.open(params)
        self._rx_task = asyncio.create_task(self._rx_loop())

    async def reconfigure(self, params: RadioParams) -> None:
        self.network = params.network
        await self.radio.configure(params)

    async def stop(self) -> None:
        if self._rx_task:
            self._rx_task.cancel()
            try:
                await self._rx_task
            except (asyncio.CancelledError, Exception):
                pass
            self._rx_task = None
        for fut in self._acks.values():
            if not fut.done():
                fut.cancel()
        self._acks.clear()
        await self.radio.close()

    def airtime_last_hour(self) -> float:
        return self.duty.used(time.monotonic())

    def airtime_of(self, payload_len: int) -> float:
        return airtime_for_air_rate(HEADER_LEN + payload_len + 8, self.radio.params.air_rate_kbps)

    # --- trasmissione -----------------------------------------------------

    async def send(
        self,
        ptype: PacketType,
        dst: int,
        payload: bytes,
        key: bytes,
        urgent: bool = False,
        wait_duty: bool = True,
        on_counter: Callable[[int], None] | None = None,
    ) -> int:
        """Cifra e trasmette. Restituisce il contatore usato.

        Oltre l'1% si trattiene tutto tranne conferme ed eventi urgenti
        (``urgent``): con ``wait_duty`` si aspetta che il tempo torni
        disponibile, altrimenti si solleva ``DutyCycleExceeded``.
        """
        airtime = self.airtime_of(len(payload))
        if not urgent and ptype != PacketType.ACK:
            # l'attesa avviene fuori dal blocco: le conferme urgenti devono poter passare
            while (wait := self.duty.wait_time(airtime, time.monotonic())) > 0:
                self.stats.held_back += 1
                if not wait_duty or wait == float("inf"):
                    raise DutyCycleExceeded(f"limite dell'1% raggiunto, libero tra {wait:.0f} s")
                log.info("limite dell'1%%: trasmissione rimandata di %.1f s", wait)
                await asyncio.sleep(wait)
        async with self._tx_lock:
            counter = self.counter.next()
            if on_counter is not None:
                on_counter(counter)
            frame = encode_packet(
                Packet(type=ptype, network=self.network, dst=dst, src=self.addr, counter=counter, payload=payload), key
            )
            real = await self.radio.send(frame)
            self.duty.record(real or airtime, time.monotonic())
            self.stats.tx += 1
            return counter

    def expect_ack(self, peer: int, counter: int) -> asyncio.Future[tuple[Ack, Received]]:
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._acks[(peer, counter)] = fut
        return fut

    async def request(
        self,
        ptype: PacketType,
        dst: int,
        payload: bytes,
        key: bytes,
        timeout: float,
        urgent: bool = False,
    ) -> tuple[Ack, Received] | None:
        """Trasmette e aspetta la conferma di quel pacchetto. None se non arriva."""
        # il futuro va registrato prima di trasmettere: la conferma può essere velocissima
        holder: list[int] = []

        def register(c: int) -> None:
            holder.append(c)
            self.expect_ack(dst, c)

        try:
            counter = await self.send(ptype, dst, payload, key, urgent=urgent, on_counter=register)
        except BaseException:
            for c in holder:
                self._acks.pop((dst, c), None)
            raise
        fut = self._acks[(dst, counter)]
        try:
            return await asyncio.wait_for(fut, timeout)
        except TimeoutError:
            return None
        finally:
            self._acks.pop((dst, counter), None)

    async def send_ack(self, dst: int, counter: int, key: bytes, status=0, detail: bytes = b"") -> None:
        from luma_proto.payloads import AckStatus

        payload = encode_ack(Ack(counter=counter, status=AckStatus(status), detail=detail))
        await self.send(PacketType.ACK, dst, payload, key, urgent=True)

    # --- ricezione --------------------------------------------------------

    async def _rx_loop(self) -> None:
        while True:
            try:
                frame = await self.radio.receive()
            except asyncio.CancelledError:
                raise
            except RadioError as exc:
                log.error("radio: %s", exc)
                await asyncio.sleep(1)
                continue
            try:
                await self._on_frame(frame)
            except Exception:
                log.exception("errore gestendo un pacchetto radio")

    async def _on_frame(self, frame: RxFrame) -> None:
        try:
            header = decode_header(frame.data)
        except PacketError:
            self.stats.crc_errors += 1
            return
        if header.network != self.network:
            return
        if header.dst not in (self.addr, ADDR_BROADCAST) or header.src == self.addr:
            return
        key = self.keys(header.src)
        if key is None:
            self.stats.unknown += 1
            return
        try:
            pkt = decode_packet(frame.data, key)
        except AuthError:
            self.stats.crc_errors += 1
            return
        except PacketError:
            self.stats.crc_errors += 1
            return
        if not self.replay.accept(ReplayGuard.key(pkt.network, pkt.src), pkt.counter):
            self.stats.replays += 1
            return
        self.stats.rx += 1
        rx = Received(pkt, frame.rssi, frame.snr, self.clock())
        self.last_rx = rx
        if pkt.type == PacketType.ACK:
            try:
                ack = decode_ack(pkt.payload)
            except PayloadError:
                self.stats.crc_errors += 1
                return
            fut = self._acks.get((pkt.src, ack.counter))
            if fut is not None and not fut.done():
                fut.set_result((ack, rx))
            return
        await self.handler(rx)
