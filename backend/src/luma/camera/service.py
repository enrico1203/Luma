"""Video della telecamera attraverso go2rtc (container `media`)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx

from luma.devices.registry import DeviceRecord, DeviceRegistry
from luma.errors import LumaError


class CameraService:
    def __init__(self, registry: DeviceRegistry, media_url: str) -> None:
        self._registry = registry
        self._media_url = media_url

    def camera(self, device_id: str | None = None) -> DeviceRecord:
        """La telecamera indicata, oppure la prima. Senza indicazione vince una che registra i movimenti."""
        if device_id is not None:
            device = self._registry.get(device_id)
            if "camera" not in device.capabilities:
                raise LumaError("capability_not_supported", details={"capability": "camera"})
            return device
        cameras = [d for d in self._registry.all() if "camera" in d.capabilities]
        cameras.sort(key=lambda d: "motion" not in d.capabilities)
        device = cameras[0] if cameras else None
        if device is None:
            raise LumaError("camera_unavailable", "Nessuna telecamera collegata")
        return device

    async def frame(self, device_id: str | None = None) -> bytes:
        response = await self._ask("GET", "/api/frame.jpeg", params={"src": _stream(self.camera(device_id))})
        if not response.content:
            raise LumaError("camera_unavailable")
        return response.content

    async def mjpeg(self, device_id: str) -> tuple[str, AsyncIterator[bytes]]:
        """Diretta MJPEG così come esce dalla webcam: nessuna ricodifica, per i browser di casa."""
        http = httpx.AsyncClient(base_url=self._media_url, timeout=httpx.Timeout(10, read=None))
        request = http.build_request("GET", "/api/stream.mjpeg", params={"src": _stream(self.camera(device_id))})
        try:
            response = await http.send(request, stream=True)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            await http.aclose()
            raise LumaError("camera_unavailable") from exc

        async def body() -> AsyncIterator[bytes]:
            try:
                async for chunk in response.aiter_raw():
                    yield chunk
            finally:
                await response.aclose()
                await http.aclose()

        return response.headers.get("content-type", "multipart/x-mixed-replace; boundary=frame"), body()

    async def negotiate(self, device_id: str, offer: str) -> str:
        """Scambio WebRTC: dall'offerta del client alla risposta di go2rtc."""
        params = {"src": _stream(self.camera(device_id))}
        response = await self._ask("POST", "/api/webrtc", params=params, json={"type": "offer", "sdp": offer})
        return response.json()["sdp"]

    async def publish(self, device_id: str, video: AsyncIterator[bytes]) -> None:
        """Inoltra la diretta MPEG-TS del nodo finché il nodo la manda."""
        params = {"dst": _stream(self.camera(device_id))}
        await self._ask("POST", "/api/stream.ts", params=params, content=video, timeout=None)

    async def _ask(self, method: str, path: str, *, timeout: float | None = 10, **request: Any) -> httpx.Response:
        try:
            async with httpx.AsyncClient(base_url=self._media_url, timeout=timeout) as http:
                response = await http.request(method, path, **request)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LumaError("camera_unavailable") from exc
        return response


def _stream(device: DeviceRecord) -> str:
    """Nome del flusso in go2rtc (media/go2rtc.yaml)."""
    return f"camera_{device.id}"
