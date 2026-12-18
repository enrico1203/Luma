import os

import pytest
from conftest import FakeRunner
from luma_hostd.display import Display
from luma_hostd.errors import HostdError
from luma_hostd.system import System, compose_base


def test_brightness_unsupported_without_backlight_and_x(cfg):
    r = FakeRunner()
    d = Display(cfg, r)
    assert d.brightness_method() == "none"
    for p in (None, 50):
        with pytest.raises(HostdError) as e:
            d.brightness(p)
        assert e.value.code == "unsupported"


def test_brightness_sysfs(cfg, fake_root):
    fake_root.w("/sys/class/backlight/10-0045/max_brightness", "255\n")
    fake_root.w("/sys/class/backlight/10-0045/brightness", "255\n")
    d = Display(cfg, FakeRunner())
    assert d.brightness_method() == "sysfs"
    assert d.brightness(None) == {"percent": 100, "method": "sysfs"}
    assert d.brightness(40) == {"percent": 40, "method": "sysfs"}
    assert (fake_root / "sys/class/backlight/10-0045/brightness").read_text() == "102"


def test_brightness_ddcutil_configured(cfg):
    cfg.brightness = "ddcutil"
    cfg.ddc_bus = "14"
    r = FakeRunner()
    r.on("ddcutil", "--bus", "14", "setvcp", out="")
    r.on("ddcutil", "--bus", "14", "--brief", "getvcp", out="VCP 10 C 30 100\n")
    assert Display(cfg, r).brightness(30) == {"percent": 30, "method": "ddcutil"}
    r.on("ddcutil", "--bus", "14", "setvcp", rc=1, err="DDC communication failed")
    with pytest.raises(HostdError) as e:
        Display(cfg, r).brightness(30)
    assert e.value.code == "unsupported"


def test_display_power_uses_xset_with_display_env(cfg):
    r = FakeRunner()
    state = {"on": True}

    def xset(argv):
        from luma_hostd.runner import Result

        if argv[1:] == ["dpms", "force", "off"]:
            state["on"] = False
        if argv[1:] == ["dpms", "force", "on"]:
            state["on"] = True
        if argv[1:] == ["q"]:
            return Result(0, f"DPMS is Enabled\n  Monitor is {'On' if state['on'] else 'Off'}\n", "")
        return Result(0, "", "")

    r.on("xset", fn=xset)
    d = Display(cfg, r)
    assert d.power(False) == {"on": False, "method": "x11-dpms"}
    assert ["xset", "dpms", "0", "0", "0"] in r.calls
    assert d.power(None)["on"] is False
    assert d.power(True)["on"] is True
    assert ["xset", "-dpms"] in r.calls and ["xset", "s", "off"] in r.calls
    assert r.envs[0] == {"DISPLAY": ":0", "XAUTHORITY": "/home/dietpi/.Xauthority"}


def test_display_power_without_x(cfg):
    r = FakeRunner()
    r.on("xset", rc=1, err='xset:  unable to open display ":0"')
    with pytest.raises(HostdError) as e:
        Display(cfg, r).power(True)
    assert e.value.code == "display_unavailable"


def test_host_info(cfg, fake_root):
    fake_root.w("/proc/device-tree/model", "Raspberry Pi 5 Model B Rev 1.1\x00")
    fake_root.w("/etc/os-release", 'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nNAME="Debian"\n')
    fake_root.w("/sys/class/thermal/thermal_zone0/temp", "46300\n")
    fake_root.w("/proc/uptime", "3600.5 100.0\n")
    fake_root.w("/proc/meminfo", "MemTotal:        8000000 kB\nMemFree:  100 kB\nMemAvailable:    6000000 kB\n")
    fake_root.w("/proc/loadavg", "0.10 0.20 0.30 1/200 999\n")
    r = FakeRunner(programs=["vcgencmd"])
    r.on("vcgencmd", "get_throttled", out="throttled=0x50005\n")
    info = System(cfg, r).host_info()
    assert info["model"] == "Raspberry Pi 5 Model B Rev 1.1"
    assert info["os"] == "Debian GNU/Linux 13 (trixie)"
    assert info["cpu_temp_c"] == 46.3
    assert info["uptime_s"] == 3600
    assert info["memory"] == {"total_mb": 7812, "available_mb": 5859, "used_percent": 25.0}
    assert info["load"] == [0.1, 0.2, 0.3]
    assert info["throttled"]["flags"] == ["under_voltage", "throttled", "under_voltage_occurred", "throttled_occurred"]
    assert info["disks"][0]["path"] == "/"


def deferred():
    calls = []
    return calls, (lambda delay, fn: calls.append((delay, fn)))


def test_service_restart_argv(cfg):
    r = FakeRunner()
    r.on("docker", "compose", out="")
    calls, defer = deferred()
    s = System(cfg, r, defer=defer)
    assert s.service_restart("mqtt") == {"service": "mqtt", "status": "restarted"}
    argv = r.calls[-1]
    assert argv == compose_base(cfg) + ["restart", "mqtt"]
    assert argv[:6] == ["docker", "compose", "--project-name", "luma", "--project-directory", cfg.compose_dir]
    assert argv[-4:-2] == ["--file", os.path.join(cfg.compose_dir, "compose.yaml")]


def test_service_restart_backend_is_deferred(cfg):
    r = FakeRunner()
    r.on("docker", "compose", out="")
    calls, defer = deferred()
    s = System(cfg, r, defer=defer)
    assert s.service_restart("backend")["status"] == "scheduled"
    assert r.calls == []
    calls[0][1]()
    assert r.calls[0][-2:] == ["restart", "backend"]


def test_service_restart_failure(cfg):
    r = FakeRunner()
    r.on("docker", "compose", rc=1, err="no such service")
    with pytest.raises(HostdError) as e:
        System(cfg, r).service_restart("web")
    assert e.value.code == "command_failed"


def test_kiosk_restart(cfg):
    r = FakeRunner()
    r.on("systemctl", out="")
    assert System(cfg, r).kiosk_restart()["restarting"]
    assert r.calls == [["systemctl", "restart", "--no-block", "luma-kiosk.service"]]


@pytest.mark.parametrize("action,verb", [("reboot", "reboot"), ("shutdown", "poweroff")])
def test_power(cfg, action, verb):
    r = FakeRunner()
    r.on("systemctl", out="")
    calls, defer = deferred()
    res = System(cfg, r, defer=defer).power(action)
    assert res["action"] == action
    assert r.calls == []  # prima la risposta
    calls[0][1]()
    assert r.calls == [["systemctl", verb]]
