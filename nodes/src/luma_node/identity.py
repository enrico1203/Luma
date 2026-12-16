"""Identità del nodo ricevuta all'abbinamento (``identity.json``, permessi 0600)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from luma_proto.enroll import Credentials, LoraCredentials, MqttCredentials

from .storage import DataDir, read_json, write_json

__all__ = ["Identity", "load_identity", "save_identity", "identity_from_preset"]


@dataclass(frozen=True)
class Identity:
    node_id: str
    mqtt: MqttCredentials | None
    lora: LoraCredentials | None
    hub_url: str | None = None
    api_token: str | None = None  # per mandare video e clip all'hub

    def to_json(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "mqtt": self.mqtt.__dict__ if self.mqtt else None,
            "lora": self.lora.to_json() if self.lora else None,
            "hub_url": self.hub_url,
            "api_token": self.api_token,
        }

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> Identity:
        creds = Credentials.from_json({**d, "config": None})
        return cls(creds.node_id, creds.mqtt, creds.lora, d.get("hub_url"), creds.api_token)


def load_identity(data: DataDir) -> Identity | None:
    d = read_json(data.identity)
    return Identity.from_json(d) if d else None


def save_identity(data: DataDir, ident: Identity) -> None:
    write_json(data.identity, ident.to_json(), private=True)


def identity_from_preset(p: dict[str, str]) -> tuple[Identity, dict | None]:
    """Identità dalle variabili ``LUMA_*`` (nodi simulati senza abbinamento)."""
    mqtt = None
    if p.get("mqtt_host"):
        mqtt = MqttCredentials(
            p["mqtt_host"], int(p.get("mqtt_port") or 1883), p.get("mqtt_username", ""), p.get("mqtt_password", "")
        )
    lora = None
    if p.get("lora_addr") and p.get("lora_key_b64"):
        lora = LoraCredentials.from_json(
            {"network": int(p.get("lora_network") or 1), "addr": int(p["lora_addr"]), "key_b64": p["lora_key_b64"]}
        )
    config = json.loads(p["config_json"]) if p.get("config_json") else None
    return Identity(p["node_id"], mqtt, lora), config
