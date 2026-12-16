import os
import socket
import stat
import threading
import time

import pytest
from luma_hostd import protocol
from luma_hostd.server import Client, HostdServer


class Slow:
    def dispatch(self, cmd, args):
        if cmd == "update_check":
            time.sleep(0.3)
        return {"cmd": cmd}


@pytest.fixture
def server(tmp_path):
    path = str(tmp_path / "s" / "hostd.sock")
    srv = HostdServer(
        path,
        protocol.FuncDispatcher(
            type(
                "T",
                (),
                {
                    "cmd_host_info": lambda self: {"ok": 1},
                    "cmd_update_check": lambda self: (time.sleep(0.3), {"slow": 1})[1],
                },
            )()
        ),
        mode=0o660,
    )
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def test_socket_permissions(server):
    st = os.stat(server.socket_path)
    assert stat.S_ISSOCK(st.st_mode)
    assert stat.S_IMODE(st.st_mode) == 0o660


def test_multiple_requests_same_connection(server):
    with Client(server.socket_path) as c:
        for _ in range(3):
            r = c.call("host_info")
            assert r["ok"] and r["result"] == {"ok": 1}
        r = c.call("shutdown")
        assert r["error"]["code"] == "unsupported"
        r = c.send_raw(b"garbage\n")
        assert r["error"]["code"] == "invalid_request"
        assert c.call("host_info")["ok"]  # la connessione resta aperta


def test_blank_lines_ignored(server):
    with Client(server.socket_path) as c:
        r = c.send_raw(b'\n\n{"id":"z","cmd":"host_info"}\n')
        assert r["id"] == "z" and r["ok"]


def test_too_long_line_closes(server):
    with Client(server.socket_path) as c:
        r = c.send_raw(b"x" * (protocol.MAX_LINE_BYTES + 10) + b"\n")
        assert r["error"]["code"] == "invalid_request"


def test_concurrent_clients(server):
    results = []

    def worker():
        with Client(server.socket_path) as c:
            results.append(c.call("update_check")["ok"])

    t0 = time.monotonic()
    ts = [threading.Thread(target=worker) for _ in range(5)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert results == [True] * 5
    assert time.monotonic() - t0 < 1.2  # in parallelo, non in serie


def test_stale_socket_is_replaced(tmp_path):
    path = str(tmp_path / "x.sock")
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.bind(path)
    s.close()  # socket lasciato da un processo morto
    srv = HostdServer(path, protocol.FuncDispatcher(object()))
    srv.server_close()
    assert not os.path.exists(path)


def test_refuses_when_already_running(server):
    with pytest.raises(RuntimeError):
        HostdServer(server.socket_path, protocol.FuncDispatcher(object()))


def test_refuses_non_socket(tmp_path):
    p = tmp_path / "file"
    p.write_text("x")
    with pytest.raises(RuntimeError):
        HostdServer(str(p), protocol.FuncDispatcher(object()))


def test_group_by_gid(tmp_path):
    path = str(tmp_path / "g.sock")
    gid = os.getgid()
    srv = HostdServer(path, protocol.FuncDispatcher(object()), group=str(gid), mode=0o660)
    try:
        assert os.stat(path).st_gid == gid
    finally:
        srv.server_close()
