"""Interfaccia della radio LoRa e parametri."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from luma_proto.config import RadioConfig

__all__ = ["RadioParams", "RxFrame", "Radio", "RadioError"]


class RadioError(RuntimeError):
    pass


@dataclass(frozen=True)
class RadioParams:
    channel: int = 18
    air_rate_kbps: float = 2.4
    network: int = 1
    power_dbm: int = 13

    @classmethod
    def from_config(cls, cfg: RadioConfig) -> "RadioParams":
        return cls(cfg.channel, cfg.air_rate_kbps, cfg.network, cfg.power_dbm)


@dataclass(frozen=True)
class RxFrame:
    data: bytes
    rssi: int | None = None
    snr: float | None = None


class Radio(Protocol):
    params: RadioParams

    async def open(self, params: RadioParams) -> None: ...

    async def configure(self, params: RadioParams) -> None: ...

    async def send(self, data: bytes) -> float:
        """Trasmette e restituisce il tempo in aria stimato (secondi)."""
        ...

    async def receive(self) -> RxFrame: ...

    async def close(self) -> None: ...
