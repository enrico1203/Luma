from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field

from luma.api.common import ERROR_RESPONSES
from luma.api.deps import (
    CSRF_COOKIE,
    CSRF_HEADER,
    REFRESH_COOKIE,
    clear_auth_cookies,
    client_ip,
    current_principal,
    get_ctx,
    require,
    set_auth_cookies,
)
from luma.auth import tokens
from luma.auth.service import IssuedTokens
from luma.context import AppContext
from luma.core.permissions import P, Principal, Role
from luma.errors import LumaError

router = APIRouter(prefix="/auth", tags=["accesso"], responses=ERROR_RESPONSES)


class UserOut(BaseModel):
    id: str
    username: str
    display_name: str
    role: Literal["admin", "member", "guest", "display"]
    active: bool
    allowed_device_ids: list[str] = []
    created_at: datetime


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)
    use_cookies: bool = Field(False, description="Browser: i token arrivano come cookie HttpOnly e non nel corpo")
    device_name: str = Field("", max_length=128, description="Nome del dispositivo, mostrato tra le sessioni")


class TokenOut(BaseModel):
    user: UserOut
    session_id: str
    token_type: Literal["bearer"] = "bearer"
    access_token: str | None = Field(None, description="Assente con use_cookies")
    refresh_token: str | None = Field(None, description="Assente con use_cookies")
    expires_in: int = Field(description="Secondi di validità del token di accesso")
    refresh_expires_at: datetime
    csrf_token: str | None = Field(None, description="Solo con i cookie: da rimandare in X-CSRF-Token")


class RefreshIn(BaseModel):
    refresh_token: str | None = Field(None, description="Assente se si usa il cookie luma_refresh")


class MeOut(BaseModel):
    user: UserOut | None
    role: Literal["admin", "member", "guest", "display"]
    kind: Literal["browser", "app", "api_key", "kiosk"]
    permissions: list[str]
    session_id: str | None = None
    unlocked: bool = False
    unlock_remaining_s: int = 0
    setup_completed: bool


class PinIn(BaseModel):
    pin: str = Field(min_length=4, max_length=8)


class UnlockOut(BaseModel):
    unlocked: bool
    expires_in: int


class PairingIn(BaseModel):
    user_id: str | None = Field(None, description="Account da collegare. Senza, quello di chi chiede")


class PairingOut(BaseModel):
    code: str
    expires_at: datetime
    api_url: str
    qr_payload: str = Field(description="Contenuto del QR: luma://pair?api=...&code=...")


class RedeemIn(BaseModel):
    code: str = Field(min_length=6, max_length=32)
    device_name: str = Field("iPhone", max_length=128)


def user_out(u) -> UserOut:  # noqa: ANN001
    return UserOut(
        id=u.id, username=u.username, display_name=u.display_name, role=u.role, active=u.active,
        allowed_device_ids=list(u.allowed_device_ids or []), created_at=u.created_at,
    )


def token_response(request: Request, response: Response, issued: IssuedTokens, cookies: bool) -> TokenOut:
    ctx: AppContext = request.app.state.ctx
    out = TokenOut(
        user=user_out(issued.user),
        session_id=issued.session.id,
        expires_in=ctx.settings.access_ttl_s,
        refresh_expires_at=issued.refresh_expires_at,
    )
    if cookies:
        out.csrf_token = set_auth_cookies(request, response, issued)
    else:
        out.access_token = issued.access_token
        out.refresh_token = issued.refresh_token
    response.headers["Cache-Control"] = "no-store"
    return out


@router.post("/login", response_model=TokenOut, summary="Accesso con nome utente e password")
async def login(body: LoginIn, request: Request, response: Response, ctx: AppContext = Depends(get_ctx)) -> TokenOut:
    ip = client_ip(request)
    ctx.ratelimit.hit("login-ip", ip, 30, 300)
    ctx.ratelimit.hit("login-user", f"{ip}|{body.username.lower()}", 8, 300)
    issued = await ctx.auth.login(
        body.username, body.password, kind="browser" if body.use_cookies else "app",
        device_name=body.device_name, user_agent=request.headers.get("user-agent", ""),
    )
    ctx.ratelimit.reset("login-user", f"{ip}|{body.username.lower()}")
    await ctx.audit.record(None, "auth.login", issued.user.id, {"kind": issued.session.kind, "ip": ip},
                           actor=issued.user.username)
    return token_response(request, response, issued, body.use_cookies)


