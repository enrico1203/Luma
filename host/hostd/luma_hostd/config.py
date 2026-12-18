"""Configurazione da variabili d'ambiente (file /etc/luma/hostd.env)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _targets(raw: str) -> list[tuple[str, int]]:
    out = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        host, _, port = item.rpartition(":")
        if host and port.isdigit():
            out.append((host.strip("[]"), int(port)))
    return out


@dataclass
class Config:
    socket_path: str = "/run/luma/hostd.sock"
    socket_group: str = "luma"
    socket_mode: int = 0o660
    # Radice del filesystem per /sys, /proc e /boot: cambia solo nei test.
    root: str = "/"
    grace_s: float = 30.0
    poll_s: float = 5.0
    probe_interval_s: float = 10.0
    probe_timeout_s: float = 2.0
    probe_targets: list[tuple[str, int]] = field(
        default_factory=lambda: [("1.1.1.1", 443), ("9.9.9.9", 443), ("8.8.8.8", 53)]
    )
    x_display: str = ":0"
    xauthority: str = "/home/dietpi/.Xauthority"
    brightness: str = "auto"  # auto | sysfs | ddcutil | xrandr | none
    ddc_bus: str = ""
    kiosk_unit: str = "luma-kiosk.service"
    compose_dir: str = "/opt/luma"
    compose_project: str = "luma"
    compose_files: list[str] = field(default_factory=lambda: ["compose.yaml"])
    health_timeout_s: float = 180.0
    state_dir: str = "/var/lib/luma/hostd"
    nm_conn_dir: str = "/etc/NetworkManager/system-connections"
    power_delay_s: float = 2.0

    def path(self, p: str) -> str:
        """Percorso assoluto sotto la radice configurata."""
        return os.path.join(self.root, p.lstrip("/"))

    @classmethod
    def from_env(cls) -> Config:
        c = cls()
        c.socket_path = _env("LUMA_HOSTD_SOCKET", c.socket_path)
        c.socket_group = _env("LUMA_HOSTD_SOCKET_GROUP", c.socket_group)
        c.socket_mode = int(_env("LUMA_HOSTD_SOCKET_MODE", "0660"), 8)
        c.root = _env("LUMA_HOSTD_ROOT", c.root)
        c.grace_s = _float("LUMA_HOSTD_GRACE_S", c.grace_s)
        c.poll_s = _float("LUMA_HOSTD_POLL_S", c.poll_s)
        c.probe_interval_s = _float("LUMA_HOSTD_PROBE_INTERVAL_S", c.probe_interval_s)
        c.probe_timeout_s = _float("LUMA_HOSTD_PROBE_TIMEOUT_S", c.probe_timeout_s)
        if "LUMA_HOSTD_PROBE_TARGETS" in os.environ:
            c.probe_targets = _targets(os.environ["LUMA_HOSTD_PROBE_TARGETS"])
        c.x_display = _env("LUMA_HOSTD_X_DISPLAY", c.x_display)
        c.xauthority = _env("LUMA_HOSTD_XAUTHORITY", c.xauthority)
        c.brightness = _env("LUMA_HOSTD_BRIGHTNESS", c.brightness)
        c.ddc_bus = _env("LUMA_HOSTD_DDC_BUS", c.ddc_bus)
        c.kiosk_unit = _env("LUMA_HOSTD_KIOSK_UNIT", c.kiosk_unit)
        c.compose_dir = _env("LUMA_HOSTD_COMPOSE_DIR", c.compose_dir)
        c.compose_project = _env("LUMA_HOSTD_COMPOSE_PROJECT", c.compose_project)
        if "LUMA_HOSTD_COMPOSE_FILES" in os.environ:
            c.compose_files = [f for f in os.environ["LUMA_HOSTD_COMPOSE_FILES"].split(":") if f]
        c.health_timeout_s = _float("LUMA_HOSTD_HEALTH_TIMEOUT_S", c.health_timeout_s)
        c.state_dir = _env("LUMA_HOSTD_STATE_DIR", c.state_dir)
        c.nm_conn_dir = _env("LUMA_HOSTD_NM_CONN_DIR", c.nm_conn_dir)
        c.power_delay_s = _float("LUMA_HOSTD_POWER_DELAY_S", c.power_delay_s)
        return c
