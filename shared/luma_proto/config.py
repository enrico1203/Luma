"""Configurazione di un nodo come dataclass, con i valori predefiniti dello schema.

``NodeConfig.from_dict`` valida contro lo schema e riempie i valori mancanti.
``to_dict`` restituisce la forma JSON (senza i predefiniti aggiunti, se
``include_defaults=False``, così il confronto tra revisioni resta stabile).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from .schema import validate_config

__all__ = [
    "SENSORS",
    "PAGES",
    "RadioConfig",
    "EnvHatConfig",
    "EinkConfig",
    "CameraConfig",
    "LoraGatewayConfig",
    "NodeConfig",
    "MODULE_NAMES",
]

SENSORS = ("temperature", "humidity", "pressure", "illuminance", "uv_index", "voc_index")
PAGES = ("normal", "status", "debug", "pairing", "error")
MODULE_NAMES = ("env_hat", "eink", "camera", "lora_gateway")


@dataclass(frozen=True)
class RadioConfig:
    channel: int = 18
    power_dbm: int = 13
    air_rate_kbps: float = 2.4
    network: int = 1

    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> RadioConfig:
        d = d or {}
        return cls(
            channel=int(d.get("channel", 18)),
            power_dbm=int(d.get("power_dbm", 13)),
            air_rate_kbps=float(d.get("air_rate_kbps", 2.4)),
            network=int(d.get("network", 1)),
        )


@dataclass(frozen=True)
class EnvHatConfig:
    enabled: bool = False
    sensors: tuple[str, ...] = ()
    interval_s: int = 60
    temperature_offset_c: float = 0.0

    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> EnvHatConfig:
        d = d or {}
        return cls(
            enabled=bool(d.get("enabled", False)),
            sensors=tuple(d.get("sensors", ())),
            interval_s=int(d.get("interval_s", 60)),
            temperature_offset_c=float(d.get("temperature_offset_c", 0)),
        )


@dataclass(frozen=True)
class EinkConfig:
    enabled: bool = False
    page: str = "normal"
    refresh_s: int = 300

    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> EinkConfig:
        d = d or {}
        return cls(
            enabled=bool(d.get("enabled", False)),
            page=str(d.get("page", "normal")),
            refresh_s=int(d.get("refresh_s", 300)),
        )


@dataclass(frozen=True)
class CameraConfig:
    enabled: bool = False
    resolution: str = "720p"
    motion: bool = True
    motion_sensitivity: int = 50
    ignore_zones: tuple[tuple[float, float, float, float], ...] = ()
    pre_roll_s: int = 3
    record_motion: bool = True

    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> CameraConfig:
        d = d or {}
        return cls(
            enabled=bool(d.get("enabled", False)),
            resolution=str(d.get("resolution", "720p")),
            motion=bool(d.get("motion", True)),
            motion_sensitivity=int(d.get("motion_sensitivity", 50)),
            ignore_zones=tuple(tuple(z) for z in d.get("ignore_zones", ())),  # type: ignore[misc]
            pre_roll_s=int(d.get("pre_roll_s", 3)),
            record_motion=bool(d.get("record_motion", True)),
        )


@dataclass(frozen=True)
class LoraGatewayConfig:
    enabled: bool = False

    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> LoraGatewayConfig:
        return cls(enabled=bool((d or {}).get("enabled", False)))


@dataclass(frozen=True)
class NodeConfig:
    rev: int
    name: str
    uplink_type: str
    gateway: str | None = None
    radio: RadioConfig = field(default_factory=RadioConfig)
    env_hat: EnvHatConfig = field(default_factory=EnvHatConfig)
    eink: EinkConfig = field(default_factory=EinkConfig)
    camera: CameraConfig = field(default_factory=CameraConfig)
    lora_gateway: LoraGatewayConfig = field(default_factory=LoraGatewayConfig)
    raw: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)

    @classmethod
    def from_dict(cls, d: dict[str, Any], *, validate: bool = True) -> NodeConfig:
        if validate:
            validate_config(d)
        modules = d.get("modules", {})
        return cls(
            rev=int(d["rev"]),
            name=str(d["name"]),
            uplink_type=str(d["uplink"]["type"]),
            gateway=d["uplink"].get("gateway"),
            radio=RadioConfig.from_dict(d.get("radio")),
            env_hat=EnvHatConfig.from_dict(modules.get("env_hat")),
            eink=EinkConfig.from_dict(modules.get("eink")),
            camera=CameraConfig.from_dict(modules.get("camera")),
            lora_gateway=LoraGatewayConfig.from_dict(modules.get("lora_gateway")),
            raw=copy.deepcopy(d),
        )

    def module(self, name: str):
        return getattr(self, name)

    def module_section(self, name: str) -> dict[str, Any]:
        """Sezione grezza del modulo (per capire se è cambiata tra due revisioni)."""
        return copy.deepcopy(self.raw.get("modules", {}).get(name, {}))

    def to_dict(self) -> dict[str, Any]:
        return copy.deepcopy(self.raw)
