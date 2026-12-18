"""Configurazione del backend, letta dalle variabili d'ambiente con prefisso LUMA_.

L'elenco completo con i valori predefiniti è documentato in backend/README.md.
"""

from __future__ import annotations

import json
from functools import cached_property
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url

# Nomi delle animazioni usati dall'interfaccia -> id dell'effetto WLED (fx).
# Valori provvisori presi dall'elenco degli effetti di WLED 0.15: vanno
# verificati sull'ESP32 reale e si cambiano con LUMA_WLED_EFFECTS.
DEFAULT_WLED_EFFECTS: dict[str, int] = {
    "tinta": 0,  # Solid
    "respiro": 2,  # Breathe
    "arcobaleno": 9,  # Rainbow
    "scia": 10,  # Scan
    "onda": 67,  # Colorwaves
    "scintille": 20,  # Sparkle
    "fuoco": 66,  # Fire 2012
    "tramonto": 104,  # Sunrise
    "suono": 139,  # effetto audio-reattivo (WLED Sound Reactive)
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LUMA_", extra="ignore")

    # Generale
    host: str = "0.0.0.0"
    port: int = 8000
    env: str = Field("production", description="production, development o test")
    data_dir: Path = Path("/data")
    # PostgreSQL (D-04). La password sta in un file, montato come segreto.
    database_url: str = "postgresql+asyncpg://luma@db:5432/luma"
    database_password_file: Path | None = Path("/run/secrets/db_password")
    secret_key_file: Path = Path("/run/secrets/luma_secret_key")
    log_level: str = "INFO"
    log_json: bool = True
    timezone: str = "Europe/Rome"

    # Indirizzi pubblici (tramite cloudflared)
    # Indirizzo pubblico, tramite cloudflared: console su /, API su /api/v1 (D-11).
    public_url: str = "https://luma.nuvola.zip"
    allowed_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # Accesso
    access_ttl_s: int = 900
    refresh_ttl_days: int = 30
    cookie_secure: str = Field("auto", description="auto (segue X-Forwarded-Proto), true o false")
    trust_listener_header: bool = True
    pairing_code_ttl_s: int = 300
    kiosk_unlock_ttl_s: int = 600

    # MQTT
    mqtt_enabled: bool = True
    mqtt_host: str = "mqtt"
    mqtt_port: int = 1883
    mqtt_username: str = "backend"
    mqtt_password: str | None = None
    mqtt_password_file: Path | None = None
    mqtt_client_id: str = "luma-backend"
    mqtt_dynsec: bool = True
    mqtt_public_host: str = "luma.local"
    mqtt_public_port: int = 1883

    # Nodi
    node_command_timeout_s: int = 30
    node_lora_command_timeout_s: int = 180
    node_stale_s: int = 900
    lora_network: int = 1
    enroll_ttl_s: int = 900
    motion_clear_s: int = 60

    # WLED
    wled_enabled: bool = True
    wled_topic: str = "luma/led"
    wled_device_id: str = "led"
    wled_device_name: str = "Striscia LED"
    wled_effects: Annotated[dict[str, int], NoDecode] = Field(default_factory=lambda: dict(DEFAULT_WLED_EFFECTS))
    device_command_timeout_s: int = 10

    # Storico
    history_flush_s: float = 10.0
    history_flush_max: int = 500
    history_raw_days: int = 30
    history_15m_days: int = 365

    # Sistema
    hostd_socket: Path = Path("/run/luma/hostd.sock")
    hostd_timeout_s: float = 10.0
    hostd_poll_s: float = 15.0
    # Le metriche arrivano tramite Caddy: il backend non sta sulla rete del tunnel.
    cloudflared_metrics_url: str | None = "http://web:8083"
    tunnel_token_file: Path = Path("/run/luma-tunnel/token")

    # Video: go2rtc, sulla rete interna
    media_url: str = "http://media:1984"
    # Webcam USB dell'hub (es. /dev/video0), letta da go2rtc. Vuota: nessuna.
    hub_camera: str = ""
    # Movimento, persone, mani e gesti della webcam dell'hub
    vision_url: str = "http://vision:8094"
    clips_max_mb: int = 10_000

    # "Hey Luma": servizio voice, sulla rete interna
    voice_url: str = "http://voice:8093"

    # WebSocket
    ws_batch_ms: int = 50
    ws_buffer_size: int = 5000

    @field_validator("wled_effects", mode="before")
    @classmethod
    def _parse_effects(cls, v: Any) -> Any:
        if isinstance(v, str):
            return json.loads(v)
        return v

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _parse_origins(cls, v: Any) -> Any:
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                return json.loads(v)
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @cached_property
    def effective_database_url(self) -> str:
        """URL completo, con la password letta dal file se c'è."""
        url = make_url(self.database_url)
        if self.database_password_file and self.database_password_file.exists():
            url = url.set(password=self.database_password_file.read_text().strip())
        return url.render_as_string(hide_password=False)

    def mqtt_secret(self) -> str | None:
        if self.mqtt_password_file and self.mqtt_password_file.exists():
            return self.mqtt_password_file.read_text().strip()
        return self.mqtt_password


def load_settings(**overrides: Any) -> Settings:
    return Settings(**overrides)
