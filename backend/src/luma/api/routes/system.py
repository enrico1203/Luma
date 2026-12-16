import asyncio
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, Field

from luma.api.common import ERROR_RESPONSES, Page, page_result, page_window
from luma.api.deps import get_ctx, require
from luma.context import AppContext
from luma.core.audit import audit_dict, list_audit
from luma.core.permissions import P, Principal
from luma.errors import LumaError
from luma.system import backup
from luma.system.hostd import SERVICES

router = APIRouter(prefix="/system", tags=["sistema"], responses=ERROR_RESPONSES)


class VersionOut(BaseModel):
    version: str
    python: str
    api: str
    uptime_s: int


class TunnelOut(BaseModel):
    configured: bool
    tunnel_id: str | None
    reachable: bool = Field(description="Le metriche di cloudflared rispondono")
    connected: bool
    connections: int


class InfoOut(BaseModel):
    version: VersionOut
    mqtt_connected: bool
    hostd_available: bool
    network: dict[str, Any]
    tunnel: TunnelOut
    public_api_url: str
    public_console_url: str
    setup_completed: bool
    websocket_clients: int
    history_pending: int


class WifiConnectIn(BaseModel):
    ssid: str = Field(min_length=1, max_length=32)
    password: str = Field("", max_length=64, description="Va a NetworkManager, non viene salvata nel database")
    hidden: bool = False


class WifiForgetIn(BaseModel):
    ssid: str = Field(min_length=1, max_length=32)


class BrightnessIn(BaseModel):
    percent: int = Field(ge=0, le=100)


class PowerIn(BaseModel):
    on: bool


class TunnelTokenIn(BaseModel):
    token: str = Field(min_length=50, max_length=4096, description="Token del tunnel dalla dashboard di Cloudflare")


class BackupIn(BaseModel):
    passphrase: str = Field(min_length=8, max_length=256)


class RestoreOut(BaseModel):
    staged: bool
    created_at: str | None
    version: str | None
    restart_requested: bool


class AuditOut(BaseModel):
    id: int
    ts: datetime
    user_id: str | None
    actor: str
    action: str
    target: str
    details: dict[str, Any]


class HostResult(BaseModel):
    result: Any


@router.get("/version", response_model=VersionOut, summary="Versione del backend")
async def version(_: Principal = Depends(require(P.system_read)), ctx: AppContext = Depends(get_ctx)) -> dict:
    return ctx.system.version()


@router.get("/info", response_model=InfoOut, summary="Stato generale: rete, tunnel, broker, versione")
async def info(_: Principal = Depends(require(P.system_read)), ctx: AppContext = Depends(get_ctx)) -> InfoOut:
    return InfoOut(
        version=VersionOut(**ctx.system.version()),
        mqtt_connected=ctx.mqtt.connected,
        hostd_available=ctx.hostd.available,
        network=ctx.system.network,
        tunnel=TunnelOut(**(ctx.system.tunnel_status or await ctx.tunnel.status())),
        public_api_url=ctx.settings.public_api_url,
        public_console_url=ctx.settings.public_console_url,
        setup_completed=ctx.setup.completed,
        websocket_clients=ctx.state.subscriber_count,
        history_pending=ctx.history.pending,
    )


# --- rete ------------------------------------------------------------------


@router.get("/network", response_model=HostResult, summary="Stato della rete dell'hub")
async def network(_: Principal = Depends(require(P.system_read)), ctx: AppContext = Depends(get_ctx)) -> HostResult:
    result = await ctx.hostd.call("network_status")
    return HostResult(result=result)


@router.get("/network/wifi", response_model=HostResult, summary="Reti WiFi visibili")
async def wifi_scan(_: Principal = Depends(require(P.system_manage)), ctx: AppContext = Depends(get_ctx)) -> HostResult:
    return HostResult(result=await ctx.hostd.call("wifi_scan"))


@router.post("/network/wifi/connect", response_model=HostResult, summary="Collega l'hub a una rete WiFi")
async def wifi_connect(body: WifiConnectIn, principal: Principal = Depends(require(P.system_manage)),
                       ctx: AppContext = Depends(get_ctx)) -> HostResult:
    result = await ctx.hostd.call("wifi_connect", {"ssid": body.ssid, "password": body.password, "hidden": body.hidden})
    await ctx.audit.record(principal, "system.wifi_connect", body.ssid, {"hidden": body.hidden})
    asyncio.create_task(ctx.system.refresh())
    return HostResult(result=result)


