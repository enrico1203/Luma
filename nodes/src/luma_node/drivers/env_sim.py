"""Sensori ambientali simulati (``sim-node``).

Valori plausibili per un giardino a dicembre nel nord Italia, con andamento
sulle 24 ore: temperatura minima all'alba e massima nel primo pomeriggio,
umidità che va al contrario, luce e UV solo di giorno, pressione che deriva
lentamente, VOC intorno a 100 con qualche picco.

Guasti simulati:

- ``error_rate``: probabilità che un singolo sensore fallisca una lettura;
- ``disconnect_every_s`` e ``disconnect_for_s``: il bus I2C sparisce per un po'
  (tutti i sensori in errore), come un HAT con un contatto difettoso;
- ``broken``: sensori sempre in errore.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field

from .env_sensors import EnvReading, SensorError

__all__ = ["SimEnvSensors", "SimProfile"]


@dataclass
class SimProfile:
    temp_mean_c: float = 6.0
    temp_amplitude_c: float = 5.0
    humidity_mean: float = 78.0
    humidity_amplitude: float = 15.0
    pressure_hpa: float = 1016.0
    max_lux: float = 25000.0
    max_uv: float = 1.8
    sunrise_h: float = 7.8
    sunset_h: float = 16.7


@dataclass
class SimEnvSensors:
    profile: SimProfile = field(default_factory=SimProfile)
    seed: int | None = None
    error_rate: float = 0.0
    disconnect_every_s: float = 0.0
    disconnect_for_s: float = 0.0
    broken: set[str] = field(default_factory=set)
    clock: object = time.time  # funzione che restituisce i secondi Unix
    fail_open: bool = False

    def __post_init__(self) -> None:
        self.rng = random.Random(self.seed)
        self._pressure_drift = 0.0
        self._voc_spike = 0.0
        self.opened = False

    def open(self) -> None:
        if self.fail_open:
            raise SensorError("bus I2C simulato assente")
        self.opened = True

    def close(self) -> None:
        self.opened = False

    def _hour(self, ts: float) -> float:
        lt = time.localtime(ts)
        return lt.tm_hour + lt.tm_min / 60 + lt.tm_sec / 3600

    def _disconnected(self, ts: float) -> bool:
        if self.disconnect_every_s <= 0 or self.disconnect_for_s <= 0:
            return False
        return (ts % self.disconnect_every_s) < self.disconnect_for_s

    def true_values(self, ts: float) -> dict[str, float]:
        p = self.profile
        h = self._hour(ts)
        # minimo verso le 7, massimo verso le 15
        temp = p.temp_mean_c + p.temp_amplitude_c * math.sin(2 * math.pi * (h - 9) / 24)
        humidity = p.humidity_mean - p.humidity_amplitude * math.sin(2 * math.pi * (h - 9) / 24)
        day = 0.0
        if p.sunrise_h < h < p.sunset_h:
            day = math.sin(math.pi * (h - p.sunrise_h) / (p.sunset_h - p.sunrise_h))
        # nuvole: attenuazione lenta
        clouds = 0.6 + 0.4 * math.sin(ts / 5400.0) ** 2
        lux = p.max_lux * day**1.5 * clouds
        uv = p.max_uv * day**2 * clouds
        pressure = p.pressure_hpa + 4 * math.sin(ts / 86400.0 * 2 * math.pi / 3) + self._pressure_drift
        return {
            "temperature": temp,
            "humidity": max(5.0, min(100.0, humidity)),
            "pressure": pressure,
            "illuminance": lux,
            "uv_index": uv,
            "voc_index": 100.0,
        }

    def read(self, sensors: tuple[str, ...]) -> EnvReading:
        ts = self.clock()  # type: ignore[operator]
        out = EnvReading()
        if self._disconnected(ts):
            for s in sensors:
                out.errors[s] = "sensore scollegato (simulato)"
            return out
        base = self.true_values(ts)
        self._pressure_drift = max(-8.0, min(8.0, self._pressure_drift + self.rng.gauss(0, 0.05)))
        if self.rng.random() < 0.01:
            self._voc_spike = self.rng.uniform(80, 250)
        self._voc_spike *= 0.85
        noise = {
            "temperature": self.rng.gauss(0, 0.08),
            "humidity": self.rng.gauss(0, 0.6),
            "pressure": self.rng.gauss(0, 0.15),
            # di notte luce e UV restano a zero
            "illuminance": base["illuminance"] * self.rng.gauss(0, 0.03),
            "uv_index": base["uv_index"] * self.rng.gauss(0, 0.05),
            "voc_index": self.rng.gauss(0, 6) + self._voc_spike,
        }
        for s in sensors:
            if s in self.broken or self.rng.random() < self.error_rate:
                out.errors[s] = f"lettura di {s} fallita (simulato)"
                continue
            v = base[s] + noise[s]
            if s in ("illuminance", "uv_index"):
                v = max(0.0, v)
            if s == "voc_index":
                v = int(max(1, min(500, round(v))))
            out.values[s] = v
        return out
