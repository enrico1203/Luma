import json

import pytest
from luma_hostd import errors, protocol
from luma_hostd.errors import HostdError


class Echo:
    def __init__(self):
        self.calls = []

    def dispatch(self, cmd, args):
        self.calls.append((cmd, args))
        if cmd == "host_info":
            raise RuntimeError("bug")
        if cmd == "reboot":
            raise HostdError(errors.BUSY, "occupato")
        return {"cmd": cmd, "args": args}


def run(line, d=None):
    return protocol.process_line(line, d or Echo())


def test_ok_response_echoes_id():
    r = run(b'{"id":"a1","cmd":"network_status"}')
    assert r == {"id": "a1", "ok": True, "result": {"cmd": "network_status", "args": {}}}


def test_integer_id_and_explicit_empty_args():
    r = run('{"id":7,"cmd":"wifi_scan","args":{}}')
    assert r["id"] == 7 and r["ok"]


@pytest.mark.parametrize(
    "line,code",
    [
        (b"not json", "invalid_request"),
        (b"[1,2]", "invalid_request"),
        (b'{"cmd":"host_info"}', "invalid_request"),
        (b'{"id":true,"cmd":"host_info"}', "invalid_request"),
        (b'{"id":"","cmd":"host_info"}', "invalid_request"),
        (b'{"id":"x","cmd":"host_info","extra":1}', "invalid_request"),
        (b'{"id":"x"}', "invalid_request"),
        (b'{"id":"x","cmd":"rm -rf /"}', "unknown_command"),
        (b'{"id":"x","cmd":"network_status","args":[]}', "invalid_args"),
        (b'{"id":"x","cmd":"network_status","args":{"a":1}}', "invalid_args"),
        (b"\xff\xfe", "invalid_request"),
    ],
)
def test_invalid_requests(line, code):
    r = run(line)
    assert r["ok"] is False
    assert r["error"]["code"] == code
    assert r["error"]["message"]


def test_too_long_line():
    r = run(b'{"id":"x","cmd":"' + b"a" * protocol.MAX_LINE_BYTES + b'"}')
    assert r["error"]["code"] == "invalid_request"


def test_internal_error_does_not_leak():
    r = run(b'{"id":"x","cmd":"host_info"}')
    assert r["error"]["code"] == "internal_error"
    assert "bug" not in json.dumps(r)


def test_hostd_error_passthrough():
    r = run(b'{"id":"x","cmd":"reboot"}')
    assert r["error"] == {"code": "busy", "message": "occupato"}


@pytest.mark.parametrize(
    "args,ok",
    [
        ({"ssid": "Casa"}, True),
        ({"ssid": "Casa", "password": "12345678"}, True),
        ({"ssid": "Casa", "password": "a" * 63}, True),
        ({"ssid": "Casa", "password": "A1" * 32}, True),  # 64 esadecimali
        ({"ssid": "Casa", "password": "g" * 64}, False),
        ({"ssid": "Casa", "password": "1234567"}, False),
        ({"ssid": "Casa", "password": "pässword"}, False),
        ({"ssid": "Casa", "hidden": True}, True),
        ({"ssid": "Casa", "hidden": 1}, False),
        ({"ssid": ""}, False),
        ({"ssid": "x" * 33}, False),
        ({"ssid": "è" * 16}, True),  # 32 byte
        ({"ssid": "è" * 17}, False),  # 34 byte
        ({"ssid": "a\nb"}, False),
        ({"ssid": 5}, False),
        ({}, False),
        ({"ssid": "Casa", "bssid": "x"}, False),
    ],
)
def test_wifi_connect_validation(args, ok):
    if ok:
        out = protocol.validate_args("wifi_connect", args)
        assert out["ssid"] == args["ssid"]
        assert out["hidden"] == args.get("hidden", False)
        assert out["password"] == args.get("password", "")
    else:
        with pytest.raises(HostdError) as e:
            protocol.validate_args("wifi_connect", args)
        assert e.value.code == "invalid_args"


@pytest.mark.parametrize(
    "value,ok",
    [(0, True), (100, True), (55, True), (101, False), (-1, False), (True, False), (50.0, False), ("50", False)],
)
def test_brightness_validation(value, ok):
    if ok:
        assert protocol.validate_args("display_brightness", {"percent": value}) == {"percent": value}
    else:
        with pytest.raises(HostdError):
            protocol.validate_args("display_brightness", {"percent": value})


def test_optional_args_absent():
    assert protocol.validate_args("display_brightness", {}) == {}
    assert protocol.validate_args("display_power", {}) == {}
    assert protocol.validate_args("display_power", {"on": False}) == {"on": False}


@pytest.mark.parametrize("name", ["backend", "web", "mqtt", "media", "voice", "cloudflared"])
def test_service_names_allowed(name):
    assert protocol.validate_args("service_restart", {"name": name}) == {"name": name}


@pytest.mark.parametrize("name", ["kiosk", "docker", "backend;reboot", "", "BACKEND", None])
def test_service_names_rejected(name):
    with pytest.raises(HostdError) as e:
        protocol.validate_args("service_restart", {"name": name})
    assert e.value.code == "invalid_args"


def test_command_list_is_closed():
    assert set(protocol.COMMANDS) == {
        "network_status",
        "wifi_scan",
        "wifi_connect",
        "wifi_forget",
        "display_brightness",
        "display_power",
        "kiosk_restart",
        "service_restart",
        "host_info",
        "update_check",
        "update_apply",
        "reboot",
        "shutdown",
    }


def test_redact_hides_password():
    assert protocol.redact({"ssid": "a", "password": "segreta"}) == {"ssid": "a", "password": "***"}


def test_password_never_logged(caplog):
    caplog.set_level("DEBUG")
    run(b'{"id":"x","cmd":"wifi_connect","args":{"ssid":"Casa","password":"segretissima"}}')
    assert "segretissima" not in caplog.text


def test_func_dispatcher():
    class T:
        def cmd_reboot(self):
            return {"x": 1}

    d = protocol.FuncDispatcher(T())
    assert d.dispatch("reboot", {}) == {"x": 1}
    with pytest.raises(HostdError) as e:
        d.dispatch("shutdown", {})
    assert e.value.code == "unsupported"