@router.post("/network/wifi/forget", response_model=HostResult, summary="Dimentica una rete WiFi")
async def wifi_forget(body: WifiForgetIn, principal: Principal = Depends(require(P.system_manage)),
                      ctx: AppContext = Depends(get_ctx)) -> HostResult:
    result = await ctx.hostd.call("wifi_forget", {"ssid": body.ssid})
    await ctx.audit.record(principal, "system.wifi_forget", body.ssid)
    return HostResult(result=result)


# --- display ---------------------------------------------------------------


@router.get("/display/brightness", response_model=HostResult, summary="Luminosità del display")
async def get_brightness(_: Principal = Depends(require(P.system_read)), ctx: AppContext = Depends(get_ctx)) -> HostResult:
    return HostResult(result=await ctx.hostd.call("display_brightness", {}))


@router.put("/display/brightness", response_model=HostResult, summary="Imposta la luminosità del display")
async def set_brightness(body: BrightnessIn, principal: Principal = Depends(require(P.settings_manage)),
                         ctx: AppContext = Depends(get_ctx)) -> HostResult:
    result = await ctx.hostd.call("display_brightness", {"percent": body.percent})
    await ctx.audit.record(principal, "system.display_brightness", "display", {"percent": body.percent})
    return HostResult(result=result)


@router.get("/display/power", response_model=HostResult, summary="Display acceso o spento")
async def get_power(_: Principal = Depends(require(P.system_read)), ctx: AppContext = Depends(get_ctx)) -> HostResult:
    return HostResult(result=await ctx.hostd.call("display_power", {}))


@router.put("/display/power", response_model=HostResult, summary="Accende o spegne il display")
async def set_power(body: PowerIn, principal: Principal = Depends(require(P.settings_manage)),
                    ctx: AppContext = Depends(get_ctx)) -> HostResult:
    result = await ctx.hostd.call("display_power", {"on": body.on})
    await ctx.audit.record(principal, "system.display_power", "display", {"on": body.on})
    return HostResult(result=result)


@router.post("/display/kiosk/restart", response_model=HostResult, summary="Riavvia Chromium sul display")
async def kiosk_restart(principal: Principal = Depends(require(P.system_manage)),
                        ctx: AppContext = Depends(get_ctx)) -> HostResult:
    result = await ctx.hostd.call("kiosk_restart")
    await ctx.audit.record(principal, "system.kiosk_restart", "display")
    return HostResult(result=result)


# --- servizi, aggiornamenti, alimentazione ----------------------------------


@router.get("/host", response_model=HostResult, summary="Temperatura, disco, memoria dell'hub")
async def host_info(_: Principal = Depends(require(P.system_read)), ctx: AppContext = Depends(get_ctx)) -> HostResult:
    return HostResult(result=await ctx.hostd.call("host_info"))


@router.post("/services/{name}/restart", response_model=HostResult, summary="Riavvia un servizio dell'hub")
async def service_restart(name: Literal["backend", "web", "mqtt", "media", "cloudflared"],
                          principal: Principal = Depends(require(P.system_manage)),
                          ctx: AppContext = Depends(get_ctx)) -> HostResult:
    if name not in SERVICES:
        raise LumaError("service_unknown")
    await ctx.audit.record(principal, "system.service_restart", name)
    return HostResult(result=await ctx.hostd.call("service_restart", {"name": name}))


@router.get("/updates", response_model=HostResult, summary="Controlla se ci sono aggiornamenti")
async def update_check(_: Principal = Depends(require(P.system_manage)), ctx: AppContext = Depends(get_ctx)) -> HostResult:
    return HostResult(result=await ctx.hostd.call("update_check"))


@router.post("/updates/apply", response_model=HostResult, summary="Installa gli aggiornamenti")
async def update_apply(principal: Principal = Depends(require(P.system_manage)),
                       ctx: AppContext = Depends(get_ctx)) -> HostResult:
    await ctx.audit.record(principal, "system.update_apply", "hub")
    return HostResult(result=await ctx.hostd.call("update_apply"))


@router.post("/reboot", response_model=HostResult, summary="Riavvia l'hub")
async def reboot(principal: Principal = Depends(require(P.system_manage)), ctx: AppContext = Depends(get_ctx)) -> HostResult:
    await ctx.audit.record(principal, "system.reboot", "hub")
    return HostResult(result=await ctx.hostd.call("reboot"))


@router.post("/shutdown", response_model=HostResult, summary="Spegne l'hub")
async def shutdown(principal: Principal = Depends(require(P.system_manage)),
                   ctx: AppContext = Depends(get_ctx)) -> HostResult:
    await ctx.audit.record(principal, "system.shutdown", "hub")
    return HostResult(result=await ctx.hostd.call("shutdown"))


