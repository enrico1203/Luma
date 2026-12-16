"""Telecamera: diretta verso l'hub, movimento e clip.

Un solo ffmpeg legge la telecamera e, senza ricodificare il video, produce:

- pezzi da un secondo su disco, da cui si compongono le clip (anche i secondi
  prima del movimento);
- lo stesso video per la diretta;
- un fotogramma minuscolo al secondo, in grigio, per cercare il movimento.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from luma_proto.config import CameraConfig, NodeConfig

from ..drivers.camera import CameraSource
from ..hub_upload import ClipOutbox, LiveVideo
from ..motion import HEIGHT, WIDTH, MotionDetector
from . import CommandResult, Module, ModuleError

log = logging.getLogger(__name__)

TS_CHUNK = 188 * 28  # pacchetti MPEG-TS interi: la diretta può cominciare da qualunque blocco
SEGMENT_S = 1.0
AFTER_MOTION_S = 5.0  # la clip finisce dopo questi secondi senza movimento
MAX_CLIP_S = 60.0
MOTION_EVENT_EVERY_S = 30.0  # l'hub considera finito il movimento dopo un minuto di silenzio
RESTART_S = 10.0
NO_FRAMES_S = 20.0


@dataclass
class Recording:
    motion_at: float  # il momento da mostrare nella miniatura
    start: float
    end: float


class CameraModule(Module):
    name = "camera"

    def __init__(self, runtime):
        super().__init__(runtime)
        self.cfg = CameraConfig()
        self.recording: Recording | None = None
        self._tasks: set[asyncio.Task] = set()
        self._segments: Path | None = None
        self._outbox: ClipOutbox | None = None
        self._last_event = 0.0

    async def start(self, cfg: NodeConfig) -> None:
        identity = self.rt.identity
        if not identity.hub_url or not identity.api_token:
            raise ModuleError("manca il token per mandare il video all'hub: abbina di nuovo il nodo")
        source = self.rt.drivers.camera(cfg.camera.resolution)
        for program in ("ffmpeg", *(source.command or [])[:1]):
            if shutil.which(program) is None:
                raise ModuleError(f"manca il programma {program}")
        await super().start(cfg)
        self.cfg = cfg.camera
        self._segments = Path(tempfile.mkdtemp(prefix="luma-camera-"))
        self._outbox = ClipOutbox(identity, self.rt.data.clips)
        live = LiveVideo(identity)
        self._spawn(self._outbox.run())
        self._spawn(live.run())
        self._spawn(self._keep_capturing(source, live))

    async def stop(self) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self._segments is not None:
            shutil.rmtree(self._segments, ignore_errors=True)
        self.recording = None
        await super().stop()

    async def command(self, name: str, args: dict[str, Any]) -> CommandResult | None:
        if name != "camera_record":
            return None
        if self.status != "ok":
            return "rejected", self.error or "telecamera spenta"
        now = time.time()
        self._record(now, until=now + min(float(args.get("seconds", 15)), MAX_CLIP_S))
        return "done", None

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # --- cattura ------------------------------------------------------------

    async def _keep_capturing(self, source: CameraSource, live: LiveVideo) -> None:
        while True:
            try:
                await self._capture(source, live)
            except (OSError, EOFError, TimeoutError) as exc:
                self.set_error(f"video interrotto: {str(exc) or type(exc).__name__}"[:100])
                self.rt.state_changed()
            await asyncio.sleep(RESTART_S)

    async def _capture(self, source: CameraSource, live: LiveVideo) -> None:
        video_out, video_in = os.pipe()
        camera = camera_out = None
        try:
            if source.command:
                camera_out, camera_in = os.pipe()
                camera = await asyncio.create_subprocess_exec(
                    *source.command, stdout=camera_in, stderr=asyncio.subprocess.DEVNULL
                )
                os.close(camera_in)
            ffmpeg = await asyncio.create_subprocess_exec(
                *self._ffmpeg_args(source, video_in),
                stdin=camera_out if camera_out is not None else asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                pass_fds=(video_in,),
            )
        finally:
            os.close(video_in)
            if camera_out is not None:
                os.close(camera_out)
        relay = asyncio.create_task(self._relay(video_out, live))
        try:
            await self._watch(ffmpeg.stdout)
        finally:
            relay.cancel()
            for process in (ffmpeg, camera):
                if process is not None and process.returncode is None:
                    process.kill()
                    await process.wait()

    def _ffmpeg_args(self, source: CameraSource, video_fd: int) -> list[str]:
        return [
            *("ffmpeg", "-hide_banner", "-loglevel", "error"),
            *("-skip_frame", "nokey", *source.ffmpeg_input),  # decodifica solo i fotogrammi chiave
            *("-map", "0:v", "-c", "copy", "-f", "segment", "-segment_time", str(SEGMENT_S)),
            *("-segment_format", "mpegts", str(self._segments / "%08d.ts")),
            *("-map", "0:v", "-c", "copy", "-f", "mpegts", f"pipe:{video_fd}"),
            *("-map", "0:v", "-vf", f"scale={WIDTH}:{HEIGHT}:flags=area,format=gray", "-fps_mode", "passthrough"),
            *("-f", "rawvideo", "-flush_packets", "1", "pipe:1"),
        ]

    @staticmethod
    async def _relay(fd: int, live: LiveVideo) -> None:
        reader = asyncio.StreamReader()
        transport, _ = await asyncio.get_running_loop().connect_read_pipe(
            lambda: asyncio.StreamReaderProtocol(reader), os.fdopen(fd, "rb", buffering=0)
        )
        try:
            with contextlib.suppress(asyncio.IncompleteReadError):
                while True:
                    live.feed(await reader.readexactly(TS_CHUNK))
        finally:
            transport.close()

    async def _watch(self, frames: asyncio.StreamReader) -> None:
        detector = MotionDetector(self.cfg.motion_sensitivity, self.cfg.ignore_zones)
        while True:
            frame = await asyncio.wait_for(frames.readexactly(WIDTH * HEIGHT), NO_FRAMES_S)
            if self.status != "ok":
                self.set_error(None)
                self.rt.state_changed()
            now = time.time()
            if self.cfg.motion and detector.moved(frame):
                await self._on_motion(now)
            if self.recording and now >= self.recording.end + SEGMENT_S * 2:  # gli ultimi pezzi sono chiusi
                recording, self.recording = self.recording, None
                await self._save(recording)
            self._drop_old_segments(now)

    # --- movimento e clip ---------------------------------------------------

    async def _on_motion(self, now: float) -> None:
        if self.cfg.record_motion:
            self._record(now, until=now + AFTER_MOTION_S)
        if now - self._last_event >= MOTION_EVENT_EVERY_S:
            self._last_event = now
            await self.rt.emit_event("motion")

    def _record(self, now: float, until: float) -> None:
        """Comincia una clip o allunga quella in corso, fino alla durata massima."""
        if self.recording is None:
            self.recording = Recording(motion_at=now, start=now - self.cfg.pre_roll_s, end=now)
        recording = self.recording
        recording.end = min(max(recording.end, until), recording.start + MAX_CLIP_S)

    def _drop_old_segments(self, now: float) -> None:
        keep_from = (self.recording.start if self.recording else now - self.cfg.pre_roll_s) - SEGMENT_S * 2
        for segment in self._segments.glob("*.ts"):
            if segment.stat().st_mtime < keep_from:
                segment.unlink()

    async def _save(self, recording: Recording) -> None:
        # La data di un pezzo è quella della sua fine.
        segments = [
            (path, ended)
            for path in sorted(self._segments.glob("*.ts"))
            if recording.start < (ended := path.stat().st_mtime) <= recording.end + SEGMENT_S
        ]
        if not segments:
            return
        started_at = segments[0][1] - SEGMENT_S
        clip_id = f"{self.rt.node_id}-{int(started_at)}"
        video = self._outbox.folder / f"{clip_id}.mp4"
        index = self._segments / "clip.txt"
        index.write_text("".join(f"file '{path}'\n" for path, _ in segments))
        try:
            await _ffmpeg("-f", "concat", "-safe", "0", "-i", index, "-c", "copy", "-movflags", "+faststart", video)
            await _ffmpeg(
                *("-ss", max(0.0, recording.motion_at - started_at - SEGMENT_S), "-i", video),
                *("-frames:v", 1, "-vf", "scale=480:-2", video.with_suffix(".jpg")),
            )
        except OSError as exc:
            self.rt.note_error(f"clip non salvata: {exc}")
            video.unlink(missing_ok=True)
            return
        duration = segments[-1][1] - started_at
        self._outbox.add(clip_id, {"started_at": round(started_at, 3), "duration_s": round(duration, 1)})
        log.info("clip %s di %.0f s pronta", clip_id, duration)


async def _ffmpeg(*args: Any) -> None:
    process = await asyncio.create_subprocess_exec(
        *("ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y"),
        *map(str, args),
        stderr=asyncio.subprocess.PIPE,
    )
    _, err = await process.communicate()
    if process.returncode:
        raise OSError(err.decode(errors="replace").strip()[-100:] or "ffmpeg non riuscito")
