import time

import pytest
from luma_node.drivers.env_sensors import (
    BME280,
    LTR390,
    SGP40,
    TSL25911,
    EnvHat,
    SensorError,
    VocIndex,
    sensirion_crc,
)
from luma_node.drivers.env_sim import SimEnvSensors
from luma_node.drivers.radio import RadioError, RadioParams
from luma_node.drivers.sx126x_uart import build_config_registers


class FakeBus:
    """Bus I2C finto: registri per indirizzo più risposte grezze in coda."""

    def __init__(self):
        self.regs: dict[int, dict[int, int]] = {}
        self.raw_out: dict[int, list[bytes]] = {}
        self.writes: list[tuple[int, int | bytes, int | None]] = []
        self.dead: set[int] = set()

    def _check(self, addr):
        if addr in self.dead:
            raise OSError(121, "Remote I/O error")

    def read_byte_data(self, addr, reg):
        self._check(addr)
        return self.regs.get(addr, {}).get(reg, 0)

    def write_byte_data(self, addr, reg, value):
        self._check(addr)
        self.writes.append((addr, reg, value))

    def read_i2c_block_data(self, addr, reg, length):
        self._check(addr)
        r = self.regs.get(addr, {})
        return [r.get(reg + i, 0) for i in range(length)]

    def write_raw(self, addr, data):
        self._check(addr)
        self.writes.append((addr, bytes(data), None))

    def read_raw(self, addr, length):
        self._check(addr)
        return self.raw_out[addr].pop(0)


def bme_bus(bus: FakeBus):
    import struct

    # calibrazione dell'esempio della scheda tecnica Bosch (BMP280/BME280)
    cal = struct.pack("<HhhHhhhhhhhh", 27504, 26435, -1000, 36477, -10685, 3024, 2855, 140, -7, 15500, -14600, 6000)
    regs = {0xD0: 0x60, 0xA1: 75}
    for i, b in enumerate(cal):
        regs[0x88 + i] = b
    # umidità: H2=362, H3=0, H4=313, H5=50, H6=30
    e = [362 & 0xFF, 362 >> 8, 0, 313 >> 4, (313 & 0x0F) | ((50 & 0x0F) << 4), 50 >> 4, 30]
    for i, b in enumerate(e):
        regs[0xE1 + i] = b
    adc_p, adc_t, adc_h = 415148, 519888, 30000
    data = [
        adc_p >> 12,
        (adc_p >> 4) & 0xFF,
        (adc_p & 0xF) << 4,
        adc_t >> 12,
        (adc_t >> 4) & 0xFF,
        (adc_t & 0xF) << 4,
        adc_h >> 8,
        adc_h & 0xFF,
    ]
    for i, b in enumerate(data):
        regs[0xF7 + i] = b
    bus.regs[0x76] = regs


def test_bme280_datasheet_example():
    bus = FakeBus()
    bme_bus(bus)
    bme = BME280(bus, sleep=lambda s: None)
    bme.open()
    t, h, p = bme.measure()
    assert t == pytest.approx(25.08, abs=0.01)
    assert p == pytest.approx(1006.53, abs=0.05)  # 100653 Pa dell'esempio Bosch
    assert 0 <= h <= 100
    assert (0x76, 0xF4, 0x25) in bus.writes


def test_bme280_wrong_chip():
    bus = FakeBus()
    bus.regs[0x76] = {0xD0: 0x58}
    with pytest.raises(SensorError):
        BME280(bus).open()


def test_sensirion_crc():
    assert sensirion_crc(b"\xbe\xef") == 0x92  # esempio della scheda tecnica Sensirion


def test_sgp40_measure_raw():
    bus = FakeBus()
    word = (30000).to_bytes(2, "big")
    bus.raw_out[0x59] = [b"\xd4\x00" + bytes([sensirion_crc(b"\xd4\x00")]), word + bytes([sensirion_crc(word)])]
    sgp = SGP40(bus, sleep=lambda s: None)
    sgp.open()
    assert sgp.measure_raw(50, 25) == 30000
    cmd = bus.writes[-1][1]
    assert cmd[:2] == b"\x26\x0f" and len(cmd) == 8
    assert cmd[4] == sensirion_crc(cmd[2:4]) and cmd[7] == sensirion_crc(cmd[5:7])
    # 50 %RH e 25 °C: valori predefiniti della scheda tecnica
    assert cmd[2:4] == b"\x7f\xff" and cmd[5:7] == b"\x66\x66"


def test_sgp40_bad_crc():
    bus = FakeBus()
    bus.raw_out[0x59] = [b"\xd4\x00\x00"]
    with pytest.raises(SensorError):
        SGP40(bus, sleep=lambda s: None).open()


