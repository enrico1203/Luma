"""Prova della fase 2 con un broker Mosquitto vero.

Due nodi simulati: n1 fa da ponte (uplink MQTT), n2 ha solo LoRa. Il canale
``sim-lora`` gira come server TCP e perde il 20% dei pacchetti. Un finto hub
pubblica peers e configurazioni e controlla che nessun ``(id, seq)`` arrivi due
volte e che il cambio dei sensori arrivi a n2 via radio.

Si attiva con ``LUMA_TEST_MQTT=host:porta``, per esempio::

    docker run -d --rm --name luma-nodes-mosquitto -p 21883:1883 \\
        -v $PWD/mosquitto.conf:/mosquitto/config/mosquitto.conf eclipse-mosquitto:2
    LUMA_TEST_MQTT=127.0.0.1:21883 pytest tests/test_integration_mosquitto.py
"""

import asyncio
import copy
import json
import os
import threading
import uuid
from collections import Counter

import pytest
from conftest import KEY_N2, make_settings, peers_msg, run
from luma_node.drivers.env_sim import SimEnvSensors
from luma_node.drivers.factory import Drivers
from luma_node.identity import Identity
from luma_node.runtime import NodeRuntime
from luma_node.storage import DataDir, write_json
from luma_node.system import SimSystem
from luma_proto.enroll import LoraCredentials, MqttCredentials
from sim_lora import Channel, ChannelConfig
from sim_lora.server import _handle

TARGET = os.environ.get("LUMA_TEST_MQTT")
pytestmark = pytest.mark.skipif(not TARGET, reason="serve LUMA_TEST_MQTT=host:porta con un Mosquitto in ascolto")


class FakeHub:
    """Finto hub con paho, indipendente dal client del nodo."""

    def __init__(self, host, port):
        import paho.mqtt.client as mqtt

        self.msgs: list[tuple[str, dict]] = []
        self.lock = threading.Lock()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"hub-{uuid.uuid4().hex[:6]}")
        self.client.on_message = self._on_message
        self.client.connect(host, port)
        self.client.subscribe("luma/#", qos=1)
        self.client.loop_start()

    def _on_message(self, client, userdata, msg):
        if not msg.payload:
            return
        try:
            body = json.loads(msg.payload)
        except ValueError:
            return
        with self.lock:
            self.msgs.append((msg.topic, body))

    def publish(self, topic, body, retain=False):
        payload = json.dumps(body) if body is not None else b""
        self.client.publish(topic, payload, qos=1, retain=retain).wait_for_publish(5)

    def get(self, topic):
        with self.lock:
            return [b for t, b in self.msgs if t == topic]

    def close(self):
        self.client.loop_stop()
        self.client.disconnect()


