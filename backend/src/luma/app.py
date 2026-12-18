"""Applicazione FastAPI: rotte /api/v1, errori con codici stabili, ciclo di vita dei servizi."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from luma import __version__
from luma.api.routes import (
    agent,
    auth,
    automation,
    calendar,
    camera,
    devices,
    health,
    history,
    home,
    media,
    nodes,
    personal,
    setup,
    system,
    users,
    ws,
)
from luma.api.routes import settings as settings_routes
from luma.config import Settings
from luma.context import AppContext
from luma.errors import LumaError, error_body
from luma.logging import configure_logging

log = structlog.get_logger(__name__)

API_PREFIX = "/api/v1"

DESCRIPTION = """API pubblica dell'hub LUMA, usata da display, console web e app iPhone.

Accesso: `Authorization: Bearer <token>` (app e script, anche con chiavi API `lk_...`)
oppure cookie `luma_access` con `X-CSRF-Token` nelle richieste che modificano (browser).
Errori: `{"error":{"code","message","details"}}` con codici stabili.
Aggiornamenti in tempo reale: WebSocket `/api/v1/ws` (vedi contracts/api.md).
"""

TAGS = [
    {"name": "accesso", "description": "Accesso, rinnovo, abbinamento iPhone, PIN del display"},
    {"name": "persone", "description": "Account, ruoli, sessioni, chiavi API"},
    {"name": "casa", "description": "Stanze, dispositivi, comandi, disposizione del display"},
    {"name": "telecamera", "description": "Fotogrammi, video in diretta, clip"},
    {"name": "nodi", "description": "Abbinamento, configurazione a revisioni, comandi, e-ink"},
    {"name": "storico", "description": "Serie storiche dei sensori"},
    {"name": "dati personali", "description": "Liste, sveglie, promemoria, pacchi, notifiche"},
    {"name": "Luma Agent", "description": "Assistente AI: configurazione e conversazioni"},
    {"name": "routine e connettori", "description": "Routine SE/ALLORA e servizi collegati"},
    {"name": "impostazioni", "description": "Impostazioni dell'hub"},
    {"name": "prima accensione", "description": "Configurazione iniziale"},
    {"name": "sistema", "description": "Rete, display, servizi, aggiornamenti, tunnel, backup, registro"},
]


def _json_error(status: int, body: dict[str, Any], headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content=body, headers=headers)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(LumaError)
    async def _luma(_: Request, exc: LumaError) -> JSONResponse:
        return _json_error(exc.status, exc.to_body(), exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"loc": [str(p) for p in e.get("loc", ())], "message": e.get("msg", ""), "type": e.get("type", "")}
            for e in exc.errors()[:50]
        ]
        return _json_error(422, error_body("validation_error", details={"errors": errors}))

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {
            404: "not_found",
            405: "method_not_allowed",
            413: "payload_too_large",
            401: "auth_required",
            403: "forbidden",
        }.get(exc.status_code, "bad_request")
        return _json_error(exc.status_code, error_body(code), getattr(exc, "headers", None))

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error", path=request.url.path)
        return _json_error(500, error_body("internal_error"))


def create_app(settings: Settings | None = None, *, configure_logs: bool = True) -> FastAPI:
    settings = settings or Settings()
    if configure_logs:
        configure_logging(settings.log_level, settings.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        ctx = await AppContext.build(settings)
        app.state.ctx = ctx
        await ctx.start()
        await ctx.agent.start(app)
        try:
            yield
        finally:
            await ctx.stop()

    app = FastAPI(
        title="LUMA API",
        version=__version__,
        description=DESCRIPTION,
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
        lifespan=lifespan,
        openapi_tags=TAGS,
    )
    app.state.settings = settings
    install_error_handlers(app)
    if settings.allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.allowed_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "X-CSRF-Token",
                "Idempotency-Key",
                "X-Luma-Backup-Passphrase",
            ],
            max_age=600,
        )
    for module in (
        health,
        auth,
        users,
        devices,
        camera,
        home,
        media,
        nodes,
        history,
        personal,
        calendar,
        automation,
        agent,
        settings_routes,
        setup,
        system,
    ):
        app.include_router(module.router, prefix=API_PREFIX)
    app.include_router(ws.router, prefix=API_PREFIX)

    def custom_openapi() -> dict[str, Any]:
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title, version=app.version, description=app.description, routes=app.routes, tags=TAGS
        )
        comps = schema.setdefault("components", {})
        comps["securitySchemes"] = {
            "bearer": {"type": "http", "scheme": "bearer", "description": "Token di accesso JWT o chiave API lk_..."},
            "cookie": {
                "type": "apiKey",
                "in": "cookie",
                "name": "luma_access",
                "description": "Browser: con X-CSRF-Token nelle richieste che modificano",
            },
        }
        schema["security"] = [{"bearer": []}, {"cookie": []}]
        schema["info"]["x-websocket"] = f"{API_PREFIX}/ws"
        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi  # type: ignore[method-assign]
    return app
