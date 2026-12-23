"""Ponte e nodo LoRa nello stesso processo: broker in memoria e canale ``sim_lora``."""

import copy
import itertools
import json
from collections import Counter

from conftest import KEY_N2, N1_CONFIG, N2_CONFIG, NodeHarness, peers_msg, run, wait_for
from sim_lora import Channel, ChannelConfig


def payloads(broker, topic):
    return [json.loads(m.payload) for m in broker.messages(topic) if m.payload]


def last_values(broker, node):
    tel = payloads(broker, f"luma/nodes/{node}/telemetry")
    return set(tel[-1]["values"]) if tel else None


async def setup(tmp_path, broker, loss=0.0, n2_config=N2_CONFIG, seed=7, **n2_over):
    channel = Channel(ChannelConfig(loss=loss, time_scale=0.02, seed=seed))
    n1 = NodeHarness(tmp_path, "n1", broker, channel=channel, config=N1_CONFIG)
    n2 = NodeHarness(
        tmp_path, "n2", broker, channel=channel, config=n2_config, mqtt=False, lora_addr=2, key=KEY_N2, **n2_over
    )
    hub = n1.factory(type("R", (), {"node_id": "hub"})(), None)
    await hub.start()
    await hub.publish("luma/gateways/n1/peers", peers_msg(("n2", 2, KEY_N2)), retain=True)
    await hub.publish("luma/nodes/n2/config/set", n2_config, retain=True)
    await n1.start()
    await n2.start()
    return channel, n1, n2, hub


def no_duplicates(broker, node="n2"):
    seqs = Counter(
        m["seq"]
        for m in payloads(broker, f"luma/nodes/{node}/telemetry") + payloads(broker, f"luma/nodes/{node}/event")
    )
    dups = {s: c for s, c in seqs.items() if c > 1}
    assert not dups, f"seq duplicati: {dups}"


def test_telemetry_via_gateway(tmp_path, broker):
    async def main():
        channel, n1, n2, hub = await setup(tmp_path, broker)
        await wait_for(lambda: len(payloads(broker, "luma/nodes/n2/telemetry")) >= 5)
        tel = payloads(broker, "luma/nodes/n2/telemetry")
        assert tel[0]["via"]["gateway"] == "n1" and "rssi" in tel[0]["via"]
        assert set(tel[0]["values"]) == {"temperature", "humidity"}
        # timestamp ricostruito dall'età: vicino a quello del nodo
        rec_ts = {r["seq"]: r["ts"] for r in n2.rt.events_log}
        boot = next(e for e in payloads(broker, "luma/nodes/n2/event") if e["type"] == "boot")
        assert abs(boot["ts"] - rec_ts[boot["seq"]]) <= 1.5
        state = json.loads(broker.retained["luma/nodes/n2/state"])
        assert state["uplink"] == "lora" and state["rev"] == 1 and state["modules"]["env_hat"] == "ok"
        assert json.loads(broker.retained["luma/nodes/n1/state"])["modules"]["lora_gateway"] == "ok"
        # il nodo 2 non ha WiFi dopo la prima conferma radio (azione simulata)
        assert ("wifi", False) in n2.system.actions
        await wait_for(lambda: payloads(broker, "luma/gateways/n1/stats"))
        stats = payloads(broker, "luma/gateways/n1/stats")[-1]
        assert stats["rx"] > 0 and stats["tx"] > 0 and stats["airtime_s_last_hour"] > 0
        no_duplicates(broker)
        await n2.stop()
        await n1.stop()

    run(main())


