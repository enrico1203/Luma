import json
import os
import stat

import pytest
from conftest import FakeRunner
from luma_hostd import network
from luma_hostd.errors import HostdError


def test_list_interfaces_skips_virtual(fake_root, cfg):
    fake_root.iface("eth0", carrier=True)
    fake_root.iface("wlan0", carrier=False, wireless=True)
    fake_root.iface("docker0", carrier=True, physical=False)
    fake_root.iface("tailscale0", carrier=True, physical=False)
    fake_root.iface("lo", carrier=True, physical=True)
    ifs = network.list_interfaces(cfg)
    assert [i["name"] for i in ifs] == ["eth0", "wlan0"]
    assert ifs[0] == {"name": "eth0", "kind": "ethernet", "carrier": True, "operstate": "up", "speed_mbps": 1000}
    assert ifs[1]["kind"] == "wifi" and ifs[1]["carrier"] is False


def test_disabled_in_config(fake_root, cfg):
    fake_root.w("/boot/firmware/config.txt", "dtparam=audio=off\n#dtoverlay=foo\ndtoverlay=disable-wifi\n")
    assert network.wifi_disabled_in_config(cfg)
    fake_root.w("/boot/firmware/config.txt", "# dtoverlay=disable-wifi\n")
    assert not network.wifi_disabled_in_config(cfg)


def test_sysfs_wifi_unavailable_reasons(fake_root, cfg):
    fake_root.iface("eth0", carrier=True)
    b = network.SysfsBackend(cfg, FakeRunner())
    st = b.wifi_status(network.list_interfaces(cfg))
    assert st["available"] is False and st["reason"] == "no_interface"
    fake_root.w("/boot/firmware/config.txt", "dtoverlay=disable-wifi\n")
    with pytest.raises(HostdError) as e:
        b.wifi_scan()
    assert e.value.code == "wifi_unavailable"
    assert e.value.details["reason"] == "disabled_in_config"
    for fn, args in ((b.wifi_connect, ("x", "12345678", False)), (b.wifi_forget, ("x",))):
        with pytest.raises(HostdError) as e:
            fn(*args)
        assert e.value.code == "wifi_unavailable"


def test_sysfs_wifi_present_but_unmanaged(fake_root, cfg):
    fake_root.iface("wlan0", carrier=True, wireless=True)
    b = network.SysfsBackend(cfg, FakeRunner())
    st = b.wifi_status(network.list_interfaces(cfg))
    assert st["available"] and not st["managed"] and st["connected"]
    with pytest.raises(HostdError) as e:
        b.wifi_scan()
    assert e.value.details["reason"] == "network_manager_missing"


def test_addresses_parses_ip_json():
    r = FakeRunner(programs=["ip"])
    r.on(
        "ip",
        out=json.dumps(
            [
                {
                    "addr_info": [
                        {"local": "192.0.2.10", "prefixlen": 24, "scope": "global"},
                        {"local": "fe80::1", "prefixlen": 64, "scope": "link"},
                    ]
                }
            ]
        ),
    )
    assert network.addresses(r, "eth0") == ["192.0.2.10/24"]


def test_split_terse():
    assert network.split_terse(r"*:Casa\: piano 1:80:WPA2:2437 MHz") == ["*", "Casa: piano 1", "80", "WPA2", "2437 MHz"]
    assert network.split_terse(r"a\\:b") == ["a\\", "b"]
    assert network.split_terse("::") == ["", "", ""]


def test_keyfile_has_no_injection():
    text = network.build_keyfile("Casa\n[evil]", " pa\\ss\nword", False, "u-1")
    assert "[evil]" not in text
    assert "ssid=67;97;115;97;10;91;101;118;105;108;93;" in text
    assert "psk=\\spa\\\\ss\\nword" in text
    assert "key-mgmt=wpa-psk" in text
    open_net = network.build_keyfile("Ospiti", "", True, "u-2")
    assert "wifi-security" not in open_net and "hidden=true" in open_net


