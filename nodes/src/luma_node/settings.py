"""Impostazioni locali del nodo: file ``/etc/luma-node/node.toml`` più variabili d'ambiente.

Queste impostazioni descrivono l'hardware e l'ambiente, non il comportamento:
quello arriva dall'hub con la configurazione a revisioni.

Variabili d'ambiente (hanno la precedenza sul file):

``LUMA_DATA_DIR``         cartella dei dati
``LUMA_HUB_URL``          indirizzo dell'hub se mDNS e ``luma.local`` non rispondono
``LUMA_DRIVERS``          ``real`` oppure ``sim``
``LUMA_SIM_LORA``         ``host:porta`` del canale ``sim-lora`` (vuoto = nessuna radio)
``LUMA_EINK``             ``png``, ``none``, ``waveshare-2in13b-v4``
``LUMA_EINK_DIR``         cartella delle immagini di ``sim-eink``
``LUMA_EINK_SIZE``        per esempio ``250x122``
``LUMA_SERIAL``           porta seriale del modulo LoRa
``LUMA_INTERVAL_SCALE``   moltiplica gli intervalli (solo prove, per esempio 0.05)
``LUMA_SIM_CAMERA_VIDEO`` video che fa da telecamera simulata
``LUMA_SIM_ERROR_RATE``   probabilità di errore dei sensori simulati
``LUMA_SIM_SEED``         seme dei valori simulati
``LUMA_WIFI_OFF``         ``false`` per lasciare acceso il WiFi di un nodo solo LoRa
``LUMA_LOG_LEVEL``        ``INFO``, ``DEBUG``...

Identità preimpostata, per i nodi simulati che saltano l'abbinamento:
``LUMA_NODE_ID``, ``LUMA_MQTT_HOST``, ``LUMA_MQTT_PORT``, ``LUMA_MQTT_USERNAME``,
``LUMA_MQTT_PASSWORD``, ``LUMA_LORA_NETWORK``, ``LUMA_LORA_ADDR``,
``LUMA_LORA_KEY_B64``, ``LUMA_CONFIG_JSON`` (configurazione iniziale).
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

__all__ = ["Settings", "Timing"]

DEFAULT_CONFIG_FILE = "/etc/luma-node/node.toml"

# chiavi delle sezioni del file TOML -> attributi
SECTION_KEYS = {
    "radio": {"serial": "serial", "baud": "serial_baud", "m0_pin": "m0_pin", "m1_pin": "m1_pin"},
    "eink": {"driver": "eink", "dir": "eink_dir", "width": "eink_width", "height": "eink_height"},
    "sensors": {"i2c_bus": "i2c_bus", "extreme_low_c": "extreme_low_c", "extreme_high_c": "extreme_high_c"},
    "sim": {
        "lora": "sim_lora",
        "camera_video": "sim_camera_video",
        "error_rate": "sim_error_rate",
        "seed": "sim_seed",
        "disconnect_every_s": "sim_disconnect_every_s",
        "disconnect_for_s": "sim_disconnect_for_s",
        "interval_scale": "interval_scale",
    },
}


@dataclass
class Timing:
    """Tempi del protocollo radio e dei moduli. I valori predefiniti sono quelli reali."""

    ack_timeout_s: float = 6.0
    ack_retries: int = 3
    offline_probe_min_s: float = 60.0
    offline_probe_max_s: float = 120.0  # il ponte riacceso deve sentire il nodo in fretta
    presence_interval_s: float = 600.0
    radio_trial_s: float = 600.0  # piano, sezione 10: 10 minuti
    radio_probe_s: float = 30.0
    downlink_retry_s: float = 8.0
    downlink_retries: int = 4
    gateway_stats_s: float = 60.0
    state_interval_s: float = 300.0
    peer_offline_s: float = 1800.0
    peer_silent_s: float = 300.0  # silenzio minimo prima di dire che la radio è persa
    ack_every: int = 10  # piano, sezione 11: conferma ogni dieci letture


@dataclass
class Settings:
    data_dir: str = "/var/lib/luma-node"
    hub_url: str = ""
    drivers: str = "real"
    sim_lora: str = ""
    sim_camera_video: str = "/opt/sim-camera/video.mp4"
    serial: str = "/dev/serial0"
    serial_baud: int = 9600
    m0_pin: int = 22
    m1_pin: int = 27
    i2c_bus: int = 1
    eink: str = "png"
    eink_dir: str = ""
    eink_width: int = 250  # provvisorio, H-08
    eink_height: int = 122
    interval_scale: float = 1.0
    wifi_off: bool = True  # spegne il WiFi di un nodo LoRa dopo la prima conferma via radio
    sim_error_rate: float = 0.0
    sim_seed: int | None = None
    sim_disconnect_every_s: float = 0.0
    sim_disconnect_for_s: float = 0.0
    log_level: str = "INFO"
    extreme_low_c: float = 0.5  # provvisorio: gelo vicino
    extreme_high_c: float = 38.0
    hardware: str = ""
    timing: Timing = field(default_factory=Timing)
    preset_identity: dict[str, Any] | None = None

    @classmethod
    def load(cls, path: str | None = None, env: dict[str, str] | None = None) -> Settings:
        env = dict(os.environ if env is None else env)
        s = cls()
        file = Path(path or env.get("LUMA_NODE_CONFIG", DEFAULT_CONFIG_FILE))
        if file.exists():
            with open(file, "rb") as fh:
                data = tomllib.load(fh)
            s._apply(data.get("node", {}))
            for section, keys in SECTION_KEYS.items():
                sec = data.get(section, {})
                s._apply({keys[k]: v for k, v in sec.items() if k in keys})
            for k, v in data.get("timing", {}).items():
                if hasattr(s.timing, k):
                    setattr(s.timing, k, type(getattr(s.timing, k))(v))
        mapping = {
            "LUMA_DATA_DIR": "data_dir",
            "LUMA_HUB_URL": "hub_url",
            "LUMA_DRIVERS": "drivers",
            "LUMA_SIM_LORA": "sim_lora",
            "LUMA_SIM_CAMERA_VIDEO": "sim_camera_video",
            "LUMA_SERIAL": "serial",
            "LUMA_EINK": "eink",
            "LUMA_EINK_DIR": "eink_dir",
            "LUMA_INTERVAL_SCALE": "interval_scale",
            "LUMA_SIM_ERROR_RATE": "sim_error_rate",
            "LUMA_SIM_SEED": "sim_seed",
            "LUMA_WIFI_OFF": "wifi_off",
            "LUMA_LOG_LEVEL": "log_level",
            "LUMA_HARDWARE": "hardware",
        }
        for var, attr in mapping.items():
            if env.get(var, "") != "":
                s._apply({attr: env[var]})
        if size := env.get("LUMA_EINK_SIZE"):
            w, _, h = size.lower().partition("x")
            s.eink_width, s.eink_height = int(w), int(h)
        if env.get("LUMA_NODE_ID"):
            s.preset_identity = {
                "node_id": env["LUMA_NODE_ID"],
                "mqtt_host": env.get("LUMA_MQTT_HOST", ""),
                "mqtt_port": env.get("LUMA_MQTT_PORT", "1883"),
                "mqtt_username": env.get("LUMA_MQTT_USERNAME", ""),
                "mqtt_password": env.get("LUMA_MQTT_PASSWORD", ""),
                "lora_network": env.get("LUMA_LORA_NETWORK", ""),
                "lora_addr": env.get("LUMA_LORA_ADDR", ""),
                "lora_key_b64": env.get("LUMA_LORA_KEY_B64", ""),
                "config_json": env.get("LUMA_CONFIG_JSON", ""),
            }
        return s

    def _apply(self, data: dict[str, Any]) -> None:
        types = {f.name: f.type for f in fields(self)}
        for key, value in data.items():
            attr = key
            if attr not in types or attr in ("timing", "preset_identity"):
                continue
            current = getattr(self, attr)
            if attr == "sim_seed":
                setattr(self, attr, None if value in ("", None) else int(value))
            elif isinstance(current, bool):
                setattr(self, attr, str(value).lower() in ("1", "true", "yes", "si", "sì"))
            elif isinstance(current, int):
                setattr(self, attr, int(value))
            elif isinstance(current, float):
                setattr(self, attr, float(value))
            else:
                setattr(self, attr, str(value))

    @property
    def simulated(self) -> bool:
        return self.drivers == "sim"
