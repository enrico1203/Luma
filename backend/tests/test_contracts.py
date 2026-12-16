"""Contratti condivisi: openapi.json, schema della configurazione dei nodi, migrazioni."""

import asyncio
import json
from typing import Any

import jsonschema
import pytest
from luma.api.export_openapi import build_schema, default_path, render
from luma.nodes.config import NodeConfig
from pydantic import ValidationError

SCHEMA_PATH = default_path().parent / "schemas" / "node-config.schema.json"


def test_openapi_matches_contract() -> None:
    path = default_path()
    assert path.exists(), f"manca {path}: esegui python -m luma.api.export_openapi"
    assert path.read_text(encoding="utf-8") == render(build_schema()), (
        "contracts/openapi.json non corrisponde al codice: esegui python -m luma.api.export_openapi"
    )


def test_openapi_has_error_model_and_auth() -> None:
    schema = build_schema()
    assert "ErrorResponse" in schema["components"]["schemas"]
    assert set(schema["components"]["securitySchemes"]) == {"bearer", "cookie"}
    paths = schema["paths"]
    for p in (
        "/api/v1/nodes/enroll",
        "/api/v1/nodes/enroll/{claim_id}",
        "/api/v1/devices/{device_id}/commands",
        "/api/v1/auth/login",
        "/api/v1/auth/refresh",
        "/api/v1/system/backup",
        "/api/v1/setup/admin",
        "/api/v1/history",
        "/api/v1/connectors",
        "/api/v1/routines",
    ):
        assert p in paths, p
    params = {p["name"] for p in paths["/api/v1/devices/{device_id}/commands"]["post"]["parameters"]}
    assert "Idempotency-Key" in params


SAMPLES_OK = [
    {"rev": 1, "name": "Ingresso", "uplink": {"type": "mqtt"}, "modules": {}},
    {
        "rev": 12,
        "name": "Giardino",
        "uplink": {"type": "lora", "gateway": "n1"},
        "radio": {"channel": 18, "power_dbm": 13, "air_rate_kbps": 2.4, "network": 1},
        "modules": {
            "env_hat": {
                "enabled": True,
                "sensors": ["temperature", "humidity", "pressure", "illuminance", "voc_index"],
                "interval_s": 60,
                "temperature_offset_c": -1.5,
            },
            "eink": {"enabled": True, "page": "debug", "refresh_s": 300},
            "camera": {"enabled": False},
            "lora_gateway": {"enabled": False},
        },
    },
    {
        "rev": 2,
        "name": "Cam",
        "uplink": {"type": "mqtt"},
        "modules": {"camera": {"enabled": True, "resolution": "480p", "ignore_zones": [[0, 0, 0.5, 0.5]]}},
    },
]
SAMPLES_BAD = [
    {"rev": 0, "name": "x", "uplink": {"type": "mqtt"}, "modules": {}},
    {"rev": 1, "name": "", "uplink": {"type": "mqtt"}, "modules": {}},
    {"rev": 1, "name": "x", "uplink": {"type": "lora"}, "modules": {}},
    {"rev": 1, "name": "x", "uplink": {"type": "wifi"}, "modules": {}},
    {"rev": 1, "name": "x", "uplink": {"type": "mqtt"}, "modules": {"env_hat": {"sensors": ["co2"]}}},
    {"rev": 1, "name": "x", "uplink": {"type": "mqtt"}, "modules": {"eink": {"refresh_s": 10}}},
    {"rev": 1, "name": "x", "uplink": {"type": "mqtt"}, "radio": {"power_dbm": 22}, "modules": {}},
    {"rev": 1, "name": "x", "uplink": {"type": "mqtt"}, "modules": {}, "extra": 1},
    {"rev": 1, "name": "x", "uplink": {"type": "mqtt"}, "modules": {"camera": {"ignore_zones": [[0, 0, 2, 1]]}}},
]


@pytest.mark.parametrize("sample", SAMPLES_OK)
def test_node_config_accepted_by_both(sample: dict) -> None:
    schema = json.loads(SCHEMA_PATH.read_text())
    jsonschema.validate(sample, schema)
    dumped = NodeConfig(**sample).model_dump(mode="json", exclude_none=True)
    jsonschema.validate(dumped, schema)


@pytest.mark.parametrize("sample", SAMPLES_BAD)
def test_node_config_rejected_by_both(sample: dict) -> None:
    schema = json.loads(SCHEMA_PATH.read_text())
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(sample, schema)
    with pytest.raises(ValidationError):
        NodeConfig(**sample)


def test_migrations_match_models() -> None:
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from conftest import new_database
    from luma.storage.db import _upgrade, create_engine
    from luma.storage.models import Base

    def compare(conn: Any) -> list[Any]:
        return compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)

    async def migrate_and_compare(url: str) -> list[Any]:
        engine = create_engine(url)
        async with engine.begin() as conn:
            await conn.run_sync(_upgrade)
        async with engine.connect() as conn:
            diff = await conn.run_sync(compare)
        await engine.dispose()
        return diff

    diff = asyncio.run(migrate_and_compare(new_database()))
    assert diff == [], f"i modelli sono cambiati senza una migrazione: {diff}"
