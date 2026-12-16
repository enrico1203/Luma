import asyncio

import pytest

from sim_lora import Channel, ChannelConfig, RadioParams
from sim_lora.client import connect
from sim_lora.server import _handle


def run(coro):
    return asyncio.run(coro)


def test_delivery_and_airtime():
    async def main():
        ch = Channel(ChannelConfig(time_scale=0))
        a, b, c = ch.attach("a"), ch.attach("b"), ch.attach("c", RadioParams(channel=19))
        airtime = await a.transmit(b"x" * 30)
        assert airtime > 0.05
        frame = await asyncio.wait_for(b.receive(), 1)
        assert frame.data == b"x" * 30 and frame.rssi is not None
        assert c.receive_nowait() is None  # altro canale
        assert a.receive_nowait() is None  # chi trasmette non riceve sé stesso
        assert a.stats.airtime_s == pytest.approx(airtime)
        assert ch.totals.detuned == 1

    run(main())


def test_loss_rate_and_order():
    async def main():
        ch = Channel(ChannelConfig(loss=0.2, time_scale=0, seed=1))
        a, b = ch.attach("a"), ch.attach("b")
        for i in range(2000):
            await a.transmit(i.to_bytes(2, "big"))
        await asyncio.sleep(0.01)
        got = []
        while (f := b.receive_nowait()) is not None:
            got.append(int.from_bytes(f.data, "big"))
        assert 0.15 < 1 - len(got) / 2000 < 0.25
        assert got == sorted(got)  # nessun riordino

    run(main())


def test_corruption_and_duplicates():
    async def main():
        ch = Channel(ChannelConfig(corrupt=1.0, duplicate=1.0, time_scale=0, seed=2))
        a, b = ch.attach("a"), ch.attach("b")
        await a.transmit(b"\x00" * 10)
        await asyncio.sleep(0.01)
        f1, f2 = b.receive_nowait(), b.receive_nowait()
        assert f1 is not None and f2 is not None and f1.data == f2.data != b"\x00" * 10
        assert ch.totals.corrupted == 1 and ch.totals.duplicated == 1

    run(main())


def test_delay_scaled():
    async def main():
        ch = Channel(ChannelConfig(time_scale=1.0, latency_s=0.05))
        a, b = ch.attach("a", RadioParams(air_rate_kbps=62.5)), ch.attach("b", RadioParams(air_rate_kbps=62.5))
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        await a.transmit(b"y" * 20)
        await asyncio.wait_for(b.receive(), 1)
        assert loop.time() - t0 >= 0.05

    run(main())


def test_remote_server_round_trip():
    async def main():
        ch = Channel(ChannelConfig(time_scale=0))
        server = await asyncio.start_server(lambda r, w: _handle(ch, r, w), "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        async with server:
            a = await connect("127.0.0.1", port, "a")
            b = await connect("127.0.0.1", port, "b")
            await asyncio.sleep(0.05)
            airtime = await a.transmit(b"ciao")
            assert airtime > 0
            frame = await asyncio.wait_for(b.receive(), 2)
            assert frame.data == b"ciao"
            b.set_params(RadioParams(channel=5))
            await asyncio.sleep(0.05)
            await a.transmit(b"perso")
            await asyncio.sleep(0.05)
            assert b._queue.empty()
            a.close()
            b.close()

    run(main())
