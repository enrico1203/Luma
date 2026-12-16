"""Backup cifrato scaricabile e ripristino.

Formato del file:

    LUMABK1\\n
    <intestazione JSON>\\n          kdf scrypt, sale, data, versione
    <nonce 12 byte><AES-256-GCM>   dati: tar.gz con luma.dump e manifest.json

L'intestazione è anche dato autenticato. La chiave si ricava dalla frase scelta
dall'utente. Il backup contiene il database (``pg_dump`` in formato custom) e
la chiave principale dell'hub, così il ripristino su un hub nuovo può
ricifrare i segreti dei connettori e le chiavi radio con la chiave locale.

Il ripristino prepara i file in <data_dir>/restore/ e li applica al riavvio
del backend, prima delle migrazioni, con ``pg_restore``.
"""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
import tarfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import structlog
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine

from luma.errors import LumaError
from luma.storage.crypto import KeyRing

log = structlog.get_logger(__name__)

MAGIC = b"LUMABK1\n"
SCRYPT_N = 2**15
SCRYPT_R = 8
SCRYPT_P = 1
MIN_PASSPHRASE = 8
MAX_BACKUP_BYTES = 512 * 1024 * 1024
FILES = {"luma.dump", "manifest.json"}


def _derive(passphrase: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return Scrypt(salt=salt, length=32, n=n, r=r, p=p).derive(passphrase.encode())


def _check_passphrase(passphrase: str) -> None:
    if len(passphrase) < MIN_PASSPHRASE:
        raise LumaError(
            "validation_error", "La frase di cifratura deve avere almeno 8 caratteri", details={"field": "passphrase"}
        )


def _pg_command(args: list[str], db_url: str) -> subprocess.CompletedProcess[bytes]:
    """Esegue pg_dump o pg_restore. La password passa nell'ambiente, non nella riga di comando."""
    url = make_url(db_url)
    env = {**os.environ, "PGPASSWORD": url.password or ""}
    dsn = url.set(drivername="postgresql", password=None).render_as_string(hide_password=False)
    return subprocess.run([*args, "--dbname", dsn], env=env, capture_output=True, check=False)


def dump_database(db_url: str) -> bytes:
    r = _pg_command(["pg_dump", "--format=custom", "--no-owner"], db_url)
    if r.returncode != 0:
        log.error("backup_dump_failed", error=r.stderr.decode(errors="replace")[-500:])
        raise LumaError("backup_failed")
    return r.stdout


def create_backup(dump: bytes, keys: KeyRing, passphrase: str, version: str) -> bytes:
    _check_passphrase(passphrase)
    created = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    manifest = {
        "format": 2,
        "created_at": created,
        "version": version,
        "master_key_b64": base64.b64encode(keys.master).decode(),
    }
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in (("luma.dump", dump), ("manifest.json", json.dumps(manifest).encode())):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    salt = os.urandom(16)
    header = json.dumps(
        {
            "v": 1,
            "kdf": "scrypt",
            "n": SCRYPT_N,
            "r": SCRYPT_R,
            "p": SCRYPT_P,
            "salt": base64.b64encode(salt).decode(),
            "created_at": created,
            "version": version,
        },
        separators=(",", ":"),
    ).encode()
    key = _derive(passphrase, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    nonce = os.urandom(12)
    return MAGIC + header + b"\n" + nonce + AESGCM(key).encrypt(nonce, buf.getvalue(), header)


def _parse(blob: bytes, passphrase: str) -> tuple[dict[str, Any], bytes]:
    if len(blob) > MAX_BACKUP_BYTES or not blob.startswith(MAGIC):
        raise LumaError("backup_invalid")
    rest = blob[len(MAGIC) :]
    nl = rest.find(b"\n")
    if nl <= 0 or nl > 4096:
        raise LumaError("backup_invalid")
    header_raw = rest[:nl]
    try:
        header = json.loads(header_raw)
        salt = base64.b64decode(header["salt"])
        n, r, p = int(header["n"]), int(header["r"]), int(header["p"])
    except (ValueError, KeyError, TypeError) as exc:
        raise LumaError("backup_invalid") from exc
    if header.get("kdf") != "scrypt" or not (2**10 <= n <= 2**20) or r > 16 or p > 4:
        raise LumaError("backup_invalid")
    body = rest[nl + 1 :]
    if len(body) < 12 + 16:
        raise LumaError("backup_invalid")
    key = _derive(passphrase, salt, n, r, p)
    try:
        payload = AESGCM(key).decrypt(body[:12], body[12:], header_raw)
    except InvalidTag as exc:
        raise LumaError("backup_passphrase_wrong") from exc
    return header, payload


def stage_restore(blob: bytes, passphrase: str, data_dir: Path) -> dict[str, Any]:
    """Controlla il backup e lo mette in <data_dir>/restore/, pronto per il prossimo avvio."""
    header, payload = _parse(blob, passphrase)
    try:
        with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as tar:
            members = {m.name: m for m in tar.getmembers()}
            if set(members) != FILES or not all(m.isfile() for m in members.values()):
                raise LumaError("backup_invalid")
            files = {name: tar.extractfile(m).read() for name, m in members.items()}  # type: ignore[union-attr]
        manifest = json.loads(files["manifest.json"])
        base64.b64decode(manifest["master_key_b64"], validate=True)
    except (tarfile.TarError, ValueError, KeyError, OSError) as exc:
        raise LumaError("backup_invalid") from exc

    staging = data_dir / "restore"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    for name, data in files.items():
        (staging / name).write_bytes(data)
    # pg_restore --list legge solo l'indice: basta a capire se il dump è valido.
    if subprocess.run(["pg_restore", "--list", str(staging / "luma.dump")], capture_output=True).returncode != 0:
        shutil.rmtree(staging, ignore_errors=True)
        raise LumaError("backup_invalid")
    log.warning("restore_staged", created_at=header.get("created_at"))
    return {"created_at": header.get("created_at"), "version": header.get("version")}


async def apply_staged_restore(engine: AsyncEngine, db_url: str, keys: KeyRing, data_dir: Path) -> bool:
    """All'avvio, prima delle migrazioni: carica il database preparato da stage_restore."""
    staging = data_dir / "restore"
    dump = staging / "luma.dump"
    if not dump.exists():
        return False
    manifest = json.loads((staging / "manifest.json").read_text())
    r = _pg_command(["pg_restore", "--clean", "--if-exists", "--no-owner", "--single-transaction", str(dump)], db_url)
    if r.returncode != 0:
        log.error("restore_failed", error=r.stderr.decode(errors="replace")[-500:])
        raise LumaError("backup_invalid")
    await _reencrypt(engine, KeyRing(base64.b64decode(manifest["master_key_b64"])), keys)
    shutil.rmtree(staging, ignore_errors=True)
    log.warning("restore_applied", created_at=manifest.get("created_at"))
    return True


async def _reencrypt(engine: AsyncEngine, old: KeyRing, new: KeyRing) -> None:
    """Ricifra con la chiave di questo hub i dati cifrati con quella del backup."""
    if old.master == new.master:
        return
    async with engine.begin() as conn:
        rows = await conn.execute(text("SELECT id, secrets_enc FROM connectors WHERE secrets_enc IS NOT NULL"))
        for cid, blob in rows.all():
            aad = f"connector:{cid}".encode()
            await conn.execute(
                text("UPDATE connectors SET secrets_enc = :b WHERE id = :id"),
                {"b": new.box.encrypt(old.box.decrypt(blob, aad), aad), "id": cid},
            )
        rows = await conn.execute(text("SELECT id, lora_key_enc FROM nodes WHERE lora_key_enc IS NOT NULL"))
        for nid, blob in rows.all():
            aad = nid.encode()
            await conn.execute(
                text("UPDATE nodes SET lora_key_enc = :b WHERE id = :id"),
                {"b": new.box.encrypt(old.box.decrypt(blob, aad), aad), "id": nid},
            )
        # credenziali di abbinamento in sospeso e sessioni non servono più
        await conn.execute(text("UPDATE enrollment_claims SET credentials_enc = NULL, status = 'expired'"))
        await conn.execute(
            text("UPDATE sessions SET revoked_at = now(), revoked_reason = 'restore' WHERE revoked_at IS NULL")
        )
