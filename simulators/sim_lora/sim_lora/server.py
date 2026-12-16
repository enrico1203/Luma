"""Canale LoRa simulato come processo, per nodi in container diversi.

Protocollo su TCP, una riga JSON per messaggio:

client -> server
    {"op": "hello", "name": "n2", "channel": 18, "air_rate_kbps": 2.4, "network": 1, "power_dbm": 13}
    {"op": "params", "channel": 18, "air_rate_kbps": 2.4, "network": 1, "power_dbm": 13}
    {"op": "tx", "id": 7, "data": "<base64>"}

server -> client
    {"op": "txdone", "id": 7, "airtime_s": 0.21}
    {"op": "rx", "data": "<base64>", "rssi": -92, "snr": 7.5}

Uso::

    python -m sim_lora.server --port 7400 --loss 0.2 --corrupt 0.02 --duplicate 0.05
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import logging
import signal

from .channel import Channel, ChannelConfig, Port, RadioParams

log = logging.getLogger("sim_lora")

__all__ = ["serve", "main", "params_from_msg"]


def params_from_msg(msg: dict) -> RadioParams:
    return RadioParams(
        channel=int(msg.get("channel", 18)),
        air_rate_kbps=float(msg.get("air_rate_kbps", 2.4)),
        network=int(msg.get("network", 1)),
        power_dbm=int(msg.get("power_dbm", 13)),
    )


async def _handle(channel: Channel, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    peer = writer.get_extra_info("peername")
    port: Port | None = None
    write_lock = asyncio.Lock()

    async def send(obj: dict) -> None:
        async with write_lock:
            writer.write(json.dumps(obj).encode() + b"\n")
            await writer.drain()

    async def pump() -> None:
        assert port is not None
        while True:
            frame = await port.receive()
            await send(
                {"op": "rx", "data": base64.b64encode(frame.data).decode(), "rssi": frame.rssi, "snr": frame.snr}
            )

    async def tx(msg_id, data: bytes) -> None:
        assert port is not None
        airtime = await port.transmit(data)
        await send({"op": "txdone", "id": msg_id, "airtime_s": airtime})

    pump_task: asyncio.Task | None = None
    tasks: set[asyncio.Task] = set()
    try:
        while line := await reader.readline():
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            op = msg.get("op")
            if op == "hello" and port is None:
                port = channel.attach(str(msg.get("name", peer)), params_from_msg(msg))
                pump_task = asyncio.create_task(pump())
                log.info("collegato %s %s", port.name, port.params)
            elif port is None:
                continue
            elif op == "params":
                port.set_params(params_from_msg(msg))
                log.info("%s cambia parametri: %s", port.name, port.params)
            elif op == "tx":
                t = asyncio.create_task(tx(msg.get("id"), base64.b64decode(msg["data"])))
                tasks.add(t)
                t.add_done_callback(tasks.discard)
    except (ConnectionError, asyncio.IncompleteReadError):
        pass
    finally:
        if pump_task:
            pump_task.cancel()
        for t in tasks:
            t.cancel()
        if port:
            port.close()
            log.info("scollegato %s", port.name)
        writer.close()


async def serve(host: str, port: int, config: ChannelConfig, stats_every: float = 60.0) -> None:
    channel = Channel(config)
    server = await asyncio.start_server(lambda r, w: _handle(channel, r, w), host, port)
    log.info("canale LoRa simulato su %s:%d (perdita %.0f%%)", host, port, config.loss * 100)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # pragma: no cover
            pass

    async def report() -> None:
        while True:
            await asyncio.sleep(stats_every)
            log.info("statistiche: %s", json.dumps(channel.stats()))

    reporter = asyncio.create_task(report())
    async with server:
        await stop.wait()
    reporter.cancel()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="sim-lora", description="Canale LoRa simulato")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=7400)
    ap.add_argument("--loss", type=float, default=0.0, help="probabilità di perdita, da 0 a 1")
    ap.add_argument("--corrupt", type=float, default=0.0)
    ap.add_argument("--duplicate", type=float, default=0.0)
    ap.add_argument("--latency", type=float, default=0.005, help="secondi aggiunti al tempo in aria")
    ap.add_argument("--time-scale", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--stats-every", type=float, default=60.0)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    cfg = ChannelConfig(
        loss=args.loss,
        corrupt=args.corrupt,
        duplicate=args.duplicate,
        latency_s=args.latency,
        time_scale=args.time_scale,
        seed=args.seed,
    )
    asyncio.run(serve(args.host, args.port, cfg, args.stats_every))


if __name__ == "__main__":
    main()
