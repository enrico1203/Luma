"""Rete dell'host: Ethernet da /sys e `ip`, WiFi con NetworkManager se c'è.

Due backend:

- `NetworkManagerBackend`: usato quando `nmcli` esiste e NetworkManager è in
  esecuzione. Scansione, connessione e rimozione delle reti WiFi.
- `SysfsBackend`: sola lettura. Legge lo stato di Ethernet e WiFi senza
  cambiare nulla. Le operazioni WiFi rispondono `wifi_unavailable`.

La password WiFi non passa mai sulla riga di comando (sarebbe leggibile in
/proc da qualsiasi utente): si scrive un profilo keyfile 0600 nella cartella
di NetworkManager e lo si carica con `nmcli connection load`.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import uuid
from typing import Any

from . import errors
from .config import Config
from .errors import HostdError
from .runner import Runner

log = logging.getLogger("luma_hostd.network")

LUMA_PROFILE_PREFIX = "luma-wifi-"


# --- interfacce da /sys ----------------------------------------------------------


def _read(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return None


def list_interfaces(cfg: Config) -> list[dict[str, Any]]:
    """Interfacce fisiche (con `device`), esclusi bridge, docker, VPN e loopback."""
    base = cfg.path("/sys/class/net")
    out = []
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return out
    for name in names:
        d = os.path.join(base, name)
        if name == "lo" or not os.path.exists(os.path.join(d, "device")):
            continue
        wireless = os.path.isdir(os.path.join(d, "wireless")) or os.path.exists(os.path.join(d, "phy80211"))
        carrier = _read(os.path.join(d, "carrier")) == "1"
        operstate = _read(os.path.join(d, "operstate")) or "unknown"
        speed = None
        if carrier and not wireless:
            s = _read(os.path.join(d, "speed"))
            if s and s.lstrip("-").isdigit() and int(s) > 0:
                speed = int(s)
        out.append(
            {
                "name": name,
                "kind": "wifi" if wireless else "ethernet",
                "carrier": carrier,
                "operstate": operstate,
                "speed_mbps": speed,
            }
        )
    return out


def addresses(runner: Runner, ifname: str) -> list[str]:
    if not runner.which("ip"):
        return []
    try:
        r = runner.run(["ip", "-j", "addr", "show", "dev", ifname], timeout=5)
    except HostdError:
        return []
    if not r.ok:
        return []
    try:
        data = json.loads(r.stdout or "[]")
    except json.JSONDecodeError:
        return []
    out = []
    for entry in data:
        for a in entry.get("addr_info", []):
            if a.get("scope") == "global" and a.get("local"):
                out.append(f"{a['local']}/{a.get('prefixlen')}")
    return out


def wifi_disabled_in_config(cfg: Config) -> bool:
    for p in ("/boot/firmware/config.txt", "/boot/config.txt"):
        text = _read(cfg.path(p))
        if text is None:
            continue
        for line in text.splitlines():
            line = line.split("#", 1)[0].strip()
            if re.fullmatch(r"dtoverlay\s*=\s*(pi3-)?disable-wifi(,.*)?", line):
                return True
    return False


# --- backend ---------------------------------------------------------------------


class SysfsBackend:
    name = "sysfs"
    managed = False

    def __init__(self, cfg: Config, runner: Runner):
        self.cfg = cfg
        self.runner = runner

    def wifi_status(self, ifaces: list[dict[str, Any]]) -> dict[str, Any]:
        wl = [i for i in ifaces if i["kind"] == "wifi"]
        if not wl:
            reason = "disabled_in_config" if wifi_disabled_in_config(self.cfg) else "no_interface"
            return {
                "available": False,
                "managed": False,
                "reason": reason,
                "interface": None,
                "connected": False,
                "ssid": None,
                "signal": None,
                "saved": [],
            }
        i = wl[0]
        connected = i["carrier"] and i["operstate"] in ("up", "unknown")
        return {
            "available": True,
            "managed": False,
            "reason": "network_manager_missing",
            "interface": i["name"],
            "connected": connected,
            "ssid": None,
            "signal": None,
            "saved": [],
        }

    def _unavailable(self) -> HostdError:
        ifaces = list_interfaces(self.cfg)
        st = self.wifi_status(ifaces)
        if st["reason"] == "disabled_in_config":
            msg = "Il WiFi è disattivato nella configurazione di avvio dell'hub"
        elif st["reason"] == "no_interface":
            msg = "Questo hub non ha un'interfaccia WiFi"
        else:
            msg = "Gestione del WiFi non disponibile: NetworkManager non è installato"
        return HostdError(errors.WIFI_UNAVAILABLE, msg, {"reason": st["reason"]})

    def wifi_scan(self) -> dict[str, Any]:
        raise self._unavailable()

    def wifi_connect(self, ssid: str, password: str, hidden: bool) -> dict[str, Any]:
        raise self._unavailable()

    def wifi_forget(self, ssid: str) -> dict[str, Any]:
        raise self._unavailable()


def split_terse(line: str) -> list[str]:
    """Divide una riga di `nmcli -t -e yes` sui ':' non preceduti da '\\'."""
    out, cur, i = [], [], 0
    while i < len(line):
        c = line[i]
        if c == "\\" and i + 1 < len(line):
            cur.append(line[i + 1])
            i += 2
            continue
        if c == ":":
            out.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    out.append("".join(cur))
    return out


def keyfile_escape(value: str) -> str:
    """Escape per un valore di GKeyFile (formato keyfile di NetworkManager)."""
    out = value.replace("\\", "\\\\").replace("\n", "\\n").replace("\t", "\\t").replace("\r", "\\r")
    if out.startswith(" "):
        out = "\\s" + out[1:]
    return out


def ssid_bytes_list(ssid: str) -> str:
    # Lista di byte separati da ';': nessun problema di escape per nessun SSID.
    return ";".join(str(b) for b in ssid.encode("utf-8")) + ";"


def profile_name(ssid: str) -> str:
    return LUMA_PROFILE_PREFIX + hashlib.sha256(ssid.encode("utf-8")).hexdigest()[:12]


def build_keyfile(ssid: str, password: str, hidden: bool, conn_uuid: str) -> str:
    lines = [
        "[connection]",
        f"id={profile_name(ssid)}",
        f"uuid={conn_uuid}",
        "type=wifi",
        "autoconnect=true",
        "",
        "[wifi]",
        "mode=infrastructure",
        f"ssid={ssid_bytes_list(ssid)}",
        f"hidden={'true' if hidden else 'false'}",
        "",
    ]
    if password:
        lines += [
            "[wifi-security]",
            "key-mgmt=wpa-psk",
            "psk-flags=0",
            f"psk={keyfile_escape(password)}",
            "",
        ]
    lines += ["[ipv4]", "method=auto", "", "[ipv6]", "method=auto", "addr-gen-mode=default", ""]
    return "\n".join(lines)


class NetworkManagerBackend:
    name = "networkmanager"
    managed = True

    def __init__(self, cfg: Config, runner: Runner):
        self.cfg = cfg
        self.runner = runner
        self._lock = threading.Lock()

    # -- utilità

    def _nmcli(self, *args: str, timeout: float = 20) -> str:
        r = self.runner.run(["nmcli", *args], timeout=timeout)
        if not r.ok:
            raise HostdError(
                errors.COMMAND_FAILED,
                "NetworkManager ha rifiutato l'operazione",
                {"detail": (r.stderr or r.stdout).strip()[:300]},
            )
        return r.stdout

    def _wifi_device(self) -> str | None:
        out = self._nmcli("-t", "-e", "yes", "-f", "DEVICE,TYPE,STATE", "device")
        for line in out.splitlines():
            f = split_terse(line)
            if len(f) >= 3 and f[1] == "wifi":
                return f[0]
        return None

    def saved_networks(self) -> list[dict[str, str]]:
        out = self._nmcli("-t", "-e", "yes", "-f", "NAME,UUID,TYPE", "connection", "show")
        saved = []
        for line in out.splitlines():
            f = split_terse(line)
            if len(f) >= 3 and f[2] in ("802-11-wireless", "wifi"):
                ssid = self._nmcli("-g", "802-11-wireless.ssid", "connection", "show", "uuid", f[1]).strip()
                saved.append({"name": f[0], "uuid": f[1], "ssid": ssid.replace("\\:", ":")})
        return saved

    # -- stato

    def wifi_status(self, ifaces: list[dict[str, Any]]) -> dict[str, Any]:
        dev = self._wifi_device()
        if dev is None:
            reason = "disabled_in_config" if wifi_disabled_in_config(self.cfg) else "no_interface"
            return {
                "available": False,
                "managed": True,
                "reason": reason,
                "interface": None,
                "connected": False,
                "ssid": None,
                "signal": None,
                "saved": [],
            }
        ssid, signal = None, None
        out = self._nmcli("-t", "-e", "yes", "-f", "ACTIVE,SSID,SIGNAL", "device", "wifi", "list", "--rescan", "no")
        for line in out.splitlines():
            f = split_terse(line)
            if len(f) >= 3 and f[0] == "yes":
                ssid = f[1]
                signal = int(f[2]) if f[2].isdigit() else None
                break
        try:
            saved = sorted({s["ssid"] for s in self.saved_networks() if s["ssid"]})
        except HostdError:
            saved = []
        return {
            "available": True,
            "managed": True,
            "reason": None,
            "interface": dev,
            "connected": ssid is not None,
            "ssid": ssid,
            "signal": signal,
            "saved": saved,
        }

    def _require_device(self) -> str:
        dev = self._wifi_device()
        if dev is None:
            reason = "disabled_in_config" if wifi_disabled_in_config(self.cfg) else "no_interface"
            msg = (
                "Il WiFi è disattivato nella configurazione di avvio dell'hub"
                if reason == "disabled_in_config"
                else "Questo hub non ha un'interfaccia WiFi"
            )
            raise HostdError(errors.WIFI_UNAVAILABLE, msg, {"reason": reason})
        return dev

    # -- comandi

    def wifi_scan(self) -> dict[str, Any]:
        self._require_device()
        out = self._nmcli(
            "-t",
            "-e",
            "yes",
            "-f",
            "IN-USE,SSID,SIGNAL,SECURITY,FREQ",
            "device",
            "wifi",
            "list",
            "--rescan",
            "yes",
            timeout=30,
        )
        try:
            saved = {s["ssid"] for s in self.saved_networks()}
        except HostdError:
            saved = set()
        best: dict[str, dict[str, Any]] = {}
        for line in out.splitlines():
            f = split_terse(line)
            if len(f) < 5 or not f[1]:
                continue  # reti nascoste: non hanno nome
            security = f[3].strip()
            freq = re.match(r"\d+", f[4] or "")
            net = {
                "ssid": f[1],
                "signal": int(f[2]) if f[2].isdigit() else 0,
                "security": security if security and security != "--" else "open",
                "secure": bool(security and security != "--"),
                "frequency_mhz": int(freq.group()) if freq else None,
                "in_use": f[0].strip() == "*",
                "saved": f[1] in saved,
            }
            prev = best.get(net["ssid"])
            if prev is None or net["in_use"] or (not prev["in_use"] and net["signal"] > prev["signal"]):
                best[net["ssid"]] = net
        nets = sorted(best.values(), key=lambda n: (not n["in_use"], -n["signal"], n["ssid"]))
        return {"networks": nets}

    def wifi_connect(self, ssid: str, password: str, hidden: bool) -> dict[str, Any]:
        with self._lock:
            dev = self._require_device()
            if not hidden:
                visible = {n["ssid"]: n for n in self.wifi_scan()["networks"]}
                if ssid not in visible:
                    raise HostdError(errors.NETWORK_NOT_FOUND, "Rete WiFi non trovata", {"ssid": ssid})
                if visible[ssid]["secure"] and not password:
                    raise HostdError(errors.WRONG_PASSWORD, "Questa rete richiede una password")
            path = os.path.join(self.cfg.nm_conn_dir, profile_name(ssid) + ".nmconnection")
            old_content = None
            conn_uuid = str(uuid.uuid4())
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    old_content = f.read()
                m = re.search(r"^uuid=(\S+)$", old_content, re.M)
                if m:
                    conn_uuid = m.group(1)
            _write_secret_file(path, build_keyfile(ssid, password, hidden, conn_uuid))
            try:
                self._nmcli("connection", "load", path)
                r = self.runner.run(
                    ["nmcli", "--wait", "45", "connection", "up", "uuid", conn_uuid, "ifname", dev],
                    timeout=60,
                )
            except HostdError:
                self._restore(path, old_content, conn_uuid)
                raise
            if not r.ok:
                self._restore(path, old_content, conn_uuid)
                raise _map_connect_error(r.stderr or r.stdout, ssid)
            return {"connected": True, "ssid": ssid, "interface": dev}

    def _restore(self, path: str, old_content: str | None, conn_uuid: str) -> None:
        try:
            if old_content is None:
                self.runner.run(["nmcli", "connection", "delete", "uuid", conn_uuid], timeout=20)
                if os.path.exists(path):
                    os.unlink(path)
            else:
                _write_secret_file(path, old_content)
                self.runner.run(["nmcli", "connection", "load", path], timeout=20)
        except (OSError, HostdError):
            log.warning("ripristino del profilo WiFi non riuscito")

    def wifi_forget(self, ssid: str) -> dict[str, Any]:
        with self._lock:
            self._require_device()
            matches = [s for s in self.saved_networks() if s["ssid"] == ssid]
            if not matches:
                raise HostdError(errors.NETWORK_NOT_FOUND, "Nessuna rete salvata con questo nome", {"ssid": ssid})
            for s in matches:
                self._nmcli("connection", "delete", "uuid", s["uuid"])
            return {"forgotten": True, "ssid": ssid, "profiles": len(matches)}


def _write_secret_file(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, content.encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _map_connect_error(text: str, ssid: str) -> HostdError:
    t = text.lower()
    detail = {"ssid": ssid, "detail": text.strip()[:300]}
    if "secrets were required" in t or "no secrets" in t or "802-1x" in t or "psk" in t:
        return HostdError(errors.WRONG_PASSWORD, "Password WiFi errata", detail)
    if "no network with ssid" in t or "not found" in t:
        return HostdError(errors.NETWORK_NOT_FOUND, "Rete WiFi non trovata", detail)
    if "timeout" in t or "timed out" in t:
        return HostdError(errors.TIMEOUT, "La rete WiFi non ha risposto in tempo", detail)
    return HostdError(errors.CONNECT_FAILED, "Connessione WiFi non riuscita", detail)


def nm_running(runner: Runner) -> bool:
    if not runner.which("nmcli"):
        return False
    try:
        r = runner.run(["nmcli", "-t", "-f", "RUNNING", "general"], timeout=5)
    except HostdError:
        return False
    return r.ok and r.stdout.strip() == "running"


def pick_backend(cfg: Config, runner: Runner) -> SysfsBackend | NetworkManagerBackend:
    if nm_running(runner):
        return NetworkManagerBackend(cfg, runner)
    return SysfsBackend(cfg, runner)