def test_tsl_lux_formula_and_ltr_uv():
    assert TSL25911.lux(0, 0, 25, 100) == 0
    lux = TSL25911.lux(1000, 200, 25.0, 100.0)
    assert lux == pytest.approx((800 * 0.8) / (100 * 25 / 408), rel=1e-6)
    assert LTR390.uv_index(575) == pytest.approx(1.0)


def test_voc_index_reacts_to_gas():
    voc = VocIndex(sample_s=60)
    for _ in range(300):
        assert 1 <= voc.update(30000) <= 500
    base = voc.update(30000)
    assert 80 <= base <= 120
    spike = voc.update(24000)  # più gas = segnale più basso
    assert spike > base + 30


def test_env_hat_partial_failure():
    bus = FakeBus()
    bme_bus(bus)
    bus.dead = {0x29, 0x53, 0x59}  # funziona solo il BME280
    hat = EnvHat(bus=bus)
    hat.bme = None
    hat.open()
    assert set(hat.open_errors) == {"TSL25911", "LTR390", "SGP40"}
    hat.bme.sleep = lambda s: None
    r = hat.read(("temperature", "pressure", "illuminance", "voc_index"))
    assert set(r.values) == {"temperature", "pressure"}
    assert set(r.errors) == {"illuminance", "voc_index"}


def test_env_hat_reopens_after_close(monkeypatch):
    """Cambiando la configurazione il modulo chiude e riapre lo stesso driver."""

    class ClosableBus(FakeBus):
        closed = False

        def _check(self, addr):
            if self.closed:
                raise TypeError("argument must be an int, or have a fileno() method.")
            super()._check(addr)

        def close(self):
            self.closed = True

    def new_bus(_number):
        bus = ClosableBus()
        bme_bus(bus)
        bus.dead = {0x29, 0x53, 0x59}
        return bus

    monkeypatch.setattr("luma_node.drivers.env_sensors.SMBusAdapter", new_bus)
    hat = EnvHat()
    hat.open()
    hat.close()
    hat.open()
    hat.bme.sleep = lambda s: None
    assert "temperature" in hat.read(("temperature",)).values


def test_env_hat_nothing_answers():
    bus = FakeBus()
    bus.dead = {0x76, 0x29, 0x53, 0x59}
    with pytest.raises(SensorError):
        EnvHat(bus=bus).open()


def test_sim_env_24h_plausible():
    sim = SimEnvSensors(seed=5)
    day = time.mktime((2026, 12, 16, 0, 0, 0, 0, 0, -1))
    temps, luxes = [], []
    for minute in range(0, 24 * 60, 10):
        sim.clock = lambda m=minute: day + m * 60
        r = sim.read(("temperature", "humidity", "pressure", "illuminance", "uv_index", "voc_index"))
        assert not r.errors
        temps.append(r.values["temperature"])
        luxes.append(r.values["illuminance"])
        assert 0 <= r.values["humidity"] <= 100
        assert 980 < r.values["pressure"] < 1050
        assert 1 <= r.values["voc_index"] <= 500
    assert max(temps) - min(temps) > 6  # escursione tra giorno e notte
    assert temps.index(max(temps)) * 10 / 60 > 11  # massimo nel pomeriggio
    assert luxes[0] == 0 and max(luxes) > 5000  # buio a mezzanotte, luce di giorno


def test_sim_env_errors_and_disconnect():
    sim = SimEnvSensors(seed=1, error_rate=1.0)
    r = sim.read(("temperature",))
    assert "temperature" in r.errors and not r.values
    sim = SimEnvSensors(seed=1, disconnect_every_s=100, disconnect_for_s=50, clock=lambda: 1020.0)
    assert sim.read(("temperature", "humidity")).errors.keys() == {"temperature", "humidity"}
    sim.clock = lambda: 1070.0
    assert not sim.read(("temperature",)).errors


def test_sx126x_registers():
    regs = build_config_registers(RadioParams(channel=18, air_rate_kbps=2.4, network=1, power_dbm=13))
    assert regs == bytes([0xC2, 0x00, 0x09, 0xFF, 0xFF, 0x01, 0x62, 0x22, 18, 0x83, 0x00, 0x00])
    regs = build_config_registers(RadioParams(channel=0, air_rate_kbps=62.5, network=7, power_dbm=10), rssi_byte=False)
    assert regs[6] == 0x67 and regs[7] == 0x23 and regs[9] == 0x03
    with pytest.raises(RadioError):
        build_config_registers(RadioParams(power_dbm=14))
