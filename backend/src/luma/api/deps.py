"""Dipendenze FastAPI: contesto, chi fa la richiesta, permessi, CSRF, cookie."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import Header, Request, Response

from luma.agent.tools import PRINCIPAL_SCOPE
from luma.auth import tokens
from luma.core.permissions import P, Principal
from luma.errors import LumaError

if TYPE_CHECKING:
    from luma.auth.service import IssuedTokens
    from luma.context import AppContext

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

ACCESS_COOKIE = "luma_access"
REFRESH_COOKIE = "luma_refresh"
CSRF_COOKIE = "luma_csrf"
CSRF_HEADER = "X-CSRF-Token"
LISTENER_HEADER = "X-Luma-Listener"


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def client_ip(request: Request) -> str:
    """Caddy mette l'indirizzo vero in X-Real-IP (dietro il tunnel è quello di Cloudflare)."""
    real = request.headers.get("x-real-ip")
    if real:
        return real.strip()[:64]
    return request.client.host if request.client else "unknown"


def is_kiosk_request(request: Request) -> bool:
    ctx: AppContext = request.app.state.ctx
    return ctx.settings.trust_listener_header and request.headers.get(LISTENER_HEADER, "").lower() == "kiosk"


async def resolve_principal(request: Request, *, check_csrf: bool = True) -> Principal | None:
    ctx: AppContext = request.app.state.ctx
    if internal := request.scope.get(PRINCIPAL_SCOPE):  # chiamata di Luma Agent, dentro il processo
        return internal
    if is_kiosk_request(request):
        return ctx.auth.kiosk_principal(setup_mode=not ctx.setup.completed)
    auth = request.headers.get("authorization", "")
    if auth:
        scheme, _, token = auth.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise LumaError("token_invalid")
        token = token.strip()
        if token.startswith(tokens.API_KEY_PREFIX):
            return await ctx.auth.principal_from_api_key(token)
        return await ctx.auth.principal_from_access(token)
    cookie = request.cookies.get(ACCESS_COOKIE)
    if cookie:
        principal = await ctx.auth.principal_from_access(cookie, via_cookie=True)
        if check_csrf and request.method not in SAFE_METHODS:
            ctx.auth.check_csrf(
                principal.session_id, request.headers.get(CSRF_HEADER), request.cookies.get(CSRF_COOKIE)
            )
        return principal
    return None


async def current_principal(request: Request) -> Principal:
    principal = await resolve_principal(request)
    if principal is None:
        raise LumaError("auth_required")
    request.state.principal = principal
    return principal


async def optional_principal(request: Request) -> Principal | None:
    principal = await resolve_principal(request)
    request.state.principal = principal
    return principal


def require(*perms: P) -> Callable[..., Coroutine[Any, Any, Principal]]:
    async def _dep(request: Request) -> Principal:
        principal = await current_principal(request)
        for perm in perms:
            principal.require(perm)
        return principal

    _dep.__name__ = "require_" + "_".join(p.name for p in perms)
    return _dep


async def require_node(node_id: str, request: Request) -> str:
    """Il nodo stesso, riconosciuto dal token ricevuto all'abbinamento."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not get_ctx(request).nodes.check_api_token(node_id, token.strip()):
        raise LumaError("token_invalid")
    return node_id


IdempotencyKey = Annotated[
    str | None,
    Header(
        alias="Idempotency-Key",
        max_length=128,
        description="Chiave scelta dal client: lo stesso comando ripetuto non viene eseguito due volte",
    ),
]


# --- cookie ----------------------------------------------------------------


def cookies_secure(request: Request) -> bool:
    ctx: AppContext = request.app.state.ctx
    mode = str(ctx.settings.cookie_secure).lower()
    if mode in ("true", "1", "yes"):
        return True
    if mode in ("false", "0", "no"):
        return False
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    return proto.split(",")[0].strip().lower() == "https"


def set_auth_cookies(request: Request, response: Response, issued: IssuedTokens) -> str:
    ctx: AppContext = request.app.state.ctx
    secure = cookies_secure(request)
    csrf = ctx.auth.csrf_token(issued.session.id)
    response.set_cookie(
        ACCESS_COOKIE,
        issued.access_token,
        max_age=ctx.settings.access_ttl_s,
        path="/api",
        httponly=True,
        secure=secure,
        samesite="strict",
    )
    response.set_cookie(
        REFRESH_COOKIE,
        issued.refresh_token,
        max_age=ctx.settings.refresh_ttl_days * 86400,
        path="/api/v1/auth",
        httponly=True,
        secure=secure,
        samesite="strict",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf,
        max_age=ctx.settings.refresh_ttl_days * 86400,
        path="/",
        httponly=False,
        secure=secure,
        samesite="strict",
    )
    return csrf


def clear_auth_cookies(request: Request, response: Response) -> None:
    secure = cookies_secure(request)
    response.delete_cookie(ACCESS_COOKIE, path="/api", secure=secure, httponly=True, samesite="strict")
    response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth", secure=secure, httponly=True, samesite="strict")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=secure, samesite="strict")
