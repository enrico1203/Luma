"""Fixture comuni. I test con il marcatore `mqtt` richiedono un Mosquitto reale
con Dynamic Security: LUMA_TEST_MQTT_HOST, LUMA_TEST_MQTT_PORT,
LUMA_TEST_MQTT_USERNAME, LUMA_TEST_MQTT_PASSWORD (vedi tests/docker/)."""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from luma.app import create_app
from luma.config import Settings

ADMIN = {"username": "anna", "password": "password-lunga-1"}


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "data_dir": tmp_path / "data",
        "secret_key_file": tmp_path / "secrets" / "luma.key",
        "mqtt_enabled": False,
        "mqtt_dynsec": False,
        "wled_enabled": True,
        "hostd_socket": tmp_path / "hostd.sock",
        "hostd_poll_s": 3600,
        "tunnel_token_file": tmp_path / "tunnel" / "token",
        "cloudflared_metrics_url": None,
        "log_json": False,
        "log_level": "WARNING",
        "ws_batch_ms": 5,
        "cookie_secure": "false",
        "history_flush_s": 0.2,
        "public_api_url": "https://api.example.test",
        "public_console_url": "https://console.example.test",
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)  # type: ignore[call-arg]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings, configure_logs=False)
    with TestClient(app, base_url="http://hub.test") as c:
        yield c


def ctx_of(client: TestClient) -> Any:
    return client.app.state.ctx  # type: ignore[attr-defined]


def run(client: TestClient, fn: Callable[..., Any], *args: Any) -> Any:
    """Esegue una coroutine nel ciclo dell'applicazione."""
    return client.portal.call(fn, *args)  # type: ignore[union-attr]


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def setup_admin(client: TestClient) -> dict[str, str]:
    r = client.post("/api/v1/setup/admin", json=ADMIN)
    assert r.status_code == 201, r.text
    return bearer(r.json()["access_token"])


def create_user(client: TestClient, admin: dict[str, str], username: str, role: str, **extra: Any) -> dict[str, str]:
    password = "password-" + username
    r = client.post("/api/v1/users", headers=admin, json={"username": username, "password": password, "role": role,
                                                           **extra})
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return bearer(r.json()["access_token"])


def wait_for(cond: Callable[[], Any], timeout: float = 5.0, interval: float = 0.05) -> Any:
    deadline = time.monotonic() + timeout
    while True:
        value = cond()
        if value:
            return value
        if time.monotonic() > deadline:
            raise AssertionError("condizione non verificata entro il tempo")
        time.sleep(interval)


# --- MQTT reale ----------------------------------------------------------------


def mqtt_env() -> dict[str, Any] | None:
    host = os.environ.get("LUMA_TEST_MQTT_HOST")
    if not host:
        return None
    return {
        "host": host,
        "port": int(os.environ.get("LUMA_TEST_MQTT_PORT", "1883")),
        "username": os.environ.get("LUMA_TEST_MQTT_USERNAME", "backend"),
        "password": os.environ.get("LUMA_TEST_MQTT_PASSWORD", ""),
    }


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if mqtt_env() is None:
        skip = pytest.mark.skip(reason="LUMA_TEST_MQTT_HOST non impostato: serve un Mosquitto reale")
        for item in items:
            if "mqtt" in item.keywords:
                item.add_marker(skip)
