import time
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from luma.api.common import ERROR_RESPONSES
from luma.api.deps import get_ctx, require
from luma.context import AppContext
from luma.core.permissions import P, Principal
from luma.errors import LumaError

router = APIRouter(prefix="/history", tags=["storico"], responses=ERROR_RESPONSES)


class Point(BaseModel):
    ts: datetime
    value: float
    min: float | None = None
    max: float | None = None
    count: int | None = None


class SeriesOut(BaseModel):
    device_id: str
    metric: str
    resolution: Literal["raw", "15m", "1h", "1d"]
    from_: datetime = Field(alias="from")
    to: datetime
    points: list[Point]

    model_config = {"populate_by_name": True}


class SeriesInfo(BaseModel):
    device_id: str
    metric: str
    first_day: datetime
    last_day: datetime
    count: int


@router.get("/series", response_model=list[SeriesInfo], summary="Serie disponibili")
async def series(
    principal: Principal = Depends(require(P.history_read)), ctx: AppContext = Depends(get_ctx)
) -> list[dict]:
    return [s for s in await ctx.history.series() if principal.can_see_device(s["device_id"])]


@router.get(
    "",
    response_model=SeriesOut,
    response_model_by_alias=True,
    summary="Valori di una serie con aggregazione (raw, 15m, 1h, 1d o auto)",
)
async def query(
    device_id: str,
    metric: str,
    from_: datetime | None = Query(None, alias="from", description="Inizio, ISO 8601. Predefinito: 24 ore fa"),
    to: datetime | None = Query(None, description="Fine, ISO 8601. Predefinito: adesso"),
    resolution: Literal["auto", "raw", "15m", "1h", "1d"] = "auto",
    limit: int = Query(10000, ge=1, le=50000),
    principal: Principal = Depends(require(P.history_read)),
    ctx: AppContext = Depends(get_ctx),
) -> dict:
    if not principal.can_see_device(device_id):
        raise LumaError("history_series_not_found")
    end = to.timestamp() if to else time.time()
    start = from_.timestamp() if from_ else end - 86400
    if node := ctx.nodes.find(device_id):
        # gli id si riusano: le letture di un nodo tolto non sono di quello nuovo.
        # Un'ora di margine per quelle prese poco prima dell'abbinamento.
        start = min(max(start, node.created_at.timestamp() - 3600), end - 1)
    out = await ctx.history.query(device_id, metric, start, end, resolution, limit)
    out["from_"] = out.pop("from")
    return out
