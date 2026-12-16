"""Informazioni sull'host, servizi compose, kiosk, riavvio e spegnimento."""

from __future__ import annotations

import os
import platform
import re
import shutil
import threading
import time
from collections.abc import Callable
from typing import Any

from . import errors
from .config import Config
from .errors import HostdError
from .netstate import iso
from .protocol import SERVICES
from .runner import Runner

THROTTLE_BITS = {
    0: "under_voltage",
    1: "freq_capped",
    2: "throttled",
    3: "soft_temp_limit",
    16: "under_voltage_occurred",
    17: "freq_capped_occurred",
    18: "throttled_occurred",
    19: "soft_temp_limit_occurred",
}


def _read(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def compose_base(cfg: Config) -> list[str]:
    argv = ["docker", "compose", "--project-name", cfg.compose_project, "--project-directory", cfg.compose_dir]
    for f in cfg.compose_files:
        argv += ["--file", os.path.join(cfg.compose_dir, f)]
    return argv


class System:
    def __init__(self, cfg: Config, runner: Runner, defer: Callable[[float, Callable[[], None]], None] | None = None):
        self.cfg = cfg
        self.runner = runner
        self._defer = defer or _defer_thread

    def host_info(self) -> dict[str, Any]:
        p = self.cfg.path
        model = (_read(p("/proc/device-tree/model")) or "").strip("\x00\n ") or None
        os_name = None
        osr = _read(p("/etc/os-release")) or ""
        m = re.search(r'^PRETTY_NAME="?([^"\n]*)"?', osr, re.M)
        if m:
            os_name = m.group(1)
        temp = None
        t = _read(p("/sys/class/thermal/thermal_zone0/temp"))
        if t and t.strip().lstrip("-").isdigit():
            temp = round(int(t.strip()) / 1000, 1)
        uptime = None
        u = _read(p("/proc/uptime"))
        if u:
            uptime = int(float(u.split()[0]))
        mem: dict[str, Any] = {}
        mi = _read(p("/proc/meminfo")) or ""
        vals = {k: int(v) for k, v in re.findall(r"^(\w+):\s+(\d+) kB", mi, re.M)}
        if "MemTotal" in vals:
            total = vals["MemTotal"]
            avail = vals.get("MemAvailable", vals.get("MemFree", 0))
            mem = {
                "total_mb": total // 1024,
                "available_mb": avail // 1024,
                "used_percent": round((total - avail) * 100 / total, 1) if total else None,
            }
        disks = []
        for path in ("/", self.cfg.compose_dir):
            full = p(path)
            if not os.path.exists(full) or any(d["path"] == path for d in disks):
                continue
            du = shutil.disk_usage(full)
            disks.append(
                {
                    "path": path,
                    "total_gb": round(du.total / 1e9, 1),
                    "free_gb": round(du.free / 1e9, 1),
                    "used_percent": round(du.used * 100 / du.total, 1) if du.total else None,
                }
            )
        load = None
        la = _read(p("/proc/loadavg"))
        if la:
            load = [float(x) for x in la.split()[:3]]
        return {
            "model": model,
            "os": os_name,
            "kernel": platform.release(),
            "arch": platform.machine(),
            "uptime_s": uptime,
            "boot_time": iso(time.time() - uptime) if uptime is not None else None,
            "cpu_temp_c": temp,
            "throttled": self._throttled(),
            "load": load,
            "memory": mem,
            "disks": disks,
        }

    def _throttled(self) -> dict[str, Any] | None:
        if not self.runner.which("vcgencmd"):
            return None
        try:
            r = self.runner.run(["vcgencmd", "get_throttled"], timeout=5)
        except HostdError:
            return None
        m = re.search(r"throttled=(0x[0-9a-fA-F]+)", r.stdout)
        if not r.ok or not m:
            return None
        v = int(m.group(1), 16)
        return {"raw": m.group(1), "flags": [n for b, n in THROTTLE_BITS.items() if v & (1 << b)]}

    # -- servizi

    def kiosk_restart(self) -> dict[str, Any]:
        r = self.runner.run(["systemctl", "restart", "--no-block", self.cfg.kiosk_unit], timeout=20)
        if not r.ok:
            raise HostdError(
                errors.COMMAND_FAILED,
                "Riavvio del display non riuscito",
                {"detail": r.stderr.strip()[:200]},
            )
        return {"restarting": True, "unit": self.cfg.kiosk_unit}

    def service_restart(self, name: str) -> dict[str, Any]:
        if name not in SERVICES:  # già validato, ma non si passa mai un nome libero a docker
            raise HostdError(errors.INVALID_ARGS, "Servizio non ammesso")
        argv = compose_base(self.cfg) + ["restart", name]
        if name == "backend":
            # Il backend è il chiamante: prima la risposta, poi il riavvio.
            self._defer(1.0, lambda: self.runner.run(argv, timeout=120))
            return {"service": name, "status": "scheduled"}
        r = self.runner.run(argv, timeout=120)
        if not r.ok:
            raise HostdError(
                errors.COMMAND_FAILED,
                "Riavvio del servizio non riuscito",
                {"service": name, "detail": r.stderr.strip()[:300]},
            )
        return {"service": name, "status": "restarted"}

    # -- alimentazione

    def power(self, action: str) -> dict[str, Any]:
        verb = {"reboot": "reboot", "shutdown": "poweroff"}[action]
        delay = self.cfg.power_delay_s
        self._defer(delay, lambda: self.runner.run(["systemctl", verb], timeout=30))
        return {"action": action, "in_s": delay}


def _defer_thread(delay: float, fn: Callable[[], None]) -> None:
    def run() -> None:
        time.sleep(delay)
        try:
            fn()
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=run, daemon=True).start()
