import json
from pathlib import Path

import pytest

from luma_proto.config import NodeConfig
from luma_proto.schema import ValidationError, iter_errors, load_schema, validate_config

REPO = Path(__file__).resolve().parents[2]


def test_schema_copy_matches_contract():
    contract = REPO / "contracts" / "schemas" / "node-config.schema.json"
    if not contract.exists():
        pytest.skip("contracts/ non disponibile")
    assert json.loads(contract.read_text()) == load_schema()


def test_valid_config(base_config):
    assert iter_errors(base_config) == []
    cfg = NodeConfig.from_dict(base_config)
    assert cfg.env_hat.interval_s == 60
    assert cfg.radio.channel == 18
    assert cfg.gateway == "n1"
    assert cfg.eink.page == "debug"


def test_defaults_applied():
    cfg = NodeConfig.from_dict({"rev": 1, "name": "a", "uplink": {"type": "mqtt"}, "modules": {}})
    assert cfg.radio.air_rate_kbps == 2.4
    assert cfg.radio.power_dbm == 13
    assert not cfg.env_hat.enabled
    assert cfg.eink.refresh_s == 300


@pytest.mark.parametrize(
    "mutate,fragment",
    [
        (lambda c: c.pop("rev"), "rev"),
        (lambda c: c.update(rev=0), "minimo"),
        (lambda c: c.update(rev=True), "tipo"),
        (lambda c: c.update(name=""), "almeno"),
        (lambda c: c.update(name="x" * 33), "al massimo"),
        (lambda c: c.update(extra=1), "non previsto"),
        (lambda c: c["uplink"].pop("gateway"), "varianti"),
        (lambda c: c.update(uplink={"type": "mqtt", "gateway": "n1"}), "varianti"),
        (lambda c: c["radio"].update(power_dbm=22), "non ammesso"),
        (lambda c: c["radio"].update(channel=84), "massimo"),
        (lambda c: c["modules"]["env_hat"].update(sensors=["temperature", "temperature"]), "ripetuti"),
        (lambda c: c["modules"]["env_hat"].update(sensors=["co2"]), "non ammesso"),
        (lambda c: c["modules"]["env_hat"].update(interval_s=5), "minimo"),
        (lambda c: c["modules"]["eink"].update(page="home"), "non ammesso"),
        (lambda c: c["modules"]["camera"].update(ignore_zones=[[0, 0, 1]]), "almeno"),
        (lambda c: c["modules"]["camera"].update(ignore_zones=[[0, 0, 1, 2]]), "massimo"),
        (lambda c: c["modules"].update(pir={}), "non previsto"),
    ],
)
def test_invalid_configs(base_config, mutate, fragment):
    mutate(base_config)
    errors = iter_errors(base_config)
    assert errors, "doveva essere non valida"
    assert any(fragment in e for e in errors), errors
    with pytest.raises(ValidationError):
        validate_config(base_config)


def test_cross_check_with_jsonschema(base_config):
    jsonschema = pytest.importorskip("jsonschema")
    import random

    from conftest import random_config
    from luma_proto.schema import validate_with_jsonschema

    rng = random.Random(5)
    samples = [base_config] + [random_config(rng, rev=i + 1) for i in range(200)]
    bad = dict(base_config, rev=0)
    samples.append(bad)
    for s in samples:
        assert (iter_errors(s) == []) == (validate_with_jsonschema(s) == []), s
