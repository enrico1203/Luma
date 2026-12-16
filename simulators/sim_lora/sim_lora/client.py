"""Porta remota verso ``sim_lora.server``, con la stessa interfaccia di ``Port``."""

from __future__ import annotations

import asyncio
import base64
import itertools
import json

from .channel import RadioParams, RxFrame

__all__ = ["RemotePort", "connect"]


class RemotePort:
    def __init__(self, name: str, params: RadioParams, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self.name = name
        self.params = params
        self._reader = reader
        self._writer = writer
        self._queue: asyncio.Queue[RxFrame] = asyncio.Queue()
        self._pending: dict[int, asyncio.Future] = {}
        self._ids = itertools.count(1)
        self._lock = asyncio.Lock()
        self.closed = False
        self._task = asyncio.create_task(self._read_loop())

    async def _send(self, obj: dict) -> None:
        async with self._lock:
            self._writer.write(json.dumps(obj).encode() + b"\n")
            await self._writer.drain()

    async def _read_loop(self) -> None:
        try:
            while line := await self._reader.readline():
                msg = json.loads(line)
                if msg.get("op") == "rx":
                    self._queue.put_nowait(RxFrame(base64.b64decode(msg["data"]), msg.get("rssi"), msg.get("snr")))
                elif msg.get("op") == "txdone":
                    fut = self._pending.pop(msg.get("id"), None)
                    if fut and not fut.done():
                        fut.set_result(float(msg.get("airtime_s", 0.0)))
        except (ConnectionError, ValueError):
            pass
        finally:
            self.closed = True
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(ConnectionError("canale simulato non raggiungibile"))

    @staticmethod
    def _params_msg(params: RadioParams) -> dict:
        return {
            "channel": params.channel,
            "air_rate_kbps": params.air_rate_kbps,
            "network": params.network,
            "power_dbm": params.power_dbm,
        }

    async def hello(self) -> None:
        await self._send({"op": "hello", "name": self.name, **self._params_msg(self.params)})

    def set_params(self, params: RadioParams) -> None:
        self.params = params
        asyncio.get_running_loop().create_task(self._send({"op": "params", **self._params_msg(params)}))

    async def transmit(self, data: bytes) -> float:
        if self.closed:
            raise ConnectionError("canale simulato non raggiungibile")
        msg_id = next(self._ids)
        fut = asyncio.get_running_loop().create_future()
        self._pending[msg_id] = fut
        await self._send({"op": "tx", "id": msg_id, "data": base64.b64encode(data).decode()})
        return await fut

    async def receive(self) -> RxFrame:
        if self.closed and self._queue.empty():
            raise ConnectionError("canale simulato non raggiungibile")
        return await self._queue.get()

    def close(self) -> None:
        self.closed = True
        self._task.cancel()
        self._writer.close()


async def connect(host: str, port: int, name: str, params: RadioParams | None = None) -> RemotePort:
    reader, writer = await asyncio.open_connection(host, port)
    rp = RemotePort(name, params or RadioParams(), reader, writer)
    await rp.hello()
    return rp
