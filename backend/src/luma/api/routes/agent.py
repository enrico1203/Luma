import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from luma.agent.service import AgentConfig, AgentEvent, conversation_dict
from luma.api.common import ERROR_RESPONSES
from luma.api.deps import get_ctx, require
from luma.context import AppContext
from luma.core.permissions import P, Principal

router = APIRouter(prefix="/agent", tags=["Luma Agent"], responses=ERROR_RESPONSES)

STREAM_RESPONSE: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "Eventi `data: {...}` con `type` text, tool, confirm, error o done (contracts/api.md)",
        "content": {"text/event-stream": {"schema": {"type": "string"}}},
    }
}


class AgentConfigOut(AgentConfig):
    key_set: bool
    requests_today: int


class AgentKeyIn(BaseModel):
    key: str | None = Field(None, max_length=400, description="null per cancellarla")


class ModelsOut(BaseModel):
    models: list[str]


class ConversationSummary(BaseModel):
    id: str
    title: str
    updated_at: datetime


class MessageOut(BaseModel):
    role: Literal["user", "assistant"]
    text: str


class PendingOut(BaseModel):
    id: str
    operation: str
    summary: str
    method: str
    path: str
    body: dict[str, Any] | None


class ConversationOut(ConversationSummary):
    messages: list[MessageOut]
    pending: PendingOut | None
    created_at: datetime


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class DecisionIn(BaseModel):
    confirmation_id: str
    approve: bool


async def speaker(
    principal: Principal = Depends(require(P.agent_use)), ctx: AppContext = Depends(get_ctx)
) -> Principal:
    return await ctx.agent.speaker(principal)


def _config_out(ctx: AppContext) -> AgentConfigOut:
    agent = ctx.agent
    return AgentConfigOut(**agent.config.model_dump(), key_set=agent.key_set, requests_today=agent.requests_today())


def _sse(events: AsyncIterator[AgentEvent]) -> StreamingResponse:
    async def lines() -> AsyncIterator[str]:
        async for event in events:
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(lines(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.get("/config", response_model=AgentConfigOut, summary="Configurazione di Luma Agent")
async def get_config(
    _: Principal = Depends(require(P.settings_manage)), ctx: AppContext = Depends(get_ctx)
) -> AgentConfigOut:
    return _config_out(ctx)


@router.put("/config", response_model=AgentConfigOut, summary="Cambia provider, modello e limiti di Luma Agent")
async def put_config(
    body: AgentConfig, principal: Principal = Depends(require(P.settings_manage)), ctx: AppContext = Depends(get_ctx)
) -> AgentConfigOut:
    await ctx.agent.set_config(body)
    await ctx.audit.record(principal, "agent.config", body.model)
    return _config_out(ctx)


@router.put("/key", status_code=204, summary="Salva la chiave del provider (non si può rileggere)")
async def put_key(
    body: AgentKeyIn, principal: Principal = Depends(require(P.settings_manage)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.agent.set_key(body.key)
    await ctx.audit.record(principal, "agent.key", "impostata" if body.key else "cancellata")
    return Response(status_code=204)


@router.get("/models", response_model=ModelsOut, summary="Modelli offerti dal provider: prova anche la chiave")
async def models(
    _: Principal = Depends(require(P.settings_manage)), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    return {"models": await ctx.agent.model().models()}


@router.get("/conversations", response_model=list[ConversationSummary], summary="Le mie conversazioni")
async def list_conversations(
    principal: Principal = Depends(speaker), ctx: AppContext = Depends(get_ctx)
) -> list[dict[str, Any]]:
    return await ctx.agent.list(principal.user_id)


@router.post("/conversations", response_model=ConversationOut, status_code=201, summary="Nuova conversazione")
async def create_conversation(
    principal: Principal = Depends(speaker), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    return await ctx.agent.create(principal.user_id)


@router.get("/conversations/{conversation_id}", response_model=ConversationOut, summary="Una conversazione")
async def get_conversation(
    conversation_id: str, principal: Principal = Depends(speaker), ctx: AppContext = Depends(get_ctx)
) -> dict[str, Any]:
    return conversation_dict(await ctx.agent.get(principal.user_id, conversation_id))


@router.delete("/conversations/{conversation_id}", status_code=204, summary="Elimina una conversazione")
async def delete_conversation(
    conversation_id: str, principal: Principal = Depends(speaker), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.agent.delete(principal.user_id, conversation_id)
    return Response(status_code=204)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_class=StreamingResponse,
    responses=STREAM_RESPONSE,
    summary="Scrive all'agente: la risposta arriva in streaming",
)
async def send_message(
    conversation_id: str,
    body: MessageIn,
    principal: Principal = Depends(speaker),
    ctx: AppContext = Depends(get_ctx),
) -> StreamingResponse:
    return _sse(await ctx.agent.send(principal, conversation_id, body.text))


@router.post(
    "/conversations/{conversation_id}/confirm",
    response_class=StreamingResponse,
    responses=STREAM_RESPONSE,
    summary="Conferma o rifiuta l'azione in attesa: la risposta arriva in streaming",
)
async def confirm(
    conversation_id: str,
    body: DecisionIn,
    principal: Principal = Depends(speaker),
    ctx: AppContext = Depends(get_ctx),
) -> StreamingResponse:
    return _sse(await ctx.agent.decide(principal, conversation_id, body.confirmation_id, body.approve))
