"""Riga di comando: `python -m luma serve|migrate|export-openapi|dynsec-init`."""

from __future__ import annotations

import argparse
import os
import secrets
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
        app, host=settings.host, port=settings.port, loop=loop, http="httptools", ws="websockets",
        proxy_headers=False, access_log=False, server_header=False, lifespan="on",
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


def _export(path: str | None, check: bool) -> int:
    from luma.api.export_openapi import export

    return export(Path(path) if path else None, check=check)


def _dynsec_init(path: str) -> int:
    from luma.nodes.dynsec import write_bootstrap

    password = os.environ.get("LUMA_MQTT_PASSWORD") or secrets.token_urlsafe(24)
    write_bootstrap(Path(path), password)
    print(f"creato {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="luma", description="Backend dell'hub LUMA")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="avvia il server (predefinito)")
    sub.add_parser("migrate", help="applica le migrazioni del database")
    exp = sub.add_parser("export-openapi", help="scrive contracts/openapi.json")
    exp.add_argument("--output")
    exp.add_argument("--check", action="store_true", help="fallisce se il file non coincide")
    dyn = sub.add_parser("dynsec-init", help="file iniziale di Dynamic Security (solo per prove)")
    dyn.add_argument("path")
    ns = parser.parse_args(argv)
    match ns.cmd:
        case None | "serve":
            return _serve()
        case "migrate":
            return _migrate()
        case "export-openapi":
            return _export(ns.output, ns.check)
        case "dynsec-init":
            return _dynsec_init(ns.path)
    return 2


if __name__ == "__main__":
    sys.exit(main())
