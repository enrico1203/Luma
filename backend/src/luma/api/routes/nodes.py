from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field

from luma.api.common import ERROR_RESPONSES, CommandAccepted, Page, paginate
from luma.api.deps import IdempotencyKey, client_ip, get_ctx, require, require_node
from luma.context import AppContext
from luma.core.permissions import P, Principal
from luma.nodes.config import EinkPage, NodeConfigBody

router = APIRouter(tags=["nodi"], responses=ERROR_RESPONSES)


# --- abbinamento (senza accesso, con limite di tentativi) -------------------


class EnrollIn(BaseModel):
    code: str = Field(pattern=r"^\d{6}$", description="Codice di 6 cifre mostrato sull'e-ink")
    hardware: str = Field(min_length=1, max_length=64)
    version: str = Field(min_length=1, max_length=32)
    mac_hint: str | None = Field(None, max_length=32)


class EnrollOut(BaseModel):
    claim_id: str
    poll_after_s: float


class MqttCredentials(BaseModel):
    host: str
    port: int
    username: str
    password: str


class LoraCredentials(BaseModel):
    network: int
    addr: int
    key_b64: str


class Credentials(BaseModel):
    node_id: str
    mqtt: MqttCredentials
    lora: LoraCredentials | None
    config: dict[str, Any] = Field(description="Configurazione completa, schema node-config.schema.json")
    api_token: str | None = Field(None, description="Token con cui il nodo manda video e clip all'hub")


class EnrollStatus(BaseModel):
    status: Literal["pending", "approved", "rejected"]
    credentials: Credentials | None = None


class ClaimOut(BaseModel):
    claim_id: str
    hardware: str
    version: str
    mac_hint: str | None
    source_ip: str | None
    created_at: datetime
    expires_at: datetime


class ApproveIn(NodeConfigBody):
    code: str = Field(pattern=r"^\d{6}$", description="Il codice che il nodo mostra sull'e-ink")


class NodeOut(BaseModel):
    id: str
    name: str
    hardware: str
    version: str
    online: bool
    uplink: Literal["mqtt", "lora"]
    gateway: str | None
    is_gateway: bool
    lora_addr: int | None
    desired_rev: int
    applied_rev: int | None
    config_status: Literal["applied", "pending", "failed"]
    config_error: str | None
    last_seen: str | None
    ip: str | None
    rssi: float | None
    snr: float | None
    uptime_s: float | None
    last_error: Any = None
    modules: dict[str, Any]
    via: dict[str, Any] | None
    gateway_stats: dict[str, Any] | None
    device_id: str | None
    created_at: str | None


class NodeDetail(NodeOut):
    desired_config: dict[str, Any]
    peers: list[str] = Field(description="Nodi LoRa serviti, se è un ponte")


class RevisionOut(BaseModel):
    rev: int
    status: Literal["pending", "applied", "failed", "superseded"]
    error: str | None
    config: dict[str, Any]
    created_by: str | None
    created_at: str | None
    applied_at: str | None


class NodeCommandIn(BaseModel):
    name: Literal["eink_page", "eink_refresh", "reboot", "wifi_window", "read_now", "camera_record"]
    args: dict[str, Any] = Field(default_factory=dict)


class EinkIn(BaseModel):
    page: EinkPage
    persist: bool = Field(False, description="Salva la pagina anche nella configurazione (nuova revisione)")


class EinkOut(CommandAccepted):
    rev: int | None = None


@router.post(
    "/nodes/enroll",
    response_model=EnrollOut,
    status_code=201,
    summary="Il nodo chiede di essere abbinato (senza accesso)",
)
async def enroll(body: EnrollIn, request: Request, ctx: AppContext = Depends(get_ctx)) -> EnrollOut:
    ip = client_ip(request)
    ctx.ratelimit.hit("enroll-ip", ip, 10, 600)
    claim = await ctx.nodes.enrollment.request(body.code, body.hardware, body.version, body.mac_hint, ip)
    return EnrollOut(claim_id=claim.id, poll_after_s=3)


@router.get(
    "/nodes/enroll/{claim_id}",
    response_model=EnrollStatus,
    response_model_exclude_unset=True,
    summary="Il nodo controlla l'esito dell'abbinamento (senza accesso)",
)
async def enroll_status(
    claim_id: str, request: Request, response: Response, ctx: AppContext = Depends(get_ctx)
) -> dict:
    ctx.ratelimit.hit("enroll-poll-ip", client_ip(request), 120, 60)
    response.headers["Cache-Control"] = "no-store"
    return await ctx.nodes.enrollment.status(claim_id)


@router.get("/nodes/enrollments", response_model=Page[ClaimOut], summary="Richieste di abbinamento in attesa")
async def list_enrollments(
    limit: int = Query(50, ge=1, le=500),
    cursor: str | None = None,
    _: Principal = Depends(require(P.nodes_manage)),
    ctx: AppContext = Depends(get_ctx),
):
    claims = [
        ClaimOut(
            claim_id=c.id,
            hardware=c.hardware,
            version=c.version,
            mac_hint=c.mac_hint,
            source_ip=c.source_ip,
            created_at=c.created_at,
            expires_at=c.expires_at,
        )
        for c in await ctx.nodes.enrollment.pending()
    ]
    return paginate(claims, limit, cursor)


