"""Richieste del nodo all'API dell'hub, con il suo token: video, clip e credenziali radio."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import ssl
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from luma_proto.enroll import LoraCredentials

from .identity import Identity

log = logging.getLogger(__name__)

__all__ = ["LiveVideo", "ClipOutbox", "fetch_radio_credentials"]

RETRY_S = 5.0
MAX_BACKLOG = 1_000_000  # byte in attesa oltre i quali la rete non tiene il passo
MAX_PENDING_CLIPS = 30


def fetch_radio_credentials(identity: Identity) -> LoraCredentials:
    """Indirizzo e chiave radio: servono a un nodo abbinato via WiFi che passa a LoRa."""
    request = urllib.request.Request(
        f"{identity.hub_url}/api/v1/nodes/{identity.node_id}/radio",
        headers={"Authorization": f"Bearer {identity.api_token}"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return LoraCredentials.from_json(json.load(response))


class LiveVideo:
    """Trasmette il video in diretta. Se l'hub manca i dati si buttano: la diretta non si recupera."""

    def __init__(self, identity: Identity):
        self._url = urlsplit(f"{identity.hub_url}/api/v1/nodes/{identity.node_id}/video")
        self._token = identity.api_token
        self._writer: asyncio.StreamWriter | None = None
        self._video = asyncio.Event()  # la telecamera sta mandando immagini

    def feed(self, data: bytes) -> None:
        self._video.set()
        writer = self._writer
        if writer is None or writer.is_closing():
            return
        if writer.transport.get_write_buffer_size() > MAX_BACKLOG:
            writer.transport.abort()
            return
        writer.write(b"%x\r\n%s\r\n" % (len(data), data))

    async def run(self) -> None:
        """Tiene aperta la connessione finché il compito non viene annullato."""
        while True:
            # go2rtc cerca il video solo nei primi 5 secondi: si apre la connessione quando c'è già.
            self._video.clear()
            await self._video.wait()
            try:
                await self._connection()
            except OSError as exc:
                log.debug("diretta non trasmessa: %s", exc)
            await asyncio.sleep(RETRY_S)

    async def _connection(self) -> None:
        url = self._url
        secure = url.scheme == "https"
        reader, writer = await asyncio.open_connection(
            url.hostname, url.port or (443 if secure else 80), ssl=ssl.create_default_context() if secure else None
        )
        try:
            writer.write(
                f"POST {url.path} HTTP/1.1\r\nHost: {url.netloc}\r\nAuthorization: Bearer {self._token}\r\n"
                "Content-Type: video/mp2t\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n".encode()
            )
            self._writer = writer
            # L'hub risponde solo quando chiude: un rifiuto, oppure il suo riavvio.
            answer = await reader.readline()
            log.info("diretta interrotta: %s", answer.decode("latin-1").strip() or "connessione chiusa")
        finally:
            self._writer = None
            writer.close()


class ClipOutbox:
    """Clip su disco finché l'hub non le ha ricevute: ``<id>.mp4``, ``<id>.jpg`` e ``<id>.json``."""

    def __init__(self, identity: Identity, folder: Path, send: Callable[..., int] | None = None):
        self._url = f"{identity.hub_url}/api/v1/nodes/{identity.node_id}/clips"
        self._token = identity.api_token
        self._send = send or _post_clip
        self._ready = asyncio.Event()
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)

    def add(self, clip_id: str, info: dict[str, Any]) -> None:
        """Da chiamare quando video e miniatura sono già nella cartella."""
        (self.folder / f"{clip_id}.json").write_text(json.dumps(info))
        for old in self._pending()[:-MAX_PENDING_CLIPS]:
            log.warning("troppe clip in attesa dell'hub: tolgo %s", old.stem)
            self._remove(old)
        self._ready.set()

    def _pending(self) -> list[Path]:
        return sorted(self.folder.glob("*.json"))

    async def run(self) -> None:
        while True:
            self._ready.clear()
            for path in self._pending():
                if not await self._deliver(path):
                    break
            else:
                await self._ready.wait()
                continue
            await asyncio.sleep(RETRY_S * 6)

    async def _deliver(self, path: Path) -> bool:
        """Falso se la clip va ritentata più tardi."""
        fields = {"id": path.stem, **json.loads(path.read_text())}
        files = {"video": path.with_suffix(".mp4"), "thumbnail": path.with_suffix(".jpg")}
        try:
            status = await asyncio.to_thread(self._send, self._url, self._token, fields, files)
        except OSError as exc:
            log.info("clip %s non inviata: %s", path.stem, exc)
            return False
        if status in (400, 413, 422):
            log.warning("l'hub rifiuta la clip %s (%s)", path.stem, status)
        elif status >= 300:
            log.info("clip %s non inviata: HTTP %s", path.stem, status)
            return False
        self._remove(path)
        return True

    @staticmethod
    def _remove(path: Path) -> None:
        for suffix in (".json", ".mp4", ".jpg"):
            path.with_suffix(suffix).unlink(missing_ok=True)


def _post_clip(url: str, token: str, fields: dict[str, Any], files: dict[str, Path]) -> int:
    boundary = secrets.token_hex(16)
    body = bytearray()
    for name, value in fields.items():
        body += f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
    for name, path in files.items():
        body += (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{path.name}"\r\n\r\n'.encode()
        )
        body += path.read_bytes() + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    request = urllib.request.Request(
        url,
        data=bytes(body),
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code
