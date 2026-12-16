from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field

from luma.api.common import ERROR_RESPONSES, Page, paginate
from luma.api.deps import current_principal, get_ctx, require
from luma.api.routes.auth import UserOut, user_out
from luma.auth.service import session_dict
from luma.context import AppContext
from luma.core.permissions import P, Principal, Role
from luma.errors import LumaError

router = APIRouter(tags=["persone"], responses=ERROR_RESPONSES)

RoleIn = Literal["admin", "member", "guest"]


class UserCreate(BaseModel):
    username: str = Field(min_length=2, max_length=32)
    password: str = Field(min_length=8, max_length=256)
    display_name: str | None = Field(None, max_length=64)
    role: RoleIn = "member"
    allowed_device_ids: list[str] = Field(default_factory=list, description="Solo per gli ospiti")


class UserPatch(BaseModel):
    display_name: str | None = Field(None, max_length=64)
    role: RoleIn | None = None
    active: bool | None = None
    allowed_device_ids: list[str] | None = None
    password: str | None = Field(None, min_length=8, max_length=256)


class MePatch(BaseModel):
    display_name: str | None = Field(None, min_length=1, max_length=64)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class SessionOut(BaseModel):
    id: str
    user_id: str
    kind: str
    device_name: str
    user_agent: str
    created_at: datetime
    last_used_at: datetime
    expires_at: datetime
    revoked: bool
    current: bool


class ApiKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)


class ApiKeyOut(BaseModel):
    id: str
    user_id: str
    name: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None


class ApiKeyCreated(ApiKeyOut):
    key: str = Field(description="Mostrata solo adesso: non si può rileggere")


def _self_principal(principal: Principal) -> None:
    if principal.kind == "kiosk":
        raise LumaError("forbidden", "Il display non ha un account personale")


# --- utenti ----------------------------------------------------------------


@router.get("/users", response_model=Page[UserOut], summary="Elenco degli account")
async def list_users(limit: int = Query(100, ge=1, le=500), cursor: str | None = None,
                     _: Principal = Depends(require(P.users_manage)), ctx: AppContext = Depends(get_ctx)):
    return paginate([user_out(u) for u in await ctx.auth.list_users()], limit, cursor)


@router.post("/users", response_model=UserOut, status_code=201, summary="Crea un account")
async def create_user(body: UserCreate, principal: Principal = Depends(require(P.users_manage)),
                      ctx: AppContext = Depends(get_ctx)) -> UserOut:
    user = await ctx.auth.create_user(body.username, body.password, Role(body.role), body.display_name,
                                      body.allowed_device_ids)
    await ctx.audit.record(principal, "user.create", user.id, {"username": user.username, "role": user.role})
    return user_out(user)


@router.get("/users/me", response_model=UserOut, summary="Il mio account")
async def get_me(principal: Principal = Depends(current_principal), ctx: AppContext = Depends(get_ctx)) -> UserOut:
    _self_principal(principal)
    return user_out(await ctx.auth.get_user(principal.user_id))


@router.patch("/users/me", response_model=UserOut, summary="Modifica il mio nome")
async def patch_me(body: MePatch, principal: Principal = Depends(require(P.self_manage)),
                   ctx: AppContext = Depends(get_ctx)) -> UserOut:
    _self_principal(principal)
    return user_out(await ctx.auth.update_user(principal.user_id, display_name=body.display_name))


