from typing import Any, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from luma.api.common import ERROR_RESPONSES
from luma.api.deps import get_ctx, require
from luma.context import AppContext
from luma.core.permissions import P, Principal

router = APIRouter(prefix="/settings", tags=["impostazioni"], responses=ERROR_RESPONSES)

GENERAL_KEY = "general"


class Location(BaseModel):
    name: str | None = Field(None, max_length=64)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class DisplaySettings(BaseModel):
    theme: Literal["light", "dark", "auto"] = "auto"
    idle_brightness: int = Field(20, ge=0, le=100)
    quiet_hours: dict[str, str] | None = Field(None, description='Per esempio {"from":"23:00","to":"07:00"}')


class SettingsOut(BaseModel):
    home_name: str | None
    language: str
    timezone: str
    location: Location | None
    display: DisplaySettings
    display_pin_set: bool


class SettingsPatch(BaseModel):
    home_name: str | None = Field(None, max_length=64)
    language: Literal["it", "en"] | None = None
    location: Location | None = None
    display: DisplaySettings | None = None


class PinSet(BaseModel):
    pin: str = Field(pattern=r"^\d{4,8}$")


def _out(ctx: AppContext) -> SettingsOut:
    general: dict[str, Any] = ctx.store.get(GENERAL_KEY, {})
    return SettingsOut(
        home_name=ctx.store.get("home_name"),
        language=ctx.store.get("language", "it"),
        timezone=ctx.settings.timezone,
        location=ctx.store.get("location"),
        display=DisplaySettings(**(general.get("display") or {})),
        display_pin_set=ctx.auth.pin_set,
    )


@router.get("", response_model=SettingsOut, summary="Impostazioni dell'hub")
async def get_settings(_: Principal = Depends(require(P.system_read)), ctx: AppContext = Depends(get_ctx)) -> SettingsOut:
    return _out(ctx)


@router.patch("", response_model=SettingsOut, summary="Modifica le impostazioni (amministratore)")
async def patch_settings(body: SettingsPatch, principal: Principal = Depends(require(P.settings_manage)),
                         ctx: AppContext = Depends(get_ctx)) -> SettingsOut:
    fields = body.model_dump(exclude_unset=True)
    if "home_name" in fields:
        await ctx.store.set("home_name", fields["home_name"])
    if fields.get("language"):
        await ctx.store.set("language", fields["language"])
    if "location" in fields:
        if fields["location"] is None:
            await ctx.store.delete("location")
        else:
            await ctx.store.set("location", fields["location"])
    if fields.get("display") is not None:
        general = ctx.store.get(GENERAL_KEY, {})
        general["display"] = fields["display"]
        await ctx.store.set(GENERAL_KEY, general)
        ctx.state.set("system/display", fields["display"])
    await ctx.audit.record(principal, "settings.update", "hub", {"fields": sorted(fields)})
    return _out(ctx)


@router.put("/display-pin", status_code=204, summary="Imposta il PIN delle impostazioni sul display")
async def set_pin(body: PinSet, principal: Principal = Depends(require(P.settings_manage)),
                  ctx: AppContext = Depends(get_ctx)) -> Response:
    await ctx.auth.set_pin(body.pin)
    await ctx.audit.record(principal, "settings.display_pin", "display")
    return Response(status_code=204)


@router.delete("/display-pin", status_code=204, summary="Toglie il PIN del display")
async def clear_pin(principal: Principal = Depends(require(P.settings_manage)), ctx: AppContext = Depends(get_ctx)) -> Response:
    await ctx.auth.clear_pin()
    ctx.auth.lock_kiosk()
    await ctx.audit.record(principal, "settings.display_pin_removed", "display")
    return Response(status_code=204)