def test_phase2_two_nodes_20_percent_loss(tmp_path):
    host, _, port = TARGET.rpartition(":")
    port = int(port)
    suffix = uuid.uuid4().hex[:4]
    n1_id, n2_id = f"n1t{suffix}", f"n2t{suffix}"
    n1_cfg = {
        "rev": 1,
        "name": "Ponte di prova",
        "uplink": {"type": "mqtt"},
        "radio": {"channel": 18, "air_rate_kbps": 9.6, "network": 1},
        "modules": {"lora_gateway": {"enabled": True}},
    }
    n2_cfg = {
        "rev": 1,
        "name": "Giardino di prova",
        "uplink": {"type": "lora", "gateway": n1_id},
        "radio": {"channel": 18, "air_rate_kbps": 9.6, "network": 1},
        "modules": {
            "env_hat": {"enabled": True, "sensors": ["temperature", "humidity"], "interval_s": 60},
            "eink": {"enabled": True, "page": "debug"},
        },
    }
    retained = [
        f"luma/gateways/{n1_id}/peers",
        f"luma/nodes/{n1_id}/config/set",
        f"luma/nodes/{n2_id}/config/set",
        f"luma/nodes/{n1_id}/state",
        f"luma/nodes/{n2_id}/state",
        f"luma/nodes/{n1_id}/config/applied",
        f"luma/nodes/{n2_id}/config/applied",
    ]

    async def main():
        hub = FakeHub(host, port)
        channel = Channel(ChannelConfig(loss=0.2, corrupt=0.02, duplicate=0.05, time_scale=0.02, seed=42))
        server = await asyncio.start_server(lambda r, w: _handle(channel, r, w), "127.0.0.1", 0)
        lora_target = f"127.0.0.1:{server.sockets[0].getsockname()[1]}"
        nodes = []
        try:
            hub.publish(f"luma/gateways/{n1_id}/peers", peers_msg((n2_id, 2, KEY_N2)), retain=True)
            hub.publish(f"luma/nodes/{n1_id}/config/set", n1_cfg, retain=True)
            hub.publish(f"luma/nodes/{n2_id}/config/set", n2_cfg, retain=True)
            for node_id, mqtt, lora in (
                (n1_id, MqttCredentials(host, port, "", ""), None),
                (n2_id, None, LoraCredentials(1, 2, KEY_N2)),
            ):
                s = make_settings(tmp_path, node_id, sim_lora=lora_target)
                data = DataDir(tmp_path / node_id)
                # Come in enroll_flow, il nodo riceve la prima configurazione
                # prima di accendere la radio. La revisione 2 viaggia via LoRa.
                if lora:
                    write_json(data.config, n2_cfg)
                drivers = Drivers(s, env_override=SimEnvSensors(seed=9))
                rt = NodeRuntime(s, Identity(node_id, mqtt, lora), data, drivers, SimSystem())
                await rt.start()
                nodes.append(rt)
            n1, n2 = nodes

            async def until(pred, timeout):
                loop = asyncio.get_running_loop()
                end = loop.time() + timeout
                while loop.time() < end:
                    if pred():
                        return
                    await asyncio.sleep(0.1)
                raise AssertionError("tempo scaduto")

            tel_topic = f"luma/nodes/{n2_id}/telemetry"
            applied_topic = f"luma/nodes/{n2_id}/config/applied"
            # n1 applica la sua configurazione (MQTT) e n2 la sua (via radio)
            await until(lambda: {"rev": 1, "ok": True} in hub.get(f"luma/nodes/{n1_id}/config/applied"), 20)
            await until(lambda: len(hub.get(tel_topic)) >= 40, 90)
            assert all(m["via"]["gateway"] == n1_id for m in hub.get(tel_topic))

            # cambio dei sensori dalla "console": scende via radio come differenza
            cfg2 = copy.deepcopy(n2_cfg)
            cfg2["rev"] = 2
            cfg2["modules"]["env_hat"]["sensors"] = ["temperature", "pressure", "voc_index"]
            hub.publish(f"luma/nodes/{n2_id}/config/set", cfg2, retain=True)
            await until(lambda: {"rev": 2, "ok": True} in hub.get(applied_topic), 60)
            await until(
                lambda: (
                    sum(set(m["values"]) == {"temperature", "pressure", "voc_index"} for m in hub.get(tel_topic)) >= 5
                ),
                60,
            )
            # comando via radio
            hub.publish(f"luma/nodes/{n2_id}/cmd", {"id": "cmd-1", "name": "read_now", "args": {}})
            await until(lambda: any(r["id"] == "cmd-1" for r in hub.get(f"luma/nodes/{n2_id}/cmd/result")), 60)

            # si ferma la produzione e si aspetta il recupero di tutto ciò che è in coda
            await n2.modules["env_hat"].stop()
            await until(lambda: n2.uplink.pending_count() == 0, 120)
            await asyncio.sleep(1)

            # nessun duplicato per (id, seq) tra telemetria ed eventi
            for node_id in (n1_id, n2_id):
                seen = Counter()
                for leaf in ("telemetry", "event"):
                    for m in hub.get(f"luma/nodes/{node_id}/{leaf}"):
                        seen[(node_id, m["seq"])] += 1
                dups = {k: v for k, v in seen.items() if v > 1}
                assert not dups, f"duplicati: {dups}"
            # nessuna lettura persa: ogni lettura prodotta da n2 è arrivata una volta
            tel_seqs = {m["seq"] for m in hub.get(tel_topic)}
            assert len(tel_seqs) == n2.modules["env_hat"].readings
            assert channel.totals.lost > 10, channel.stats()
            stats = hub.get(f"luma/gateways/{n1_id}/stats")
            assert stats and stats[-1]["rx"] > 0
            state = hub.get(f"luma/nodes/{n2_id}/state")[-1]
            assert state["uplink"] == "lora" and state["rev"] == 2
            print("canale:", json.dumps(channel.stats()["totals"]), "telemetrie:", len(tel_seqs))
        finally:
            for rt in reversed(nodes):
                await rt.stop()
            server.close()
            for t in retained:
                hub.publish(t, None, retain=True)
            hub.close()

    run(main(), timeout=400)
