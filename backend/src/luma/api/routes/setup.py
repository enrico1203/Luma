from typing import Any

import httpx
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field

from luma.api.common import ERROR_RESPONSES
from luma.api.deps import client_ip, get_ctx, optional_principal, require
from luma.api.routes.auth import TokenOut, token_response
from luma.api.routes.settings import Location
from luma.api.routes.system import TunnelOut, TunnelTokenIn
from luma.context import AppContext
from luma.core.permissions import P, Principal
from luma.errors import LumaError

router = APIRouter(prefix="/setup", tags=["prima accensione"], responses=ERROR_RESPONSES)


class SetupSteps(BaseModel):
    admin: bool
    location: bool
    tunnel: bool


class SetupOut(BaseModel):
    completed: bool
    has_admin: bool
    language: str
    home_name: str | None
    location: Location | None
    tunnel_configured: bool
    steps: SetupSteps


class AdminIn(BaseModel):
    username: str = Field(min_length=2, max_length=32)
    password: str = Field(min_length=8, max_length=256)
    display_name: str | None = Field(None, max_length=64)
    use_cookies: bool = Field(False, description="Dal browser: accesso con i cookie subito dopo la creazione")
    device_name: str = Field("", max_length=128)


class GeneralIn(BaseModel):
    language: str | None = Field(None, pattern=r"^(it|en)$")
    home_name: str | None = Field(None, max_length=64)


@router.get("", response_model=SetupOut, summary="Stato della prima accensione (senza accesso)")
async def status(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return await ctx.setup.status()


@router.post(
    "/admin",
    response_model=TokenOut,
    status_code=201,
    summary="Crea l'amministratore, solo se non ne esiste uno (senza accesso)",
)
async def create_admin(
    body: AdminIn, request: Request, response: Response, ctx: AppContext = Depends(get_ctx)
) -> TokenOut:
    ctx.ratelimit.hit("setup-ip", client_ip(request), 10, 600)
    user = await ctx.setup.create_admin(body.username, body.password, body.display_name)
    await ctx.audit.record(None, "setup.admin", user.id, actor=user.username)
    issued = await ctx.auth.open_session(
        user,
        kind="browser" if body.use_cookies else "app",
        device_name=body.device_name,
        user_agent=request.headers.get("user-agent", ""),
    )
    return token_response(request, response, issued, body.use_cookies)


async def _setup_principal(request: Request) -> Principal:
    """Durante la prima accensione basta il display; dopo serve l'amministratore."""
    principal = await optional_principal(request)
    if principal is None:
        raise LumaError("auth_required")
    principal.require(P.settings_manage)
    return principal


@router.put("/general", response_model=SetupOut, summary="Lingua e nome della casa")
async def general(
    body: GeneralIn, principal: Principal = Depends(_setup_principal), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    await ctx.setup.set_general(body.language, body.home_name)
    return await ctx.setup.status()


class Place(BaseModel):
    name: str
    region: str | None = None
    latitude: float
    longitude: float


class PlacesOut(BaseModel):
    items: list[Place]


GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"


@router.get("/places", response_model=PlacesOut, summary="Cerca un comune per nome (geocodifica di Open-Meteo)")
async def places(q: str = Query(min_length=2, max_length=64), _: Principal = Depends(_setup_principal)) -> PlacesOut:
    try:
        async with httpx.AsyncClient(timeout=8, headers={"User-Agent": "LUMA-hub"}) as http:
            r = await http.get(GEOCODING_URL, params={"name": q, "count": 8, "language": "it", "format": "json"})
            r.raise_for_status()
    except httpx.HTTPError as exc:
        raise LumaError("upstream_unavailable", "Ricerca dei comuni non disponibile, serve internet") from exc
    found = r.json().get("results") or []
    return PlacesOut(
        items=[
            Place(name=p["name"], region=p.get("admin1"), latitude=p["latitude"], longitude=p["longitude"])
            for p in found
        ]
    )


@router.put("/location", response_model=SetupOut, summary="Posizione, per meteo e alba e tramonto")
async def location(
    body: Location, principal: Principal = Depends(_setup_principal), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    await ctx.setup.set_location(body.name, body.latitude, body.longitude)
    await ctx.audit.record(principal, "setup.location", "hub")
    return await ctx.setup.status()


@router.put("/tunnel", response_model=TunnelOut, summary="Token del tunnel cloudflared")
async def tunnel(
    body: TunnelTokenIn, principal: Principal = Depends(_setup_principal), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    info = ctx.tunnel.write_token(body.token)
    await ctx.audit.record(principal, "setup.tunnel", info["tunnel_id"])
    try:
        await ctx.hostd.call("service_restart", {"name": "cloudflared"})
    except LumaError:
        pass
    return await ctx.tunnel.status()


@router.post("/complete", response_model=SetupOut, summary="Conclude la prima accensione")
async def complete(
    principal: Principal = Depends(_setup_principal), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    await ctx.setup.complete()
    if ctx.store.get("location") and not any(c["type"] == "weather" for c in await ctx.connectors.list()):
        await ctx.connectors.create("weather", None, {}, True, None)
    await ctx.audit.record(principal, "setup.complete", "hub")
    return await ctx.setup.status()


__all__ = ["router", "require"]
