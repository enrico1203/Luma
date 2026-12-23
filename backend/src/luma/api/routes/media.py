"""Musica: comandi al lettore, coda, dispositivi e ricerca. Il brano corrente è nello stato, sotto `media`."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field, RootModel

from luma.api.common import ERROR_RESPONSES
from luma.api.deps import get_ctx, require
from luma.context import AppContext
from luma.core.permissions import P, Principal

router = APIRouter(prefix="/media", tags=["Musica"], responses=ERROR_RESPONSES)

CONNECTOR = "spotify"


class Play(BaseModel):
    action: Literal["play"]
    uri: str | None = Field(
        None, max_length=200, description="Brano, album o playlist da GET /media/search. Vuoto = riprende"
    )
    output_id: str | None = Field(
        None, max_length=100, description="Dove ascoltare, da GET /media/outputs. Vuoto = quello attivo"
    )
    volume: int | None = Field(None, ge=0, le=100, description="Volume di partenza, impostato prima del suono")


class Step(BaseModel):
    action: Literal["pause", "next", "previous"]


class Seek(BaseModel):
    action: Literal["seek"]
    position_ms: int = Field(ge=0)


class Volume(BaseModel):
    action: Literal["volume"]
    volume: int = Field(ge=0, le=100)


class Shuffle(BaseModel):
    action: Literal["shuffle"]
    shuffle: bool


class Repeat(BaseModel):
    action: Literal["repeat"]
    repeat: Literal["off", "context", "track"] = Field(description="context = tutta la playlist o l'album")


class Like(BaseModel):
    action: Literal["like"]
    liked: bool


class Transfer(BaseModel):
    action: Literal["transfer"]
    output_id: str = Field(min_length=1, max_length=100, description="Da GET /media/outputs")


class MediaCommand(RootModel):
    root: Play | Step | Seek | Volume | Shuffle | Repeat | Like | Transfer = Field(discriminator="action")


class TrackOut(BaseModel):
    title: str
    artist: str
    album: str | None
    art_url: str | None


class FoundOut(TrackOut):
    kind: Literal["track", "album", "playlist"]
    uri: str


class OutputOut(BaseModel):
    id: str
    name: str
    active: bool


@router.post("/command", status_code=204, summary="Musica: riproduci, pausa, brano successivo, volume, dispositivo")
async def command(
    body: MediaCommand, _: Principal = Depends(require(P.media)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.connectors.run_action(CONNECTOR, "command", body.model_dump())
    await ctx.connectors.wake(CONNECTOR)
    return Response(status_code=204)


async def _items(ctx: AppContext, action: str, **params: Any) -> list[dict[str, Any]]:
    return (await ctx.connectors.run_action(CONNECTOR, action, params))["items"]


@router.get("/queue", response_model=list[TrackOut], summary="Prossimi brani in coda")
async def queue(_: Principal = Depends(require(P.media)), ctx: AppContext = Depends(get_ctx)) -> list[dict[str, Any]]:
    return await _items(ctx, "queue")


@router.get("/outputs", response_model=list[OutputOut], summary="Dispositivi su cui si può ascoltare la musica")
async def outputs(_: Principal = Depends(require(P.media)), ctx: AppContext = Depends(get_ctx)) -> list[dict[str, Any]]:
    return await _items(ctx, "outputs")


@router.get("/search", response_model=list[FoundOut], summary="Cerca brani, album e playlist")
async def search(
    q: str = Query(min_length=1, max_length=100),
    _: Principal = Depends(require(P.media)),
    ctx: AppContext = Depends(get_ctx),
) -> list[dict[str, Any]]:
    return await _items(ctx, "search", q=q)
