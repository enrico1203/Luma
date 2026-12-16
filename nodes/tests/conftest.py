import asyncio
import base64
import copy
import os
from pathlib import Path

import pytest
from luma_node.drivers.env_sim import SimEnvSensors
from luma_node.drivers.factory import Drivers
from luma_node.identity import Identity
from luma_node.runtime import NodeRuntime
from luma_node.settings import Settings, Timing
from luma_node.storage import DataDir, write_json
from luma_node.system import SimSystem
from luma_node.uplink.mqtt_client import MemoryBroker, MemoryMqttClient
from luma_proto.enroll import LoraCredentials, MqttCredentials

KEY_N2 = bytes(range(16))
KEY_N3 = bytes(range(16, 32))

N1_CONFIG = {
    "rev": 1,
    "name": "Ingresso",
    "uplink": {"type": "mqtt"},
    "radio": {"channel": 18, "air_rate_kbps": 9.6, "network": 1},
    "modules": {
        "lora_gateway": {"enabled": True},
        "eink": {"enabled": True, "page": "debug"},
        "camera": {"enabled": True},
    },
}

N2_CONFIG = {
    "rev": 1,
    "name": "Giardino",
    "uplink": {"type": "lora", "gateway": "n1"},
    "radio": {"channel": 18, "air_rate_kbps": 9.6, "network": 1},
    "modules": {
        "env_hat": {"enabled": True, "sensors": ["temperature", "humidity"], "interval_s": 60},
        "eink": {"enabled": True, "page": "normal"},
    },
}


def run(coro, timeout=60):
    return asyncio.run(asyncio.wait_for(coro, timeout))


def fast_timing(**over) -> Timing:
    t = Timing(
        ack_timeout_s=10,  # x scala 0.01 = 0,1 s (minimo 0,2)
        ack_retries=3,
        offline_probe_min_s=30,
        offline_probe_max_s=100,
        presence_interval_s=600,
        radio_trial_s=3,
        radio_probe_s=20,
        downlink_retry_s=20,
        downlink_retries=4,
        gateway_stats_s=50,
        state_interval_s=100,
        peer_offline_s=1000,
    )
    for k, v in over.items():
        setattr(t, k, v)
    return t


def make_settings(tmp: Path, name: str, scale: float = 0.01, **over) -> Settings:
    s = Settings(
        data_dir=str(tmp / name),
        drivers="sim",
        eink="png",
        eink_dir=str(tmp / name / "eink"),
        interval_scale=scale,
        sim_seed=1,
    )
    s.timing = over.pop("timing", fast_timing())
    for k, v in over.items():
        setattr(s, k, v)
    return s


class NodeHarness:
    """Un nodo nello stesso processo, con broker in memoria e canale radio simulato."""

    def __init__(
        self,
        tmp,
        node_id,
        broker,
        channel=None,
        config=None,
        mqtt=True,
        lora_addr=None,
        key=None,
        env=None,
        scale=0.01,
        hub_url=None,
        **settings_over,
    ):
        self.settings = make_settings(tmp, node_id, scale=scale, **settings_over)
        self.data = DataDir(Path(self.settings.data_dir))
        self.identity = Identity(
            node_id,
            MqttCredentials("broker", 1883, node_id, "x") if mqtt else None,
            LoraCredentials(1, lora_addr, key) if lora_addr else None,
            hub_url=hub_url,
            api_token="token-di-prova" if hub_url else None,
        )
        if config is not None:
            write_json(self.data.config, copy.deepcopy(config))
        self.broker = broker
        self.channel = channel
        self.env = env or SimEnvSensors(seed=3)
        self.drivers = Drivers(self.settings, sim_channel=channel, env_override=self.env)
        self.system = SimSystem()
        self.rt: NodeRuntime | None = None
        self.clients: list[MemoryMqttClient] = []

    def factory(self, runtime, will):
        c = MemoryMqttClient(self.broker, runtime.node_id, will)
        self.clients.append(c)
        return c

    async def start(self) -> NodeRuntime:
        self.rt = NodeRuntime(
            self.settings, self.identity, self.data, self.drivers, self.system, mqtt_factory=self.factory
        )
        await self.rt.start()
        return self.rt

    async def stop(self) -> None:
        if self.rt:
            await self.rt.stop()
            self.rt = None

    async def restart(self) -> NodeRuntime:
        await self.stop()
        return await self.start()


async def wait_for(pred, timeout=10.0, interval=0.02):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while loop.time() < end:
        if pred():
            return True
        await asyncio.sleep(interval)
    raise AssertionError("condizione non raggiunta entro il tempo")


def peers_msg(*peers):
    return {"network": 1, "peers": [{"id": i, "addr": a, "key": base64.b64encode(k).decode()} for i, a, k in peers]}


@pytest.fixture
def broker():
    return MemoryBroker()


@pytest.fixture(autouse=True)
def _no_proxy_env(monkeypatch):
    for var in list(os.environ):
        if var.startswith("LUMA_"):
            monkeypatch.delenv(var, raising=False)
