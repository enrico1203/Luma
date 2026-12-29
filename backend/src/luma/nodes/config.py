"""Configurazione dei nodi: modelli Pydantic equivalenti a
contracts/schemas/node-config.schema.json (un test li confronta con lo schema)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Sensor = Literal["temperature", "humidity", "pressure", "illuminance", "uv_index", "voc_index"]
EinkPage = Literal["normal", "status", "debug", "pairing", "error"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MqttUplink(_Strict):
    type: Literal["mqtt"]


class LoraUplink(_Strict):
    type: Literal["lora"]
    gateway: str


Uplink = Annotated[MqttUplink | LoraUplink, Field(discriminator="type")]


class Radio(_Strict):
    channel: int = Field(18, ge=0, le=83)
    power_dbm: Literal[10, 13] = 13
    # Pydantic accetta i decimali in Literal, mypy no
    air_rate_kbps: Literal[0.3, 1.2, 2.4, 4.8, 9.6, 19.2, 38.4, 62.5] = 2.4  # type: ignore[valid-type]
    network: int = Field(1, ge=0, le=255)


class EnvHat(_Strict):
    enabled: bool | None = None
    sensors: list[Sensor] | None = None
    interval_s: int = Field(60, ge=10, le=3600)
    temperature_offset_c: float = Field(0, ge=-10, le=10)


class Eink(_Strict):
    enabled: bool | None = None
    page: EinkPage = "normal"
    refresh_s: int = Field(300, ge=60, le=86400)


class Camera(_Strict):
    enabled: bool | None = None
    resolution: Literal["480p", "720p"] = "720p"
    motion: bool = True
    motion_sensitivity: int = Field(50, ge=1, le=100)
    ignore_zones: (
        list[Annotated[list[Annotated[float, Field(ge=0, le=1)]], Field(min_length=4, max_length=4)]] | None
    ) = None
    pre_roll_s: int = Field(3, ge=0, le=10)
    record_motion: bool = True


class LoraGateway(_Strict):
    enabled: bool | None = None


class Modules(_Strict):
    env_hat: EnvHat | None = None
    eink: Eink | None = None
    camera: Camera | None = None
    lora_gateway: LoraGateway | None = None


class NodeConfigBody(_Strict):
    """Configurazione senza revisione, come la manda la console."""

    name: str = Field(min_length=1, max_length=32)
    uplink: Uplink
    radio: Radio | None = None
    modules: Modules


class NodeConfig(NodeConfigBody):
    rev: int = Field(ge=1)


def dump_config(cfg: NodeConfig) -> dict:
    """JSON da pubblicare su config/set: solo i campi presenti, senza None."""
    return cfg.model_dump(mode="json", exclude_none=True)


def is_gateway(cfg: dict) -> bool:
    return bool(((cfg.get("modules") or {}).get("lora_gateway") or {}).get("enabled"))


def enabled_sensors(cfg: dict) -> list[str]:
    env = (cfg.get("modules") or {}).get("env_hat") or {}
    if not env.get("enabled"):
        return []
    return list(env.get("sensors") or [])


def camera_enabled(cfg: dict) -> bool:
    return bool(((cfg.get("modules") or {}).get("camera") or {}).get("enabled"))
