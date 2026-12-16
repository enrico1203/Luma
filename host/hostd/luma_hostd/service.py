"""I comandi di luma-hostd, uno per metodo `cmd_<nome>`."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from . import __version__
from .config import Config
from .display import Display
from .netstate import InternetProbe, NetworkStateTracker
from .network import NetworkManagerBackend, SysfsBackend, addresses, list_interfaces, pick_backend
from .runner import Runner
from .system import System
from .update import UpdateManager

log = logging.getLogger("luma_hostd.service")


class Hostd:
    def __init__(
        self,
        cfg: Config,
        runner: Runner | None = None,
        probe: InternetProbe | None = None,
        tracker: NetworkStateTracker | None = None,
        system: System | None = None,
        updater: UpdateManager | None = None,
    ):
        self.cfg = cfg
        self.runner = runner or Runner()
        self.probe = probe or InternetProbe(
            cfg.probe_targets, timeout_s=cfg.probe_timeout_s, interval_s=cfg.probe_interval_s
        )
        self.tracker = tracker or NetworkStateTracker(grace_s=cfg.grace_s)
        self.display = Display(cfg, self.runner)
        self.system = system or System(cfg, self.runner)
        self.updater = updater or UpdateManager(cfg, self.runner)
        self._net_lock = threading.Lock()
        self._wifi_lock = threading.Lock()
        self._backend: SysfsBackend | NetworkManagerBackend | None = None
        self._backend_checked = 0.0
        self._last_sample: dict[str, Any] | None = None
        self._stop = threading.Event()

    # -- rete

    def backend(self) -> SysfsBackend | NetworkManagerBackend:
        now = time.monotonic()
        if self._backend is None or now - self._backend_checked > 30:
            b = pick_backend(self.cfg, self.runner)
            if self._backend is None or b.name != self._backend.name:
                log.info("backend di rete: %s", b.name)
                self._backend = b
            self._backend_checked = now
        return self._backend

    def sample(self, force_probe: bool = False) -> dict[str, Any]:
        with self._net_lock:
            ifaces = list_interfaces(self.cfg)
            backend = self.backend()
            eth = [i for i in ifaces if i["kind"] == "ethernet"]
            for i in eth:
                i["addresses"] = addresses(self.runner, i["name"]) if i["carrier"] else []
            eth_up = any(i["carrier"] for i in eth)
            try:
                wifi = backend.wifi_status(ifaces)
            except Exception:  # noqa: BLE001 - lo stato della rete non deve mai fallire
                log.exception("lettura dello stato WiFi non riuscita")
                wifi = {
                    "available": False,
                    "managed": backend.managed,
                    "reason": "error",
                    "interface": None,
                    "connected": False,
                    "ssid": None,
                    "signal": None,
                    "saved": [],
                }
            if wifi.get("connected") and wifi.get("interface"):
                wifi["addresses"] = addresses(self.runner, wifi["interface"])
            link = eth_up or bool(wifi.get("connected"))
            if link:
                internet = self.probe.check(force=force_probe or self._link_changed(link))
            else:
                self.probe.mark_down()
                internet = False
            st = self.tracker.update(link, internet)
            primary = "ethernet" if eth_up else ("wifi" if wifi.get("connected") else None)
            result = {
                **st,
                "primary": primary,
                "backend": backend.name,
                "ethernet": {
                    "present": bool(eth),
                    "connected": eth_up,
                    "interfaces": [
                        {k: i[k] for k in ("name", "carrier", "operstate", "speed_mbps", "addresses")} for i in eth
                    ],
                },
                "wifi": wifi,
                "internet": self.probe.info(),
            }
            self._last_sample = result
            return result

    def _link_changed(self, link: bool) -> bool:
        prev = self._last_sample
        if prev is None:
            return True
        was = prev["ethernet"]["connected"] or prev["wifi"].get("connected")
        return bool(was) != link

    def run_monitor(self) -> None:
        """Campiona la rete ogni poll_s, così i 30 secondi scorrono anche senza richieste."""
        while not self._stop.wait(self.cfg.poll_s):
            try:
                self.sample()
            except Exception:  # noqa: BLE001
                log.exception("campionamento della rete non riuscito")

    def start_monitor(self) -> threading.Thread:
        t = threading.Thread(target=self.run_monitor, daemon=True, name="net-monitor")
        t.start()
        return t

    def stop(self) -> None:
        self._stop.set()

    # -- comandi

    def cmd_network_status(self) -> dict[str, Any]:
        return self.sample()

    def cmd_wifi_scan(self) -> dict[str, Any]:
        with self._wifi_lock:
            return self.backend().wifi_scan()

    def cmd_wifi_connect(self, ssid: str, password: str = "", hidden: bool = False) -> dict[str, Any]:
        with self._wifi_lock:
            result = self.backend().wifi_connect(ssid, password, hidden)
        self.sample(force_probe=True)
        return result

    def cmd_wifi_forget(self, ssid: str) -> dict[str, Any]:
        with self._wifi_lock:
            return self.backend().wifi_forget(ssid)

    def cmd_display_brightness(self, percent: int | None = None) -> dict[str, Any]:
        return self.display.brightness(percent)

    def cmd_display_power(self, on: bool | None = None) -> dict[str, Any]:
        return self.display.power(on)

    def cmd_kiosk_restart(self) -> dict[str, Any]:
        return self.system.kiosk_restart()

    def cmd_service_restart(self, name: str) -> dict[str, Any]:
        return self.system.service_restart(name)

    def cmd_host_info(self) -> dict[str, Any]:
        info = self.system.host_info()
        info["hostd_version"] = __version__
        info["network_backend"] = self.backend().name
        info["brightness_method"] = self.display.brightness_method()
        return info

    def cmd_update_check(self) -> dict[str, Any]:
        return self.updater.check()

    def cmd_update_apply(self) -> dict[str, Any]:
        return self.updater.apply()

    def cmd_reboot(self) -> dict[str, Any]:
        return self.system.power("reboot")

    def cmd_shutdown(self) -> dict[str, Any]:
        return self.system.power("shutdown")
