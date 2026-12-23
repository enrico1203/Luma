import asyncio
import copy
import dataclasses
import json

from conftest import KEY_N2, N1_CONFIG, N2_CONFIG, NodeHarness, run, wait_for
from luma_node.drivers.env_sim import SimEnvSensors
from luma_node.identity import Identity, load_identity
from luma_node.main import run_node
from luma_node.settings import Settings
from luma_proto.config import NodeConfig
from luma_proto.enroll import LoraCredentials

CFG = {
    "rev": 1,
    "name": "Ingresso",
    "uplink": {"type": "mqtt"},
    "modules": {
        "env_hat": {"enabled": True, "sensors": ["temperature", "humidity"], "interval_s": 60},
        "eink": {"enabled": True, "page": "normal"},
    },
}


def payloads(broker, topic):
    return [json.loads(m.payload) for m in broker.messages(topic) if m.payload]


def last_values(broker, node):
    tel = payloads(broker, f"luma/nodes/{node}/telemetry")
    return set(tel[-1]["values"]) if tel else None


def test_state_telemetry_and_seq(tmp_path, broker):
    async def main():
        h = NodeHarness(tmp_path, "n1", broker, config=CFG)
        rt = await h.start()
        await wait_for(lambda: len(payloads(broker, "luma/nodes/n1/telemetry")) >= 3)
        state = json.loads(broker.retained["luma/nodes/n1/state"])
        assert state["online"] is True and state["rev"] == 1 and state["uplink"] == "mqtt"
        assert state["modules"] == {"env_hat": "ok", "eink": "ok", "camera": "off", "lora_gateway": "off"}
        tel = payloads(broker, "luma/nodes/n1/telemetry")
        assert set(tel[0]["values"]) == {"temperature", "humidity"}
        events = payloads(broker, "luma/nodes/n1/event")
        assert events[0]["type"] == "boot"
        seqs = sorted(m["seq"] for m in events + tel)
        assert len(seqs) == len(set(seqs))
        # il seq sopravvive al riavvio e non torna indietro
        last = max(seqs)
        await h.restart()
        await wait_for(lambda: len(payloads(broker, "luma/nodes/n1/telemetry")) > len(tel) + 1)
        later = [m["seq"] for m in payloads(broker, "luma/nodes/n1/#") if "seq" in m]
        assert all(s > last for s in later[len(seqs) :])
        assert (tmp_path / "n1" / "eink" / "current.png").exists()
        await h.stop()
        # arresto pulito: stato offline retained
        assert json.loads(broker.retained["luma/nodes/n1/state"]) == {"online": False}
        _ = rt

    run(main())


def test_config_change_and_rollback(tmp_path, broker):
    async def main():
        env = SimEnvSensors(seed=2)
        h = NodeHarness(tmp_path, "n1", broker, config=CFG, env=env)
        await h.start()
        hub = h.factory(type("R", (), {"node_id": "hub"})(), None)
        await hub.start()
        # nuova revisione valida: cambia i sensori
        cfg2 = copy.deepcopy(CFG)
        cfg2["rev"] = 2
        cfg2["modules"]["env_hat"]["sensors"] = ["pressure", "voc_index"]
        await hub.publish("luma/nodes/n1/config/set", cfg2, retain=True)
        await wait_for(lambda: json.loads(broker.retained.get("luma/nodes/n1/config/applied", b"{}")).get("rev") == 2)
        assert json.loads(broker.retained["luma/nodes/n1/config/applied"]) == {"rev": 2, "ok": True}
        await wait_for(lambda: last_values(broker, "n1") == {"pressure", "voc_index"})
        # revisione con un modulo che non parte: si torna alla 2
        env.fail_open = True
        cfg3 = copy.deepcopy(cfg2)
        cfg3["rev"] = 3
        cfg3["modules"]["env_hat"]["interval_s"] = 30
        await hub.publish("luma/nodes/n1/config/set", cfg3, retain=True)
        await wait_for(lambda: json.loads(broker.retained["luma/nodes/n1/config/applied"]).get("failed_rev") == 3)
        applied = json.loads(broker.retained["luma/nodes/n1/config/applied"])
        assert applied["ok"] is False and applied["rev"] == 2 and "env_hat" in applied["error"]
        assert h.rt.config.rev == 2
        assert json.loads((tmp_path / "n1" / "config.json").read_text())["rev"] == 2
        # il modulo è stato riavviato con la configurazione vecchia... che ora non parte: errore visibile
        env.fail_open = False
        # configurazione non valida
        await hub.publish(
            "luma/nodes/n1/config/set", {"rev": 4, "name": "", "uplink": {"type": "mqtt"}, "modules": {}}, retain=True
        )
        await wait_for(lambda: json.loads(broker.retained["luma/nodes/n1/config/applied"]).get("failed_rev") == 4)
        assert "non valida" in json.loads(broker.retained["luma/nodes/n1/config/applied"])["error"]
        # revisione vecchia
        old = copy.deepcopy(CFG)
        await hub.publish("luma/nodes/n1/config/set", old, retain=True)
        await wait_for(lambda: json.loads(broker.retained["luma/nodes/n1/config/applied"]).get("failed_rev") == 1)
        # la stessa revisione attiva è idempotente
        await hub.publish("luma/nodes/n1/config/set", cfg2, retain=True)
        await wait_for(lambda: json.loads(broker.retained["luma/nodes/n1/config/applied"]) == {"rev": 2, "ok": True})
        await h.stop()

    run(main())