def test_config_and_command_via_radio(tmp_path, broker):
    async def main():
        channel, n1, n2, hub = await setup(tmp_path, broker)
        await wait_for(lambda: n1.rt.modules["lora_gateway"].peers.get("n2") is not None)
        await wait_for(lambda: json.loads(broker.retained.get("luma/nodes/n2/config/applied", b"{}")).get("rev") == 1)
        cfg2 = copy.deepcopy(N2_CONFIG)
        cfg2["rev"] = 2
        cfg2["modules"]["env_hat"]["sensors"] = ["temperature", "pressure", "voc_index"]
        await hub.publish("luma/nodes/n2/config/set", cfg2, retain=True)
        await wait_for(lambda: json.loads(broker.retained["luma/nodes/n2/config/applied"]).get("rev") == 2)
        assert json.loads(broker.retained["luma/nodes/n2/config/applied"]) == {"rev": 2, "ok": True}
        assert n2.rt.config.rev == 2
        await wait_for(lambda: last_values(broker, "n2") == {"temperature", "pressure", "voc_index"})
        # comando via radio
        await hub.publish("luma/nodes/n2/cmd", {"id": "c1", "name": "eink_page", "args": {"page": "debug"}})
        await hub.publish("luma/nodes/n2/cmd", {"id": "c2", "name": "wifi_window", "args": {"minutes": 15}})
        await hub.publish("luma/nodes/n2/cmd", {"id": "c3", "name": "camera_record", "args": {}})
        await wait_for(lambda: len(payloads(broker, "luma/nodes/n2/cmd/result")) == 3)
        res = {r["id"]: r for r in payloads(broker, "luma/nodes/n2/cmd/result")}
        assert res["c1"]["status"] == "done" and n2.rt.modules["eink"].last_page == "debug"
        assert res["c2"]["status"] == "done" and ("wifi", True) in n2.system.actions
        assert res["c3"]["status"] == "rejected"
        # configurazione con un modulo che non parte: esito negativo riferito dal ponte
        n2.env.fail_open = True
        cfg3 = copy.deepcopy(cfg2)
        cfg3["rev"] = 3
        cfg3["modules"]["env_hat"]["interval_s"] = 120
        await hub.publish("luma/nodes/n2/config/set", cfg3, retain=True)
        await wait_for(lambda: json.loads(broker.retained["luma/nodes/n2/config/applied"]).get("failed_rev") == 3)
        applied = json.loads(broker.retained["luma/nodes/n2/config/applied"])
        assert applied["ok"] is False and applied["rev"] == 2 and "env_hat" in applied["error"]
        assert n2.rt.config.rev == 2
        n2.env.fail_open = False
        no_duplicates(broker)
        await n2.stop()
        await n1.stop()

    run(main())


def test_gateway_restart_sends_full_config(tmp_path, broker):
    """Il ponte perde lo stato: manda una differenza da una revisione sbagliata e poi la configurazione completa."""

    async def main():
        channel, n1, n2, hub = await setup(tmp_path, broker)
        await wait_for(lambda: json.loads(broker.retained.get("luma/nodes/n2/config/applied", b"{}")).get("rev") == 1)
        await n1.stop()
        (tmp_path / "n1" / "gateway.json").write_text(json.dumps({"n2": {"addr": 2, "key_fp": "x"}}))
        # il ponte crede che il nodo abbia una revisione diversa
        await n1.start()
        gw = n1.rt.modules["lora_gateway"]
        await wait_for(lambda: "n2" in gw.peers)
        gw.peers["n2"].confirmed = {**N2_CONFIG, "rev": 99}
        cfg2 = copy.deepcopy(N2_CONFIG)
        cfg2["rev"] = 5
        cfg2["name"] = "Orto"
        await hub.publish("luma/nodes/n2/config/set", cfg2, retain=True)
        await wait_for(lambda: n2.rt.config.rev == 5)
        assert n2.rt.config.name == "Orto"
        await wait_for(lambda: json.loads(broker.retained["luma/nodes/n2/config/applied"]) == {"rev": 5, "ok": True})
        await n2.stop()
        await n1.stop()

    run(main())