@router.post("/users/me/password", status_code=204, summary="Cambia la mia password (revoca le altre sessioni)")
async def change_password(body: PasswordChange, principal: Principal = Depends(require(P.self_manage)),
                          ctx: AppContext = Depends(get_ctx)) -> Response:
    _self_principal(principal)
    await ctx.auth.change_own_password(principal.user_id, body.current_password, body.new_password)
    await ctx.audit.record(principal, "user.password", principal.user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/users/{user_id}", response_model=UserOut, summary="Un account")
async def get_user(user_id: str, _: Principal = Depends(require(P.users_manage)),
                   ctx: AppContext = Depends(get_ctx)) -> UserOut:
    return user_out(await ctx.auth.get_user(user_id))


@router.patch("/users/{user_id}", response_model=UserOut, summary="Modifica ruolo, stato, dispositivi o password")
async def patch_user(user_id: str, body: UserPatch, principal: Principal = Depends(require(P.users_manage)),
                     ctx: AppContext = Depends(get_ctx)) -> UserOut:
    fields = body.model_dump(exclude_unset=True)
    if "role" in fields and fields["role"] is not None:
        fields["role"] = Role(fields["role"])
    user = await ctx.auth.update_user(user_id, **fields)
    await ctx.audit.record(principal, "user.update", user_id, {k: v for k, v in body.model_dump(exclude_unset=True).items()
                                                               if k != "password"})
    return user_out(user)


@router.delete("/users/{user_id}", status_code=204, summary="Elimina un account")
async def delete_user(user_id: str, principal: Principal = Depends(require(P.users_manage)),
                      ctx: AppContext = Depends(get_ctx)) -> Response:
    if user_id == principal.user_id:
        raise LumaError("conflict", "Non puoi eliminare il tuo account")
    await ctx.auth.delete_user(user_id)
    await ctx.audit.record(principal, "user.delete", user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- sessioni --------------------------------------------------------------


@router.get("/sessions", response_model=Page[SessionOut], summary="Dispositivi collegati")
async def list_sessions(user_id: str | None = None, all_users: bool = False,
                        limit: int = Query(100, ge=1, le=500), cursor: str | None = None,
                        principal: Principal = Depends(require(P.self_manage)),
                        ctx: AppContext = Depends(get_ctx)):
    _self_principal(principal)
    target: str | None = principal.user_id
    if all_users or (user_id and user_id != principal.user_id):
        principal.require(P.users_manage)
        target = None if all_users else user_id
    rows = await ctx.auth.list_sessions(target)
    return paginate([SessionOut(**session_dict(s, principal.session_id)) for s in rows], limit, cursor)


@router.delete("/sessions/{session_id}", status_code=204, summary="Revoca una sessione (scollega il dispositivo)")
async def revoke_session(session_id: str, principal: Principal = Depends(require(P.self_manage)),
                         ctx: AppContext = Depends(get_ctx)) -> Response:
    _self_principal(principal)
    session = await ctx.auth.get_session(session_id)
    if session.user_id != principal.user_id:
        if not principal.has(P.users_manage):
            raise LumaError("session_not_found")
    await ctx.auth.revoke_session(session_id, "revoked")
    await ctx.audit.record(principal, "session.revoke", session_id, {"user_id": session.user_id})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- chiavi API ------------------------------------------------------------


def _key_out(k) -> ApiKeyOut:  # noqa: ANN001
    return ApiKeyOut(id=k.id, user_id=k.user_id, name=k.name, prefix=k.prefix, created_at=k.created_at,
                     last_used_at=k.last_used_at)


@router.get("/api-keys", response_model=Page[ApiKeyOut], summary="Le mie chiavi API (tutte, per l'amministratore)")
async def list_keys(all_users: bool = False, limit: int = Query(100, ge=1, le=500), cursor: str | None = None,
                    principal: Principal = Depends(require(P.self_manage)), ctx: AppContext = Depends(get_ctx)):
    _self_principal(principal)
    if all_users:
        principal.require(P.users_manage)
    rows = await ctx.auth.list_api_keys(None if all_users else principal.user_id)
    return paginate([_key_out(k) for k in rows], limit, cursor)


@router.post("/api-keys", response_model=ApiKeyCreated, status_code=201, summary="Crea una chiave API per script")
async def create_key(body: ApiKeyIn, principal: Principal = Depends(require(P.self_manage)),
                     ctx: AppContext = Depends(get_ctx)) -> ApiKeyCreated:
    _self_principal(principal)
    if principal.kind == "api_key":
        raise LumaError("forbidden", "Una chiave API non può crearne altre")
    row, key = await ctx.auth.create_api_key(principal.user_id, body.name)
    await ctx.audit.record(principal, "api_key.create", row.id, {"name": row.name})
    return ApiKeyCreated(**_key_out(row).model_dump(), key=key)


@router.delete("/api-keys/{key_id}", status_code=204, summary="Revoca una chiave API")
async def revoke_key(key_id: str, principal: Principal = Depends(require(P.self_manage)),
                     ctx: AppContext = Depends(get_ctx)) -> Response:
    _self_principal(principal)
    await ctx.auth.revoke_api_key(key_id, None if principal.has(P.users_manage) else principal.user_id)
    await ctx.audit.record(principal, "api_key.revoke", key_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
