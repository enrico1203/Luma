"""Velocità di internet: ping, download e upload verso i server di Cloudflare.

Una misura ogni 30 minuti. La prima arriva 5 minuti dopo l'avvio del backend,
quando i container hanno finito di partire e la rete non è occupata. Ogni
misura scarica al massimo 25 MB e ne carica 10, e si ferma comunque dopo
10 secondi per verso.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx

from luma.connectors.base import Connector, ConnectorManifest
from luma.connectors.registry import register_connector_type

SERVER = "https://speed.cloudflare.com"
FIRST_DELAY_S = 300
DOWNLOAD_BYTES = 25_000_000
UPLOAD_BYTES = 10_000_000
CHUNK = 256 * 1024
MAX_S = 10.0
PINGS = 5
HISTORY = 48  # un giorno di misure


def mbps(n_bytes: int, seconds: float) -> float:
    return round(n_bytes * 8 / max(seconds, 0.001) / 1_000_000, 1)


async def ping(http: httpx.AsyncClient) -> float:
    """Il tempo di andata e ritorno migliore su qualche richiesta vuota, in millisecondi."""
    best = float("inf")
    for _ in range(PINGS):
        start = time.perf_counter()
        response = await http.get(f"{SERVER}/__down", params={"bytes": 0})
        response.raise_for_status()
        best = min(best, time.perf_counter() - start)
    return round(best * 1000, 1)


async def download(http: httpx.AsyncClient) -> float:
    async with http.stream("GET", f"{SERVER}/__down", params={"bytes": DOWNLOAD_BYTES}) as response:
        response.raise_for_status()
        start = time.perf_counter()
        received = 0
        async for chunk in response.aiter_raw():
            received += len(chunk)
            if time.perf_counter() - start > MAX_S:
                break
        return mbps(received, time.perf_counter() - start)


async def upload(http: httpx.AsyncClient) -> float:
    sent = 0
    start = time.perf_counter()

    async def body() -> AsyncIterator[bytes]:
        nonlocal sent
        block = bytes(CHUNK)
        while sent < UPLOAD_BYTES and time.perf_counter() - start < MAX_S:
            sent += CHUNK
            yield block

    response = await http.post(f"{SERVER}/__up", content=body())
    response.raise_for_status()
    return mbps(sent, time.perf_counter() - start)


async def measure(http: httpx.AsyncClient) -> dict[str, Any]:
    latency = await ping(http)
    down = await download(http)
    up = await upload(http)
    return {
        "download_mbps": down,
        "upload_mbps": up,
        "ping_ms": latency,
        "measured_at": datetime.now(UTC).isoformat(),
    }


@register_connector_type
class SpeedtestConnector(Connector):
    manifest = ConnectorManifest(
        type="speedtest",
        name="Speed test",
        description=(
            "Misura la velocità di internet ogni 30 minuti, la prima volta 5 minuti dopo l'accensione. "
            "Usa i server di Cloudflare: ogni misura scarica fino a 25 MB e ne carica fino a 10."
        ),
        refresh_interval_s=1800,
    )

    async def start(self) -> None:
        self._data: dict[str, Any] = dict(self.ctx.load())
        self._first = True
        if self._data:
            self.ctx.publish({**self._data, "running": False})

    async def stop(self) -> None:
        return None

    async def refresh(self) -> None:
        if self._first:
            self._first = False
            await asyncio.sleep(FIRST_DELAY_S)
        self.ctx.publish({**self._data, "running": True})
        try:
            async with self.ctx.http() as http:
                http.timeout = httpx.Timeout(MAX_S + 10)
                result = await measure(http)
        except Exception:
            self.ctx.publish({**self._data, "running": False})
            raise
        history = [*self._data.get("history", []), result][-HISTORY:]
        self._data = {**result, "history": history}
        await self.ctx.save(self._data)
        self.ctx.publish({**self._data, "running": False})