def test_profile_name_stable():
    assert network.profile_name("Casa") == network.profile_name("Casa")
    assert network.profile_name("Casa").startswith("luma-wifi-")
    assert network.profile_name("Casa") != network.profile_name("casa")


# --- NetworkManager con nmcli finto ----------------------------------------------

SCAN = "\n".join(
    [
        r" :Casa:70:WPA2:2437 MHz",
        r"*:Casa:85:WPA2:5180 MHz",
        r" :Bar\: wifi:40:--:2412 MHz",
        r" ::30:WPA2:2412 MHz",
        r" :Vicino:55:WPA1 WPA2:2462 MHz",
    ]
)


def nm_runner(cfg, connect_rc=0, connect_err=""):
    r = FakeRunner(programs=["nmcli", "ip"])
    r.on("nmcli", "-t", "-f", "RUNNING", "general", out="running\n")
    r.on(
        "nmcli",
        "-t",
        "-e",
        "yes",
        "-f",
        "DEVICE,TYPE,STATE",
        "device",
        out="eth0:ethernet:connected\nwlan0:wifi:disconnected\n",
    )
    r.on("nmcli", "-t", "-e", "yes", "-f", "IN-USE,SSID,SIGNAL,SECURITY,FREQ", out=SCAN)
    r.on("nmcli", "-t", "-e", "yes", "-f", "ACTIVE,SSID,SIGNAL", out="no:Vicino:55\nyes:Casa:85\n")
    r.on(
        "nmcli",
        "-t",
        "-e",
        "yes",
        "-f",
        "NAME,UUID,TYPE",
        "connection",
        "show",
        out="Wired:u-eth:802-3-ethernet\nluma-wifi-x:u-casa:802-11-wireless\nvecchio:u-old:802-11-wireless\n",
    )
    r.on("nmcli", "-g", "802-11-wireless.ssid", "connection", "show", "uuid", "u-casa", out="Casa\n")
    r.on("nmcli", "-g", "802-11-wireless.ssid", "connection", "show", "uuid", "u-old", out="Casa\n")
    r.on("nmcli", "connection", "load", out="")
    r.on("nmcli", "connection", "delete", out="")
    r.on("nmcli", "--wait", rc=connect_rc, err=connect_err)
    return r


def test_pick_backend(cfg):
    assert network.pick_backend(cfg, FakeRunner()).name == "sysfs"
    assert network.pick_backend(cfg, nm_runner(cfg)).name == "networkmanager"


def test_nm_scan(cfg):
    b = network.NetworkManagerBackend(cfg, nm_runner(cfg))
    nets = b.wifi_scan()["networks"]
    assert [n["ssid"] for n in nets] == ["Casa", "Vicino", "Bar: wifi"]
    casa = nets[0]
    assert casa["in_use"] and casa["signal"] == 85 and casa["frequency_mhz"] == 5180 and casa["saved"]
    bar = nets[2]
    assert bar["security"] == "open" and bar["secure"] is False


def test_nm_status(cfg):
    b = network.NetworkManagerBackend(cfg, nm_runner(cfg))
    st = b.wifi_status([])
    assert st == {
        "available": True,
        "managed": True,
        "reason": None,
        "interface": "wlan0",
        "connected": True,
        "ssid": "Casa",
        "signal": 85,
        "saved": ["Casa"],
    }


def test_nm_connect_writes_private_keyfile_and_no_password_in_argv(cfg):
    r = nm_runner(cfg)
    b = network.NetworkManagerBackend(cfg, r)
    res = b.wifi_connect("Casa", "segretissima", False)
    assert res == {"connected": True, "ssid": "Casa", "interface": "wlan0"}
    path = os.path.join(cfg.nm_conn_dir, network.profile_name("Casa") + ".nmconnection")
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert "psk=segretissima" in open(path).read()
    assert all("segretissima" not in " ".join(c) for c in r.calls)
    up = r.find("nmcli", "--wait")[0]
    assert up[3:5] == ["connection", "up"] and up[-2:] == ["ifname", "wlan0"]


