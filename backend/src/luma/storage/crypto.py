"""Chiave principale dell'hub e cifratura dei segreti.

La chiave sta in un file montato (LUMA_SECRET_KEY_FILE), mai nel database.
Da lì si derivano con HKDF chiavi separate per JWT, segreti, CSRF e hash.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path
from typing import Any

import structlog
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

log = structlog.get_logger(__name__)

_VERSION = b"\x01"


def load_or_create_master_key(path: Path, fallback_dir: Path | None = None) -> bytes:
    """Legge la chiave principale. Se il file manca la crea (solo il proprietario la legge).

    Se il percorso non è scrivibile (per esempio /run/secrets in sviluppo) usa
    `fallback_dir/secret.key`.
    """
    candidates = [path]
    if fallback_dir is not None:
        candidates.append(fallback_dir / "secret.key")
    for p in candidates:
        if p.exists():
            raw = p.read_bytes().strip()
            try:
                key = base64.b64decode(raw, validate=True)
            except ValueError:
                key = raw
            if len(key) < 32:
                raise RuntimeError(f"chiave principale troppo corta in {p}")
            return key
    for p in candidates:
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            key = secrets.token_bytes(32)
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(base64.b64encode(key) + b"\n")
            log.warning("secret_key_created", path=str(p))
            return key
        except OSError:
            continue
    raise RuntimeError("impossibile leggere o creare la chiave principale")


class KeyRing:
    def __init__(self, master: bytes) -> None:
        self._master = master
        self.jwt = self.derive(b"luma/jwt")
        self.secrets = self.derive(b"luma/secrets")
        self.csrf = self.derive(b"luma/csrf")
        self.token_hash = self.derive(b"luma/token-hash")
        self.box = SecretBox(self.secrets)

    def derive(self, info: bytes, length: int = 32) -> bytes:
        return HKDF(algorithm=hashes.SHA256(), length=length, salt=None, info=info).derive(self._master)

    def hash_token(self, token: str) -> str:
        """Hash deterministico per token ad alta entropia (refresh, chiavi API, codici)."""
        return hmac.new(self.token_hash, token.encode(), hashlib.sha256).hexdigest()

    def csrf_for(self, session_id: str) -> str:
        mac = hmac.new(self.csrf, session_id.encode(), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(mac).decode().rstrip("=")

    @property
    def master(self) -> bytes:
        return self._master


class SecretBox:
    """AES-256-GCM. Formato: versione (1) | nonce (12) | testo cifrato con tag."""

    def __init__(self, key: bytes) -> None:
        self._aes = AESGCM(key)

    def encrypt(self, data: bytes, aad: bytes = b"") -> bytes:
        nonce = os.urandom(12)
        return _VERSION + nonce + self._aes.encrypt(nonce, data, aad)

    def decrypt(self, blob: bytes, aad: bytes = b"") -> bytes:
        if not blob or blob[:1] != _VERSION:
            raise ValueError("formato cifrato sconosciuto")
        return self._aes.decrypt(blob[1:13], blob[13:], aad)

    def encrypt_json(self, obj: Any, aad: bytes = b"") -> bytes:
        return self.encrypt(json.dumps(obj, separators=(",", ":")).encode(), aad)

    def decrypt_json(self, blob: bytes, aad: bytes = b"") -> Any:
        return json.loads(self.decrypt(blob, aad))