# --- tunnel ----------------------------------------------------------------


@router.get("/tunnel", response_model=TunnelOut, summary="Stato del tunnel cloudflared")
async def tunnel(_: Principal = Depends(require(P.system_read)), ctx: AppContext = Depends(get_ctx)) -> dict:
    return await ctx.tunnel.status()


@router.put("/tunnel", response_model=TunnelOut, summary="Salva il token del tunnel e riavvia cloudflared")
async def set_tunnel(body: TunnelTokenIn, principal: Principal = Depends(require(P.system_manage)),
                     ctx: AppContext = Depends(get_ctx)) -> dict:
    info = ctx.tunnel.write_token(body.token)
    await ctx.audit.record(principal, "system.tunnel_token", info["tunnel_id"])
    try:
        await ctx.hostd.call("service_restart", {"name": "cloudflared"})
    except LumaError:
        pass
    return await ctx.tunnel.status()


@router.delete("/tunnel", response_model=TunnelOut, summary="Rimuove il token del tunnel")
async def clear_tunnel(principal: Principal = Depends(require(P.system_manage)), ctx: AppContext = Depends(get_ctx)) -> dict:
    ctx.tunnel.clear_token()
    await ctx.audit.record(principal, "system.tunnel_token_removed", "tunnel")
    try:
        await ctx.hostd.call("service_restart", {"name": "cloudflared"})
    except LumaError:
        pass
    return await ctx.tunnel.status()


# --- backup ----------------------------------------------------------------


@router.post("/backup", summary="Scarica un backup cifrato con la frase scelta",
             response_class=Response,
             responses={200: {"content": {"application/octet-stream": {}}, "description": "File di backup"}})
async def make_backup(body: BackupIn, principal: Principal = Depends(require(P.system_manage)),
                      ctx: AppContext = Depends(get_ctx)) -> Response:
    db = ctx.settings.sqlite_path
    if db is None:
        raise LumaError("not_implemented", "Il backup funziona solo con SQLite")
    await ctx.history.flush()
    await ctx.nodes.flush()
    await ctx.registry.flush()
    blob = await asyncio.to_thread(backup.create_backup, db, ctx.keys, body.passphrase, ctx.system.version()["version"])
    await ctx.audit.record(principal, "system.backup", "hub", {"bytes": len(blob)})
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    return Response(
        content=blob, media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="luma-{stamp}.lumabackup"', "Cache-Control": "no-store"},
    )


@router.post("/restore", response_model=RestoreOut,
             summary="Ripristina un backup: corpo = file, frase nell'intestazione X-Luma-Backup-Passphrase",
             openapi_extra={"requestBody": {"required": True,
                                            "content": {"application/octet-stream": {"schema": {"type": "string",
                                                                                                "format": "binary"}}}}})
async def restore(request: Request,
                  passphrase: str = Header(alias="X-Luma-Backup-Passphrase", min_length=8, max_length=256),
                  restart: bool = Query(True, description="Riavvia il backend tramite luma-hostd per applicarlo"),
                  principal: Principal = Depends(require(P.system_manage)),
                  ctx: AppContext = Depends(get_ctx)) -> RestoreOut:
    blob = await request.body()
    if len(blob) > backup.MAX_BACKUP_BYTES:
        raise LumaError("payload_too_large")
    info = await asyncio.to_thread(backup.stage_restore, blob, passphrase, ctx.keys, ctx.settings.data_dir)
    await ctx.audit.record(principal, "system.restore", "hub", info)
    requested = False
    if restart:
        try:
            await ctx.hostd.call("service_restart", {"name": "backend"})
            requested = True
        except LumaError:
            requested = False
    return RestoreOut(staged=True, created_at=info.get("created_at"), version=info.get("version"),
                      restart_requested=requested)


# --- registro --------------------------------------------------------------


@router.get("/audit", response_model=Page[AuditOut], summary="Registro di chi ha cambiato cosa")
async def audit(user_id: str | None = None, action: str | None = None, limit: int = Query(100, ge=1, le=500),
                cursor: str | None = None, _: Principal = Depends(require(P.audit_read)),
                ctx: AppContext = Depends(get_ctx)):
    offset, limit = page_window(limit, cursor)
    rows = await list_audit(ctx.sessions, offset, limit, user_id, action)
    return page_result([audit_dict(r) for r in rows], offset, limit)