@router.post("/refresh", response_model=TokenOut, summary="Rinnovo con rotazione del token di rinnovo")
async def refresh(body: RefreshIn, request: Request, response: Response,
                  ctx: AppContext = Depends(get_ctx)) -> TokenOut:
    ctx.ratelimit.hit("refresh-ip", client_ip(request), 120, 300)
    if body.refresh_token:
        issued = await ctx.auth.refresh(body.refresh_token)
        return token_response(request, response, issued, cookies=False)
    cookie = request.cookies.get(REFRESH_COOKIE)
    if not cookie:
        raise LumaError("auth_required")
    sid = tokens.parse_refresh_token(cookie)
    ctx.auth.check_csrf(sid, request.headers.get(CSRF_HEADER), request.cookies.get(CSRF_COOKIE))
    issued = await ctx.auth.refresh(cookie)
    return token_response(request, response, issued, cookies=True)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Uscita: revoca la sessione corrente")
async def logout(request: Request, response: Response, principal: Principal = Depends(current_principal),
                 ctx: AppContext = Depends(get_ctx)) -> Response:
    if principal.session_id:
        await ctx.auth.revoke_session(principal.session_id, "logout")
    response.status_code = status.HTTP_204_NO_CONTENT
    clear_auth_cookies(request, response)
    return response


@router.get("/me", response_model=MeOut, summary="Chi sono e cosa posso fare")
async def me(principal: Principal = Depends(current_principal), ctx: AppContext = Depends(get_ctx)) -> MeOut:
    user = None
    if principal.kind != "kiosk":
        user = user_out(await ctx.auth.get_user(principal.user_id))
    return MeOut(
        user=user, role=principal.role.value, kind=principal.kind,
        permissions=sorted(p.value for p in principal.permissions), session_id=principal.session_id,
        unlocked=principal.unlocked, unlock_remaining_s=ctx.auth.kiosk_unlock_remaining_s if principal.kind == "kiosk" else 0,
        setup_completed=ctx.setup.completed,
    )


@router.post("/kiosk/unlock", response_model=UnlockOut, summary="Display: sblocca le impostazioni con il PIN")
async def kiosk_unlock(body: PinIn, principal: Principal = Depends(current_principal),
                       ctx: AppContext = Depends(get_ctx)) -> UnlockOut:
    if principal.kind != "kiosk":
        raise LumaError("forbidden", "Solo il display usa il PIN")
    ctx.ratelimit.hit("kiosk-pin", "kiosk", 5, 300)
    ttl = await ctx.auth.unlock_kiosk(body.pin)
    ctx.ratelimit.reset("kiosk-pin", "kiosk")
    await ctx.audit.record(principal, "kiosk.unlock", "display")
    return UnlockOut(unlocked=True, expires_in=int(ttl))


@router.post("/kiosk/lock", response_model=UnlockOut, summary="Display: richiude le impostazioni")
async def kiosk_lock(principal: Principal = Depends(current_principal), ctx: AppContext = Depends(get_ctx)) -> UnlockOut:
    if principal.kind != "kiosk":
        raise LumaError("forbidden", "Solo il display usa il PIN")
    ctx.auth.lock_kiosk()
    return UnlockOut(unlocked=False, expires_in=0)


@router.post("/pairing", response_model=PairingOut, status_code=201,
             summary="Crea un codice monouso per collegare l'iPhone (da mostrare come QR)")
async def create_pairing(body: PairingIn, principal: Principal = Depends(require(P.pairing_create)),
                         ctx: AppContext = Depends(get_ctx)) -> PairingOut:
    target = body.user_id or (principal.user_id if principal.kind != "kiosk" else None)
    if target is None:
        raise LumaError("validation_error", "Indica l'account da collegare", details={"field": "user_id"})
    if target != principal.user_id:
        principal.require(P.users_manage)
    code, expires = await ctx.auth.create_pairing_code(target, principal.user_id)
    api = ctx.settings.public_api_url.rstrip("/")
    await ctx.audit.record(principal, "auth.pairing_created", target)
    from urllib.parse import urlencode

    return PairingOut(code=code, expires_at=expires, api_url=api,
                      qr_payload="luma://pair?" + urlencode({"api": api, "code": code}))


@router.post("/pairing/redeem", response_model=TokenOut, summary="L'iPhone scambia il codice del QR con i token")
async def redeem_pairing(body: RedeemIn, request: Request, response: Response,
                         ctx: AppContext = Depends(get_ctx)) -> TokenOut:
    ctx.ratelimit.hit("pairing-ip", client_ip(request), 10, 300)
    issued = await ctx.auth.redeem_pairing_code(body.code, device_name=body.device_name,
                                                user_agent=request.headers.get("user-agent", ""))
    await ctx.audit.record(None, "auth.paired", issued.user.id, {"device": body.device_name},
                           actor=issued.user.username)
    return token_response(request, response, issued, cookies=False)


__all__ = ["router", "user_out", "UserOut", "TokenOut", "token_response", "Role"]
