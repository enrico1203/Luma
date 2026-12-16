"""Azioni sul sistema del nodo: riavvio, finestra WiFi, indirizzo IP.

``SimSystem`` registra le azioni senza toccare la macchina: lo usano i nodi
simulati e i test.
"""

from __future__ import annotations

import asyncio
import logging
import socket
import subprocess

log = logging.getLogger(__name__)

__all__ = ["System", "RealSystem", "SimSystem", "RestartRequested"]


class RestartRequested(Exception):
    """Il programma deve ripartire (riavvio simulato o cambio di uplink)."""


class System:
    async def reboot(self) -> None:  # pragma: no cover - interfaccia
        raise NotImplementedError

    async def wifi(self, on: bool) -> None:  # pragma: no cover
        raise NotImplementedError

    def ip_address(self, probe_host: str | None = None) -> str | None:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                # nessun pacchetto parte: serve solo a scegliere l'interfaccia
                s.connect((probe_host or "192.0.2.1", 9))
                ip = s.getsockname()[0]
                return None if ip.startswith("0.") else ip
        except OSError:
            return None

    def hardware(self) -> str:
        try:
            with open("/proc/device-tree/model", encoding="utf-8") as fh:
                return fh.read().strip("\x00\n ")
        except OSError:
            return "sconosciuto"

    def mac_hint(self) -> str | None:
        try:
            with open("/sys/class/net/wlan0/address", encoding="ascii") as fh:
                mac = fh.read().strip()
            return mac[-8:]  # solo gli ultimi tre byte: bastano a riconoscere il nodo
        except OSError:
            return None


class RealSystem(System):
    def __init__(self, allow_wifi_off: bool = True):
        self.allow_wifi_off = allow_wifi_off

    async def reboot(self) -> None:
        log.warning("riavvio richiesto dall'hub")
        await asyncio.to_thread(subprocess.run, ["systemctl", "reboot"], check=False)

    async def wifi(self, on: bool) -> None:
        if not on and not self.allow_wifi_off:
            return
        await asyncio.to_thread(subprocess.run, ["nmcli", "radio", "wifi", "on" if on else "off"], check=False)


class SimSystem(System):
    def __init__(self, hardware: str = "Nodo simulato"):
        self.actions: list[tuple[str, object]] = []
        self.wifi_on = True
        self._hardware = hardware

    async def reboot(self) -> None:
        self.actions.append(("reboot", None))
        raise RestartRequested("riavvio simulato")

    async def wifi(self, on: bool) -> None:
        self.actions.append(("wifi", on))
        self.wifi_on = on

    def hardware(self) -> str:
        return self._hardware

    def mac_hint(self) -> str | None:
        return None