def test_commands(tmp_path, broker):
    async def main():
        h = NodeHarness(tmp_path, "n1", broker, config=CFG)
        rt = await h.start()
        hub = h.factory(type("R", (), {"node_id": "hub"})(), None)
        await hub.start()

        def results():
            return {r["id"]: r for r in payloads(broker, "luma/nodes/n1/cmd/result")}

        n_before = len(payloads(broker, "luma/nodes/n1/telemetry"))
        await hub.publish(
            "luma/nodes/n1/cmd", {"id": "a", "name": "read_now", "args": {}, "expires_ts": rt.clock() + 60}
        )
        await hub.publish("luma/nodes/n1/cmd", {"id": "b", "name": "eink_page", "args": {"page": "debug"}})
        await hub.publish("luma/nodes/n1/cmd", {"id": "c", "name": "camera_record", "args": {}})
        await hub.publish("luma/nodes/n1/cmd", {"id": "d", "name": "wifi_window", "args": {"minutes": 15}})
        await hub.publish("luma/nodes/n1/cmd", {"id": "e", "name": "boh", "args": {}})
        await hub.publish(
            "luma/nodes/n1/cmd", {"id": "f", "name": "read_now", "args": {}, "expires_ts": rt.clock() - 1}
        )
        await hub.publish("luma/nodes/n1/cmd", {"id": "g", "name": "eink_page", "args": {"page": "nuova"}})
        await wait_for(lambda: len(results()) == 7)
        r = results()
        assert r["a"]["status"] == "done" and r["b"]["status"] == "done"
        assert r["c"]["status"] == "rejected"  # telecamera spenta
        assert r["d"]["status"] == "rejected"  # solo nodi LoRa
        assert r["e"]["status"] == "rejected" and r["f"]["detail"] == "comando scaduto"
        assert r["g"]["status"] == "rejected"
        assert len(payloads(broker, "luma/nodes/n1/telemetry")) > n_before
        assert rt.modules["eink"].last_page == "debug"
        # stesso id ripetuto: non si esegue due volte
        reads = rt.modules["env_hat"].readings
        await hub.publish("luma/nodes/n1/cmd", {"id": "a", "name": "read_now", "args": {}})
        await wait_for(lambda: len(payloads(broker, "luma/nodes/n1/cmd/result")) == 8)
        assert rt.modules["env_hat"].readings == reads
        # riavvio: il programma riparte (riavvio simulato)
        await hub.publish("luma/nodes/n1/cmd", {"id": "r", "name": "reboot", "args": {}})
        await asyncio.wait_for(rt.run(), 5)
        assert ("reboot", None) in h.system.actions
        await h.stop()

    run(main())


