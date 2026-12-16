import math

import pytest

from luma_proto.airtime import AIR_RATES, LoraParams, airtime_for_air_rate, lora_airtime
from luma_proto.dutycycle import DutyCycle


def test_semtech_reference_values():
    # valori del calcolatore Semtech: SF7/125 kHz, CR 4/5, preambolo 8, 20 byte
    assert lora_airtime(20, LoraParams(7, 125_000)) == pytest.approx(0.056576, abs=1e-6)
    # SF12/125 kHz con ottimizzazione bassa velocità, 10 byte
    assert lora_airtime(10, LoraParams(12, 125_000)) == pytest.approx(0.991232, abs=1e-6)


def test_sf5_formula():
    # SX1262: SF5/500 kHz, 34 byte. Tsym = 64 us
    t = lora_airtime(34, LoraParams(5, 500_000))
    tsym = 32 / 500_000
    n = 8 + math.ceil((8 * 34 + 16 - 20 + 20) / 20) * 5
    assert t == pytest.approx((8 + 6.25) * tsym + n * tsym)


def test_air_rates_monotonic_and_close():
    rates = sorted(AIR_RATES)
    times = [airtime_for_air_rate(34, r) for r in rates]
    assert times == sorted(times, reverse=True)
    for r, p in AIR_RATES.items():
        assert 0.5 < p.nominal_bps / (r * 1000) < 1.5


def test_default_rate_below_plan_estimate():
    # la sezione 11 del piano stima 0,3 s a messaggio a 2,4 kbps
    assert airtime_for_air_rate(34, 2.4) < 0.3


def test_unknown_rate():
    with pytest.raises(ValueError):
        airtime_for_air_rate(10, 3.0)


def test_duty_cycle_window():
    d = DutyCycle()
    assert d.budget_s == pytest.approx(36)
    now = 1000.0
    for i in range(120):
        assert d.allows(0.3, now + i)
        d.record(0.3, now + i)
    assert d.used(now + 120) == pytest.approx(36)
    assert not d.allows(0.3, now + 120)
    wait = d.wait_time(0.3, now + 120)
    assert wait == pytest.approx(3600 - 120)
    assert d.allows(0.3, now + 120 + wait)
    assert d.used(now + 3600 + 200) == 0
    assert d.wait_time(100, now) == float("inf")


def test_duty_cycle_partial_free():
    d = DutyCycle(limit=0.01, window_s=100)  # budget 1 s
    d.record(0.5, 0)
    d.record(0.5, 50)
    assert d.wait_time(0.2, 60) == pytest.approx(40)
    assert d.remaining(60) == pytest.approx(0)
    assert d.remaining(101) == pytest.approx(0.5)
