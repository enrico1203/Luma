import pytest

from luma_proto.counter import CounterExhausted, PersistentCounter
from luma_proto.packet import Packet, PacketType, decode_packet, encode_packet
from luma_proto.replay import ReplayGuard, ReplayWindow

KEY = b"k" * 16


def test_strict_window():
    w = ReplayWindow()
    assert w.accept(5)
    assert not w.accept(5)
    assert not w.accept(4)
    assert w.accept(6)
    assert w.accept(100)
    assert not w.accept(99)


def test_bitmap_window():
    w = ReplayWindow(size=8)
    for c in (10, 12, 11):
        assert w.accept(c)
    assert not w.accept(11)
    assert w.accept(9)
    assert w.accept(20)
    assert not w.accept(12)  # fuori finestra
    assert w.accept(15)
    assert not w.accept(15)


def test_guard_persists(tmp_path):
    path = tmp_path / "replay.json"
    g = ReplayGuard(path)
    key = ReplayGuard.key(1, 2)
    assert g.accept(key, 10)
    g2 = ReplayGuard(path)
    assert not g2.accept(key, 10)
    assert not g2.accept(key, 3)
    assert g2.accept(key, 11)


def test_replayed_packet_dropped():
    g = ReplayGuard()
    pkt = Packet(PacketType.TELEMETRY, 1, 0, 2, 33, b"x")
    data = encode_packet(pkt, KEY)
    received = []
    for frame in (data, data, data):
        p = decode_packet(frame, KEY)
        if g.accept(ReplayGuard.key(p.network, p.src), p.counter):
            received.append(p)
    assert len(received) == 1


def test_counter_blocks_and_restart(tmp_path):
    path = tmp_path / "tx.counter"
    c = PersistentCounter(path, block=64)
    values = [c.next() for _ in range(10)]
    assert values == list(range(10))
    assert path.read_text() == "64"
    # riavvio improvviso: si riparte dal blocco successivo
    c2 = PersistentCounter(path, block=64)
    assert c2.next() == 64
    used = set(values) | {64}
    for _ in range(20):
        c3 = PersistentCounter(path, block=64)
        for _ in range(70):
            v = c3.next()
            assert v not in used
            used.add(v)


def test_counter_writes_once_per_block(tmp_path, monkeypatch):
    c = PersistentCounter(tmp_path / "c", block=64)
    writes = []
    orig = c._write
    monkeypatch.setattr(c, "_write", lambda v: (writes.append(v), orig(v)))
    for _ in range(200):
        c.next()
    assert writes == [64, 128, 192, 256]


def test_counter_exhausted(tmp_path):
    c = PersistentCounter(tmp_path / "c", block=4, start=0, limit=5)
    for _ in range(6):
        c.next()
    with pytest.raises(CounterExhausted):
        c.next()


def test_corrupt_counter_file(tmp_path):
    p = tmp_path / "c"
    p.write_text("garbage")
    with pytest.raises(RuntimeError):
        PersistentCounter(p)
