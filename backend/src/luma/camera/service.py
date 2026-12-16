"""Accesso alla telecamera attraverso go2rtc (container `media`)."""

from __future__ import annotations

import httpx

from luma.devices.registry import DeviceRecord, DeviceRegistry
from luma.errors import LumaError


class CameraService:
    def __init__(self, registry: DeviceRegistry, media_url: str) -> None:
        self._registry = registry
        self._media_url = media_url

    def camera(self, device_id: str | None = None) -> DeviceRecord:
        """La telecamera indicata, oppure la prima."""
        if device_id is not None:
            device = self._registry.get(device_id)
            if "camera" not in device.capabilities:
                raise LumaError("capability_not_supported", details={"capability": "camera"})
            return device
        device = next((d for d in self._registry.all() if "camera" in d.capabilities), None)
        if device is None:
            raise LumaError("camera_unavailable", "Nessuna telecamera collegata")
        return device

    @staticmethod
    def stream(device: DeviceRecord) -> str:
        """Nome del flusso in go2rtc (media/go2rtc.yaml)."""
        return f"camera_{device.id}"

    async def frame(self, device_id: str | None = None) -> bytes:
        stream = self.stream(self.camera(device_id))
        try:
            async with httpx.AsyncClient(base_url=self._media_url, timeout=10) as http:
                response = await http.get("/api/frame.jpeg", params={"src": stream})
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LumaError("camera_unavailable") from exc
        if not response.content:
            raise LumaError("camera_unavailable")
        return response.content
