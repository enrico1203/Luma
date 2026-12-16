from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text

from luma import __version__
from luma.api.deps import get_ctx
from luma.context import AppContext

router = APIRouter(tags=["sistema"])


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    database: bool
    mqtt: bool
    setup_completed: bool


@router.get("/health", response_model=HealthOut, summary="Controllo di salute (senza accesso)")
async def health(ctx: AppContext = Depends(get_ctx)) -> HealthOut:
    db_ok = True
    try:
        async with ctx.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    return HealthOut(
        status="ok" if db_ok else "degraded",
        version=__version__,
        database=db_ok,
        mqtt=ctx.mqtt.connected,
        setup_completed=ctx.setup.completed,
    )
