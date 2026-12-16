from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from luma.api.common import ERROR_RESPONSES, Page, page_result, page_window, paginate
from luma.api.deps import get_ctx, require
from luma.context import AppContext
from luma.core.permissions import P, Principal

router = APIRouter(tags=["dati personali"], responses=ERROR_RESPONSES)


class ListOut(BaseModel):
    id: str
    name: str
    kind: Literal["todo", "shopping"]
    position: int
    items: int
    open_items: int
    created_at: datetime


class ListIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    kind: Literal["todo", "shopping"] = "todo"
    position: int | None = None


class ListPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=64)
    kind: Literal["todo", "shopping"] | None = None
    position: int | None = None


class ItemOut(BaseModel):
    id: str
    list_id: str
    text: str
    done: bool
    position: int
    created_at: datetime
    updated_at: datetime


class ItemIn(BaseModel):
    text: str = Field(min_length=1, max_length=256)
    position: int | None = None


class ItemPatch(BaseModel):
    text: str | None = Field(None, min_length=1, max_length=256)
    done: bool | None = None
    position: int | None = None


class AlarmOut(BaseModel):
    id: str
    label: str
    time: str = Field(description="HH:MM, ora locale dell'hub")
    days: list[int] = Field(description="0 = lunedì ... 6 = domenica. Vuoto = una volta sola")
    enabled: bool
    next_at: datetime | None
    created_at: datetime


class AlarmIn(BaseModel):
    label: str = Field("", max_length=64)
    time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    days: list[int] = Field(default_factory=list)
    enabled: bool = True


class AlarmPatch(BaseModel):
    label: str | None = Field(None, max_length=64)
    time: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    days: list[int] | None = None
    enabled: bool | None = None


class SnoozeIn(BaseModel):
    minutes: int = Field(9, ge=1, le=60)


class SnoozeOut(BaseModel):
    until: datetime


class RingingOut(BaseModel):
    ringing: dict | None


class ReminderOut(BaseModel):
    id: str
    text: str
    due_at: datetime | None
    done: bool
    notified_at: datetime | None
    created_at: datetime


class ReminderIn(BaseModel):
    text: str = Field(min_length=1, max_length=256)
    due_at: datetime | None = None


class ReminderPatch(BaseModel):
    text: str | None = Field(None, min_length=1, max_length=256)
    due_at: datetime | None = None
    done: bool | None = None


# --- liste -----------------------------------------------------------------


@router.get("/lists", response_model=Page[ListOut], summary="Liste")
async def lists(
    limit: int = Query(100, ge=1, le=500),
    cursor: str | None = None,
    _: Principal = Depends(require(P.lists_read)),
    ctx: AppContext = Depends(get_ctx),
):
    return paginate(await ctx.lists.lists(), limit, cursor)


@router.post("/lists", response_model=ListOut, status_code=201, summary="Crea una lista")
async def create_list(
    body: ListIn, principal: Principal = Depends(require(P.lists_write)), ctx: AppContext = Depends(get_ctx)
) -> dict:
    out = await ctx.lists.create_list(body.name, body.kind, body.position)
    await ctx.audit.record(principal, "list.create", out["id"])
    return out


@router.patch("/lists/{list_id}", response_model=ListOut, summary="Modifica una lista")
async def patch_list(
    list_id: str, body: ListPatch, _: Principal = Depends(require(P.lists_write)), ctx: AppContext = Depends(get_ctx)
) -> dict:
    return await ctx.lists.update_list(list_id, body.model_dump(exclude_unset=True))