def test_buffer_when_broker_down(tmp_path, broker):
    async def main():
        h = NodeHarness(tmp_path, "n1", broker, config=CFG)
        rt = await h.start()
        await wait_for(lambda: len(payloads(broker, "luma/nodes/n1/telemetry")) >= 1)
        await broker.set_up(False)
        assert json.loads(broker.retained["luma/nodes/n1/state"]) == {"online": False}  # testamento
        sent_before = len(payloads(broker, "luma/nodes/n1/telemetry"))
        await wait_for(lambda: rt.uplink.pending_count() >= 4)
        # riavvio durante l'assenza: la coda è su disco
        await h.restart()
        assert h.rt.uplink.pending_count() >= 4
        await broker.set_up(True)
        await wait_for(lambda: h.rt.uplink.pending_count() == 0)
        tel = payloads(broker, "luma/nodes/n1/telemetry")
        assert len(tel) >= sent_before + 4
        seqs = [m["seq"] for m in tel]
        assert len(seqs) == len(set(seqs)) and seqs == sorted(seqs)
        await wait_for(lambda: json.loads(broker.retained["luma/nodes/n1/state"])["online"] is True)
        await h.stop()

    run(main())


def test_sensor_error_events(tmp_path, broker):
    async def main():
        env = SimEnvSensors(seed=1, broken={"humidity"})
        h = NodeHarness(tmp_path, "n1", broker, config=CFG, env=env, extreme_low_c=100.0)
        rt = await h.start()
        await wait_for(lambda: len(payloads(broker, "luma/nodes/n1/telemetry")) >= 2)
        events = payloads(broker, "luma/nodes/n1/event")
        types = [e["type"] for e in events]
        assert types.count("sensor_error") == 1  # solo al cambio di stato
        assert types.count("extreme") == 1
        err = next(e for e in events if e["type"] == "sensor_error")
        assert err["data"]["sensor"] == "humidity"
        assert last_values(broker, "n1") == {"temperature"}
        assert rt.module_states()["env_hat"] == "error"
        await h.stop()

    run(main())


def test_wifi_node_gets_radio_credentials_when_it_moves_to_lora(tmp_path, broker, monkeypatch):
    """Abbinato via WiFi, senza chiave radio: la chiede all'hub e la conserva."""
    asked = []

    def fetch(identity):
        asked.append(identity.api_token)
        return LoraCredentials(1, 2, KEY_N2)

    monkeypatch.setattr("luma_node.runtime.fetch_radio_credentials", fetch)

    async def go():
        node = NodeHarness(tmp_path, "n2", broker, config=N1_CONFIG, hub_url="http://hub")
        rt = await node.start()
        result = await rt.apply_config({**N2_CONFIG, "rev": 2})
        assert result.ok and result.restart, result.error
        assert rt.config.uplink_type == "lora" and rt.trial["kind"] == "uplink"
        assert load_identity(node.data).lora.key == KEY_N2
        await node.stop()

    run(go())
    assert asked == ["token-di-prova"]


def test_node_restarts_on_lora_with_the_credentials_it_just_received(tmp_path, monkeypatch):
    """Dopo il cambio di uplink il programma riparte con la nuova identità, non con quella letta all'avvio."""
    seen = []
    stop = asyncio.Event()

    class FakeRuntime:
        def __init__(self, settings, identity, *args, **kwargs):
            self.identity = identity
            self.config = NodeConfig.from_dict(N1_CONFIG)
            seen.append(identity.lora)

        async def start(self):
            if len(seen) == 2:
                stop.set()

        async def run(self):
            self.identity = dataclasses.replace(self.identity, lora=LoraCredentials(1, 2, KEY_N2))
            return "uplink cambiato"

        async def stop(self):
            pass

    monkeypatch.setattr("luma_node.main.NodeRuntime", FakeRuntime)
    monkeypatch.setattr("luma_node.main.load_identity", lambda data: Identity("n2", None, None))
    settings = Settings(data_dir=str(tmp_path), drivers="sim")
    run(asyncio.wait_for(run_node(settings, stop), 10))
    assert [lora.key if lora else None for lora in seen] == [None, KEY_N2]
