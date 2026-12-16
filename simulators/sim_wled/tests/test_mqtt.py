"""Prova con un broker vero. Si attiva con SIM_WLED_TEST_MQTT_HOST.

Avvia il simulatore in un thread e controlla status, g, c, v e testamento.
"""

import os
import queue
import threading
import time
import uuid

import pytest

mqtt = pytest.importorskip("paho.mqtt.client")

HOST = os.environ.get("SIM_WLED_TEST_MQTT_HOST")
pytestmark = pytest.mark.skipif(not HOST, reason="SIM_WLED_TEST_MQTT_HOST non impostato")


def _client(user_env: str, pw_env: str) -> "mqtt.Client":
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"t-{uuid.uuid4().hex[:8]}")
    c.username_pw_set(os.environ[user_env], os.environ[pw_env])
    c.connect(HOST, int(os.environ.get("SIM_WLED_TEST_MQTT_PORT", "1883")))
    c.loop_start()
    return c


def test_roundtrip_and_last_will(monkeypatch):
    from sim_wled.__main__ import SimWled

    topic = "luma/led"
    monkeypatch.setenv("SIM_WLED_MQTT_HOST", HOST)
    monkeypatch.setenv("SIM_WLED_MQTT_PORT", os.environ.get("SIM_WLED_TEST_MQTT_PORT", "1883"))
    monkeypatch.setenv("SIM_WLED_MQTT_USERNAME", os.environ["SIM_WLED_TEST_WLED_USER"])
    monkeypatch.setenv("SIM_WLED_MQTT_PASSWORD", os.environ["SIM_WLED_TEST_WLED_PASSWORD"])
    monkeypatch.setenv("SIM_WLED_MQTT_PASSWORD_FILE", "")
    monkeypatch.setenv("SIM_WLED_HTTP_PORT", "18089")
    monkeypatch.setenv("SIM_WLED_CLIENT_ID", f"sim-wled-test-{uuid.uuid4().hex[:6]}")

    got: queue.Queue[tuple[str, str]] = queue.Queue()
    obs = _client("SIM_WLED_TEST_BACKEND_USER", "SIM_WLED_TEST_BACKEND_PASSWORD")
    obs.on_message = lambda _c, _u, m: got.put((m.topic, m.payload.decode()))
    obs.subscribe(f"{topic}/#")

    sim = SimWled()
    threading.Thread(target=sim.run, daemon=True).start()

    def wait_for(t: str, pred, timeout: float = 10.0) -> str:
        end = time.time() + timeout
        while time.time() < end:
            try:
                top, val = got.get(timeout=0.5)
            except queue.Empty:
                continue
            if top == t and pred(val):
                return val
        raise AssertionError(f"nessun messaggio valido su {t}")

    wait_for(f"{topic}/status", lambda v: v == "online")
    obs.publish(f"{topic}/api", '{"on":true,"bri":178,"seg":[{"col":[[255,122,0]],"fx":67}]}')
    wait_for(f"{topic}/g", lambda v: v == "178")
    wait_for(f"{topic}/c", lambda v: v == "#FF7A00")
    wait_for(f"{topic}/v", lambda v: "<fx>67</fx>" in v)

    sim.drop_connection()
    wait_for(f"{topic}/status", lambda v: v == "offline", timeout=40)
    # paho si ricollega da solo e torna online.
    wait_for(f"{topic}/status", lambda v: v == "online", timeout=40)
    obs.loop_stop()
