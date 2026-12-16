"""sim-wled: un ESP32 con WLED, visto dal broker MQTT di LUMA.

Topic (contracts/mqtt.md, prefisso ``SIM_WLED_TOPIC``, predefinito ``luma/led``):

- ascolta ``<topic>/api`` (JSON o API HTTP di WLED), ``<topic>`` (ON, OFF, T,
  luminosità) e ``<topic>/col`` (colore);
- pubblica ``<topic>/status`` ``online`` (retained) con testamento ``offline``,
  e dopo ogni cambio ``<topic>/g``, ``<topic>/c``, ``<topic>/v``.

Espone anche, solo sulla rete interna, l'API HTTP di lettura di WLED:
``/json``, ``/json/state``, ``/json/info``, ``/json/effects``, ``/json/eff``
(elenco con ID), più ``/health`` e ``POST /sim/drop`` per simulare una caduta
della connessione (il broker pubblica il testamento).
"""

from __future__ import annotations

import json
import logging
import os
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

from .state import WledState, load_effects

log = logging.getLogger("sim_wled")


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _read_secret(path: str) -> str | None:
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except FileNotFoundError:
        return None


class SimWled:
    def __init__(self) -> None:
        self.topic = _env("SIM_WLED_TOPIC", "luma/led").rstrip("/")
        self.retain = _env("SIM_WLED_RETAIN", "0") == "1"
        self.state = WledState(
            name=_env("SIM_WLED_NAME", "LUMA LED"),
            led_count=int(_env("SIM_WLED_LED_COUNT", "60")),
            effects=load_effects(os.environ.get("SIM_WLED_EFFECTS_FILE") or None),
        )
        self.lock = threading.Lock()
        self.connected = threading.Event()
        self.client = mqtt.Client(
            CallbackAPIVersion.VERSION2,
            client_id=_env("SIM_WLED_CLIENT_ID", "sim-wled"),
            protocol=mqtt.MQTTv311,
        )
        user = _env("SIM_WLED_MQTT_USERNAME", "wled")
        password = _read_secret(_env("SIM_WLED_MQTT_PASSWORD_FILE", "/run/secrets/wled")) or os.environ.get(
            "SIM_WLED_MQTT_PASSWORD"
        )
        if user:
            self.client.username_pw_set(user, password)
        self.client.will_set(f"{self.topic}/status", "offline", qos=1, retain=True)
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    # --- MQTT ------------------------------------------------------------

    def _on_connect(self, client: mqtt.Client, _ud: Any, _flags: Any, reason: Any, _props: Any) -> None:
        if reason.is_failure:
            log.warning("connessione rifiutata dal broker: %s", reason)
            return
        log.info("collegato al broker, topic %s", self.topic)
        client.subscribe([(f"{self.topic}/api", 0), (self.topic, 0), (f"{self.topic}/col", 0)])
        client.publish(f"{self.topic}/status", "online", qos=1, retain=True)
        self.connected.set()
        self.publish_state()

    def _on_disconnect(self, _c: mqtt.Client, _ud: Any, _flags: Any, reason: Any, _props: Any) -> None:
        self.connected.clear()
        log.info("scollegato dal broker: %s", reason)

    def _on_message(self, _c: mqtt.Client, _ud: Any, msg: mqtt.MQTTMessage) -> None:
        payload = msg.payload.decode("utf-8", errors="replace")
        try:
            with self.lock:
                if msg.topic == f"{self.topic}/api":
                    changed = self.state.apply_api_payload(payload)
                elif msg.topic == f"{self.topic}/col":
                    changed = self.state.apply_color_command(payload)
                else:
                    changed = self.state.apply_topic_command(payload)
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            log.warning("comando ignorato su %s: %s", msg.topic, exc)
            return
        log.info("comando su %s: %s (cambiato: %s)", msg.topic, payload[:200], changed)
        # WLED ripubblica lo stato anche se il comando non cambia nulla.
        self.publish_state()

    def publish_state(self) -> None:
        with self.lock:
            outputs = self.state.mqtt_outputs()
        for sub, value in outputs.items():
            self.client.publish(f"{self.topic}/{sub}", value, qos=0, retain=self.retain)

    def drop_connection(self) -> None:
        """Chiude il socket senza DISCONNECT: il broker pubblica il testamento."""
        sock = self.client.socket()
        if sock is not None:
            log.info("simulo una caduta della connessione")
            try:
                sock.close()
            except OSError:
                pass

    # --- HTTP ------------------------------------------------------------

    def http_get(self, path: str) -> tuple[int, Any]:
        with self.lock:
            st = self.state
            routes: dict[str, Any] = {
                "/json/state": st.state_json(),
                "/json/info": st.info_json(),
                "/json/effects": [e["name"] for e in st.effects],
                "/json/eff": st.effects,
                "/json": {
                    "state": st.state_json(),
                    "info": st.info_json(),
                    "effects": [e["name"] for e in st.effects],
                    "eff": st.effects,
                },
            }
        if path == "/health":
            return (200 if self.connected.is_set() else 503), {"mqtt": self.connected.is_set()}
        if path in routes:
            return 200, routes[path]
        return 404, {"error": "non trovato"}

    def http_post_state(self, body: bytes) -> tuple[int, Any]:
        try:
            cmd = json.loads(body or b"{}")
            if not isinstance(cmd, dict):
                raise TypeError("serve un oggetto JSON")
            with self.lock:
                self.state.apply_json(cmd)
                result = self.state.state_json()
        except (ValueError, TypeError) as exc:
            return 400, {"error": str(exc)}
        self.publish_state()
        return 200, result

    # --- avvio -----------------------------------------------------------

    def run(self) -> None:
        host = _env("SIM_WLED_MQTT_HOST", "mqtt")
        port = int(_env("SIM_WLED_MQTT_PORT", "1883"))
        http_port = int(_env("SIM_WLED_HTTP_PORT", "8080"))
        flap_s = float(_env("SIM_WLED_DROP_EVERY_S", "0"))

        server = ThreadingHTTPServer(("0.0.0.0", http_port), _handler_for(self))
        threading.Thread(target=server.serve_forever, name="http", daemon=True).start()
        log.info("API HTTP su :%d", http_port)

        if flap_s > 0:

            def flapper() -> None:
                while True:
                    time.sleep(flap_s)
                    self.drop_connection()

            threading.Thread(target=flapper, name="flap", daemon=True).start()

        def stop(*_: Any) -> None:
            log.info("arresto")
            self.client.publish(f"{self.topic}/status", "offline", qos=1, retain=True)
            self.client.disconnect()

        if threading.current_thread() is threading.main_thread():
            signal.signal(signal.SIGTERM, stop)
            signal.signal(signal.SIGINT, stop)

        while True:
            try:
                self.client.connect(host, port, keepalive=15)
                break
            except OSError as exc:
                log.info("broker %s:%d non raggiungibile (%s), riprovo", host, port, exc)
                time.sleep(2)
        self.client.loop_forever(retry_first_connection=True)
        server.shutdown()


def _handler_for(sim: SimWled) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: Any) -> None:
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            self._send(*sim.http_get(self.path.rstrip("/") or "/"))

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            path = self.path.rstrip("/")
            if path in ("/json/state", "/json"):
                self._send(*sim.http_post_state(body))
            elif path == "/sim/drop":
                sim.drop_connection()
                self._send(202, {"ok": True})
            else:
                self._send(404, {"error": "non trovato"})

        def log_message(self, fmt: str, *args: Any) -> None:
            log.debug("http: " + fmt, *args)

    return Handler


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("SIM_WLED_LOG_LEVEL", "INFO"),
        format="%(asctime)s sim-wled %(levelname)s %(message)s",
        stream=sys.stdout,
    )
    SimWled().run()


if __name__ == "__main__":
    main()
