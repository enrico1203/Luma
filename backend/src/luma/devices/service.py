"""Comandi verso i dispositivi, attraverso il driver della loro sorgente."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from luma.core.commands import CommandService, CommandView
from luma.core.permissions import Principal
from luma.devices.capabilities import validate_value
from luma.devices.registry import DeviceRegistry
from luma.errors import LumaError


class DeviceService:
    def __init__(self, registry: DeviceRegistry, commands: CommandService, timeout_s: float) -> None:
        self.registry = registry
        self._commands = commands
        self._timeout_s = timeout_s

    async def command(
        self,
        principal: Principal,
        device_id: str,
        capability: str,
        value: Any,
        idempotency_key: str | None,
    ) -> CommandView:
        if not principal.can_see_device(device_id):
            raise LumaError("device_not_found", details={"device_id": device_id})
        rec = self.registry.get(device_id)
        if capability not in rec.capabilities:
            raise LumaError("capability_not_supported", details={"capability": capability})
        value = validate_value(capability, value, rec.options)
        driver = self.registry.driver_for(rec)
        if driver is None:
            raise LumaError("device_readonly", details={"device_id": device_id})

        async def dispatch(command_id: str, expires_at: datetime) -> str:
            return await driver.execute(rec, capability, value, command_id, expires_at)

        return await self._commands.submit(
            principal,
            target_type="device",
            target_id=device_id,
            name=capability,
            value=value,
            timeout_s=self._timeout_s,
            dispatch=dispatch,
            idempotency_key=idempotency_key,
        )
