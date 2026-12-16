"""Topic MQTT (contracts/mqtt.md)."""

from __future__ import annotations

PREFIX = "luma"


def node(node_id: str, leaf: str) -> str:
    return f"{PREFIX}/nodes/{node_id}/{leaf}"


def state(node_id: str) -> str:
    return node(node_id, "state")


def telemetry(node_id: str) -> str:
    return node(node_id, "telemetry")


def event(node_id: str) -> str:
    return node(node_id, "event")


def config_set(node_id: str) -> str:
    return node(node_id, "config/set")


def config_applied(node_id: str) -> str:
    return node(node_id, "config/applied")


def cmd(node_id: str) -> str:
    return node(node_id, "cmd")


def cmd_result(node_id: str) -> str:
    return node(node_id, "cmd/result")


def gateway_peers(gateway_id: str) -> str:
    return f"{PREFIX}/gateways/{gateway_id}/peers"


def gateway_stats(gateway_id: str) -> str:
    return f"{PREFIX}/gateways/{gateway_id}/stats"


COMMAND_NAMES = ("eink_page", "eink_refresh", "reboot", "wifi_window", "read_now", "camera_snapshot")
EVENT_TYPES = ("motion", "sensor_error", "extreme", "boot")
