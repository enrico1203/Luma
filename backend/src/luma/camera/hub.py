"""Webcam dell'hub: il dispositivo `hub` e il collegamento con il servizio `vision`.

`vision` legge la webcam attraverso go2rtc e manda eventi: movimento, persone,
mani, gesti, clip. Qui diventano stato del dispositivo (che fa partire le routine),
clip salvate come quelle dei nodi e, solo mentre qualcuno guarda il debug,
riquadri da disegnare sopra la diretta.
"""

from __future__ import annotations

import asyncio
import io
import json
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import httpx
import structlog

from luma.core.commands import CONFIRMED, CommandView
from luma.core.permissions import Principal
from luma.devices.registry import DeviceRecord, iso
from luma.errors import LumaError
from luma.storage.db import utcnow

if TYPE_CHECKING:
    from luma.context import AppContext

log = structlog.get_logger(__name__)

HUB_CAMERA_ID = "hub"
RETRY_S = 10
GESTURE_CLEAR_S = 2  # il gesto torna vuoto, così lo stesso gesto può far ripartire una routine
# Luminosità automatica: media sugli ultimi minuti, cambi di almeno 5 punti, al massimo ogni 30 secondi.
LIGHT_SMOOTHING = 0.3
# stanza buia sotto 25, di nuovo chiara sopra 40: lo scarto evita che il tema del display cambi di continuo
DARK_BELOW, LIGHT_ABOVE = 25, 40
TIMEOUT = httpx.Timeout(10, read=60)


