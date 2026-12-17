from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from luma.api.common import ERROR_RESPONSES, Page, paginate
from luma.api.deps import get_ctx, require
from luma.context import AppContext
from luma.core.permissions import P, Principal
from luma.errors import LumaError
from luma.routines.goals import GOALS, House
from luma.routines.models import RoutineDefinition, describe_blocks, normalize

router = APIRouter(tags=["routine e connettori"], responses=ERROR_RESPONSES)


# --- connettori ------------------------------------------------------------


class ConnectorTypeOut(BaseModel):
    type: str
    name: str
    description: str
    version: str
    config_schema: dict[str, Any]
    secret_fields: list[str]
    capabilities: list[str]
    triggers: list[dict[str, Any]]
    actions: list[dict[str, Any]]
    refresh_interval_s: float | None
    multiple: bool
    requires_internet: bool


class ConnectorOut(BaseModel):
    id: str
    type: str
    name: str
    enabled: bool
    config: dict[str, Any]
    secrets_set: list[str] = Field(description="Segreti impostati: i valori non si rileggono")
    available: bool
    status: str
    last_error: str | None
    last_error_at: datetime | None
    last_refresh_at: datetime | None
    failures: int
    next_retry_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ConnectorIn(BaseModel):
    type: str = Field(min_length=1, max_length=64)
    name: str | None = Field(None, max_length=64)
    enabled: bool = True
    config: dict[str, Any] = Field(default_factory=dict)
    secrets: dict[str, str] | None = Field(None, description="Valori segreti: si salvano cifrati")


class ConnectorPatch(BaseModel):
    name: str | None = Field(None, max_length=64)
    enabled: bool | None = None
    config: dict[str, Any] | None = None


class SecretsIn(BaseModel):
    secrets: dict[str, str | None] = Field(description="Valore nuovo, oppure null per cancellarlo")


@router.get("/connectors/catalog", response_model=list[ConnectorTypeOut], summary="Tipi di connettore disponibili")
async def catalog(_: Principal = Depends(require(P.connectors_read)), ctx: AppContext = Depends(get_ctx)) -> list[dict]:
    return ctx.connectors.catalog()


@router.get(
    "/connectors", response_model=Page[ConnectorOut], summary="Connettori configurati, con stato e ultimo errore"
)
async def list_connectors(
    limit: int = Query(100, ge=1, le=500),
    cursor: str | None = None,
    _: Principal = Depends(require(P.connectors_read)),
    ctx: AppContext = Depends(get_ctx),
):
    return paginate(await ctx.connectors.list(), limit, cursor)


@router.post("/connectors", response_model=ConnectorOut, status_code=201, summary="Aggiunge un connettore")
async def create_connector(
    body: ConnectorIn, principal: Principal = Depends(require(P.connectors_manage)), ctx: AppContext = Depends(get_ctx)
) -> dict:
    out = await ctx.connectors.create(body.type, body.name, body.config, body.enabled, body.secrets)
    await ctx.audit.record(principal, "connector.create", out["id"], {"type": body.type})
    return out


@router.get("/connectors/{connector_id}", response_model=ConnectorOut, summary="Un connettore")
async def get_connector(
    connector_id: str, _: Principal = Depends(require(P.connectors_read)), ctx: AppContext = Depends(get_ctx)
) -> dict:
    return await ctx.connectors.get(connector_id)


@router.patch("/connectors/{connector_id}", response_model=ConnectorOut, summary="Modifica configurazione o stato")
async def patch_connector(
    connector_id: str,
    body: ConnectorPatch,
    principal: Principal = Depends(require(P.connectors_manage)),
    ctx: AppContext = Depends(get_ctx),
) -> dict:
    out = await ctx.connectors.update(connector_id, body.model_dump(exclude_unset=True))
    await ctx.audit.record(principal, "connector.update", connector_id)
    return out


