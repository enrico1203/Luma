"""Canale LoRa simulato.

Collega più "moduli" finti (``Port``). Un pacchetto trasmesso da una porta
arriva a tutte le altre porte sintonizzate sugli stessi parametri (canale,
velocità radio, rete), con:

- ritardo: il tempo di trasmissione calcolato con ``luma_proto.airtime`` più
  una latenza fissa, il tutto moltiplicato per ``time_scale``;
- perdita, corruzione (un byte alterato) e duplicati con probabilità
  configurabili;
- conteggio del tempo di trasmissione per porta.

Il canale non riordina i pacchetti: per ogni destinatario le consegne restano
nell'ordine di trasmissione, come in una radio seriale reale.
"""

from __future__ import annotations

import asyncio
import random
from collections import deque
from dataclasses import dataclass

from luma_proto.airtime import airtime_for_air_rate

__all__ = ["RadioParams", "RxFrame", "ChannelConfig", "Channel", "Port", "PortStats"]


@dataclass(frozen=True)
class RadioParams:
    channel: int = 18
    air_rate_kbps: float = 2.4
    network: int = 1
    power_dbm: int = 13

    def tuned_with(self, other: "RadioParams") -> bool:
        return (self.channel, round(self.air_rate_kbps, 3), self.network) == (
            other.channel,
            round(other.air_rate_kbps, 3),
            other.network,
        )


@dataclass(frozen=True)
class RxFrame:
    data: bytes
    rssi: int | None = None
    snr: float | None = None


@dataclass
class ChannelConfig:
    loss: float = 0.0
    corrupt: float = 0.0
    duplicate: float = 0.0
    latency_s: float = 0.005
    time_scale: float = 1.0  # 0 = consegna immediata, 0.01 = cento volte più veloce
    rssi: int = -92
    rssi_jitter: int = 6
    snr: float = 7.5
    seed: int | None = None


@dataclass
class PortStats:
    tx: int = 0
    rx: int = 0
    airtime_s: float = 0.0
    lost: int = 0
    corrupted: int = 0
    duplicated: int = 0


@dataclass
class _Totals:
    sent: int = 0
    delivered: int = 0
    lost: int = 0
    corrupted: int = 0
    duplicated: int = 0
    detuned: int = 0


class Port:
    """Un modulo radio collegato al canale."""

    def __init__(self, channel: "Channel", name: str, params: RadioParams):
        self.channel = channel
        self.name = name
        self.params = params
        self.stats = PortStats()
        self._queue: asyncio.Queue[RxFrame] = asyncio.Queue()
        self._last_delivery = 0.0
        self.closed = False
        self.extra_loss = 0.0  # per simulare un nodo lontano o spento

    def set_params(self, params: RadioParams) -> None:
        self.params = params

    async def transmit(self, data: bytes) -> float:
        if self.closed:
            raise ConnectionError("porta chiusa")
        return await self.channel._transmit(self, bytes(data))

    async def receive(self) -> RxFrame:
        return await self._queue.get()

    def receive_nowait(self) -> RxFrame | None:
        try:
            return self._queue.get_nowait()
        except asyncio.QueueEmpty:
            return None

    def close(self) -> None:
        self.closed = True
        self.channel._detach(self)

    # consegna interna
    def _deliver(self, frame: RxFrame, sent_with: RadioParams | None = None) -> None:
        # chi ha cambiato canale durante il volo del pacchetto non lo riceve più
        if sent_with is not None and not self.params.tuned_with(sent_with):
            self.channel.totals.detuned += 1
            return
        if not self.closed:
            self.stats.rx += 1
            self._queue.put_nowait(frame)


class Channel:
    def __init__(self, config: ChannelConfig | None = None):
        self.config = config or ChannelConfig()
        self.rng = random.Random(self.config.seed)
        self.ports: list[Port] = []
        self.totals = _Totals()
        self.log: deque[tuple[str, str, int, str]] = deque(maxlen=2000)  # (da, a, byte, esito)

    def attach(self, name: str, params: RadioParams | None = None) -> Port:
        port = Port(self, name, params or RadioParams())
        self.ports.append(port)
        return port

    def _detach(self, port: Port) -> None:
        if port in self.ports:
            self.ports.remove(port)

    def airtime(self, data: bytes, params: RadioParams) -> float:
        return airtime_for_air_rate(len(data), params.air_rate_kbps)

    async def _transmit(self, sender: Port, data: bytes) -> float:
        cfg = self.config
        airtime = self.airtime(data, sender.params)
        sender.stats.tx += 1
        sender.stats.airtime_s += airtime
        self.totals.sent += 1
        loop = asyncio.get_running_loop()
        arrival = loop.time() + (airtime + cfg.latency_s) * cfg.time_scale
        for port in list(self.ports):
            if port is sender or port.closed:
                continue
            if not port.params.tuned_with(sender.params):
                self.totals.detuned += 1
                continue
            if self.rng.random() < cfg.loss + port.extra_loss + sender.extra_loss:
                self.totals.lost += 1
                sender.stats.lost += 1
                self.log.append((sender.name, port.name, len(data), "perso"))
                continue
            payload = data
            outcome = "ok"
            if self.rng.random() < cfg.corrupt:
                buf = bytearray(data)
                i = self.rng.randrange(len(buf))
                buf[i] ^= 1 << self.rng.randrange(8)
                payload = bytes(buf)
                outcome = "corrotto"
                self.totals.corrupted += 1
                sender.stats.corrupted += 1
            copies = 2 if self.rng.random() < cfg.duplicate else 1
            if copies == 2:
                self.totals.duplicated += 1
                sender.stats.duplicated += 1
                outcome += "+doppio"
            rssi = cfg.rssi + self.rng.randint(-cfg.rssi_jitter, cfg.rssi_jitter)
            frame = RxFrame(payload, rssi, round(cfg.snr + self.rng.uniform(-2, 2), 1))
            for _ in range(copies):
                self._schedule(port, frame, arrival, sender.params)
            self.totals.delivered += 1
            self.log.append((sender.name, port.name, len(data), outcome))
        # la radio è half duplex: chi trasmette resta occupato per il tempo in aria
        if cfg.time_scale > 0:
            await asyncio.sleep(airtime * cfg.time_scale)
        else:
            await asyncio.sleep(0)
        return airtime

    def _schedule(self, port: Port, frame: RxFrame, arrival: float, sent_with: RadioParams) -> None:
        loop = asyncio.get_running_loop()
        when = max(arrival, port._last_delivery)
        port._last_delivery = when
        delay = max(0.0, when - loop.time())
        if delay == 0:
            loop.call_soon(port._deliver, frame, sent_with)
        else:
            loop.call_later(delay, port._deliver, frame, sent_with)

    def stats(self) -> dict:
        return {
            "totals": self.totals.__dict__.copy(),
            "ports": {p.name: p.stats.__dict__.copy() for p in self.ports},
        }