class HubCamera:
    def __init__(self, ctx: AppContext) -> None:
        self._ctx = ctx
        self._task: asyncio.Task[None] | None = None
        self._debug_until = 0.0
        self._light: float | None = None

    @property
    def _url(self) -> str:
        return self._ctx.settings.vision_url

    async def start(self) -> None:
        registry = self._ctx.registry
        if not self._ctx.settings.hub_camera:
            if registry.find(HUB_CAMERA_ID) is not None:
                await registry.remove(HUB_CAMERA_ID)
            return
        registry.register_driver("hub", self)
        device = await registry.upsert(
            HUB_CAMERA_ID,
            name="Hub",
            kind="camera",
            source={"type": "hub"},
            capabilities=["camera", "motion", "room_dark"],
        )
        registry.set_online(HUB_CAMERA_ID, True)
        registry.update_state(
            HUB_CAMERA_ID,
            {
                "record_motion": bool(device.state.get("record_motion", True)),
                "record_audio": bool(device.state.get("record_audio", False)),
                "audio_error": None,
            },
        )
        self._task = asyncio.create_task(self._run(), name="vision")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    # --- comandi -----------------------------------------------------------

    async def execute(
        self, device: DeviceRecord, capability: str, value: Any, command_id: str, expires_at: datetime
    ) -> str:
        """Driver della sorgente `hub`: registrare i movimenti e mettere l'audio nelle clip."""
        match value:
            case {"record_motion": bool(on)} if len(value) == 1:
                await self._post("/record-motion", {"on": int(on)})
            case {"record_audio": bool(on)} if len(value) == 1:
                await self._post("/record-audio", {"on": int(on)})
                if not on:
                    self._ctx.registry.update_state(device.id, {"audio_error": None})
            case _:
                message = "Serve record_motion oppure record_audio, vero o falso"
                raise LumaError("validation_error", message, details={"field": "value"})
        self._ctx.registry.update_state(device.id, value)
        return CONFIRMED

    async def record(self, principal: Principal, seconds: int) -> CommandView:
        async def dispatch(command_id: str, expires_at: datetime) -> str:
            await self._post("/record", {"seconds": seconds})
            return CONFIRMED

        return await self._ctx.commands.submit(
            principal,
            target_type="device",
            target_id=HUB_CAMERA_ID,
            name="camera_record",
            value={"seconds": seconds},
            timeout_s=self._ctx.settings.device_command_timeout_s,
            dispatch=dispatch,
        )

    async def debug(self, seconds: int) -> None:
        """Per qualche secondo `vision` analizza anche senza movimento e i riquadri arrivano ai client."""
        self._debug_until = time.monotonic() + seconds
        await self._post("/analyze", {"seconds": seconds})

    async def _post(self, path: str, params: dict[str, Any]) -> None:
        try:
            async with httpx.AsyncClient(base_url=self._url, timeout=10) as http:
                (await http.post(path, params=params)).raise_for_status()
        except httpx.HTTPError as exc:
            raise LumaError("camera_unavailable", "Il servizio della webcam non risponde") from exc

    # --- eventi di vision --------------------------------------------------

    async def _run(self) -> None:
        while True:
            try:
                await self._listen()
            except (httpx.HTTPError, ValueError) as exc:
                log.warning("vision_unreachable", error=repr(exc))
                self._status("Il servizio della webcam non risponde")
            await asyncio.sleep(RETRY_S)

    async def _listen(self) -> None:
        device = self._ctx.registry.get(HUB_CAMERA_ID).state
        params = {"record": int(bool(device.get("record_motion"))), "audio": int(bool(device.get("record_audio")))}
        async with (
            httpx.AsyncClient(base_url=self._url, timeout=TIMEOUT) as http,
            http.stream("GET", "/events", params=params) as response,
        ):
            response.raise_for_status()
            async for line in response.aiter_lines():
                if line:
                    await self.handle(json.loads(line))

    async def handle(self, event: dict[str, Any]) -> None:
        registry, state = self._ctx.registry, self._ctx.state
        match event["type"]:
            case "ready":
                self._status(None)
            case "audio":
                registry.update_state(HUB_CAMERA_ID, {"audio_error": event["error"]})
            case "error":
                self._status(event["text"])
            case "motion":
                values: dict[str, Any] = {"motion": event["active"]}
                if event["active"]:
                    values["last_motion_at"] = iso(utcnow())
                registry.update_state(HUB_CAMERA_ID, values)
            case "detections" if time.monotonic() < self._debug_until:
                state.event("camera_detections", {"device_id": HUB_CAMERA_ID, "items": event["items"]})
            case "presence":
                registry.update_state(HUB_CAMERA_ID, {"last_presence_at": iso(utcnow())})
                self._detected("persona")
                await self._wake_display()
            case "hand":
                self._detected("mano")
            case "gesture":
                registry.update_state(HUB_CAMERA_ID, {"gesture": event["name"], "last_gesture_at": iso(utcnow())})
                asyncio.get_running_loop().call_later(
                    GESTURE_CLEAR_S, registry.update_state, HUB_CAMERA_ID, {"gesture": None}
                )
                self._detected(event["name"])
            case "clip":
                await self._save_clip(event)
            case "light":
                self._room_light(event["level"])

    def _detected(self, name: str) -> None:
        """Cosa ha riconosciuto la webcam (persona, mano o un gesto): fa partire il trigger camera_detection."""
        registry = self._ctx.registry
        registry.update_state(HUB_CAMERA_ID, {"detected": name, "last_detected_at": iso(utcnow())})
        loop = asyncio.get_running_loop()
        loop.call_later(GESTURE_CLEAR_S, self._clear_detected, name)

    def _clear_detected(self, name: str) -> None:
        rec = self._ctx.registry.find(HUB_CAMERA_ID)
        if rec and rec.state.get("detected") == name:
            self._ctx.registry.update_state(HUB_CAMERA_ID, {"detected": None})

    def _status(self, error: str | None) -> None:
        self._ctx.registry.update_state(HUB_CAMERA_ID, {"vision_error": error})
        self._ctx.registry.set_online(HUB_CAMERA_ID, error is None)

    async def _wake_display(self) -> None:
        """Qualcuno davanti all'hub: il display esce dal riposo e, se era spento, si accende."""
        if not self._ctx.store.display().wake_on_presence:
            return
        self._ctx.state.event("display_wake", {"reason": "presence"})
        try:
            await self._ctx.hostd.call("display_power", {"on": True})
        except Exception as exc:  # hostd assente o schermo senza controllo: resta il risveglio del kiosk
            log.info("display_wake_without_power", error=repr(exc))

    def _room_light(self, level: int) -> None:
        """Luce della stanza, smorzata, e `room_dark`: con il tema automatico il display diventa scuro."""
        self._light = level if self._light is None else self._light + LIGHT_SMOOTHING * (level - self._light)
        rec = self._ctx.registry.find(HUB_CAMERA_ID)
        dark = rec.state.get("room_dark") if rec else None
        if self._light < DARK_BELOW:
            dark = True
        elif self._light > LIGHT_ABOVE:
            dark = False
        self._ctx.registry.update_state(HUB_CAMERA_ID, {"ambient_light": level, "room_dark": bool(dark)})

    async def _save_clip(self, event: dict[str, Any]) -> None:
        clip_id = event["id"]
        try:
            async with httpx.AsyncClient(base_url=self._url, timeout=60) as http:
                video = (await http.get(f"/clips/{clip_id}.mp4")).raise_for_status().content
                thumbnail = (await http.get(f"/clips/{clip_id}.jpg")).raise_for_status().content
                await self._ctx.clips.add(
                    HUB_CAMERA_ID,
                    clip_id,
                    datetime.fromtimestamp(event["started_at"], UTC),
                    float(event["duration_s"]),
                    io.BytesIO(video),
                    io.BytesIO(thumbnail),
                )
                await http.delete(f"/clips/{clip_id}")
        except httpx.HTTPError as exc:
            log.warning("vision_clip_lost", clip_id=clip_id, error=repr(exc))
