"""Hostd completo su socket, con /sys finto e runner finto."""

import json
import threading

import pytest
from conftest import FakeRunner
from luma_hostd.netstate import InternetProbe, NetworkStateTracker
from luma_hostd.protocol import FuncDispatcher
from luma_hostd.server import Client, HostdServer
from luma_hostd.service import Hostd


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture
def env(cfg, fake_root):
    fake_root.iface("eth0", carrier=True)
    fake_root.w("/boot/firmware/config.txt", "dtoverlay=disable-wifi\n")
    net = {"internet": True}

    def connect(addr, timeout):
        if not net["internet"]:
            raise OSError("unreachable")

    clock = Clock()
    runner = FakeRunner(programs=["ip"])
    runner.on("ip", out=json.dumps([{"addr_info": [{"local": "192.0.2.5", "prefixlen": 24, "scope": "global"}]}]))
    h = Hostd(
        cfg,
        runner=runner,
        probe=InternetProbe(cfg.probe_targets, interval_s=0, connect=connect),
        tracker=NetworkStateTracker(grace_s=30, clock=clock),
    )
    srv = HostdServer(cfg.socket_path, FuncDispatcher(h))
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    client = Client(cfg.socket_path)
    yield type("E", (), {"h": h, "c": client, "net": net, "clock": clock, "root": fake_root})
    client.close()
    srv.shutdown()
    srv.server_close()


def test_network_status_online(env):
    r = env.c.call("network_status")
    assert r["ok"]
    s = r["result"]
    assert s["state"] == "online"
    assert s["primary"] == "ethernet"
    assert s["backend"] == "sysfs"
    assert s["ethernet"]["interfaces"][0]["addresses"] == ["192.0.2.5/24"]
    assert s["wifi"]["available"] is False and s["wifi"]["reason"] == "disabled_in_config"
    assert s["internet"]["reachable"] is True


def test_cable_unplugged_sequence(env):
    env.c.call("network_status")
    env.root.iface("eth0", carrier=False)
    env.clock.t = 10
    s = env.c.call("network_status")["result"]
    assert s["state"] == "online" and s["raw_state"] == "no_link" and s["primary"] is None
    env.clock.t = 41
    s = env.c.call("network_status")["result"]
    assert s["state"] == "no_link"
    assert s["internet"]["reachable"] is False


def test_no_internet(env):
    env.net["internet"] = False
    s = env.c.call("network_status")["result"]
    assert s["state"] == "no_internet"


def test_wifi_commands_unavailable(env):
    for cmd, args in [
        ("wifi_scan", None),
        ("wifi_connect", {"ssid": "Casa", "password": "12345678"}),
        ("wifi_forget", {"ssid": "Casa"}),
    ]:
        r = env.c.call(cmd, args)
        assert r["ok"] is False
        assert r["error"]["code"] == "wifi_unavailable"
        assert r["error"]["details"]["reason"] == "disabled_in_config"


def test_brightness_unsupported_over_socket(env):
    r = env.c.call("display_brightness", {"percent": 50})
    assert r["error"]["code"] == "unsupported"


def test_validation_over_socket(env):
    r = env.c.call("service_restart", {"name": "sshd"})
    assert r["error"]["code"] == "invalid_args"
    assert r["error"]["details"]["allowed"] == ["backend", "web", "mqtt", "media", "voice", "cloudflared"]


def test_host_info_over_socket(env):
    r = env.c.call("host_info")
    assert r["ok"]
    assert r["result"]["network_backend"] == "sysfs"
    assert r["result"]["brightness_method"] == "xrandr"  # senza retroilluminazione: attenuazione software
    assert r["result"]["hostd_version"]
