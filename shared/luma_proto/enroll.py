"""Formato dell'abbinamento dei nodi (condiviso con il backend).

Il nodo genera un codice di 6 cifre, lo mostra sull'e-ink e chiama::

    POST {hub}/api/v1/nodes/enroll
    {"code": "123456", "hardware": "Raspberry Pi Zero 2 W Rev 1.0", "version": "0.1.0", "mac_hint": "ab:cd:ef"}
    -> 201 {"claim_id": "...", "poll_after_s": 3}

poi interroga::

    GET {hub}/api/v1/nodes/enroll/{claim_id}
    -> 200 {"status": "pending"}
    -> 200 {"status": "rejected"}
    -> 200 {"status": "approved", "credentials": {
            "node_id": "n2",
            "mqtt": {"host": "...", "port": 1883, "username": "n2", "password": "..."},
            "lora": {"network": 1, "addr": 2, "key_b64": "<16 byte in base64>"} | null,
            "api_token": "...",   # per mandare video e clip all'hub
            "config": {...configurazione completa...}}}
    -> 404 se la richiesta è scaduta o sconosciuta: il nodo ricomincia con un codice nuovo.
"""

from __future__ import annotations

import base64
import binascii
import secrets
from dataclasses import asdict, dataclass
from typing import Any

from .schema import iter_errors

__all__ = [
    "EnrollRequest",
    "EnrollClaim",
    "MqttCredentials",
    "LoraCredentials",
    "Credentials",
    "EnrollStatus",
    "EnrollFormatError",
    "new_code",
]


class EnrollFormatError(ValueError):
    pass


def new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


@dataclass(frozen=True)
class EnrollRequest:
    code: str
    hardware: str
    version: str
    mac_hint: str | None = None

    def to_json(self) -> dict[str, Any]:
        if not (len(self.code) == 6 and self.code.isdigit()):
            raise EnrollFormatError("il codice deve avere 6 cifre")
        return asdict(self)


@dataclass(frozen=True)
class EnrollClaim:
    claim_id: str
    poll_after_s: float = 3.0

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> EnrollClaim:
        try:
            return cls(str(d["claim_id"]), float(d.get("poll_after_s", 3)))
        except (KeyError, TypeError, ValueError) as exc:
            raise EnrollFormatError(f"risposta di abbinamento non valida: {exc}") from exc


@dataclass(frozen=True)
class MqttCredentials:
    host: str
    port: int
    username: str
    password: str


@dataclass(frozen=True)
class LoraCredentials:
    network: int
    addr: int
    key: bytes

    @property
    def key_b64(self) -> str:
        return base64.b64encode(self.key).decode("ascii")

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> LoraCredentials:
        raw = d.get("key_b64", d.get("key"))
        try:
            key = base64.b64decode(str(raw), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise EnrollFormatError("chiave radio non in base64") from exc
        if len(key) != 16:
            raise EnrollFormatError("la chiave radio deve essere di 16 byte")
        network, addr = int(d["network"]), int(d["addr"])
        if not (0 <= network <= 255 and 1 <= addr <= 254):
            raise EnrollFormatError("rete o indirizzo radio fuori intervallo")
        return cls(network, addr, key)

    def to_json(self) -> dict[str, Any]:
        return {"network": self.network, "addr": self.addr, "key_b64": self.key_b64}


@dataclass(frozen=True)
class Credentials:
    node_id: str
    mqtt: MqttCredentials | None
    lora: LoraCredentials | None
    config: dict[str, Any] | None
    api_token: str | None = None

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> Credentials:
        try:
            node_id = str(d["node_id"])
            m = d.get("mqtt")
            mqtt = (
                MqttCredentials(str(m["host"]), int(m.get("port", 1883)), str(m["username"]), str(m["password"]))
                if m
                else None
            )
            lora = LoraCredentials.from_json(d["lora"]) if d.get("lora") else None
        except (KeyError, TypeError, ValueError) as exc:
            raise EnrollFormatError(f"credenziali non valide: {exc}") from exc
        config = d.get("config")
        if config is not None:
            errors = iter_errors(config)
            if errors:
                raise EnrollFormatError("configurazione iniziale non valida: " + "; ".join(errors))
        if not node_id or "/" in node_id or "+" in node_id or "#" in node_id:
            raise EnrollFormatError("identificativo del nodo non valido")
        return cls(node_id, mqtt, lora, config, d.get("api_token"))

    def to_json(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "mqtt": asdict(self.mqtt) if self.mqtt else None,
            "lora": self.lora.to_json() if self.lora else None,
            "config": self.config,
            "api_token": self.api_token,
        }


@dataclass(frozen=True)
class EnrollStatus:
    status: str
    credentials: Credentials | None = None

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> EnrollStatus:
        status = d.get("status")
        if status not in ("pending", "approved", "rejected"):
            raise EnrollFormatError(f"stato di abbinamento sconosciuto: {status!r}")
        creds = None
        if status == "approved":
            if not d.get("credentials"):
                raise EnrollFormatError("abbinamento approvato senza credenziali")
            creds = Credentials.from_json(d["credentials"])
        return cls(status, creds)
