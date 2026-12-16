"""Avvio: `python3 -m luma_hostd` (servizio) oppure `python3 -m luma_hostd call <cmd> [json]`."""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import sys
import threading

from .config import Config
from .protocol import FuncDispatcher
from .server import Client, HostdServer


def serve(cfg: Config) -> int:
    from .service import Hostd

    hostd = Hostd(cfg)
    server = HostdServer(cfg.socket_path, FuncDispatcher(hostd), group=cfg.socket_group, mode=cfg.socket_mode)
    try:
        hostd.sample(force_probe=True)
    except Exception:  # noqa: BLE001
        logging.exception("primo campionamento della rete non riuscito")
    hostd.start_monitor()

    def stop(signum: int, _frame: object) -> None:
        logging.info("arresto (segnale %s)", signum)
        hostd.stop()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    logging.info("luma-hostd in ascolto su %s", cfg.socket_path)
    _notify_ready()
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()
    return 0


def _notify_ready() -> None:
    """sd_notify READY=1 senza dipendenze, per Type=notify."""
    addr = os.environ.get("NOTIFY_SOCKET")
    if not addr:
        return
    import socket

    if addr.startswith("@"):
        addr = "\0" + addr[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.connect(addr)
            s.sendall(b"READY=1")
    except OSError:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="luma-hostd")
    sub = parser.add_subparsers(dest="action")
    sub.add_parser("serve", help="avvia il servizio (predefinito)")
    c = sub.add_parser("call", help="manda un comando al servizio in esecuzione")
    c.add_argument("cmd")
    c.add_argument("args", nargs="?", default=None, help="argomenti in JSON")
    c.add_argument("--socket", default=None)
    ns = parser.parse_args(argv)

    logging.basicConfig(
        level=os.environ.get("LUMA_HOSTD_LOG_LEVEL", "INFO").upper(),
        format="%(levelname)s %(name)s: %(message)s",
    )
    cfg = Config.from_env()
    if ns.action == "call":
        with Client(ns.socket or cfg.socket_path, timeout=120) as cl:
            resp = cl.call(ns.cmd, json.loads(ns.args) if ns.args else None)
        print(json.dumps(resp, ensure_ascii=False, indent=2))
        return 0 if resp.get("ok") else 1
    return serve(cfg)


if __name__ == "__main__":
    sys.exit(main())
