"""Calendario dell'hub: eventi locali e dei calendari collegati (Google, Microsoft, iCal)."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from pydantic import AwareDatetime, BaseModel, Field

from luma.api.common import ERROR_RESPONSES
from luma.api.deps import get_ctx, require
from luma.context import AppContext
from luma.core.permissions import P, Principal

router = APIRouter(prefix="/calendar", tags=["calendario"], responses=ERROR_RESPONSES)


class CalendarOut(BaseModel):
    id: str = Field(description="`local` per il calendario dell'hub, altrimenti l'id del connettore")
    type: str = Field(description="local, google_calendar, microsoft_calendar o calendar (iCal)")
    name: str
    writable: bool
    connected: bool


class CalendarEventOut(BaseModel):
    id: str
    calendar: str
    title: str
    start: datetime
    end: datetime = Field(description="Esclusa. Per un evento di tutto il giorno è la mezzanotte del giorno dopo")
    all_day: bool = False
    location: str | None = None
    notes: str | None = None
    editable: bool


class CalendarEvents(BaseModel):
    calendars: list[CalendarOut]
    items: list[CalendarEventOut]


class CalendarEventIn(BaseModel):
    calendar: str = Field("local", max_length=64, description="Dove creare l'evento")
    title: str = Field(min_length=1, max_length=200)
    start: AwareDatetime
    end: AwareDatetime
    all_day: bool = False
    location: str | None = Field(None, max_length=200)
    notes: str | None = Field(None, max_length=2000)


class CalendarEventPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    start: AwareDatetime | None = None
    end: AwareDatetime | None = None
    all_day: bool | None = None
    location: str | None = Field(None, max_length=200)
    notes: str | None = Field(None, max_length=2000)


@router.get("/events", response_model=CalendarEvents, summary="Calendari ed eventi")
async def events(
    start: AwareDatetime | None = Query(None, description="Solo gli eventi che finiscono dopo"),
    end: AwareDatetime | None = Query(None, description="Solo gli eventi che iniziano prima"),
    _: Principal = Depends(require(P.calendar_read)),
    ctx: AppContext = Depends(get_ctx),
) -> dict[str, Any]:
    """Gli eventi da 35 giorni fa a 120 giorni da oggi, di tutti i calendari, in ordine di inizio."""
    return {"calendars": ctx.calendar.calendars(), "items": ctx.calendar.events(start, end)}


@router.post("/events", response_model=CalendarEventOut, status_code=201, summary="Crea un evento")
async def create_event(
    body: CalendarEventIn,
    principal: Principal = Depends(require(P.calendar_write)),
    ctx: AppContext = Depends(get_ctx),
) -> dict[str, Any]:
    fields = body.model_dump(exclude={"calendar"})
    return await ctx.calendar.create(body.calendar, fields, principal.user_id)


@router.patch("/{calendar_id}/events/{event_id}", response_model=CalendarEventOut, summary="Modifica un evento")
async def update_event(
    calendar_id: str,
    event_id: str,
    body: CalendarEventPatch,
    _: Principal = Depends(require(P.calendar_write)),
    ctx: AppContext = Depends(get_ctx),
) -> dict[str, Any]:
    fields = body.model_dump(exclude_unset=True)
    if fields.get("title") is None:
        fields.pop("title", None)
    for key in ("start", "end", "all_day"):
        if key in fields and fields[key] is None:
            del fields[key]
    return await ctx.calendar.update(calendar_id, event_id, fields)


@router.delete("/{calendar_id}/events/{event_id}", status_code=204, summary="Elimina un evento")
async def delete_event(
    calendar_id: str,
    event_id: str,
    _: Principal = Depends(require(P.calendar_write)),
    ctx: AppContext = Depends(get_ctx),
) -> Response:
    await ctx.calendar.delete(calendar_id, event_id)
    return Response(status_code=204)
