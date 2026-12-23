import copy
import random

import pytest

BASE_CONFIG = {
    "rev": 12,
    "name": "Giardino",
    "uplink": {"type": "lora", "gateway": "n1"},
    "radio": {"channel": 18, "power_dbm": 13, "air_rate_kbps": 2.4, "network": 1},
    "modules": {
        "env_hat": {
            "enabled": True,
            "sensors": ["temperature", "humidity", "pressure", "illuminance", "voc_index"],
            "interval_s": 60,
        },
        "eink": {"enabled": True, "page": "debug", "refresh_s": 300},
        "camera": {"enabled": False},
        "lora_gateway": {"enabled": False},
    },
}


@pytest.fixture
def base_config():
    return copy.deepcopy(BASE_CONFIG)


SENSORS = ["temperature", "humidity", "pressure", "illuminance", "uv_index", "voc_index"]


def random_config(rng: random.Random, rev: int = 1) -> dict:
    cfg = {"rev": rev, "name": rng.choice(["Giardino", "Ingresso", "Nodo è", "x" * 32])}
    cfg["uplink"] = {"type": "mqtt"} if rng.random() < 0.5 else {"type": "lora", "gateway": rng.choice(["n1", "n7"])}
    if rng.random() < 0.7:
        radio = {}
        for key, choices in {
            "channel": list(range(0, 84)),
            "power_dbm": [10, 13],
            "air_rate_kbps": [0.3, 1.2, 2.4, 4.8, 9.6, 19.2, 38.4, 62.5],
            "network": list(range(256)),
        }.items():
            if rng.random() < 0.7:
                radio[key] = rng.choice(choices)
        cfg["radio"] = radio
    modules = {}
    if rng.random() < 0.8:
        env = {"enabled": rng.random() < 0.5}
        if rng.random() < 0.8:
            env["sensors"] = rng.sample(SENSORS, rng.randint(0, len(SENSORS)))
        if rng.random() < 0.5:
            env["interval_s"] = rng.randint(10, 3600)
        if rng.random() < 0.3:
            env["temperature_offset_c"] = rng.choice([-1.5, 0, 0.25, 2, -9.999])
        modules["env_hat"] = env
    if rng.random() < 0.8:
        modules["eink"] = {
            k: v
            for k, v in {
                "enabled": rng.random() < 0.5,
                "page": rng.choice(["normal", "status", "debug", "pairing", "error"]),
                "refresh_s": rng.randint(60, 86400),
            }.items()
            if rng.random() < 0.7
        }
    if rng.random() < 0.5:
        cam = {"enabled": rng.random() < 0.5}
        if rng.random() < 0.5:
            cam["ignore_zones"] = [[round(rng.random(), 3) for _ in range(4)] for _ in range(rng.randint(0, 3))]
        if rng.random() < 0.5:
            cam["resolution"] = rng.choice(["480p", "720p"])
        modules["camera"] = cam
    if rng.random() < 0.5:
        modules["lora_gateway"] = {"enabled": rng.random() < 0.5} if rng.random() < 0.8 else {}
    cfg["modules"] = modules
    return cfg
