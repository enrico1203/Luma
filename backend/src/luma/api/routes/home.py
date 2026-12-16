from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from luma.api.common import ERROR_RESPONSES, Page, paginate
from luma.api.deps import get_ctx, require
from luma.context import AppContext
from luma.core.permissions import P, Principal

router = APIRouter(tags=["casa"], responses=ERROR_RESPONSES)


class RoomOut(BaseModel):
    id: str
    name: str
    icon: str | None
    position: int


class RoomIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    id: str | None = Field(None, max_length=64, description="Facoltativo: si ricava dal nome")
    icon: str | None = Field(None, max_length=32)
    position: int | None = None


class RoomPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=64)
    icon: str | None = Field(None, max_length=32)
    position: int | None = None


class LayoutOut(BaseModel):
    id: str
    name: str
    data: dict[str, Any]
    version: int
    updated_at: datetime


class LayoutIn(BaseModel):
    name: str | None = Field(None, max_length=64)
    data: dict[str, Any] = Field(description="Pagine e schede del display: struttura decisa dal frontend")
    version: int | None = Field(None, description="Versione letta: se è cambiata nel frattempo, 409")


@router.get("/rooms", response_model=Page[RoomOut], summary="Stanze")
async def list_rooms(limit: int = Query(200, ge=1, le=500), cursor: str | None = None,
                     _: Principal = Depends(require(P.rooms_read)), ctx: AppContext = Depends(get_ctx)):
    return paginate(await ctx.rooms.list(), limit, cursor)


@router.post("/rooms", response_model=RoomOut, status_code=201, summary="Crea una stanza")
async def create_room(body: RoomIn, principal: Principal = Depends(require(P.rooms_manage)),
                      ctx: AppContext = Depends(get_ctx)) -> dict:
    room = await ctx.rooms.create(body.name, body.id, body.icon, body.position)
    await ctx.audit.record(principal, "room.create", room["id"])
    return room


@router.get("/rooms/{room_id}", response_model=RoomOut, summary="Una stanza")
async def get_room(room_id: str, _: Principal = Depends(require(P.rooms_read)), ctx: AppContext = Depends(get_ctx)) -> dict:
    return await ctx.rooms.get(room_id)


@router.patch("/rooms/{room_id}", response_model=RoomOut, summary="Modifica una stanza")
async def patch_room(room_id: str, body: RoomPatch, principal: Principal = Depends(require(P.rooms_manage)),
                     ctx: AppContext = Depends(get_ctx)) -> dict:
    room = await ctx.rooms.update(room_id, body.model_dump(exclude_unset=True))
    await ctx.audit.record(principal, "room.update", room_id)
    return room


@router.delete("/rooms/{room_id}", status_code=204, summary="Elimina una stanza (i dispositivi restano)")
async def delete_room(room_id: str, principal: Principal = Depends(require(P.rooms_manage)),
                      ctx: AppContext = Depends(get_ctx)) -> Response:
    await ctx.rooms.delete(room_id)
    await ctx.audit.record(principal, "room.delete", room_id)
    return Response(status_code=204)


@router.get("/layouts", response_model=Page[LayoutOut], summary="Disposizioni delle schede del display")
async def list_layouts(limit: int = Query(100, ge=1, le=500), cursor: str | None = None,
                       _: Principal = Depends(require(P.layouts_read)), ctx: AppContext = Depends(get_ctx)):
    return paginate(await ctx.layouts.list(), limit, cursor)


@router.get("/layouts/{layout_id}", response_model=LayoutOut, summary="Una disposizione")
async def get_layout(layout_id: str, _: Principal = Depends(require(P.layouts_read)),
                     ctx: AppContext = Depends(get_ctx)) -> dict:
    return await ctx.layouts.get(layout_id)


@router.put("/layouts/{layout_id}", response_model=LayoutOut, summary="Salva una disposizione")
async def put_layout(layout_id: str, body: LayoutIn, principal: Principal = Depends(require(P.layouts_write)),
                     ctx: AppContext = Depends(get_ctx)) -> dict:
    out = await ctx.layouts.put(layout_id, body.name, body.data, body.version)
    await ctx.audit.record(principal, "layout.save", layout_id, {"version": out["version"]})
    return out


@router.delete("/layouts/{layout_id}", status_code=204, summary="Elimina una disposizione")
async def delete_layout(layout_id: str, principal: Principal = Depends(require(P.layouts_write)),
                        ctx: AppContext = Depends(get_ctx)) -> Response:
    await ctx.layouts.delete(layout_id)
    await ctx.audit.record(principal, "layout.delete", layout_id)
    return Response(status_code=204)
