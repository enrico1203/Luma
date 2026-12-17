"""Collegamento con il servizio `voice` (piano, R-52).

Finché la voce è attiva si resta in ascolto degli eventi di `voice`: il microfono
è aperto solo in quel periodo. Gli eventi vanno al display, che apre il pannello
dell'agente e manda la frase come se fosse stata scritta.
"""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING

import httpx
import structlog

from luma.core.permissions import KIOSK_USER_ID

if TYPE_CHECKING:
    from luma.context import AppContext

log = structlog.get_logger(__name__)

RETRY_S = 10
# `voice` si fa vivo ogni pochi secondi; il primo evento aspetta il caricamento del modello
TIMEOUT = httpx.Timeout(10, read=60)


class VoiceLink:
    def __init__(self, ctx: AppContext) -> None:
        self._ctx = ctx
        self._task: asyncio.Task[None] | None = None

    async def set_enabled(self, enabled: bool) -> None:
        if enabled and self._task is None:
            self._publish("starting")
            self._task = asyncio.create_task(self._run(), name="voice")
        elif not enabled:
            await self.stop()
            self._publish("off")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    def _publish(self, status: str, detail: str | None = None) -> None:
        self._ctx.state.set("system/voice", {"status": status, "detail": detail})

    async def _run(self) -> None:
        while True:
            try:
                await self._listen()
            except (httpx.HTTPError, ValueError) as exc:
                log.warning("voice_unreachable", error=repr(exc))
                self._publish("error", "Il servizio vocale non risponde")
            await asyncio.sleep(RETRY_S)

    async def _listen(self) -> None:
        async with (
            httpx.AsyncClient(timeout=TIMEOUT) as http,
            http.stream("GET", f"{self._ctx.settings.voice_url}/listen") as response,
        ):
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line:
                    continue
                event = json.loads(line)
                match event["phase"]:
                    case "ready":
                        self._publish("ok")
                    case "error":
                        self._publish("error", event["text"])
                    case _:
                        self._ctx.state.event("voice", event, audience=KIOSK_USER_ID)