@router.put(
    "/connectors/{connector_id}/secrets",
    response_model=ConnectorOut,
    summary="Sovrascrive i segreti (non si possono rileggere)",
)
async def put_secrets(
    connector_id: str,
    body: SecretsIn,
    principal: Principal = Depends(require(P.connectors_manage)),
    ctx: AppContext = Depends(get_ctx),
) -> dict:
    out = await ctx.connectors.set_secrets(connector_id, body.secrets)
    await ctx.audit.record(principal, "connector.secrets", connector_id, {"fields": sorted(body.secrets)})
    return out


@router.post("/connectors/{connector_id}/refresh", response_model=ConnectorOut, summary="Aggiorna subito")
async def refresh_connector(
    connector_id: str, _: Principal = Depends(require(P.connectors_manage)), ctx: AppContext = Depends(get_ctx)
) -> dict:
    return await ctx.connectors.refresh(connector_id)


@router.get(
    "/connectors/{connector_id}/data",
    response_model=dict[str, Any],
    summary="Dati letti dal connettore: meteo, notizie, eventi del calendario, raccolta, pacchi",
)
async def connector_data(
    connector_id: str, _: Principal = Depends(require(P.connectors_read)), ctx: AppContext = Depends(get_ctx)
) -> dict:
    await ctx.connectors.get(connector_id)
    return ctx.state.get(f"connectors/{connector_id}/data") or {}


class ActionIn(BaseModel):
    params: dict[str, Any] = Field(default_factory=dict, description="Secondo lo schema dell'azione nel catalogo")


@router.post(
    "/connectors/{connector_id}/actions/{action}",
    response_model=dict[str, Any],
    summary="Esegue un'azione del connettore, per esempio manda un messaggio Telegram",
)
async def connector_action(
    connector_id: str,
    action: str,
    body: ActionIn,
    principal: Principal = Depends(require(P.connectors_read, P.devices_control)),
    ctx: AppContext = Depends(get_ctx),
) -> dict:
    if not action.startswith("send_"):
        principal.require(P.connectors_manage)
    out = await ctx.connectors.run_action(connector_id, action, body.params)
    await ctx.connectors.wake(connector_id)
    await ctx.audit.record(principal, "connector.action", f"{connector_id}/{action}")
    return out


