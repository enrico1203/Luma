from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.requests import ClientDisconnect

from luma.api.common import ERROR_RESPONSES, CommandAccepted, Page, page_result, page_window
from luma.api.deps import get_ctx, require, require_node
from luma.camera.clips import clip_dict
from luma.context import AppContext
from luma.core.permissions import P, Principal
from luma.errors import LumaError
from luma.storage.models import Clip

router = APIRouter(tags=["telecamera"], responses=ERROR_RESPONSES)


class ClipOut(BaseModel):
    id: str
    device_id: str
    started_at: datetime
    duration_s: float
    size_bytes: int
    video_url: str
    thumbnail_url: str


class WebRtcDescription(BaseModel):
    sdp: str = Field(min_length=1, max_length=64_000)


class RecordIn(BaseModel):
    seconds: int = Field(15, ge=5, le=60)


class DebugIn(BaseModel):
    seconds: int = Field(30, ge=5, le=120, description="Da rinnovare finché il debug resta aperto")


def file_response(media_type: str, description: str) -> dict:
    return {
        "response_class": FileResponse,
        "responses": {200: {"content": {media_type: {}}, "description": description}},
    }


async def visible_camera(
    device_id: str, principal: Principal = Depends(require(P.devices_read)), ctx: AppContext = Depends(get_ctx)
) -> str:
    if not principal.can_see_device(device_id):
        raise LumaError("device_not_found")
    return ctx.camera.camera(device_id).id


async def visible_clip(
    clip_id: str, principal: Principal = Depends(require(P.devices_read)), ctx: AppContext = Depends(get_ctx)
) -> Clip:
    clip = await ctx.clips.get(clip_id)
    if not principal.can_see_device(clip.device_id):
        raise LumaError("clip_not_found")
    return clip


# --- diretta ---------------------------------------------------------------


@router.get(
    "/camera/{device_id}/frame",
    summary="Fotogramma attuale",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}, "description": "Immagine JPEG"}},
)
async def frame(camera: str = Depends(visible_camera), ctx: AppContext = Depends(get_ctx)) -> Response:
    return Response(await ctx.camera.frame(camera), media_type="image/jpeg")


@router.get(
    "/camera/{device_id}/stream.mjpeg",
    summary="Diretta MJPEG senza ricodifica, solo in casa (solo webcam dell'hub)",
    description="Per `<img>`: quasi nessun calcolo sull'hub. Dal tunnel non passa; fuori casa si usa /frame.",
    response_class=StreamingResponse,
    responses={200: {"content": {"multipart/x-mixed-replace": {}}, "description": "Fotogrammi JPEG uno dopo l'altro"}},
)
async def mjpeg(camera: str = Depends(visible_camera), ctx: AppContext = Depends(get_ctx)) -> StreamingResponse:
    if ctx.registry.get(camera).source.get("type") != "hub":
        raise LumaError("capability_not_supported", "La diretta MJPEG c'è solo per la webcam dell'hub")
    media_type, body = await ctx.camera.mjpeg(camera)
    return StreamingResponse(body, media_type=media_type, headers={"Cache-Control": "no-store"})


@router.post(
    "/camera/{device_id}/webrtc",
    response_model=WebRtcDescription,
    summary="Avvia il video in diretta: offerta SDP del client, risposta dell'hub",
)
async def webrtc(
    body: WebRtcDescription, camera: str = Depends(visible_camera), ctx: AppContext = Depends(get_ctx)
) -> WebRtcDescription:
    return WebRtcDescription(sdp=await ctx.camera.negotiate(camera, body.sdp))


@router.post(
    "/camera/{device_id}/debug",
    status_code=204,
    summary="Riquadri su persone, volti, mani e oggetti per qualche secondo (solo webcam dell'hub)",
    description="Gli elementi arrivano sul WebSocket come eventi `camera_detections`.",
)
async def debug(body: DebugIn, camera: str = Depends(visible_camera), ctx: AppContext = Depends(get_ctx)) -> Response:
    if ctx.registry.get(camera).source.get("type") != "hub":
        raise LumaError("capability_not_supported", "Il debug c'è solo per la webcam dell'hub")
    await ctx.hub_camera.debug(body.seconds)
    return Response(status_code=204)


