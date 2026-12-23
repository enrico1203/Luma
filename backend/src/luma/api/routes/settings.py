from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from luma.api.common import ERROR_RESPONSES
from luma.api.deps import get_ctx, require
from luma.camera.clips import KEEP_DAYS_SETTING as CLIPS_KEEP_DAYS
from luma.context import AppContext
from luma.core.permissions import P, Principal
from luma.core.settings_store import GENERAL_KEY, DisplaySettings
from luma.history.service import KEEP_DAYS_SETTING as HISTORY_KEEP_DAYS

router = APIRouter(prefix="/settings", tags=["impostazioni"], responses=ERROR_RESPONSES)


class Location(BaseModel):
    name: str | None = Field(None, max_length=64)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class SettingsOut(BaseModel):
    home_name: str | None
    language: str
    timezone: str
    location: Location | None
    display: DisplaySettings
    display_pin_set: bool
    clips_keep_days: int = Field(description="Giorni di conservazione delle clip della telecamera")
    history_keep_days: int = Field(description="Giorni di conservazione di ogni lettura dei sensori")


class SettingsPatch(BaseModel):
    home_name: str | None = Field(None, max_length=64)
    language: Literal["it", "en"] | None = None
    location: Location | None = None
    display: DisplaySettings | None = None
    clips_keep_days: int | None = Field(None, ge=1, le=365)
    history_keep_days: int | None = Field(None, ge=7, le=3650)


class PinSet(BaseModel):
    pin: str = Field(pattern=r"^\d{4,8}$")


def _out(ctx: AppContext) -> SettingsOut:
    return SettingsOut(
        home_name=ctx.store.get("home_name"),
        language=ctx.store.get("language", "it"),
        timezone=ctx.settings.timezone,
        location=ctx.store.get("location"),
        display=ctx.store.display(),
        display_pin_set=ctx.auth.pin_set,
        clips_keep_days=ctx.clips.keep_days,
        history_keep_days=ctx.history.keep_days,
    )


@router.get("", response_model=SettingsOut, summary="Impostazioni dell'hub")
async def get_settings(
    _: Principal = Depends(require(P.system_read)), ctx: AppContext = Depends(get_ctx)
) -> SettingsOut:
    return _out(ctx)


@router.patch("", response_model=SettingsOut, summary="Modifica le impostazioni (amministratore)")
async def patch_settings(
    body: SettingsPatch, principal: Principal = Depends(require(P.settings_manage)), ctx: AppContext = Depends(get_ctx)
) -> SettingsOut:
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
        await ctx.connectors.restart_all()
    if fields.get("display") is not None:
        general = ctx.store.get(GENERAL_KEY, {})
        general["display"] = fields["display"]
        await ctx.store.set(GENERAL_KEY, general)
        ctx.state.set("system/display", ctx.store.display().model_dump())
    if fields.get("clips_keep_days"):
        await ctx.store.set(CLIPS_KEEP_DAYS, fields["clips_keep_days"])
        await ctx.clips.prune()
    if fields.get("history_keep_days"):
        await ctx.store.set(HISTORY_KEEP_DAYS, fields["history_keep_days"])
        await ctx.history.prune()
    await ctx.audit.record(principal, "settings.update", "hub", {"fields": sorted(fields)})
    return _out(ctx)


@router.put("/display-pin", status_code=204, summary="Imposta il PIN delle impostazioni sul display")
async def set_pin(
    body: PinSet, principal: Principal = Depends(require(P.settings_manage)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.auth.set_pin(body.pin)
    ctx.auth.lock_kiosk()
    ctx.state.set("system/display_pin_set", True)
    ctx.state.event("display_locked")
    await ctx.audit.record(principal, "settings.display_pin", "display")
    return Response(status_code=204)


@router.delete("/display-pin", status_code=204, summary="Toglie il PIN del display")
async def clear_pin(
    principal: Principal = Depends(require(P.settings_manage)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.auth.clear_pin()
    ctx.auth.lock_kiosk()
    ctx.state.set("system/display_pin_set", False)
    await ctx.audit.record(principal, "settings.display_pin_removed", "display")
    return Response(status_code=204)
