"""Stato finto dell'host e scenari pronti.

Gli indirizzi sono nei blocchi riservati alla documentazione (RFC 5737), non
quelli di una rete vera.
"""

from __future__ import annotations

import copy
from typing import Any

DEFAULT_STATE: dict[str, Any] = {
    # Rete
    "ethernet": {
        "present": True,
        "connected": True,
        "interface": "eth0",
        "address": "192.0.2.10/24",
        "speed_mbps": 1000,
    },
    "internet": True,
    "wifi": {
        "hardware": True,  # False: risponde wifi_unavailable
        "unavailable_reason": "no_interface",  # o "disabled_in_config", "network_manager_missing"
        "interface": "wlan0",
        "connected_ssid": None,
        "address": "198.51.100.20/24",
        "autoconnect": True,  # senza cavo si collega da solo a una rete salvata in portata
    },
    "networks": [
        {
            "ssid": "Casa",
            "signal": 82,
            "security": "WPA2",
            "password": "password-di-prova",
            "frequency_mhz": 2437,
            "hidden": False,
        },
        {
            "ssid": "Casa 5G",
            "signal": 64,
            "security": "WPA2 WPA3",
            "password": "password-di-prova",
            "frequency_mhz": 5180,
            "hidden": False,
        },
        {"ssid": "Ospiti", "signal": 47, "security": "open", "password": "", "frequency_mhz": 2462, "hidden": False},
        {
            "ssid": "Vicino di casa",
            "signal": 23,
            "security": "WPA2",
            "password": "non-la-sai-123",
            "frequency_mhz": 2412,
            "hidden": False,
        },
        {
            "ssid": "Rete nascosta",
            "signal": 55,
            "security": "WPA2",
            "password": "nascosta-123",
            "frequency_mhz": 2437,
            "hidden": True,
        },
    ],
    "saved": [],  # SSID salvati (le password restano solo nel simulatore)
    "connect_delay_s": 2.0,
    "scan_delay_s": 0.5,
    "grace_s": 30.0,
    # Display
    "display": {"on": True, "brightness": 80, "brightness_supported": True},
    # Aggiornamenti
    "update": {"available": False, "fail_health": False, "duration_s": 4.0},
    # Host
    "host": {
        "cpu_temp_c": 48.5,
        "uptime_s": 3600,
        "disk_free_gb": 40.0,
        "disk_total_gb": 64.0,
        "mem_total_mb": 8062,
        "mem_available_mb": 6400,
    },
}

# Scenari: modifiche da applicare sopra lo stato predefinito.
SCENARIOS: dict[str, dict[str, Any]] = {
    "normale": {},
    "cavo_staccato": {"ethernet": {"connected": False}},
    "senza_internet": {"internet": False},
    "solo_wifi": {
        "ethernet": {"present": False, "connected": False},
        "wifi": {"connected_ssid": "Casa"},
        "saved": ["Casa"],
    },
    # Nessun collegamento e nessuna rete salvata: il display mostra subito la schermata WiFi.
    "prima_accensione": {"ethernet": {"connected": False}, "saved": [], "wifi": {"connected_ssid": None}},
    "wifi_assente": {"wifi": {"hardware": False, "unavailable_reason": "disabled_in_config"}},
    "aggiornamento_disponibile": {"update": {"available": True}},
    "aggiornamento_fallisce": {"update": {"available": True, "fail_health": True}},
    "luminosita_non_regolabile": {"display": {"brightness_supported": False}},
}


def merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Unione ricorsiva: i dizionari si fondono, il resto si sostituisce."""
    out = copy.deepcopy(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def validate_patch(patch: Any, ref: dict[str, Any] = DEFAULT_STATE, path: str = "") -> None:
    """Rifiuta chiavi sconosciute e tipi sbagliati, così un errore di battitura si vede subito."""
    if not isinstance(patch, dict):
        raise ValueError(f"{path or 'stato'}: serve un oggetto JSON")
    for k, v in patch.items():
        if k not in ref:
            raise ValueError(f"chiave sconosciuta: {path}{k}")
        r = ref[k]
        if isinstance(r, dict):
            validate_patch(v, r, f"{path}{k}.")
        elif r is None or v is None:
            continue
        elif isinstance(r, bool) and not isinstance(v, bool):
            raise ValueError(f"{path}{k}: serve true o false")
        elif (
            isinstance(r, (int, float))
            and not isinstance(r, bool)
            and (isinstance(v, bool) or not isinstance(v, (int, float)))
        ):
            raise ValueError(f"{path}{k}: serve un numero")
        elif isinstance(r, list):
            if not isinstance(v, list):
                raise ValueError(f"{path}{k}: serve un elenco")
            if k == "networks":
                for n in v:
                    if not isinstance(n, dict) or not isinstance(n.get("ssid"), str):
                        raise ValueError("networks: ogni rete deve avere almeno 'ssid'")
        elif isinstance(r, str) and not isinstance(v, str):
            raise ValueError(f"{path}{k}: serve un testo")
