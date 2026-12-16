from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from luma.api.common import ERROR_RESPONSES, Page, paginate
from luma.api.deps import get_ctx, require
from luma.context import AppContext
from luma.core.permissions import P, Principal
from luma.routines.goals import goals
from luma.routines.models import RoutineDefinition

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


@router.get("/connectors", response_model=Page[ConnectorOut], summary="Connettori configurati, con stato e ultimo errore")
async def list_connectors(limit: int = Query(100, ge=1, le=500), cursor: str | None = None,
                          _: Principal = Depends(require(P.connectors_read)), ctx: AppContext = Depends(get_ctx)):
    return paginate(await ctx.connectors.list(), limit, cursor)


@router.post("/connectors", response_model=ConnectorOut, status_code=201, summary="Aggiunge un connettore")
async def create_connector(body: ConnectorIn, principal: Principal = Depends(require(P.connectors_manage)),
                           ctx: AppContext = Depends(get_ctx)) -> dict:
    out = await ctx.connectors.create(body.type, body.name, body.config, body.enabled, body.secrets)
    await ctx.audit.record(principal, "connector.create", out["id"], {"type": body.type})
    return out


@router.get("/connectors/{connector_id}", response_model=ConnectorOut, summary="Un connettore")
async def get_connector(connector_id: str, _: Principal = Depends(require(P.connectors_read)),
                        ctx: AppContext = Depends(get_ctx)) -> dict:
    return await ctx.connectors.get(connector_id)


@router.patch("/connectors/{connector_id}", response_model=ConnectorOut, summary="Modifica configurazione o stato")
async def patch_connector(connector_id: str, body: ConnectorPatch,
                          principal: Principal = Depends(require(P.connectors_manage)),
                          ctx: AppContext = Depends(get_ctx)) -> dict:
    out = await ctx.connectors.update(connector_id, body.model_dump(exclude_unset=True))
    await ctx.audit.record(principal, "connector.update", connector_id)
    return out


@router.put("/connectors/{connector_id}/secrets", response_model=ConnectorOut,
            summary="Sovrascrive i segreti (non si possono rileggere)")
async def put_secrets(connector_id: str, body: SecretsIn, principal: Principal = Depends(require(P.connectors_manage)),
                      ctx: AppContext = Depends(get_ctx)) -> dict:
    out = await ctx.connectors.set_secrets(connector_id, body.secrets)
    await ctx.audit.record(principal, "connector.secrets", connector_id, {"fields": sorted(body.secrets)})
    return out


@router.post("/connectors/{connector_id}/refresh", response_model=ConnectorOut, summary="Aggiorna subito")
async def refresh_connector(connector_id: str, _: Principal = Depends(require(P.connectors_manage)),
                            ctx: AppContext = Depends(get_ctx)) -> dict:
    return await ctx.connectors.refresh(connector_id)


@router.delete("/connectors/{connector_id}", status_code=204, summary="Rimuove un connettore")
async def delete_connector(connector_id: str, principal: Principal = Depends(require(P.connectors_manage)),
                           ctx: AppContext = Depends(get_ctx)) -> Response:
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
    params_schema: dict[str, Any]


class TestOut(BaseModel):
    actions: list[dict[str, Any]]
    conditions: list[dict[str, Any]]


class EngineOut(BaseModel):
    available: bool


@router.get("/routines/engine", response_model=EngineOut, summary="Il motore delle routine è attivo?")
async def engine(_: Principal = Depends(require(P.routines_read)), ctx: AppContext = Depends(get_ctx)) -> EngineOut:
    return EngineOut(available=ctx.routines.engine.available)


@router.get("/routines/goals", response_model=list[GoalOut], summary="Obiettivi da cui generare una routine")
async def list_goals(_: Principal = Depends(require(P.routines_read)), ctx: AppContext = Depends(get_ctx)) -> list[dict]:
    available = {c for d in ctx.registry.all() for c in d.capabilities}
    available |= {c["type"] for c in await ctx.connectors.list()}
    return [g.describe(available) for g in goals()]


@router.get("/routines", response_model=Page[RoutineOut], summary="Routine")
async def list_routines(limit: int = Query(100, ge=1, le=500), cursor: str | None = None,
                        _: Principal = Depends(require(P.routines_read)), ctx: AppContext = Depends(get_ctx)):
    return paginate(await ctx.routines.list(), limit, cursor)


@router.post("/routines", response_model=RoutineOut, status_code=201, summary="Crea una routine")
async def create_routine(body: RoutineIn, principal: Principal = Depends(require(P.routines_write)),
                         ctx: AppContext = Depends(get_ctx)) -> dict:
    out = await ctx.routines.create(body.name, body.definition, body.enabled, principal.user_id)
    await ctx.audit.record(principal, "routine.create", out["id"])
    return out


@router.get("/routines/{routine_id}", response_model=RoutineOut, summary="Una routine")
async def get_routine(routine_id: str, _: Principal = Depends(require(P.routines_read)),
                      ctx: AppContext = Depends(get_ctx)) -> dict:
    return await ctx.routines.get(routine_id)


@router.patch("/routines/{routine_id}", response_model=RoutineOut, summary="Modifica una routine")
async def patch_routine(routine_id: str, body: RoutinePatch, principal: Principal = Depends(require(P.routines_write)),
                        ctx: AppContext = Depends(get_ctx)) -> dict:
    fields = {k: getattr(body, k) for k in body.model_fields_set}
    out = await ctx.routines.update(routine_id, fields)
    await ctx.audit.record(principal, "routine.update", routine_id)
    return out


@router.delete("/routines/{routine_id}", status_code=204, summary="Elimina una routine")
async def delete_routine(routine_id: str, principal: Principal = Depends(require(P.routines_write)),
                         ctx: AppContext = Depends(get_ctx)) -> Response:
    await ctx.routines.delete(routine_id)
    await ctx.audit.record(principal, "routine.delete", routine_id)
    return Response(status_code=204)


@router.post("/routines/{routine_id}/test", response_model=TestOut,
             summary="Prova: esegue le azioni e mostra quali condizioni sarebbero vere")
async def test_routine(routine_id: str, _: Principal = Depends(require(P.routines_write)),
                       ctx: AppContext = Depends(get_ctx)) -> dict:
    return await ctx.routines.test(routine_id)


@router.get("/routines/{routine_id}/runs", response_model=list[dict[str, Any]], summary="Cronologia delle esecuzioni")
async def routine_runs(routine_id: str, limit: int = Query(50, ge=1, le=500),
                       _: Principal = Depends(require(P.routines_read)), ctx: AppContext = Depends(get_ctx)) -> list:
    return await ctx.routines.runs(routine_id, limit)
