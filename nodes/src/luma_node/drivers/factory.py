"""Sceglie i driver reali o simulati in base alle impostazioni."""

from __future__ import annotations

from ..settings import Settings
from .camera import CameraSource, camera_source
from .eink import EinkDisplay, make_display
from .env_sensors import EnvSensors
from .radio import Radio, RadioError

__all__ = ["Drivers"]


class Drivers:
    """``sim_channel``: canale ``sim_lora`` in memoria (prove nello stesso processo)."""

    def __init__(self, settings: Settings, sim_channel=None, env_override: EnvSensors | None = None):
        self.settings = settings
        self.sim_channel = sim_channel
        self._env: EnvSensors | None = env_override

    def radio(self, name: str) -> Radio:
        s = self.settings
        if s.simulated or self.sim_channel is not None:
            target = self.sim_channel if self.sim_channel is not None else s.sim_lora
            if not target:
                raise RadioError("nessun canale LoRa simulato configurato (LUMA_SIM_LORA)")
            from .sim_radio import SimRadio

            return SimRadio(target, name)
        from .sx126x_uart import Sx126xUart

        return Sx126xUart(s.serial, s.serial_baud, s.m0_pin, s.m1_pin)

    def env_sensors(self) -> EnvSensors:
        if self._env is None:
            s = self.settings
            if s.simulated:
                from .env_sim import SimEnvSensors

                self._env = SimEnvSensors(
                    seed=s.sim_seed,
                    error_rate=s.sim_error_rate,
                    disconnect_every_s=s.sim_disconnect_every_s,
                    disconnect_for_s=s.sim_disconnect_for_s,
                )
            else:
                from .env_sensors import EnvHat

                self._env = EnvHat(bus_number=s.i2c_bus)
        return self._env

    def camera(self, resolution: str) -> CameraSource:
        s = self.settings
        return camera_source(resolution, s.sim_camera_video if s.simulated else None)

    def eink(self) -> EinkDisplay:
        s = self.settings
        return make_display(s.eink, s.eink_width, s.eink_height, s.eink_dir or str(s.data_dir) + "/eink")