def test_gateway_absent_then_recovery(tmp_path, broker):
    async def main():
        channel, n1, n2, hub = await setup(tmp_path, broker)
        await wait_for(lambda: len(payloads(broker, "luma/nodes/n2/telemetry")) >= 2)
        # il ponte si spegne: il nodo conserva le letture
        await n1.stop()
        up = n2.rt.uplink
        await wait_for(lambda: up.online is False, timeout=20)
        await wait_for(lambda: up.pending_count() >= 10, timeout=20)
        produced = up.pending_count()
        # anche un riavvio del nodo non perde la coda
        await n2.restart()
        up = n2.rt.uplink
        assert up.pending_count() >= produced
        await n1.start()
        await wait_for(lambda: up.pending_count() <= 1, timeout=30)
        tel = payloads(broker, "luma/nodes/n2/telemetry")
        no_duplicates(broker)
        seqs = sorted(m["seq"] for m in tel)
        # tutte le letture del periodo di assenza sono arrivate (nessun buco tra le telemetrie)
        tel_seqs = {r for r in seqs}
        ts_sorted = sorted(tel, key=lambda m: m["seq"])
        assert all(a["ts"] <= b["ts"] + 1.5 for a, b in itertools.pairwise(ts_sorted))
        assert len(tel_seqs) >= produced
        await n2.stop()
        await n1.stop()

    run(main())


def test_loss_20_percent_no_duplicates(tmp_path, broker):
    async def main():
        channel, n1, n2, hub = await setup(tmp_path, broker, loss=0.2, seed=11)
        await wait_for(lambda: len(payloads(broker, "luma/nodes/n2/telemetry")) >= 40, timeout=40)
        cfg2 = copy.deepcopy(N2_CONFIG)
        cfg2["rev"] = 2
        cfg2["modules"]["env_hat"]["sensors"] = ["pressure"]
        await hub.publish("luma/nodes/n2/config/set", cfg2, retain=True)
        await wait_for(
            lambda: json.loads(broker.retained.get("luma/nodes/n2/config/applied", b"{}")).get("rev") == 2, timeout=30
        )
        await wait_for(lambda: last_values(broker, "n2") == {"pressure"}, timeout=30)
        assert channel.totals.lost > 10
        no_duplicates(broker)
        await n2.stop()
        await n1.stop()

    run(main())


def test_radio_change_reverts_without_gateway(tmp_path, broker):
    """Parametri radio nuovi solo sul nodo: dopo il tempo di prova torna ai vecchi e il ponte lo riferisce."""

    async def main():
        channel, n1, n2, hub = await setup(tmp_path, broker)
        await wait_for(lambda: json.loads(broker.retained.get("luma/nodes/n2/config/applied", b"{}")).get("rev") == 1)
        cfg2 = copy.deepcopy(N2_CONFIG)
        cfg2["rev"] = 2
        cfg2["radio"]["channel"] = 5
        await hub.publish("luma/nodes/n2/config/set", cfg2, retain=True)
        await wait_for(lambda: n2.rt.trial is not None and n2.rt.uplink.link.params.channel == 5, timeout=10)
        await wait_for(lambda: n2.rt.trial is None and n2.rt.config.rev == 1, timeout=15)
        assert n2.rt.uplink.link.params.channel == 18
        await wait_for(
            lambda: json.loads(broker.retained["luma/nodes/n2/config/applied"]).get("failed_rev") == 2, timeout=15
        )
        applied = json.loads(broker.retained["luma/nodes/n2/config/applied"])
        assert applied["ok"] is False and applied["rev"] == 1
        # il ponte non riprova la revisione fallita
        assert n1.rt.modules["lora_gateway"].peers["n2"].failed_rev == 2
        await n2.stop()
        await n1.stop()

    run(main())


def test_radio_change_confirmed_when_gateway_follows(tmp_path, broker):
    async def main():
        channel, n1, n2, hub = await setup(tmp_path, broker)
        await wait_for(lambda: json.loads(broker.retained.get("luma/nodes/n2/config/applied", b"{}")).get("rev") == 1)
        cfg2 = copy.deepcopy(N2_CONFIG)
        cfg2["rev"] = 2
        cfg2["radio"]["channel"] = 5
        await hub.publish("luma/nodes/n2/config/set", cfg2, retain=True)
        await wait_for(lambda: n2.rt.trial is not None, timeout=10)
        # l'hub sposta anche il ponte sul canale 5
        n1cfg = copy.deepcopy(N1_CONFIG)
        n1cfg["rev"] = 2
        n1cfg["radio"]["channel"] = 5
        await hub.publish("luma/nodes/n1/config/set", n1cfg, retain=True)
        await wait_for(lambda: n2.rt.trial is None, timeout=10)
        assert n2.rt.config.rev == 2 and n2.rt.uplink.link.params.channel == 5
        await wait_for(
            lambda: json.loads(broker.retained["luma/nodes/n2/config/applied"]) == {"rev": 2, "ok": True}, timeout=10
        )
        before = len(payloads(broker, "luma/nodes/n2/telemetry"))
        await wait_for(lambda: len(payloads(broker, "luma/nodes/n2/telemetry")) > before + 2)
        no_duplicates(broker)
        await n2.stop()
        await n1.stop()

    run(main())