# --- clip ------------------------------------------------------------------


@router.post(
    "/camera/{device_id}/record", response_model=CommandAccepted, status_code=202, summary="Registra una clip adesso"
)
async def record(
    body: RecordIn,
    camera: str = Depends(visible_camera),
    principal: Principal = Depends(require(P.devices_control)),
    ctx: AppContext = Depends(get_ctx),
) -> CommandAccepted:
    if ctx.registry.get(camera).source.get("type") == "hub":
        view = await ctx.hub_camera.record(principal, body.seconds)
    else:
        view = await ctx.nodes.record(principal, camera, body.seconds)
    await ctx.audit.record(principal, "camera.record", camera, {"seconds": body.seconds})
    return CommandAccepted(command_id=view.command_id, status=view.status)


@router.get("/camera/{device_id}/clips", response_model=Page[ClipOut], summary="Clip registrate, dalla più recente")
async def list_clips(
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = None,
    camera: str = Depends(visible_camera),
    ctx: AppContext = Depends(get_ctx),
):
    offset, limit = page_window(limit, cursor)
    rows = await ctx.clips.list(camera, limit + 1, offset)
    return page_result([ClipOut(**clip_dict(r)) for r in rows], offset, limit)


@router.get("/camera/clips/{clip_id}/video", summary="Video di una clip", **file_response("video/mp4", "Video MP4"))
async def clip_video(clip: Clip = Depends(visible_clip), ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    return FileResponse(ctx.clips.video_path(clip.id), media_type="video/mp4")


@router.get(
    "/camera/clips/{clip_id}/thumbnail", summary="Miniatura di una clip", **file_response("image/jpeg", "Immagine JPEG")
)
async def clip_thumbnail(clip: Clip = Depends(visible_clip), ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    return FileResponse(ctx.clips.thumbnail_path(clip.id), media_type="image/jpeg")


@router.delete("/camera/clips/{clip_id}", status_code=204, summary="Cancella una clip")
async def delete_clip(
    clip_id: str, principal: Principal = Depends(require(P.devices_manage)), ctx: AppContext = Depends(get_ctx)
) -> Response:
    await ctx.clips.delete(clip_id)
    await ctx.audit.record(principal, "camera.clip_delete", clip_id)
    return Response(status_code=204)


# --- dal nodo --------------------------------------------------------------


@router.post("/nodes/{node_id}/video", status_code=204, summary="Il nodo trasmette la diretta (token del nodo)")
async def receive_video(request: Request, node_id: str = Depends(require_node), ctx: AppContext = Depends(get_ctx)):
    """Corpo MPEG-TS senza fine: la richiesta resta aperta finché la telecamera è accesa."""
    try:
        await ctx.camera.publish(node_id, request.stream())
    except ClientDisconnect:
        pass
    return Response(status_code=204)


@router.post(
    "/nodes/{node_id}/clips",
    response_model=ClipOut,
    status_code=201,
    summary="Il nodo consegna una clip (token del nodo)",
)
async def receive_clip(
    id: Annotated[str, Form(pattern=r"^[a-z0-9-]{1,40}$")],
    started_at: Annotated[float, Form(description="Secondi Unix")],
    duration_s: Annotated[float, Form(ge=0, le=600)],
    video: Annotated[UploadFile, File()],
    thumbnail: Annotated[UploadFile, File()],
    node_id: str = Depends(require_node),
    ctx: AppContext = Depends(get_ctx),
) -> ClipOut:
    if not id.startswith(f"{node_id}-"):
        raise LumaError("validation_error", "L'identificativo della clip comincia con quello del nodo")
    camera = ctx.camera.camera(node_id).id
    at = datetime.fromtimestamp(started_at, UTC)
    return ClipOut(**clip_dict(await ctx.clips.add(camera, id, at, duration_s, video.file, thumbnail.file)))
