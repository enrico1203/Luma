import asyncio
from types import SimpleNamespace

import pytest
from luma_node.drivers.env_sensors import EnvReading
from luma_node.modules.env_hat import EnvHatModule, humidity_at
from luma_proto.config import EnvHatConfig


def read_with_offset(offset: float) -> dict[str, float]:
    async def ignore(*_args):
        pass

    settings = SimpleNamespace(extreme_low_c=-20, extreme_high_c=60)
    module = EnvHatModule(SimpleNamespace(settings=settings, emit_reading=ignore, emit_event=ignore))
    module.cfg = EnvHatConfig(
        enabled=True, sensors=("temperature", "humidity", "pressure"), temperature_offset_c=offset
    )
    reading = EnvReading({"temperature": 25.4, "humidity": 46.2, "pressure": 1013.0})
    module.driver = SimpleNamespace(read=lambda _sensors: reading)
    return asyncio.run(module.read_once())


def test_offset_corrects_temperature_and_humidity():
    values = read_with_offset(-3.5)
    assert values["temperature"] == 21.9
    assert values["humidity"] == pytest.approx(57.0, abs=0.5)  # più fresco: umidità relativa più alta
    assert values["pressure"] == 1013.0


def test_no_offset_leaves_values_alone():
    assert read_with_offset(0) == {"temperature": 25.4, "humidity": 46.2, "pressure": 1013.0}


def test_humidity_never_above_100():
    assert humidity_at(95, 25, 20) == 100