@router.post(
    "/nodes/enrollments/{claim_id}/approve",
    response_model=NodeDetail,
    status_code=201,
    summary="Conferma il codice e sceglie nome, uplink e moduli",
)
async def approve(
    claim_id: str,
    body: ApproveIn,
    principal: Principal = Depends(require(P.nodes_manage)),
    ctx: AppContext = Depends(get_ctx),
) -> NodeDetail:
    cfg = NodeConfigBody(**body.model_dump(exclude={"code"}, exclude_none=True))
    node = await ctx.nodes.approve(claim_id, body.code, cfg, principal)
    await ctx.audit.record(principal, "node.enroll", node.id, {"uplink": cfg.uplink.type})
    return _detail(ctx, node.id)


@router.post("/nodes/enrollments/{claim_id}/reject", status_code=204, summary="Rifiuta una richiesta")
async def reject(
    claim_id: str, principal: Principal = Depends(require(P.nodes_manage)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.nodes.enrollment.reject(claim_id)
    await ctx.audit.record(principal, "node.enroll_reject", claim_id)
    return Response(status_code=204)


# --- nodi abbinati ----------------------------------------------------------


def _detail(ctx: AppContext, node_id: str) -> NodeDetail:
    return NodeDetail(
        **ctx.nodes.summary(node_id), desired_config=ctx.nodes.desired(node_id), peers=ctx.nodes.peers_of(node_id)
    )


@router.get("/nodes", response_model=Page[NodeOut], summary="Nodi abbinati")
async def list_nodes(
    limit: int = Query(100, ge=1, le=500),
    cursor: str | None = None,
    _: Principal = Depends(require(P.nodes_read)),
    ctx: AppContext = Depends(get_ctx),
):
    return paginate([NodeOut(**ctx.nodes.summary(n.id)) for n in ctx.nodes.all()], limit, cursor)


@router.get("/nodes/{node_id}", response_model=NodeDetail, summary="Un nodo con la configurazione desiderata")
async def get_node(
    node_id: str, _: Principal = Depends(require(P.nodes_read)), ctx: AppContext = Depends(get_ctx)
) -> NodeDetail:
    ctx.nodes.get(node_id)
    return _detail(ctx, node_id)


@router.get(
    "/nodes/{node_id}/radio",
    response_model=LoraCredentials,
    summary="Credenziali radio, chieste dal nodo quando passa a LoRa (token del nodo)",
)
async def radio_credentials(
    response: Response, node_id: str = Depends(require_node), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return ctx.nodes.radio_credentials(node_id)


@router.put(
    "/nodes/{node_id}/config",
    response_model=NodeDetail,
    summary="Nuova configurazione desiderata (nuova revisione, in attesa finché il nodo non la applica)",
)
async def put_config(
    node_id: str,
    body: NodeConfigBody,
    principal: Principal = Depends(require(P.nodes_manage)),
    ctx: AppContext = Depends(get_ctx),
) -> NodeDetail:
    cfg = await ctx.nodes.set_config(node_id, body, principal)
    await ctx.audit.record(principal, "node.config", node_id, {"rev": cfg["rev"]})
    return _detail(ctx, node_id)


@router.get(
    "/nodes/{node_id}/config/revisions", response_model=Page[RevisionOut], summary="Revisioni della configurazione"
)
async def revisions(
    node_id: str,
    limit: int = Query(50, ge=1, le=500),
    cursor: str | None = None,
    _: Principal = Depends(require(P.nodes_read)),
    ctx: AppContext = Depends(get_ctx),
):
    return paginate(await ctx.nodes.revisions(node_id, 500), limit, cursor)


@router.post(
    "/nodes/{node_id}/commands",
    response_model=CommandAccepted,
    status_code=202,
    summary="Comando al nodo: e-ink, riavvio, finestra WiFi, lettura, fotogramma",
)
async def node_command(
    node_id: str,
    body: NodeCommandIn,
    response: Response,
    idempotency_key: IdempotencyKey = None,
    principal: Principal = Depends(require(P.nodes_manage)),
    ctx: AppContext = Depends(get_ctx),
) -> CommandAccepted:
    view = await ctx.nodes.command(principal, node_id, body.name, body.args, idempotency_key)
    response.headers["Location"] = f"/api/v1/commands/{view.command_id}"
    await ctx.audit.record(principal, "node.command", node_id, {"name": body.name, "command_id": view.command_id})
    return CommandAccepted(command_id=view.command_id, status=view.status)


@router.post("/nodes/{node_id}/eink", response_model=EinkOut, status_code=202, summary="Cambia la pagina dell'e-ink")
async def set_eink(
    node_id: str,
    body: EinkIn,
    idempotency_key: IdempotencyKey = None,
    principal: Principal = Depends(require(P.nodes_manage)),
    ctx: AppContext = Depends(get_ctx),
) -> EinkOut:
    rev = None
    if body.persist:
        desired = ctx.nodes.desired(node_id)
        if not desired:
            ctx.nodes.get(node_id)
        else:
            desired.pop("rev", None)
            modules = desired.setdefault("modules", {})
            eink = modules.setdefault("eink", {"enabled": True})
            eink["page"] = body.page
            rev = (await ctx.nodes.set_config(node_id, NodeConfigBody(**desired), principal))["rev"]
    view = await ctx.nodes.command(principal, node_id, "eink_page", {"page": body.page}, idempotency_key)
    await ctx.audit.record(principal, "node.eink", node_id, {"page": body.page, "persist": body.persist})
    return EinkOut(command_id=view.command_id, status=view.status, rev=rev)


@router.delete("/nodes/{node_id}", status_code=204, summary="Rimuove il nodo e le sue credenziali")
async def delete_node(
    node_id: str, principal: Principal = Depends(require(P.nodes_manage)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.nodes.delete(node_id)
    await ctx.audit.record(principal, "node.delete", node_id)
    return Response(status_code=204)
