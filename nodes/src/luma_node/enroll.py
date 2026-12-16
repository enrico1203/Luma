"""Abbinamento lato nodo e scoperta dell'hub.

Scoperta, in ordine:

1. mDNS, servizio ``_luma._tcp.local.`` (se ``zeroconf`` è installato);
2. ``http://luma.local``;
3. l'indirizzo scritto nel file di installazione (``hub_url``).

Abbinamento (formato in ``luma_proto.enroll``):

1. il nodo genera un codice di 6 cifre e lo mostra sull'e-ink;
2. ``POST {hub}/api/v1/nodes/enroll`` con ``{code, hardware, version, mac_hint}``
   -> ``201 {claim_id, poll_after_s}``;
3. ``GET {hub}/api/v1/nodes/enroll/{claim_id}`` ogni ``poll_after_s`` secondi
   finché lo stato non è ``approved`` o ``rejected``. Un 404 vuol dire richiesta
   scaduta: si ricomincia con un codice nuovo. Il codice cambia anche dopo
   ``code_ttl_s`` secondi.
"""

from __future__ import annotations

import asyncio
import json
import logging
import socket
import time
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from luma_proto.enroll import Credentials, EnrollClaim, EnrollFormatError, EnrollRequest, EnrollStatus, new_code

log = logging.getLogger(__name__)

__all__ = ["discover_hub", "EnrollClient", "EnrollRejected", "HttpError", "http_json"]

SERVICE = "_luma._tcp.local."


class EnrollRejected(RuntimeError):
    pass


class HttpError(RuntimeError):
    def __init__(self, status: int, body: str = ""):
        super().__init__(f"HTTP {status}")
        self.status = status
        self.body = body


def http_json(method: str, url: str, body: dict | None = None, timeout: float = 10.0) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method, headers={"Content-Type": "application/json", "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8", "replace")
        raise HttpError(exc.code, text) from None


def _mdns_lookup(timeout: float) -> str | None:
    try:
        from zeroconf import ServiceBrowser, ServiceListener, Zeroconf  # type: ignore[import-not-found]
    except ImportError:
        return None
    found: list[str] = []

    class Listener(ServiceListener):
        def add_service(self, zc, type_, name):  # noqa: D401
            info = zc.get_service_info(type_, name, timeout=int(timeout * 1000))
            if info and info.parsed_addresses():
                props = {k.decode(): (v or b"").decode() for k, v in (info.properties or {}).items()}
                scheme = props.get("scheme", "http")
                path = props.get("path", "").rstrip("/")
                found.append(f"{scheme}://{info.parsed_addresses()[0]}:{info.port}{path}")

        def update_service(self, zc, type_, name):
            pass

        def remove_service(self, zc, type_, name):
            pass

    zc = Zeroconf()
    try:
        ServiceBrowser(zc, SERVICE, Listener())
        end = time.monotonic() + timeout
        while not found and time.monotonic() < end:
            time.sleep(0.1)
    finally:
        zc.close()
    return found[0] if found else None


def _reachable(url: str, timeout: float = 3.0) -> bool:
    try:
        http_json("GET", url.rstrip("/") + "/api/v1/health", timeout=timeout)
        return True
    except HttpError:
        return True  # risponde, anche se con un errore: è un server HTTP
    except (OSError, ValueError):
        return False


async def discover_hub(fallback_url: str = "", mdns_timeout: float = 3.0, probe=_reachable) -> str | None:
    url = await asyncio.to_thread(_mdns_lookup, mdns_timeout)
    if url:
        log.info("hub trovato con mDNS: %s", url)
        return url
    try:
        await asyncio.to_thread(socket.gethostbyname, "luma.local")
        if await asyncio.to_thread(probe, "http://luma.local"):
            return "http://luma.local"
    except OSError:
        pass
    if fallback_url:
        return fallback_url.rstrip("/")
    return None


@dataclass
class EnrollClient:
    hub_url: str
    hardware: str
    version: str
    mac_hint: str | None = None
    code_ttl_s: float = 900.0
    http: Callable[..., tuple[int, dict]] = http_json
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep

    async def request(self, code: str) -> EnrollClaim:
        req = EnrollRequest(code=code, hardware=self.hardware, version=self.version, mac_hint=self.mac_hint)
        status, body = await asyncio.to_thread(self.http, "POST", f"{self.hub_url}/api/v1/nodes/enroll", req.to_json())
        if status not in (200, 201):
            raise HttpError(status)
        return EnrollClaim.from_json(body)

    async def poll(self, claim: EnrollClaim) -> EnrollStatus:
        _, body = await asyncio.to_thread(self.http, "GET", f"{self.hub_url}/api/v1/nodes/enroll/{claim.claim_id}")
        return EnrollStatus.from_json(body)

    async def run(self, show_code: Callable[[str], Awaitable[None]]) -> Credentials:
        """Ripete finché l'hub non approva. ``show_code`` disegna il codice sull'e-ink."""
        backoff = 2.0
        while True:
            code = new_code()
            await show_code(code)
            try:
                claim = await self.request(code)
            except (OSError, HttpError, EnrollFormatError, ValueError) as exc:
                log.warning("richiesta di abbinamento non riuscita: %s", exc)
                await self.sleep(backoff)
                backoff = min(backoff * 2, 60)
                continue
            backoff = 2.0
            log.info("codice di abbinamento %s: conferma sul display o nella console", code)
            deadline = time.monotonic() + self.code_ttl_s
            while time.monotonic() < deadline:
                await self.sleep(max(1.0, claim.poll_after_s))
                try:
                    st = await self.poll(claim)
                except HttpError as exc:
                    if exc.status == 404:
                        log.info("richiesta scaduta: nuovo codice")
                        break
                    log.warning("stato dell'abbinamento: %s", exc)
                    continue
                except (OSError, ValueError, EnrollFormatError) as exc:
                    log.warning("stato dell'abbinamento non leggibile: %s", exc)
                    continue
                if st.status == "approved" and st.credentials:
                    return st.credentials
                if st.status == "rejected":
                    raise EnrollRejected("abbinamento rifiutato dall'hub")