@router.delete("/connectors/{connector_id}", status_code=204, summary="Rimuove un connettore")
async def delete_connector(
    connector_id: str, principal: Principal = Depends(require(P.connectors_manage)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.connectors.delete(connector_id)
    await ctx.audit.record(principal, "connector.delete", connector_id)
    return Response(status_code=204)


# --- routine ---------------------------------------------------------------


class RoutineOut(BaseModel):
    id: str
    name: str
    enabled: bool
    definition: RoutineDefinition
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class RoutineIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    enabled: bool = True
    definition: RoutineDefinition


class RoutinePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=64)
    enabled: bool | None = None
    definition: RoutineDefinition | None = None


class GoalOut(BaseModel):
    id: str
    name: str
    description: str
    requires: list[str]
    missing: list[str]


class DraftOut(BaseModel):
    name: str
    missing: list[str]
    definition: RoutineDefinition | None = Field(description="Assente se manca qualcosa da collegare")


class TestOut(BaseModel):
    actions: list[dict[str, Any]]
    conditions: list[dict[str, Any]]


class RunOut(BaseModel):
    id: int
    ts: datetime
    trigger: dict[str, Any]
    status: Literal["done", "failed", "skipped", "test"]
    conditions: list[dict[str, Any]]
    actions: list[dict[str, Any]]


class EngineOut(BaseModel):
    available: bool


class BlockType(BaseModel):
    type: str
    name: str
    params_schema: dict[str, Any]


class BlocksOut(BaseModel):
    triggers: list[BlockType]
    conditions: list[BlockType]
    actions: list[BlockType]


def _check(principal: Principal, definition: RoutineDefinition | None) -> None:
    """Una routine non può fare ciò che chi la scrive non può fare da solo."""
    if definition and any(a.type == "node_command" for a in definition.actions):
        principal.require(P.nodes_manage)


@router.get("/routines/engine", response_model=EngineOut, summary="Il motore delle routine è attivo?")
async def engine(_: Principal = Depends(require(P.routines_read)), ctx: AppContext = Depends(get_ctx)) -> EngineOut:
    return EngineOut(available=ctx.routines.engine.available)


@router.get("/routines/blocks", response_model=BlocksOut, summary="Trigger, condizioni e azioni con i loro parametri")
async def blocks(_: Principal = Depends(require(P.routines_read))) -> dict:
    return describe_blocks()


def _house(ctx: AppContext) -> House:
    return House(ctx.registry, ctx.connectors.active_types())


@router.get("/routines/goals", response_model=list[GoalOut], summary="Obiettivi da cui generare una routine")
async def list_goals(
    _: Principal = Depends(require(P.routines_read)), ctx: AppContext = Depends(get_ctx)
) -> list[dict]:
    house = _house(ctx)
    return [g.describe(house) for g in GOALS.values()]


@router.post(
    "/routines/goals/{goal_id}/draft",
    response_model=DraftOut,
    summary="Compila una routine da un obiettivo, senza salvarla",
)
async def goal_draft(
    goal_id: str, _: Principal = Depends(require(P.routines_read)), ctx: AppContext = Depends(get_ctx)
) -> dict:
    if goal_id not in GOALS:
        raise LumaError("goal_not_found")
    draft = GOALS[goal_id].draft(_house(ctx))
    if draft["definition"]:
        draft["definition"] = normalize(draft["definition"])
    return draft


@router.get("/routines", response_model=Page[RoutineOut], summary="Routine")
async def list_routines(
    limit: int = Query(100, ge=1, le=500),
    cursor: str | None = None,
    _: Principal = Depends(require(P.routines_read)),
    ctx: AppContext = Depends(get_ctx),
):
    return paginate(await ctx.routines.list(), limit, cursor)


@router.post("/routines", response_model=RoutineOut, status_code=201, summary="Crea una routine")
async def create_routine(
    body: RoutineIn, principal: Principal = Depends(require(P.routines_write)), ctx: AppContext = Depends(get_ctx)
) -> dict:
    _check(principal, body.definition)
    out = await ctx.routines.create(body.name, body.definition, body.enabled, principal.user_id)
    await ctx.audit.record(principal, "routine.create", out["id"])
    return out


@router.get("/routines/{routine_id}", response_model=RoutineOut, summary="Una routine")
async def get_routine(
    routine_id: str, _: Principal = Depends(require(P.routines_read)), ctx: AppContext = Depends(get_ctx)
) -> dict:
    return await ctx.routines.get(routine_id)


@router.patch("/routines/{routine_id}", response_model=RoutineOut, summary="Modifica una routine")
async def patch_routine(
    routine_id: str,
    body: RoutinePatch,
    principal: Principal = Depends(require(P.routines_write)),
    ctx: AppContext = Depends(get_ctx),
) -> dict:
    _check(principal, body.definition)
    fields = {k: getattr(body, k) for k in body.model_fields_set}
    out = await ctx.routines.update(routine_id, fields)
    await ctx.audit.record(principal, "routine.update", routine_id)
    return out


@router.delete("/routines/{routine_id}", status_code=204, summary="Elimina una routine")
async def delete_routine(
    routine_id: str, principal: Principal = Depends(require(P.routines_write)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.routines.delete(routine_id)
    await ctx.audit.record(principal, "routine.delete", routine_id)
    return Response(status_code=204)


@router.post(
    "/routines/{routine_id}/test",
    response_model=TestOut,
    summary="Prova: esegue le azioni e mostra quali condizioni sarebbero vere",
)
async def test_routine(
    routine_id: str, _: Principal = Depends(require(P.routines_write)), ctx: AppContext = Depends(get_ctx)
) -> dict:
    return await ctx.routines.test(routine_id)


@router.get("/routines/{routine_id}/runs", response_model=list[RunOut], summary="Cronologia delle esecuzioni")
async def routine_runs(
    routine_id: str,
    limit: int = Query(50, ge=1, le=500),
    _: Principal = Depends(require(P.routines_read)),
    ctx: AppContext = Depends(get_ctx),
) -> list:
    return await ctx.routines.runs(routine_id, limit)
