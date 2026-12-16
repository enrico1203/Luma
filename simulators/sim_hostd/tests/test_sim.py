"""sim-hostd: protocollo vero sul socket, scenari, controllo HTTP e da file."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.request

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "host", "hostd"))

from luma_hostd.protocol import FuncDispatcher  # noqa: E402
from luma_hostd.server import Client, HostdServer  # noqa: E402
from sim_hostd.__main__ import make_http, watch_file  # noqa: E402
from sim_hostd.service import SimHostd  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def env(tmp_path):
    clock = Clock()
    sim = SimHostd(sleep=lambda s: None, clock=clock)
    path = str(tmp_path / "hostd.sock")
    srv = HostdServer(path, FuncDispatcher(sim), mode=0o666)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    http = make_http(sim, "127.0.0.1", 0)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    c = Client(path)
    yield type(
        "E", (), {"sim": sim, "c": c, "clock": clock, "path": path, "port": http.server_address[1], "tmp": tmp_path}
    )
    c.close()
    srv.shutdown()
    srv.server_close()
    http.shutdown()


def http(env, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"http://127.0.0.1:{env.port}{path}", data=data, method=method, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_socket_mode(env):
    assert oct(os.stat(env.path).st_mode & 0o777) == "0o666"


def test_network_status_shape_matches_hostd(env):
    r = env.c.call("network_status")
    assert r["ok"] and r["id"] == "1"
    s = r["result"]
    for k in (
        "state",
        "state_since",
        "state_for_s",
        "raw_state",
        "pending",
        "grace_s",
        "primary",
        "backend",
        "ethernet",
        "wifi",
        "internet",
    ):
        assert k in s
    assert s["state"] == "online" and s["primary"] == "ethernet" and s["backend"] == "simulator"
    assert set(s["ethernet"]["interfaces"][0]) == {"name", "carrier", "operstate", "speed_mbps", "addresses"}
    assert set(s["internet"]) == {"reachable", "checked_at", "latency_ms", "target"}


def test_protocol_errors_are_real(env):
    assert env.c.call("rm_rf")["error"]["code"] == "unknown_command"
    r = env.c.call("service_restart", {"name": "docker"})
    assert r["error"]["code"] == "invalid_args"
    r = env.c.call("wifi_connect", {"ssid": "Casa", "password": "corta"})
    assert r["error"]["code"] == "invalid_args"
    r = env.c.send_raw(b"non json\n")
    assert r["error"]["code"] == "invalid_request"


def test_cable_unplugged_waits_grace(env):
    env.c.call("network_status")
    http(env, "PATCH", "/state", {"ethernet": {"connected": False}})
    s = env.c.call("network_status")["result"]
    assert s["raw_state"] == "no_link" and s["state"] == "online" and s["pending"]["state"] == "no_link"
    env.clock.t += 31
    s = env.c.call("network_status")["result"]
    assert s["state"] == "no_link"
    assert s["state_for_s"] >= 30


def test_scenario_switch_keeps_grace(env):
    env.c.call("network_status")
    http(env, "POST", "/scenario/cavo_staccato")
    s = env.c.call("network_status")["result"]
    assert s["state"] == "online" and s["raw_state"] == "no_link"
    env.clock.t += 30
    assert env.c.call("network_status")["result"]["state"] == "no_link"
    http(env, "POST", "/reset")
    assert env.c.call("network_status")["result"]["state"] == "online"


def test_first_boot_shows_no_link_immediately(env):
    code, _ = http(env, "POST", "/scenario/prima_accensione")
    assert code == 200
    s = env.c.call("network_status")["result"]
    assert s["state"] == "no_link" and s["pending"] is None


def test_no_internet(env):
    http(env, "POST", "/scenario/senza_internet")
    s = env.c.call("network_status")["result"]
    assert s["state"] == "no_internet" and s["internet"]["reachable"] is False


def test_scan_hides_hidden_networks(env):
    nets = env.c.call("wifi_scan")["result"]["networks"]
    names = [n["ssid"] for n in nets]
    assert "Rete nascosta" not in names and names[0] == "Casa"
    ospiti = next(n for n in nets if n["ssid"] == "Ospiti")
    assert ospiti["secure"] is False and ospiti["security"] == "open"
    assert set(nets[0]) == {"ssid", "signal", "security", "secure", "frequency_mhz", "in_use", "saved"}


def test_wrong_password_then_right(env):
    http(env, "POST", "/scenario/prima_accensione")
    r = env.c.call("wifi_connect", {"ssid": "Casa", "password": "sbagliata-123"})
    assert r["error"]["code"] == "wrong_password"
    assert env.c.call("network_status")["result"]["wifi"]["saved"] == []
    r = env.c.call("wifi_connect", {"ssid": "Casa", "password": "password-di-prova"})
    assert r["ok"] and r["result"]["connected"]
    s = env.c.call("network_status")["result"]
    assert s["state"] == "online" and s["primary"] == "wifi" and s["wifi"]["ssid"] == "Casa"
    assert s["wifi"]["saved"] == ["Casa"]


def test_secure_network_without_password(env):
    r = env.c.call("wifi_connect", {"ssid": "Casa"})
    assert r["error"]["code"] == "wrong_password"


def test_hidden_network(env):
    r = env.c.call("wifi_connect", {"ssid": "Rete nascosta", "password": "nascosta-123"})
    assert r["error"]["code"] == "network_not_found"
    r = env.c.call("wifi_connect", {"ssid": "Rete nascosta", "password": "nascosta-123", "hidden": True})
    assert r["ok"]
    r = env.c.call("wifi_connect", {"ssid": "Inesistente", "password": "qualcosa-123", "hidden": True})
    assert r["error"]["code"] == "network_not_found"


def test_open_network(env):
    assert env.c.call("wifi_connect", {"ssid": "Ospiti"})["ok"]


def test_autoconnect_to_saved_when_cable_removed(env):
    env.c.call("wifi_connect", {"ssid": "Casa", "password": "password-di-prova"})
    http(env, "PATCH", "/state", {"wifi": {"connected_ssid": None}})
    http(env, "PATCH", "/state", {"ethernet": {"connected": False}})
    s = env.c.call("network_status")["result"]
    assert s["primary"] == "wifi" and s["state"] == "online" and s["raw_state"] == "online"


def test_forget(env):
    env.c.call("wifi_connect", {"ssid": "Casa", "password": "password-di-prova"})
    r = env.c.call("wifi_forget", {"ssid": "Casa"})
    assert r["ok"] and r["result"]["forgotten"]
    assert env.c.call("wifi_forget", {"ssid": "Casa"})["error"]["code"] == "network_not_found"


def test_wifi_unavailable(env):
    http(env, "POST", "/scenario/wifi_assente")
    r = env.c.call("wifi_scan")
    assert r["error"]["code"] == "wifi_unavailable"
    assert r["error"]["details"]["reason"] == "disabled_in_config"
    s = env.c.call("network_status")["result"]
    assert s["wifi"]["available"] is False


def test_display(env):
    assert env.c.call("display_brightness", {"percent": 30})["result"]["percent"] == 30
    assert env.c.call("display_brightness")["result"]["percent"] == 30
    assert env.c.call("display_power", {"on": False})["result"]["on"] is False
    http(env, "POST", "/scenario/luminosita_non_regolabile")
    assert env.c.call("display_brightness", {"percent": 30})["error"]["code"] == "unsupported"


def test_update_flow(env):
    http(env, "POST", "/scenario/aggiornamento_disponibile")
    chk = env.c.call("update_check")["result"]
    assert chk["update_available"] is True
    job = env.c.call("update_apply")["result"]
    assert job["state"] == "running"
    for _ in range(100):
        last = env.c.call("update_check")["result"]["last_update"]
        if last["state"] != "running":
            break
        time.sleep(0.02)
    assert last["state"] == "succeeded"
    assert env.c.call("update_check")["result"]["update_available"] is False


def test_update_rollback(env):
    http(env, "POST", "/scenario/aggiornamento_fallisce")
    env.c.call("update_apply")
    for _ in range(100):
        last = env.c.call("update_check")["result"]["last_update"]
        if last["state"] != "running":
            break
        time.sleep(0.02)
    assert last["state"] == "rolled_back"


def test_misc_commands_and_events(env):
    assert env.c.call("kiosk_restart")["ok"]
    assert env.c.call("service_restart", {"name": "backend"})["result"]["status"] == "scheduled"
    assert env.c.call("service_restart", {"name": "cloudflared"})["result"]["status"] == "restarted"
    info = env.c.call("host_info")["result"]
    assert info["network_backend"] == "simulator" and info["memory"]["total_mb"] > 0
    assert env.c.call("reboot")["result"]["action"] == "reboot"
    code, ev = http(env, "GET", "/events")
    cmds = [e.get("cmd") for e in ev["events"]]
    assert "kiosk_restart" in cmds and "reboot" in cmds


def test_http_rejects_bad_patch(env):
    code, body = http(env, "PATCH", "/state", {"ethernet": {"conected": False}})
    assert code == 400 and "sconosciuta" in body["error"]
    code, body = http(env, "PATCH", "/state", {"internet": "no"})
    assert code == 400
    code, body = http(env, "POST", "/scenario/inventato")
    assert code == 400


def test_state_file(env):
    p = env.tmp / "stato.json"
    p.write_text(json.dumps({"scenario": "senza_internet", "display": {"on": False}}))
    stop = threading.Event()
    t = threading.Thread(target=watch_file, args=(env.sim, str(p), stop, 0.05), daemon=True)
    t.start()
    for _ in range(100):
        if env.sim.state["display"]["on"] is False:
            break
        time.sleep(0.02)
    stop.set()
    s = env.c.call("network_status")["result"]
    assert s["state"] == "no_internet"
    assert env.c.call("display_power")["result"]["on"] is False