def test_tampered_and_foreign_packets_are_ignored(tmp_path, broker):
    async def main():
        channel, n1, n2, hub = await setup(tmp_path, broker)
        await wait_for(lambda: len(payloads(broker, "luma/nodes/n2/telemetry")) >= 2)
        from luma_proto.packet import Packet, PacketType, encode_packet
        from luma_proto.payloads import Reading, Telemetry, encode_telemetry

        intruder = channel.attach("intruso", channel.ports[0].params)
        # chiave sbagliata, e poi un pacchetto valido ripetuto
        bad = encode_packet(
            Packet(
                PacketType.TELEMETRY,
                1,
                0,
                2,
                10**6,
                encode_telemetry(Telemetry(10**6, [Reading({"temperature": 99.0})])),
            ),
            bytes(16),
        )
        await intruder.transmit(bad)
        gw = n1.rt.modules["lora_gateway"]
        await wait_for(lambda: gw.link.stats.crc_errors >= 1)
        seen_frames = []
        orig = gw.link._on_frame

        async def spy(frame):
            seen_frames.append(frame)
            await orig(frame)

        gw.link._on_frame = spy
        await wait_for(lambda: len(seen_frames) >= 1, timeout=10)
        await intruder.transmit(seen_frames[0].data)  # ripetizione di un pacchetto vero
        await wait_for(lambda: gw.link.stats.replays >= 1)
        assert all(m["values"].get("temperature") != 99.0 for m in payloads(broker, "luma/nodes/n2/telemetry"))
        no_duplicates(broker)
        await n2.stop()
        await n1.stop()

    run(main())


def test_presence_recovers_last_reading_when_sensor_stops(tmp_path, broker):
    """Una lettura persa prima della decima deve arrivare anche senza nuove letture."""

    async def main():
        cfg = copy.deepcopy(N2_CONFIG)
        cfg["modules"] = {}
        channel, n1, n2, _ = await setup(tmp_path, broker, n2_config=cfg)
        up = n2.rt.uplink
        try:
            await wait_for(lambda: "luma/nodes/n2/state" in broker.retained and up.online and not up.pending_count())
            channel.config.loss = 1.0
            rec = await n2.rt.emit_reading({"temperature": 10.0})
            await wait_for(lambda: up.sends_since_ack == 1 and channel.totals.lost > 0)
            channel.config.loss = 0.0
            up.state_changed()
            await wait_for(lambda: up.pending_count() == 0)
            assert [m["seq"] for m in payloads(broker, "luma/nodes/n2/telemetry")] == [rec["seq"]]
        finally:
            await n2.stop()
            await n1.stop()

    run(main())


def test_status_of_peers_survives_without_hub(tmp_path, broker):
    """Il ponte conosce lo stato della radio anche se riparte senza broker."""

    async def main():
        _, n1, n2, _ = await setup(tmp_path, broker)
        gw = n1.rt.modules["lora_gateway"]
        await wait_for(lambda: gw.peer_status() and gw.peer_status()[0]["values"])
        peer = gw.peer_status()[0]
        assert peer["name"] == "Giardino" and peer["online"] is True
        assert set(peer["values"]) == {"temperature", "humidity"}
        assert n1.rt.connections()["hub"] is True
        assert (tmp_path / "n1" / "peers.json").stat().st_mode & 0o077 == 0

        await n2.stop()
        await n1.stop()
        broker.retained.clear()
        await n1.start()
        gw = n1.rt.modules["lora_gateway"]
        assert gw.peer_status()[0]["online"] is None
        gw.peers["n2"].added -= 1000
        assert gw.peer_status()[0]["online"] is False
        await n1.stop()

    run(main())