def test_nm_connect_wrong_password_removes_new_profile(cfg):
    r = nm_runner(
        cfg, connect_rc=4, connect_err="Error: Connection activation failed: Secrets were required, but not provided."
    )
    b = network.NetworkManagerBackend(cfg, r)
    with pytest.raises(HostdError) as e:
        b.wifi_connect("Casa", "sbagliata1", False)
    assert e.value.code == "wrong_password"
    path = os.path.join(cfg.nm_conn_dir, network.profile_name("Casa") + ".nmconnection")
    assert not os.path.exists(path)
    assert r.find("nmcli", "connection", "delete")


def test_nm_connect_failure_restores_existing_profile(cfg):
    r = nm_runner(cfg, connect_rc=4, connect_err="Error: something else")
    b = network.NetworkManagerBackend(cfg, r)
    os.makedirs(cfg.nm_conn_dir)
    path = os.path.join(cfg.nm_conn_dir, network.profile_name("Casa") + ".nmconnection")
    old = network.build_keyfile("Casa", "vecchiapass", False, "keep-uuid")
    open(path, "w").write(old)
    with pytest.raises(HostdError) as e:
        b.wifi_connect("Casa", "nuovapass1", False)
    assert e.value.code == "connect_failed"
    assert open(path).read() == old
    up = r.find("nmcli", "--wait")[0]
    assert "keep-uuid" in up  # stesso profilo, uuid conservato


def test_nm_connect_unknown_network(cfg):
    b = network.NetworkManagerBackend(cfg, nm_runner(cfg))
    with pytest.raises(HostdError) as e:
        b.wifi_connect("Inesistente", "12345678", False)
    assert e.value.code == "network_not_found"


def test_nm_connect_secure_without_password(cfg):
    b = network.NetworkManagerBackend(cfg, nm_runner(cfg))
    with pytest.raises(HostdError) as e:
        b.wifi_connect("Casa", "", False)
    assert e.value.code == "wrong_password"


def test_nm_connect_hidden_skips_scan(cfg):
    r = nm_runner(cfg)
    b = network.NetworkManagerBackend(cfg, r)
    b.wifi_connect("Nascosta", "12345678", True)
    assert not r.find("nmcli", "-t", "-e", "yes", "-f", "IN-USE,SSID,SIGNAL,SECURITY,FREQ")
    path = os.path.join(cfg.nm_conn_dir, network.profile_name("Nascosta") + ".nmconnection")
    assert "hidden=true" in open(path).read()


def test_nm_forget_deletes_all_profiles_for_ssid(cfg):
    r = nm_runner(cfg)
    b = network.NetworkManagerBackend(cfg, r)
    res = b.wifi_forget("Casa")
    assert res["profiles"] == 2
    deleted = [c[-1] for c in r.find("nmcli", "connection", "delete")]
    assert deleted == ["u-casa", "u-old"]
    with pytest.raises(HostdError) as e:
        b.wifi_forget("Altro")
    assert e.value.code == "network_not_found"


def test_nm_without_wifi_device(cfg, fake_root):
    fake_root.w("/boot/firmware/config.txt", "dtoverlay=disable-wifi\n")
    r = nm_runner(cfg)
    r.on("nmcli", "-t", "-e", "yes", "-f", "DEVICE,TYPE,STATE", "device", out="eth0:ethernet:connected\n")
    b = network.NetworkManagerBackend(cfg, r)
    assert b.wifi_status([])["reason"] == "disabled_in_config"
    with pytest.raises(HostdError) as e:
        b.wifi_scan()
    assert e.value.code == "wifi_unavailable"


@pytest.mark.parametrize(
    "text,code",
    [
        ("Secrets were required, but not provided", "wrong_password"),
        ("No network with SSID 'x' found", "network_not_found"),
        ("Timeout expired", "timeout"),
        ("boh", "connect_failed"),
    ],
)
def test_map_connect_error(text, code):
    assert network._map_connect_error(text, "x").code == code
