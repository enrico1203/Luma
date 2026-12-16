from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from luma.api.common import ERROR_RESPONSES, CommandAccepted, CommandOut, Page, page_result, page_window, paginate
from luma.api.deps import IdempotencyKey, get_ctx, require
from luma.context import AppContext
from luma.core.commands import CommandView
from luma.core.permissions import P, Principal
from luma.devices.capabilities import CAPABILITIES
from luma.errors import LumaError

router = APIRouter(tags=["casa"], responses=ERROR_RESPONSES)


class DeviceSource(BaseModel):
    type: str
    model_config = {"extra": "allow"}


class DeviceOut(BaseModel):
    id: str
    name: str
    room_id: str | None
    kind: str
    source: dict[str, Any]
    online: bool
    capabilities: list[str]
    state: dict[str, Any]
    options: dict[str, Any] = Field(default_factory=dict, description="Per esempio l'elenco delle animazioni")
    updated_at: datetime | None


class DevicePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=64)
    room_id: str | None = Field(None, description="null toglie il dispositivo dalla stanza")


class CommandIn(BaseModel):
    capability: str = Field(min_length=1, max_length=32)
    value: Any = None


class CapabilityOut(BaseModel):
    name: str
    label: str
    writable: bool
    value_type: str
    state_key: str
    unit: str | None
    minimum: float | None
    maximum: float | None


class EffectsIn(BaseModel):
    effects: dict[str, int] = Field(description="Nome dell'animazione -> numero dell'effetto WLED (fx)")


class EffectsOut(BaseModel):
    effects: dict[str, int]


def device_out(d: dict[str, Any]) -> DeviceOut:
    return DeviceOut(**d)


def command_out(v: CommandView) -> CommandOut:
    return CommandOut(command_id=v.command_id, status=v.status, target_type=v.target_type, target_id=v.target_id,
                      name=v.name, value=v.value, detail=v.detail, created_at=v.created_at, updated_at=v.updated_at,
                      expires_at=v.expires_at)


@router.get("/capabilities", response_model=list[CapabilityOut], summary="Catalogo delle capacità")
async def capabilities(_: Principal = Depends(require(P.devices_read))) -> list[CapabilityOut]:
    return [CapabilityOut(**c.describe()) for c in CAPABILITIES.values()]


@router.get("/devices", response_model=Page[DeviceOut], summary="Dispositivi visibili")
async def list_devices(room_id: str | None = None, capability: str | None = None,
                       limit: int = Query(200, ge=1, le=500), cursor: str | None = None,
                       principal: Principal = Depends(require(P.devices_read)), ctx: AppContext = Depends(get_ctx)):
    items = [
        device_out(d.to_dict()) for d in ctx.registry.all()
        if principal.can_see_device(d.id)
        and (room_id is None or d.room_id == room_id)
        and (capability is None or capability in d.capabilities)
    ]
    return paginate(items, limit, cursor)


@router.get("/devices/{device_id}", response_model=DeviceOut, summary="Un dispositivo")
async def get_device(device_id: str, principal: Principal = Depends(require(P.devices_read)),
                     ctx: AppContext = Depends(get_ctx)) -> DeviceOut:
    if not principal.can_see_device(device_id):
        raise LumaError("device_not_found")
    return device_out(ctx.registry.get(device_id).to_dict())


@router.patch("/devices/{device_id}", response_model=DeviceOut, summary="Rinomina o sposta in una stanza")
async def patch_device(device_id: str, body: DevicePatch, principal: Principal = Depends(require(P.devices_manage)),
                       ctx: AppContext = Depends(get_ctx)) -> DeviceOut:
    fields = body.model_dump(exclude_unset=True)
    if fields.get("room_id") and not await ctx.rooms.exists(fields["room_id"]):
        raise LumaError("room_not_found")
    if "name" in fields and fields["name"] is None:
        fields.pop("name")
    rec = await ctx.registry.edit(device_id, **fields)
    await ctx.audit.record(principal, "device.update", device_id, fields)
    return device_out(rec.to_dict())


@router.post("/devices/{device_id}/commands", response_model=CommandAccepted, status_code=202,
             summary="Comando a una capacità del dispositivo")
async def device_command(device_id: str, body: CommandIn, response: Response, idempotency_key: IdempotencyKey = None,
                         principal: Principal = Depends(require(P.devices_control)),
                         ctx: AppContext = Depends(get_ctx)) -> CommandAccepted:
    view = await ctx.devices.command(principal, device_id, body.capability, body.value, idempotency_key)
    response.headers["Location"] = f"/api/v1/commands/{view.command_id}"
    await ctx.audit.record(principal, "device.command", device_id, {"capability": body.capability,
                                                                    "value": body.value,
                                                                    "command_id": view.command_id})
    return CommandAccepted(command_id=view.command_id, status=view.status)


@router.get("/devices/{device_id}/effects", response_model=EffectsOut, summary="Animazioni WLED: nome -> fx")
async def get_effects(device_id: str, principal: Principal = Depends(require(P.devices_read)),
                      ctx: AppContext = Depends(get_ctx)) -> EffectsOut:
    if ctx.wled is None or device_id != ctx.wled.device_id or not principal.can_see_device(device_id):
        raise LumaError("device_not_found")
    return EffectsOut(effects=ctx.wled.effects)


@router.put("/devices/{device_id}/effects", response_model=EffectsOut, summary="Cambia la mappa delle animazioni WLED")
async def put_effects(device_id: str, body: EffectsIn, principal: Principal = Depends(require(P.devices_manage)),
                      ctx: AppContext = Depends(get_ctx)) -> EffectsOut:
    if ctx.wled is None or device_id != ctx.wled.device_id:
        raise LumaError("device_not_found")
    if not body.effects or any(not 0 <= v <= 255 or not k.strip() for k, v in body.effects.items()):
        raise LumaError("validation_error", "Ogni animazione ha un nome e un fx tra 0 e 255")
    await ctx.set_wled_effects(body.effects)
    await ctx.audit.record(principal, "device.effects", device_id, {"count": len(body.effects)})
    return EffectsOut(effects=ctx.wled.effects)


@router.get("/commands", response_model=Page[CommandOut], summary="Comandi recenti")
async def list_commands(limit: int = Query(50, ge=1, le=500), cursor: str | None = None,
                        principal: Principal = Depends(require(P.devices_control)), ctx: AppContext = Depends(get_ctx)):
    offset, limit = page_window(limit, cursor)
    mine_only = not principal.has(P.audit_read)
    rows = await ctx.commands.list(limit=limit + 1, offset=offset, user_id=principal.user_id if mine_only else None)
    return page_result([command_out(r) for r in rows], offset, limit)


@router.get("/commands/{command_id}", response_model=CommandOut, summary="Esito di un comando")
async def get_command(command_id: str, principal: Principal = Depends(require(P.devices_read)),
                      ctx: AppContext = Depends(get_ctx)) -> CommandOut:
    row = await ctx.commands.get_row(command_id)
    if row is None or (row.user_id != principal.user_id and not principal.has(P.audit_read)):
        raise LumaError("command_not_found")
    return command_out(CommandView.of(row))