@router.delete("/lists/{list_id}", status_code=204, summary="Elimina una lista")
async def delete_list(
    list_id: str, principal: Principal = Depends(require(P.lists_write)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.lists.delete_list(list_id)
    await ctx.audit.record(principal, "list.delete", list_id)
    return Response(status_code=204)


@router.get("/lists/{list_id}/items", response_model=Page[ItemOut], summary="Elementi di una lista")
async def items(
    list_id: str,
    limit: int = Query(500, ge=1, le=500),
    cursor: str | None = None,
    _: Principal = Depends(require(P.lists_read)),
    ctx: AppContext = Depends(get_ctx),
):
    return paginate(await ctx.lists.items(list_id), limit, cursor)


@router.post("/lists/{list_id}/items", response_model=ItemOut, status_code=201, summary="Aggiunge un elemento")
async def add_item(
    list_id: str, body: ItemIn, _: Principal = Depends(require(P.lists_write)), ctx: AppContext = Depends(get_ctx)
) -> dict:
    return await ctx.lists.add_item(list_id, body.text, body.position)


@router.patch("/lists/{list_id}/items/{item_id}", response_model=ItemOut, summary="Modifica o spunta un elemento")
async def patch_item(
    list_id: str,
    item_id: str,
    body: ItemPatch,
    _: Principal = Depends(require(P.lists_write)),
    ctx: AppContext = Depends(get_ctx),
) -> dict:
    return await ctx.lists.update_item(list_id, item_id, body.model_dump(exclude_unset=True))


@router.delete("/lists/{list_id}/items/{item_id}", status_code=204, summary="Elimina un elemento")
async def delete_item(
    list_id: str, item_id: str, _: Principal = Depends(require(P.lists_write)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.lists.delete_item(list_id, item_id)
    return Response(status_code=204)


# --- sveglie ---------------------------------------------------------------


@router.get("/alarms", response_model=Page[AlarmOut], summary="Sveglie")
async def alarms(
    limit: int = Query(100, ge=1, le=500),
    cursor: str | None = None,
    _: Principal = Depends(require(P.alarms_read)),
    ctx: AppContext = Depends(get_ctx),
):
    return paginate(await ctx.alarms.list(), limit, cursor)


@router.post("/alarms", response_model=AlarmOut, status_code=201, summary="Crea una sveglia")
async def create_alarm(
    body: AlarmIn, principal: Principal = Depends(require(P.alarms_write)), ctx: AppContext = Depends(get_ctx)
) -> dict:
    out = await ctx.alarms.create(body.label, body.time, body.days, body.enabled, principal.user_id)
    await ctx.audit.record(principal, "alarm.create", out["id"], {"time": body.time})
    return out


@router.get("/alarms/ringing", response_model=RingingOut, summary="Sveglia che sta suonando")
async def ringing(_: Principal = Depends(require(P.alarms_read)), ctx: AppContext = Depends(get_ctx)) -> RingingOut:
    return RingingOut(ringing=ctx.alarms.ringing)


@router.post("/alarms/ringing/dismiss", status_code=204, summary="Spegne la sveglia che suona")
async def dismiss(_: Principal = Depends(require(P.alarms_ack)), ctx: AppContext = Depends(get_ctx)) -> Response:
    await ctx.alarms.dismiss()
    return Response(status_code=204)


@router.post("/alarms/ringing/snooze", response_model=SnoozeOut, summary="Rimanda la sveglia che suona")
async def snooze(
    body: SnoozeIn, _: Principal = Depends(require(P.alarms_ack)), ctx: AppContext = Depends(get_ctx)
) -> SnoozeOut:
    return SnoozeOut(until=await ctx.alarms.snooze(body.minutes))


@router.get("/alarms/{alarm_id}", response_model=AlarmOut, summary="Una sveglia")
async def get_alarm(
    alarm_id: str, _: Principal = Depends(require(P.alarms_read)), ctx: AppContext = Depends(get_ctx)
) -> dict:
    return await ctx.alarms.get(alarm_id)


@router.patch("/alarms/{alarm_id}", response_model=AlarmOut, summary="Modifica una sveglia")
async def patch_alarm(
    alarm_id: str,
    body: AlarmPatch,
    principal: Principal = Depends(require(P.alarms_write)),
    ctx: AppContext = Depends(get_ctx),
) -> dict:
    out = await ctx.alarms.update(alarm_id, body.model_dump(exclude_unset=True))
    await ctx.audit.record(principal, "alarm.update", alarm_id)
    return out


@router.delete("/alarms/{alarm_id}", status_code=204, summary="Elimina una sveglia")
async def delete_alarm(
    alarm_id: str, principal: Principal = Depends(require(P.alarms_write)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.alarms.delete(alarm_id)
    await ctx.audit.record(principal, "alarm.delete", alarm_id)
    return Response(status_code=204)


@router.post("/alarms/{alarm_id}/test", status_code=204, summary="Fa suonare subito la sveglia, per provarla")
async def test_alarm(
    alarm_id: str, _: Principal = Depends(require(P.alarms_write)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.alarms.ring_now(alarm_id)
    return Response(status_code=204)


# --- promemoria ------------------------------------------------------------


@router.get("/reminders", response_model=Page[ReminderOut], summary="Promemoria")
async def reminders(
    include_done: bool = False,
    limit: int = Query(100, ge=1, le=500),
    cursor: str | None = None,
    _: Principal = Depends(require(P.reminders_read)),
    ctx: AppContext = Depends(get_ctx),
):
    return paginate(await ctx.alarms.reminders(include_done), limit, cursor)


@router.post("/reminders", response_model=ReminderOut, status_code=201, summary="Crea un promemoria")
async def create_reminder(
    body: ReminderIn, principal: Principal = Depends(require(P.reminders_write)), ctx: AppContext = Depends(get_ctx)
) -> dict:
    return await ctx.alarms.create_reminder(body.text, body.due_at, principal.user_id)


@router.patch("/reminders/{reminder_id}", response_model=ReminderOut, summary="Modifica un promemoria")
async def patch_reminder(
    reminder_id: str,
    body: ReminderPatch,
    _: Principal = Depends(require(P.reminders_write)),
    ctx: AppContext = Depends(get_ctx),
) -> dict:
    return await ctx.alarms.update_reminder(reminder_id, body.model_dump(exclude_unset=True))


@router.delete("/reminders/{reminder_id}", status_code=204, summary="Elimina un promemoria")
async def delete_reminder(
    reminder_id: str, _: Principal = Depends(require(P.reminders_write)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.alarms.delete_reminder(reminder_id)
    return Response(status_code=204)


# --- pacchi ----------------------------------------------------------------

ParcelStatus = Literal["in_transito", "in_consegna", "consegnato", "problema"]
DATE = r"^\d{4}-\d{2}-\d{2}$"


class ParcelOut(BaseModel):
    id: str
    code: str
    label: str
    carrier: str
    status: ParcelStatus
    eta: str | None = Field(description="Giorno previsto, AAAA-MM-GG")
    updated_at: datetime


class ParcelIn(BaseModel):
    code: str = Field(min_length=3, max_length=64, description="Codice di tracciamento")
    label: str = Field("", max_length=64)
    carrier: str = Field("", max_length=64)
    status: ParcelStatus = "in_transito"
    eta: str | None = Field(None, pattern=DATE)


class ParcelPatch(BaseModel):
    label: str | None = Field(None, max_length=64)
    carrier: str | None = Field(None, max_length=64)
    status: ParcelStatus | None = None
    eta: str | None = Field(None, pattern=DATE)


@router.get("/parcels", response_model=Page[ParcelOut], summary="Pacchi")
async def parcels(
    limit: int = Query(100, ge=1, le=500),
    cursor: str | None = None,
    _: Principal = Depends(require(P.lists_read)),
    ctx: AppContext = Depends(get_ctx),
):
    return paginate(await ctx.parcels.list(), limit, cursor)


@router.post("/parcels", response_model=ParcelOut, status_code=201, summary="Aggiunge un pacco")
async def create_parcel(
    body: ParcelIn, _: Principal = Depends(require(P.lists_write)), ctx: AppContext = Depends(get_ctx)
) -> dict:
    return await ctx.parcels.create(body.model_dump())


@router.patch("/parcels/{parcel_id}", response_model=ParcelOut, summary="Modifica un pacco")
async def patch_parcel(
    parcel_id: str,
    body: ParcelPatch,
    _: Principal = Depends(require(P.lists_write)),
    ctx: AppContext = Depends(get_ctx),
) -> dict:
    fields = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None or k == "eta"}
    return await ctx.parcels.update(parcel_id, fields)


@router.delete("/parcels/{parcel_id}", status_code=204, summary="Elimina un pacco")
async def delete_parcel(
    parcel_id: str, _: Principal = Depends(require(P.lists_write)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.parcels.delete(parcel_id)
    return Response(status_code=204)


# --- notifiche -------------------------------------------------------------


class NotificationOut(BaseModel):
    id: int
    ts: datetime
    title: str
    text: str
    level: Literal["info", "warning"]
    source: str
    read: bool


@router.get("/notifications", response_model=Page[NotificationOut], summary="Notifiche, dalla più recente")
async def notifications(
    limit: int = Query(50, ge=1, le=500),
    cursor: str | None = None,
    _: Principal = Depends(require(P.notifications)),
    ctx: AppContext = Depends(get_ctx),
):
    offset, limit = page_window(limit, cursor)
    return page_result(await ctx.notifications.list(offset=offset, limit=limit + 1), offset, limit)


@router.post("/notifications/read", status_code=204, summary="Segna lette tutte le notifiche")
async def read_notifications(
    _: Principal = Depends(require(P.notifications)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.notifications.mark_all_read()
    return Response(status_code=204)


@router.delete("/notifications", status_code=204, summary="Cancella tutte le notifiche")
async def clear_notifications(
    _: Principal = Depends(require(P.notifications)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.notifications.clear()
    return Response(status_code=204)
