"""Environment Sensor HAT: letture periodiche, errori dei sensori e valori estremi."""

from __future__ import annotations

import asyncio
import logging
import math
from typing import Any

from luma_proto.config import EnvHatConfig, NodeConfig

from ..drivers.env_sensors import EnvSensors, SensorError
from . import CommandResult, Module, ModuleError

log = logging.getLogger(__name__)


def humidity_at(humidity: float, measured_c: float, actual_c: float) -> float:
    """Umidità relativa alla temperatura vera, a parità di vapore nell'aria (formula di Magnus)."""

    def saturation(t: float) -> float:
        return math.exp(17.62 * t / (243.12 + t))

    return min(100.0, humidity * saturation(measured_c) / saturation(actual_c))


class EnvHatModule(Module):
    name = "env_hat"

    def __init__(self, runtime):
        super().__init__(runtime)
        self.cfg = EnvHatConfig()
        self.driver: EnvSensors | None = None
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()
        self._sensor_errors: dict[str, str] = {}
        self._extreme: str | None = None
        self.readings = 0

    async def start(self, cfg: NodeConfig) -> None:
        self.cfg = cfg.env_hat
        try:
            self.driver = self.rt.drivers.env_sensors()
            await asyncio.to_thread(self.driver.open)
        except (SensorError, OSError) as exc:
            raise ModuleError(str(exc)) from exc
        self.running = True
        self.status = "ok"
        self.error = None
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None
        if self.driver is not None:
            try:
                await asyncio.to_thread(self.driver.close)
            except Exception:
                pass
        await super().stop()

    def interval(self) -> float:
        return max(0.05, self.cfg.interval_s * self.rt.settings.interval_scale)

    async def _loop(self) -> None:
        while True:
            try:
                await self.read_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.exception("lettura dei sensori fallita")
                self.set_error(str(exc))
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), self.interval())
            except TimeoutError:
                pass

    async def read_once(self) -> dict[str, Any]:
        sensors = tuple(self.cfg.sensors)
        if not sensors or self.driver is None:
            return {}
        reading = await asyncio.to_thread(self.driver.read, sensors)
        measured = reading.values.get("temperature")
        offset = self.cfg.temperature_offset_c
        values: dict[str, Any] = {}
        for name in sensors:  # ordine della configurazione
            if name in reading.values:
                v = reading.values[name]
                if name == "temperature":
                    v = v + offset
                elif name == "humidity" and offset and measured is not None:
                    v = humidity_at(v, measured, measured + offset)
                values[name] = round(v, 2) if isinstance(v, float) else v
        await self._check_errors(reading.errors)
        if values:
            self.readings += 1
            await self.rt.emit_reading(values)
            await self._check_extreme(values)
        return values

    async def _check_errors(self, errors: dict[str, str]) -> None:
        for sensor, message in errors.items():
            if self._sensor_errors.get(sensor) != message:
                await self.rt.emit_event("sensor_error", {"sensor": sensor, "error": message[:60]})
        for sensor in set(self._sensor_errors) - set(errors):
            log.info("sensore %s di nuovo funzionante", sensor)
        self._sensor_errors = dict(errors)
        if errors and len(errors) == len(self.cfg.sensors):
            self.set_error("nessun sensore risponde")
        elif errors:
            self.set_error("errore su " + ", ".join(sorted(errors)))
        else:
            self.set_error(None)

    async def _check_extreme(self, values: dict[str, Any]) -> None:
        t = values.get("temperature")
        if t is None:
            return
        s = self.rt.settings
        state = "low" if t <= s.extreme_low_c else "high" if t >= s.extreme_high_c else None
        if state and state != self._extreme:
            threshold = s.extreme_low_c if state == "low" else s.extreme_high_c
            await self.rt.emit_event(
                "extreme", {"sensor": "temperature", "value": t, "threshold": threshold, "reason": state}
            )
        self._extreme = state

    async def command(self, name: str, args: dict[str, Any]) -> CommandResult | None:
        if name == "read_now":
            if not self.running:
                return "rejected", "sensori spenti"
            values = await self.read_once()
            return ("done", None) if values else ("failed", self.error or "nessun valore letto")
        return None
