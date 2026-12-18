"""Riga di comando: `python -m luma serve|migrate|export-openapi|reset-password`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _serve() -> int:
    import uvicorn

    from luma.app import create_app
    from luma.config import Settings

    settings = Settings()
    app = create_app(settings)
    try:
        import uvloop  # noqa: F401

        loop = "uvloop"
    except ImportError:  # pragma: no cover
        loop = "asyncio"
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        loop=loop,
        http="httptools",
        ws="websockets",
        proxy_headers=False,
        access_log=False,
        server_header=False,
        lifespan="on",
        timeout_graceful_shutdown=10,
    )
    return 0


def _migrate() -> int:
    from luma.config import Settings
    from luma.storage.db import run_migrations_sync

    settings = Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    run_migrations_sync(settings.effective_database_url)
    print("migrazioni applicate")
    return 0


def _reset_password(username: str) -> int:
    """Nuova password per un account, chiesta a terminale. Chiude le sue sessioni."""
    import asyncio
    from getpass import getpass

    from sqlalchemy import select, update

    from luma.auth.passwords import hash_password
    from luma.auth.service import MIN_PASSWORD
    from luma.config import Settings
    from luma.storage.db import create_engine, session_factory, utcnow
    from luma.storage.models import AuthSession, User

    password = getpass("Nuova password: ")
    if len(password) < MIN_PASSWORD:
        print(f"la password deve avere almeno {MIN_PASSWORD} caratteri")
        return 1
    if getpass("Ripeti la password: ") != password:
        print("le due password non coincidono")
        return 1

    async def salva() -> bool:
        engine = create_engine(Settings().effective_database_url)
        try:
            async with session_factory(engine)() as s:
                query = select(User).where(User.username == username.strip().lower())
                user = (await s.execute(query)).scalar_one_or_none()
                if user is None:
                    return False
                user.password_hash = hash_password(password)
                await s.execute(
                    update(AuthSession)
                    .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
                    .values(revoked_at=utcnow(), revoked_reason="user_changed")
                )
                await s.commit()
                return True
        finally:
            await engine.dispose()

    if not asyncio.run(salva()):
        print(f"l'utente {username} non esiste")
        return 1
    print("password cambiata")
    return 0


def _export(path: str | None, check: bool) -> int:
    from luma.api.export_openapi import export

    return export(Path(path) if path else None, check=check)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="luma", description="Backend dell'hub LUMA")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="avvia il server (predefinito)")
    sub.add_parser("migrate", help="applica le migrazioni del database")
    exp = sub.add_parser("export-openapi", help="scrive contracts/openapi.json")
    exp.add_argument("--output")
    exp.add_argument("--check", action="store_true", help="fallisce se il file non coincide")
    reset = sub.add_parser("reset-password", help="nuova password per un account, chiesta a terminale")
    reset.add_argument("username")
    ns = parser.parse_args(argv)
    match ns.cmd:
        case None | "serve":
            return _serve()
        case "migrate":
            return _migrate()
        case "export-openapi":
            return _export(ns.output, ns.check)
        case "reset-password":
            return _reset_password(ns.username)
    return 2


if __name__ == "__main__":
    sys.exit(main())
