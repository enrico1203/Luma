"""Display e-ink: pagina normale, debug, abbinamento ed errore."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from luma_proto.config import PAGES, EinkConfig, NodeConfig

from ..drivers.eink import EinkDisplay, EinkError
from ..eink_render import render_page
from . import CommandResult, Module, ModuleError

log = logging.getLogger(__name__)

CHECK_S = 5.0


def _connection_key(info: dict[str, Any]) -> tuple:
    """Ciò che fa ridisegnare la pagina di stato: i valori dei sensori non contano."""
    peers = tuple((p["name"], p["online"], tuple(sorted(p["values"]))) for p in info["peers"])
    return info["wifi_ip"], info["hub"], info["radio"], peers


class EinkModule(Module):
    name = "eink"

    def __init__(self, runtime):
        super().__init__(runtime)
        self.cfg = EinkConfig()
        self.display: EinkDisplay | None = None
        self.override: str | None = None  # pagina scelta con un comando, fino alla prossima configurazione
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()
        self.last_page: str | None = None
        self._drawn_at = 0.0
        self._drawn_state: tuple | None = None

    async def start(self, cfg: NodeConfig) -> None:
        self.cfg = cfg.eink
        self.override = None
        try:
            self.display = self.rt.drivers.eink()
            await asyncio.to_thread(self.display.open)
        except (EinkError, OSError) as exc:
            raise ModuleError(str(exc)) from exc
        self.running = True
        self.status = "ok"
        self.error = None
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None
        if self.display is not None:
            try:
                await asyncio.to_thread(self.display.close)
            except Exception:
                pass
        await super().stop()

    @property
    def page(self) -> str:
        return self.override or self.cfg.page

    def refresh_soon(self) -> None:
        self._wake.set()

    async def _loop(self) -> None:
        # primo disegno appena acceso; poi ogni refresh_s o su richiesta
        await asyncio.sleep(0)
        while True:
            try:
                await self.draw()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.exception("aggiornamento e-ink fallito")
                self.set_error(str(exc))
            await self._wait_next()

    async def _wait_next(self) -> None:
        """Aspetta il prossimo aggiornamento automatico.

        La pagina di stato cambia solo con ``refresh_s`` o quando WiFi, hub o radio
        cambiano davvero: il nuovo stato deve reggere per due controlli di fila.
        """
        assert self.display is not None
        scale = self.rt.settings.interval_scale
        pause = self.display.min_refresh_s
        previous = None
        while True:
            await asyncio.sleep(max(0.05, CHECK_S * scale))
            age = time.monotonic() - self._drawn_at
            if age >= max(pause, self.cfg.refresh_s * scale):
                return
            if self.page == "status":
                state = _connection_key(self.rt.connections())
                if state != self._drawn_state and state == previous:
                    return
                previous = state
            elif self._wake.is_set() and age >= pause:
                return

    async def draw(self) -> None:
        if self.display is None:
            return
        info: dict[str, Any] = self.rt.snapshot()
        self._wake.clear()
        self._drawn_state = _connection_key(info)
        page = self.page
        img = render_page(page, info, self.display.width, self.display.height)
        try:
            await asyncio.to_thread(self.display.show, img)
        finally:
            self._drawn_at = time.monotonic()
        self.last_page = page
        if self.error:
            self.set_error(None)

    async def command(self, name: str, args: dict[str, Any]) -> CommandResult | None:
        if name not in ("eink_page", "eink_refresh"):
            return None
        if not self.running:
            return "rejected", "e-ink spento"
        if name == "eink_page":
            page = args.get("page")
            if page not in PAGES:
                return "rejected", f"pagina {page!r} sconosciuta"
            self.override = page
        try:
            await self.draw()
        except Exception as exc:
            return "failed", str(exc)[:100]
        return "done", None
