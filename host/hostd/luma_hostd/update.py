"""Aggiornamento dello stack compose di LUMA con ritorno alla versione precedente.

update_check: confronta il digest locale delle immagini con quello del registro
(API HTTP v2, token anonimo se serve). Non scarica nulla.

update_apply: parte in background e risponde subito. Passi:
1. annota l'ID dell'immagine attuale di ogni servizio;
2. `docker compose pull`;
3. se nessuna immagine è cambiata, finisce con `up_to_date`;
4. `docker compose up -d`, poi attende che i servizi siano `healthy` (o
   `running` se non hanno healthcheck) entro `health_timeout_s`;
5. se un servizio è `unhealthy` o esce, rimette ai riferimenti le immagini
   annotate (`docker tag <id vecchio> <riferimento>`) e rilancia `up -d`.

Lo stato dell'ultima operazione si legge con update_check (`last_update`) e
resta salvato in state_dir/update.json.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from . import errors
from .config import Config
from .errors import HostdError
from .netstate import iso
from .runner import Runner
from .system import compose_base

log = logging.getLogger("luma_hostd.update")

MANIFEST_ACCEPT = ", ".join(
    [
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.docker.distribution.manifest.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
    ]
)


# --- riferimenti e registro ------------------------------------------------------


def parse_ref(ref: str) -> tuple[str, str, str]:
    """Restituisce (registro, repository, tag o digest)."""
    name, digest = ref, None
    if "@" in ref:
        name, digest = ref.split("@", 1)
    tag = "latest"
    last = name.rsplit("/", 1)[-1]
    if ":" in last:
        name, tag = name.rsplit(":", 1)
    parts = name.split("/", 1)
    if len(parts) == 2 and ("." in parts[0] or ":" in parts[0] or parts[0] == "localhost"):
        registry, repo = parts
    else:
        registry, repo = "registry-1.docker.io", name
        if "/" not in repo:
            repo = "library/" + repo
    if registry == "docker.io":
        registry = "registry-1.docker.io"
    return registry, repo, digest or tag


Opener = Callable[[urllib.request.Request, float], Any]


def _open(req: urllib.request.Request, timeout: float) -> Any:
    return urllib.request.urlopen(req, timeout=timeout)  # noqa: S310 - solo https


def remote_digest(ref: str, opener: Opener = _open, timeout: float = 15) -> str:
    registry, repo, ref_part = parse_ref(ref)
    if ref_part.startswith("sha256:"):
        return ref_part
    url = f"https://{registry}/v2/{repo}/manifests/{ref_part}"
    headers = {"Accept": MANIFEST_ACCEPT}
    req = urllib.request.Request(url, method="HEAD", headers=headers)
    try:
        resp = opener(req, timeout)
    except urllib.error.HTTPError as e:
        if e.code != 401:
            raise
        token = _anonymous_token(e.headers.get("WWW-Authenticate", ""), opener, timeout)
        headers["Authorization"] = f"Bearer {token}"
        resp = opener(urllib.request.Request(url, method="HEAD", headers=headers), timeout)
    digest = resp.headers.get("Docker-Content-Digest")
    if not digest:
        raise ValueError("il registro non ha restituito il digest")
    return digest


def _anonymous_token(challenge: str, opener: Opener, timeout: float) -> str:
    if not challenge.lower().startswith("bearer "):
        raise ValueError("autenticazione del registro non supportata")
    params = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
    realm = params.pop("realm", None)
    if not realm or not realm.startswith("https://"):
        raise ValueError("realm del registro non valido")
    url = realm + "?" + urllib.parse.urlencode(params)
    with opener(urllib.request.Request(url), timeout) as resp:
        data = json.loads(resp.read().decode())
    return data.get("token") or data["access_token"]


def parse_ps(text: str) -> list[dict[str, Any]]:
    """`docker compose ps --format json`: array JSON o un oggetto per riga."""
    text = text.strip()
    if not text:
        return []
    if text.startswith("["):
        return json.loads(text)
    return [json.loads(line) for line in text.splitlines() if line.strip()]


# --- gestore ---------------------------------------------------------------------


class UpdateManager:
    def __init__(
        self,
        cfg: Config,
        runner: Runner,
        opener: Opener = _open,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        background: bool = True,
    ):
        self.cfg = cfg
        self.runner = runner
        self.opener = opener
        self.sleep = sleep
        self.clock = clock
        self.background = background
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.job: dict[str, Any] = self._load() or {"state": "idle"}

    # -- persistenza

    def _state_file(self) -> str:
        return os.path.join(self.cfg.state_dir, "update.json")

    def _load(self) -> dict[str, Any] | None:
        try:
            with open(self._state_file(), encoding="utf-8") as f:
                job = json.load(f)
        except (OSError, ValueError):
            return None
        if job.get("state") == "running":  # hostd si è fermato a metà
            job["state"] = "interrupted"
        return job

    def _save(self) -> None:
        try:
            os.makedirs(self.cfg.state_dir, exist_ok=True)
            tmp = self._state_file() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.job, f)
            os.replace(tmp, self._state_file())
        except OSError:
            log.warning("impossibile salvare lo stato dell'aggiornamento")

    def _set(self, **kw: Any) -> None:
        with self._lock:
            self.job.update(kw)
            self._save()

    # -- docker

    def _compose(self, *args: str, timeout: float = 120) -> str:
        r = self.runner.run(compose_base(self.cfg) + list(args), timeout=timeout)
        if not r.ok:
            raise HostdError(
                errors.COMMAND_FAILED,
                "Operazione di docker compose non riuscita",
                {"step": args[0], "detail": (r.stderr or r.stdout).strip()[-400:]},
            )
        return r.stdout

    def service_images(self) -> dict[str, str]:
        cfg = json.loads(self._compose("config", "--format", "json"))
        return {name: svc["image"] for name, svc in cfg.get("services", {}).items() if svc.get("image")}

    def _image_id(self, ref: str) -> str | None:
        r = self.runner.run(["docker", "image", "inspect", "--format", "{{.Id}}", ref], timeout=20)
        return r.stdout.strip() if r.ok and r.stdout.strip() else None

    def _repo_digests(self, ref: str) -> list[str]:
        r = self.runner.run(["docker", "image", "inspect", "--format", "{{json .RepoDigests}}", ref], timeout=20)
        if not r.ok:
            return []
        try:
            return [d.split("@", 1)[1] for d in json.loads(r.stdout or "[]") if "@" in d]
        except ValueError:
            return []

    # -- comandi

    def check(self) -> dict[str, Any]:
        services = []
        for name, ref in sorted(self.service_images().items()):
            entry: dict[str, Any] = {"service": name, "image": ref}
            local = self._repo_digests(ref)
            entry["current_digest"] = local[0] if local else None
            try:
                rd = remote_digest(ref, self.opener)
                entry["remote_digest"] = rd
                entry["update_available"] = rd not in local
            except Exception as e:  # noqa: BLE001 - un registro irraggiungibile non blocca gli altri
                entry["remote_digest"] = None
                entry["update_available"] = None
                entry["error"] = str(e)[:200]
            services.append(entry)
        return {
            "checked_at": iso(time.time()),
            "update_available": any(s.get("update_available") for s in services),
            "services": services,
            "last_update": dict(self.job),
        }

    def apply(self) -> dict[str, Any]:
        with self._lock:
            if self.job.get("state") == "running":
                raise HostdError(errors.BUSY, "Un aggiornamento è già in corso")
            self.job = {"state": "running", "step": "start", "started_at": iso(time.time())}
            self._save()
        if self.background:
            self._thread = threading.Thread(target=self._run, daemon=True, name="update")
            self._thread.start()
        else:
            self._run()
        return dict(self.job)

    def _run(self) -> None:
        try:
            self._do_update()
        except HostdError as e:
            self._set(state="failed", finished_at=iso(time.time()), error=e.to_dict())
        except Exception as e:  # noqa: BLE001
            log.exception("aggiornamento fallito")
            self._set(
                state="failed",
                finished_at=iso(time.time()),
                error={"code": errors.INTERNAL_ERROR, "message": str(e)[:200]},
            )

    def _do_update(self) -> None:
        images = self.service_images()
        before = {svc: self._image_id(ref) for svc, ref in images.items()}
        self._set(step="pull")
        self._compose("pull", "--quiet", timeout=1800)
        after = {svc: self._image_id(ref) for svc, ref in images.items()}
        changed = sorted(s for s in images if after[s] != before[s])
        if not changed:
            self._set(state="up_to_date", step="done", finished_at=iso(time.time()), changed=[])
            return
        self._set(step="up", changed=changed)
        self._compose("up", "-d", timeout=900)
        self._set(step="health")
        ok, detail = self.wait_healthy()
        if ok:
            self._set(state="succeeded", step="done", finished_at=iso(time.time()), health=detail)
            return
        log.warning("servizi non sani dopo l'aggiornamento: %s", detail)
        self._set(step="rollback", health=detail)
        for svc in changed:
            old = before.get(svc)
            if old:
                r = self.runner.run(["docker", "tag", old, images[svc]], timeout=30)
                if not r.ok:
                    raise HostdError(
                        errors.COMMAND_FAILED, "Ripristino dell'immagine precedente non riuscito", {"service": svc}
                    )
        self._compose("up", "-d", timeout=900)
        ok2, detail2 = self.wait_healthy()
        self._set(
            state="rolled_back" if ok2 else "rollback_failed",
            step="done",
            finished_at=iso(time.time()),
            health_after_rollback=detail2,
        )

    def wait_healthy(self) -> tuple[bool, dict[str, str]]:
        deadline = self.clock() + self.cfg.health_timeout_s
        status: dict[str, str] = {}
        while True:
            items = parse_ps(self._compose("ps", "--all", "--format", "json", timeout=30))
            status = {}
            bad = False
            pending = False
            for it in items:
                svc = it.get("Service") or it.get("Name", "?")
                state = (it.get("State") or "").lower()
                health = (it.get("Health") or "").lower()
                if state in ("exited", "dead") or health == "unhealthy":
                    status[svc] = health or state
                    bad = True
                elif state == "running" and health in ("", "healthy"):
                    status[svc] = health or "running"
                else:
                    status[svc] = health or state or "unknown"
                    pending = True
            if bad:
                return False, status
            if not pending and items:
                return True, status
            if self.clock() >= deadline:
                return False, status
            self.sleep(3)
