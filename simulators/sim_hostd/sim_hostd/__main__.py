"""Avvio di sim-hostd: socket Unix con il protocollo di luma-hostd più un piccolo
endpoint HTTP per cambiare lo stato finto.

Variabili:
  SIM_HOSTD_SOCKET       socket (/run/luma/hostd.sock)
  SIM_HOSTD_SOCKET_MODE  permessi del socket in ottale (0666: in sviluppo il gruppo non conta)
  SIM_HOSTD_SOCKET_GROUP gruppo del socket (vuoto)
  SIM_HOSTD_HTTP         indirizzo:porta del controllo HTTP (0.0.0.0:8091; vuoto per disattivarlo)
  SIM_HOSTD_SCENARIO     scenario iniziale (normale)
  SIM_HOSTD_STATE_FILE   file JSON con modifiche allo stato, riletto quando cambia (vuoto)
  SIM_HOSTD_GRACE_S      secondi prima di no_link (30)
"""

from __future__ import annotations

import json
import logging
import os
import signal
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from luma_hostd.protocol import FuncDispatcher
from luma_hostd.server import HostdServer

from .service import SimHostd

log = logging.getLogger("sim_hostd")

MAX_BODY = 64 * 1024

HELP = {
    "GET /state": "stato finto, stato di rete calcolato, aggiornamento in corso",
    "PATCH /state": "modifica parziale dello stato, per esempio {\"ethernet\":{\"connected\":false}}",
    "POST /scenario/<nome>": "riparte da uno scenario pronto",
    "POST /reset": "riparte dallo scenario normale, come un hub appena acceso",
    "GET /events": "ultimi comandi ricevuti sul socket",
}


def make_http(sim: SimHostd, host: str, port: int) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            log.debug("http " + fmt, *args)

        def _send(self, code: int, body: Any) -> None:
            data = json.dumps(body, ensure_ascii=False, indent=2).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body(self) -> Any:
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise ValueError("richiesta troppo grande")
            raw = self.rfile.read(n) if n else b"{}"
            return json.loads(raw or b"{}")

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/state":
                self._send(200, sim.public_state())
            elif self.path == "/events":
                self._send(200, {"events": list(sim.events)})
            elif self.path in ("/", "/help"):
                self._send(200, {"endpoints": HELP})
            else:
                self._send(404, {"error": "percorso sconosciuto", "endpoints": HELP})

        def do_PATCH(self) -> None:  # noqa: N802
            if self.path != "/state":
                return self._send(404, {"error": "percorso sconosciuto"})
            try:
                self._send(200, sim.patch(self._body()))
            except (ValueError, json.JSONDecodeError) as e:
                self._send(400, {"error": str(e)})

        def do_POST(self) -> None:  # noqa: N802
            try:
                if self.path == "/reset":
                    return self._send(200, sim.reset(fresh=True))
                if self.path.startswith("/scenario/"):
                    return self._send(200, sim.reset(self.path.split("/", 2)[2]))
                if self.path == "/state":
                    return self._send(200, sim.patch(self._body()))
            except (ValueError, json.JSONDecodeError) as e:
                return self._send(400, {"error": str(e)})
            self._send(404, {"error": "percorso sconosciuto"})

    return ThreadingHTTPServer((host, port), Handler)


def watch_file(sim: SimHostd, path: str, stop: threading.Event, interval: float = 1.0) -> None:
    """Riapplica il file quando cambia: comodo per i test che non usano HTTP."""
    last = None
    while not stop.is_set():
        try:
            m = os.stat(path).st_mtime_ns
        except FileNotFoundError:
            m = None
        if m is not None and m != last:
            last = m
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                scenario = data.pop("scenario", None) if isinstance(data, dict) else None
                if scenario:
                    sim.reset(scenario)
                if data:
                    sim.patch(data)
                log.info("stato aggiornato da %s", path)
            except (OSError, ValueError) as e:
                log.warning("file di stato non valido: %s", e)
        stop.wait(interval)


def main() -> int:
    logging.basicConfig(level=os.environ.get("SIM_HOSTD_LOG_LEVEL", "INFO").upper(),
                        format="%(levelname)s %(name)s: %(message)s")
    sock_path = os.environ.get("SIM_HOSTD_SOCKET", "/run/luma/hostd.sock")
    mode = int(os.environ.get("SIM_HOSTD_SOCKET_MODE", "0666"), 8)
    group = os.environ.get("SIM_HOSTD_SOCKET_GROUP", "") or None
    sim = SimHostd()
    sim.reset(os.environ.get("SIM_HOSTD_SCENARIO", "normale"), fresh=True)
    if os.environ.get("SIM_HOSTD_GRACE_S"):
        sim.patch({"grace_s": float(os.environ["SIM_HOSTD_GRACE_S"])})
    sim.start_monitor()
    stop = threading.Event()

    server = HostdServer(sock_path, FuncDispatcher(sim), group=group, mode=mode)
    http = None
    addr = os.environ.get("SIM_HOSTD_HTTP", "0.0.0.0:8091")
    if addr:
        host, _, port = addr.rpartition(":")
        http = make_http(sim, host or "0.0.0.0", int(port))
        threading.Thread(target=http.serve_forever, daemon=True, name="http").start()
        log.info("controllo HTTP su %s", addr)
    state_file = os.environ.get("SIM_HOSTD_STATE_FILE")
    if state_file:
        threading.Thread(target=watch_file, args=(sim, state_file, stop), daemon=True).start()

    def on_signal(signum: int, _f: object) -> None:
        stop.set()
        sim.stop()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    log.info("sim-hostd in ascolto su %s", sock_path)
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()
        if http:
            http.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
