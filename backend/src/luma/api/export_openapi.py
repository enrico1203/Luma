"""Esporta lo schema OpenAPI in contracts/openapi.json.

    python -m luma.api.export_openapi            scrive il file
    python -m luma.api.export_openapi --check    fallisce se il file è diverso

Il percorso predefinito è <repo>/contracts/openapi.json, oppure LUMA_OPENAPI_PATH.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any


def default_path() -> Path:
    env = os.environ.get("LUMA_OPENAPI_PATH")
    if env:
        return Path(env)
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "contracts").is_dir():
            return parent / "contracts" / "openapi.json"
    return Path.cwd() / "contracts" / "openapi.json"


def build_schema() -> dict[str, Any]:
    from luma.app import create_app
    from luma.config import Settings

    app = create_app(Settings(_env_file=None, mqtt_enabled=False), configure_logs=False)  # type: ignore[call-arg]
    return app.openapi()


def render(schema: dict[str, Any]) -> str:
    return json.dumps(schema, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def export(path: Path | None = None, *, check: bool = False) -> int:
    path = path or default_path()
    text = render(build_schema())
    if check:
        current = path.read_text(encoding="utf-8") if path.exists() else ""
        if current != text:
            print(f"{path} non corrisponde al codice: esegui python -m luma.api.export_openapi", file=sys.stderr)
            return 1
        print(f"{path} aggiornato")
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"scritto {path}")
    return 0


if __name__ == "__main__":
    sys.exit(export(check="--check" in sys.argv[1:]))
