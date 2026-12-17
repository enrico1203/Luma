"""Comandi di sim-hostd. Le risposte hanno la stessa forma di luma-hostd."""

from __future__ import annotations

import copy
import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Any

from luma_hostd import errors
from luma_hostd.errors import HostdError
from luma_hostd.netstate import NetworkStateTracker, iso
from luma_hostd.protocol import SERVICES

from . import __version__
from .state import DEFAULT_STATE, SCENARIOS, merge, validate_patch

log = logging.getLogger("sim_hostd")

UPDATE_SERVICES = ("backend", "web", "mqtt", "media", "voice", "cloudflared")


class SimHostd:
    def __init__(self, sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic):
        self._sleep = sleep
        self._clock = clock
        self._lock = threading.RLock()
        self.state: dict[str, Any] = copy.deepcopy(DEFAULT_STATE)
        self.tracker = NetworkStateTracker(grace_s=self.state["grace_s"], clock=clock)
        self.events: deque[dict[str, Any]] = deque(maxlen=200)
        self.job: dict[str, Any] = {"state": "idle"}
        self.started = time.time()
        self.scenario = "normale"
        self._wifi_busy = threading.Lock()
        self._stop = threading.Event()
        self.sample()

    # -- controllo (HTTP o file)

    def reset(self, scenario: str = "normale", fresh: bool | None = None) -> dict[str, Any]:
        """Riparte da uno scenario.

        Lo stato di rete calcolato continua da quello di prima, così passare da
        `normale` a `cavo_staccato` fa scorrere i 30 secondi come sul Pi. Solo
        `prima_accensione` (o `fresh=True`) riparte come un hub appena acceso.
        """
        if scenario not in SCENARIOS:
            raise ValueError(f"scenario sconosciuto: {scenario}")
        if fresh is None:
            fresh = scenario == "prima_accensione"
        with self._lock:
            self.state = merge(DEFAULT_STATE, SCENARIOS[scenario])
            if fresh:
                self.tracker = NetworkStateTracker(grace_s=self.state["grace_s"], clock=self._clock)
            else:
                self.tracker.grace_s = float(self.state["grace_s"])
            self.job = {"state": "idle"}
            self.scenario = scenario
            self._record("control", {"scenario": scenario})
            self.sample()
            return self.public_state()

    def patch(self, patch: dict[str, Any]) -> dict[str, Any]:
        validate_patch(patch)
        with self._lock:
            self.state = merge(self.state, patch)
            self.tracker.grace_s = float(self.state["grace_s"])
            self.scenario = "personalizzato"
            self._record("control", {"patch": sorted(patch)})
            self.sample()
            return self.public_state()

    def public_state(self) -> dict[str, Any]:
        with self._lock:
            s = copy.deepcopy(self.state)
            return {
                "scenario": self.scenario,
                "scenarios": sorted(SCENARIOS),
                "state": s,
                "network": self._network_locked(),
                "update_job": dict(self.job),
            }

    def _record(self, kind: str, data: dict[str, Any]) -> None:
        self.events.append({"ts": iso(time.time()), "kind": kind, **data})

    # -- rete

    def _visible(self) -> dict[str, dict[str, Any]]:
        return {n["ssid"]: n for n in self.state["networks"]}

    def _wifi_connected(self) -> str | None:
        w = self.state["wifi"]
        ssid = w.get("connected_ssid")
        if not w["hardware"] or not ssid:
            return None
        return ssid if ssid in self._visible() else None

    def _autoconnect_locked(self) -> None:
        w = self.state["wifi"]
        if not w["hardware"] or not w.get("autoconnect") or self._wifi_connected():
            return
        if self.state["ethernet"]["connected"] and self.state["ethernet"]["present"]:
            return
        visible = self._visible()
        cands = [visible[s] for s in self.state["saved"] if s in visible]
        if cands:
            best = max(cands, key=lambda n: n.get("signal", 0))
            w["connected_ssid"] = best["ssid"]
            self._record("auto", {"wifi_connected": best["ssid"]})

    def sample(self) -> dict[str, Any]:
        with self._lock:
            self._autoconnect_locked()
            eth = self.state["ethernet"]
            eth_up = bool(eth["present"] and eth["connected"])
            wifi_ssid = self._wifi_connected()
            link = eth_up or wifi_ssid is not None
            internet = link and bool(self.state["internet"])
            self.tracker.update(link, internet)
            return self._network_locked()

    def _network_locked(self) -> dict[str, Any]:
        st = self.tracker.snapshot()
        eth = self.state["ethernet"]
        eth_up = bool(eth["present"] and eth["connected"])
        w = self.state["wifi"]
        ssid = self._wifi_connected()
        link = eth_up or ssid is not None
        if w["hardware"]:
            net = self._visible().get(ssid) if ssid else None
            wifi: dict[str, Any] = {
                "available": True,
                "managed": True,
                "reason": None,
                "interface": w["interface"],
                "connected": ssid is not None,
                "ssid": ssid,
                "signal": net["signal"] if net else None,
                "saved": sorted(self.state["saved"]),
            }
            if ssid:
                wifi["addresses"] = [w["address"]]
        else:
            wifi = {
                "available": False,
                "managed": True,
                "reason": w["unavailable_reason"],
                "interface": None,
                "connected": False,
                "ssid": None,
                "signal": None,
                "saved": [],
            }
        reachable = link and bool(self.state["internet"])
        return {
            **st,
            "primary": "ethernet" if eth_up else ("wifi" if ssid else None),
            "backend": "simulator",
            "ethernet": {
                "present": bool(eth["present"]),
                "connected": eth_up,
                "interfaces": [
                    {
                        "name": eth["interface"],
                        "carrier": eth_up,
                        "operstate": "up" if eth_up else "down",
                        "speed_mbps": eth["speed_mbps"] if eth_up else None,
                        "addresses": [eth["address"]] if eth_up else [],
                    }
                ]
                if eth["present"]
                else [],
            },
            "wifi": wifi,
            "internet": {
                "reachable": reachable,
                "checked_at": iso(time.time()),
                "latency_ms": 12.0 if reachable else None,
                "target": "192.0.2.53:443" if reachable else None,
            },
        }

    def run_monitor(self, interval: float = 1.0) -> None:
        while not self._stop.wait(interval):
            try:
                self.sample()
            except Exception:  # noqa: BLE001
                log.exception("campionamento non riuscito")

    def start_monitor(self) -> threading.Thread:
        t = threading.Thread(target=self.run_monitor, daemon=True, name="sim-monitor")
        t.start()
        return t

    def stop(self) -> None:
        self._stop.set()

    def _require_wifi(self) -> None:
        w = self.state["wifi"]
        if not w["hardware"]:
            msg = {
                "disabled_in_config": "Il WiFi è disattivato nella configurazione di avvio dell'hub",
                "network_manager_missing": "Gestione del WiFi non disponibile: NetworkManager non è installato",
            }.get(w["unavailable_reason"], "Questo hub non ha un'interfaccia WiFi")
            raise HostdError(errors.WIFI_UNAVAILABLE, msg, {"reason": w["unavailable_reason"]})

    # -- comandi

    def cmd_network_status(self) -> dict[str, Any]:
        self._record("cmd", {"cmd": "network_status"})
        return self.sample()

    def cmd_wifi_scan(self) -> dict[str, Any]:
        self._record("cmd", {"cmd": "wifi_scan"})
        with self._lock:
            self._require_wifi()
            delay = float(self.state["scan_delay_s"])
        self._sleep(delay)
        with self._lock:
            current = self._wifi_connected()
            saved = set(self.state["saved"])
            nets = []
            for n in self.state["networks"]:
                if n.get("hidden"):
                    continue
                sec = n.get("security") or "open"
                nets.append(
                    {
                        "ssid": n["ssid"],
                        "signal": int(n.get("signal", 50)),
                        "security": sec,
                        "secure": sec != "open",
                        "frequency_mhz": n.get("frequency_mhz"),
                        "in_use": n["ssid"] == current,
                        "saved": n["ssid"] in saved,
                    }
                )
        nets.sort(key=lambda n: (not n["in_use"], -n["signal"], n["ssid"]))
        return {"networks": nets}

    def cmd_wifi_connect(self, ssid: str, password: str = "", hidden: bool = False) -> dict[str, Any]:
        self._record("cmd", {"cmd": "wifi_connect", "ssid": ssid, "hidden": hidden})
        if not self._wifi_busy.acquire(blocking=False):
            raise HostdError(errors.BUSY, "Un'altra connessione WiFi è in corso")
        try:
            with self._lock:
                self._require_wifi()
                net = self._visible().get(ssid)
                delay = float(self.state["connect_delay_s"])
                if net is None or (net.get("hidden") and not hidden):
                    if not hidden:
                        raise HostdError(errors.NETWORK_NOT_FOUND, "Rete WiFi non trovata", {"ssid": ssid})
                secure = net is not None and (net.get("security") or "open") != "open"
                if not hidden and secure and not password:
                    raise HostdError(errors.WRONG_PASSWORD, "Questa rete richiede una password")
            self._sleep(delay)
            with self._lock:
                net = self._visible().get(ssid)
                if net is None:
                    raise HostdError(errors.NETWORK_NOT_FOUND, "Rete WiFi non trovata", {"ssid": ssid})
                expected = net.get("password") or ""
                if password != expected:
                    raise HostdError(errors.WRONG_PASSWORD, "Password WiFi errata", {"ssid": ssid})
                self.state["wifi"]["connected_ssid"] = ssid
                if ssid not in self.state["saved"]:
                    self.state["saved"].append(ssid)
                self.sample()
                return {"connected": True, "ssid": ssid, "interface": self.state["wifi"]["interface"]}
        finally:
            self._wifi_busy.release()

    def cmd_wifi_forget(self, ssid: str) -> dict[str, Any]:
        self._record("cmd", {"cmd": "wifi_forget", "ssid": ssid})
        with self._lock:
            self._require_wifi()
            if ssid not in self.state["saved"]:
                raise HostdError(errors.NETWORK_NOT_FOUND, "Nessuna rete salvata con questo nome", {"ssid": ssid})
            self.state["saved"] = [s for s in self.state["saved"] if s != ssid]
            if self.state["wifi"]["connected_ssid"] == ssid:
                self.state["wifi"]["connected_ssid"] = None
            self.sample()
            return {"forgotten": True, "ssid": ssid, "profiles": 1}

    def cmd_display_brightness(self, percent: int | None = None) -> dict[str, Any]:
        self._record("cmd", {"cmd": "display_brightness", "percent": percent})
        with self._lock:
            d = self.state["display"]
            if not d["brightness_supported"]:
                raise HostdError(
                    errors.UNSUPPORTED, "La luminosità di questo display non è regolabile dall'hub", {"hint": "H-03"}
                )
            if percent is not None:
                d["brightness"] = percent
            return {"percent": d["brightness"], "method": "simulator"}

    def cmd_display_power(self, on: bool | None = None) -> dict[str, Any]:
        self._record("cmd", {"cmd": "display_power", "on": on})
        with self._lock:
            if on is not None:
                self.state["display"]["on"] = on
            return {"on": self.state["display"]["on"], "method": "simulator"}

    def cmd_kiosk_restart(self) -> dict[str, Any]:
        self._record("cmd", {"cmd": "kiosk_restart"})
        return {"restarting": True, "unit": "luma-kiosk.service"}

    def cmd_service_restart(self, name: str) -> dict[str, Any]:
        self._record("cmd", {"cmd": "service_restart", "name": name})
        if name not in SERVICES:
            raise HostdError(errors.INVALID_ARGS, "Servizio non ammesso")
        return {"service": name, "status": "scheduled" if name == "backend" else "restarted"}

    def cmd_host_info(self) -> dict[str, Any]:
        self._record("cmd", {"cmd": "host_info"})
        with self._lock:
            h = self.state["host"]
            uptime = int(h["uptime_s"] + (time.time() - self.started))
            total, avail = h["mem_total_mb"], h["mem_available_mb"]
            return {
                "model": "Raspberry Pi 5 Model B (simulato)",
                "os": "Debian GNU/Linux 13 (trixie)",
                "kernel": "simulato",
                "arch": "aarch64",
                "uptime_s": uptime,
                "boot_time": iso(time.time() - uptime),
                "cpu_temp_c": h["cpu_temp_c"],
                "throttled": {"raw": "0x0", "flags": []},
                "load": [0.2, 0.15, 0.1],
                "memory": {
                    "total_mb": total,
                    "available_mb": avail,
                    "used_percent": round((total - avail) * 100 / total, 1),
                },
                "disks": [
                    {
                        "path": "/",
                        "total_gb": h["disk_total_gb"],
                        "free_gb": h["disk_free_gb"],
                        "used_percent": round((h["disk_total_gb"] - h["disk_free_gb"]) * 100 / h["disk_total_gb"], 1),
                    }
                ],
                "hostd_version": f"sim-{__version__}",
                "network_backend": "simulator",
                "brightness_method": "simulator" if self.state["display"]["brightness_supported"] else "none",
            }

    def cmd_update_check(self) -> dict[str, Any]:
        self._record("cmd", {"cmd": "update_check"})
        with self._lock:
            avail = bool(self.state["update"]["available"])
            services = []
            for s in UPDATE_SERVICES:
                cur = "sha256:" + "a" * 64
                rem = ("sha256:" + "b" * 64) if avail and s in ("backend", "web") else cur
                services.append(
                    {
                        "service": s,
                        "image": f"ghcr.io/esempio/luma-{s}:latest",
                        "current_digest": cur,
                        "remote_digest": rem,
                        "update_available": rem != cur,
                    }
                )
            return {
                "checked_at": iso(time.time()),
                "update_available": any(x["update_available"] for x in services),
                "services": services,
                "last_update": dict(self.job),
            }

    def cmd_update_apply(self) -> dict[str, Any]:
        self._record("cmd", {"cmd": "update_apply"})
        with self._lock:
            if self.job.get("state") == "running":
                raise HostdError(errors.BUSY, "Un aggiornamento è già in corso")
            self.job = {"state": "running", "step": "start", "started_at": iso(time.time())}
            job = dict(self.job)
        threading.Thread(target=self._run_update, daemon=True, name="sim-update").start()
        return job

    def _run_update(self) -> None:
        u = self.state["update"]
        steps = ["pull", "up", "health"]
        pause = float(u["duration_s"]) / (len(steps) + 1)
        for step in steps:
            with self._lock:
                self.job["step"] = step
            self._sleep(pause)
        with self._lock:
            now = iso(time.time())
            if not u["available"]:
                self.job.update(state="up_to_date", step="done", finished_at=now, changed=[])
            elif u["fail_health"]:
                self.job.update(
                    state="rolled_back",
                    step="done",
                    finished_at=now,
                    changed=["backend", "web"],
                    health={"backend": "unhealthy", "web": "healthy"},
                    health_after_rollback={"backend": "healthy", "web": "healthy"},
                )
            else:
                self.job.update(
                    state="succeeded",
                    step="done",
                    finished_at=now,
                    changed=["backend", "web"],
                    health={"backend": "healthy", "web": "healthy"},
                )
                self.state["update"]["available"] = False

    def cmd_reboot(self) -> dict[str, Any]:
        self._record("cmd", {"cmd": "reboot"})
        return {"action": "reboot", "in_s": 2.0}

    def cmd_shutdown(self) -> dict[str, Any]:
        self._record("cmd", {"cmd": "shutdown"})
        return {"action": "shutdown", "in_s": 2.0}
