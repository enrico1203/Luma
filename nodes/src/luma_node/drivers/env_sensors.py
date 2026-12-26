"""Interfaccia dei sensori ambientali e driver dell'Environment Sensor HAT di Waveshare.

Indirizzi I2C dalla pagina Waveshare dell'HAT (da verificare sulla scheda, H-10):
BME280 0x76, TSL25911 0x29, LTR390 0x53, SGP40 0x59.

Ogni sensore si legge da solo: se uno si guasta gli altri continuano, e
``read`` restituisce i valori riusciti più gli errori per sensore.
"""

from __future__ import annotations

import math
import struct
import time
from dataclasses import dataclass, field
from typing import Protocol

__all__ = [
    "SensorError",
    "EnvReading",
    "EnvSensors",
    "I2CBus",
    "SMBusAdapter",
    "BME280",
    "TSL25911",
    "LTR390",
    "SGP40",
    "VocIndex",
    "EnvHat",
    "sensirion_crc",
]


class SensorError(RuntimeError):
    pass


@dataclass
class EnvReading:
    values: dict[str, float] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)


class EnvSensors(Protocol):
    def open(self) -> None: ...

    def read(self, sensors: tuple[str, ...]) -> EnvReading: ...

    def close(self) -> None: ...


# --- bus I2C ------------------------------------------------------------------


class I2CBus(Protocol):
    def read_byte_data(self, addr: int, reg: int) -> int: ...

    def write_byte_data(self, addr: int, reg: int, value: int) -> None: ...

    def read_i2c_block_data(self, addr: int, reg: int, length: int) -> list[int]: ...

    def write_raw(self, addr: int, data: bytes) -> None: ...

    def read_raw(self, addr: int, length: int) -> bytes: ...


class SMBusAdapter:
    """``smbus2`` con in più scritture e letture senza registro (servono all'SGP40)."""

    def __init__(self, bus: int = 1):
        from smbus2 import SMBus  # type: ignore[import-not-found]

        self._bus = SMBus(bus)

    def read_byte_data(self, addr: int, reg: int) -> int:
        return self._bus.read_byte_data(addr, reg)

    def write_byte_data(self, addr: int, reg: int, value: int) -> None:
        self._bus.write_byte_data(addr, reg, value)

    def read_i2c_block_data(self, addr: int, reg: int, length: int) -> list[int]:
        return self._bus.read_i2c_block_data(addr, reg, length)

    def write_raw(self, addr: int, data: bytes) -> None:
        from smbus2 import i2c_msg  # type: ignore[import-not-found]

        self._bus.i2c_rdwr(i2c_msg.write(addr, list(data)))

    def read_raw(self, addr: int, length: int) -> bytes:
        from smbus2 import i2c_msg  # type: ignore[import-not-found]

        msg = i2c_msg.read(addr, length)
        self._bus.i2c_rdwr(msg)
        return bytes(msg)

    def close(self) -> None:
        self._bus.close()


# --- BME280: temperatura, umidità, pressione ----------------------------------


class BME280:
    ADDR = 0x76
    CHIP_ID = 0x60

    def __init__(self, bus: I2CBus, addr: int = ADDR, sleep=time.sleep):
        self.bus = bus
        self.addr = addr
        self.sleep = sleep
        self.cal: dict[str, int] = {}

    def open(self) -> None:
        chip = self.bus.read_byte_data(self.addr, 0xD0)
        if chip != self.CHIP_ID:
            raise SensorError(f"BME280 non trovato (id 0x{chip:02x})")
        c = bytes(self.bus.read_i2c_block_data(self.addr, 0x88, 24))
        t1, t2, t3, p1, p2, p3, p4, p5, p6, p7, p8, p9 = struct.unpack("<HhhHhhhhhhhh", c)
        h1 = self.bus.read_byte_data(self.addr, 0xA1)
        e = bytes(self.bus.read_i2c_block_data(self.addr, 0xE1, 7))
        h2 = struct.unpack("<h", e[0:2])[0]
        h3 = e[2]
        h4 = (e[3] << 4) | (e[4] & 0x0F)
        h5 = (e[5] << 4) | (e[4] >> 4)
        h4 = h4 - 4096 if h4 & 0x800 else h4
        h5 = h5 - 4096 if h5 & 0x800 else h5
        h6 = struct.unpack("<b", e[6:7])[0]
        self.cal = dict(
            T1=t1,
            T2=t2,
            T3=t3,
            P1=p1,
            P2=p2,
            P3=p3,
            P4=p4,
            P5=p5,
            P6=p6,
            P7=p7,
            P8=p8,
            P9=p9,
            H1=h1,
            H2=h2,
            H3=h3,
            H4=h4,
            H5=h5,
            H6=h6,
        )
        self.bus.write_byte_data(self.addr, 0xF5, 0x00)  # filtro spento, modo forzato

    def measure(self) -> tuple[float, float, float]:
        """(temperatura °C, umidità %, pressione hPa) in modo forzato, sovracampionamento x1."""
        self.bus.write_byte_data(self.addr, 0xF2, 0x01)
        self.bus.write_byte_data(self.addr, 0xF4, 0x25)
        for _ in range(20):
            self.sleep(0.01)
            if not self.bus.read_byte_data(self.addr, 0xF3) & 0x08:
                break
        d = self.bus.read_i2c_block_data(self.addr, 0xF7, 8)
        adc_p = (d[0] << 12) | (d[1] << 4) | (d[2] >> 4)
        adc_t = (d[3] << 12) | (d[4] << 4) | (d[5] >> 4)
        adc_h = (d[6] << 8) | d[7]
        if adc_t == 0x80000:
            raise SensorError("BME280: misura non pronta")
        return self.compensate(adc_t, adc_p, adc_h)

    def compensate(self, adc_t: int, adc_p: int, adc_h: int) -> tuple[float, float, float]:
        c = self.cal
        v1 = (adc_t / 16384.0 - c["T1"] / 1024.0) * c["T2"]
        v2 = ((adc_t / 131072.0 - c["T1"] / 8192.0) ** 2) * c["T3"]
        t_fine = v1 + v2
        temp = t_fine / 5120.0

        v1 = t_fine / 2.0 - 64000.0
        v2 = v1 * v1 * c["P6"] / 32768.0
        v2 = v2 + v1 * c["P5"] * 2.0
        v2 = v2 / 4.0 + c["P4"] * 65536.0
        v1 = (c["P3"] * v1 * v1 / 524288.0 + c["P2"] * v1) / 524288.0
        v1 = (1.0 + v1 / 32768.0) * c["P1"]
        if v1 == 0:
            raise SensorError("BME280: calibrazione non valida")
        p = 1048576.0 - adc_p
        p = (p - v2 / 4096.0) * 6250.0 / v1
        v1 = c["P9"] * p * p / 2147483648.0
        v2 = p * c["P8"] / 32768.0
        pressure = (p + (v1 + v2 + c["P7"]) / 16.0) / 100.0

        h = t_fine - 76800.0
        h = (adc_h - (c["H4"] * 64.0 + c["H5"] / 16384.0 * h)) * (
            c["H2"] / 65536.0 * (1.0 + c["H6"] / 67108864.0 * h * (1.0 + c["H3"] / 67108864.0 * h))
        )
        h = h * (1.0 - c["H1"] * h / 524288.0)
        humidity = max(0.0, min(100.0, h))
        return temp, humidity, pressure


# --- TSL25911: luce -----------------------------------------------------------


class TSL25911:
    ADDR = 0x29
    CMD = 0xA0
    GAINS = [(0x00, 1.0), (0x10, 25.0), (0x20, 428.0), (0x30, 9876.0)]
    ATIME_100MS = 0x00
    LUX_DF = 408.0

    def __init__(self, bus: I2CBus, addr: int = ADDR, sleep=time.sleep):
        self.bus = bus
        self.addr = addr
        self.sleep = sleep
        self.gain_index = 1

    def open(self) -> None:
        dev_id = self.bus.read_byte_data(self.addr, self.CMD | 0x12)
        if dev_id != 0x50:
            raise SensorError(f"TSL25911 non trovato (id 0x{dev_id:02x})")
        self.bus.write_byte_data(self.addr, self.CMD | 0x00, 0x03)  # accensione e misura
        self._set_gain()

    def _set_gain(self) -> None:
        self.bus.write_byte_data(self.addr, self.CMD | 0x01, self.GAINS[self.gain_index][0] | self.ATIME_100MS)

    def measure(self) -> float:
        for _ in range(4):
            self.sleep(0.12)
            d = self.bus.read_i2c_block_data(self.addr, self.CMD | 0x14, 4)
            full = d[0] | (d[1] << 8)
            ir = d[2] | (d[3] << 8)
            if full >= 36000 and self.gain_index > 0:  # saturazione a 100 ms
                self.gain_index -= 1
                self._set_gain()
                continue
            if full < 100 and self.gain_index < len(self.GAINS) - 1:
                self.gain_index += 1
                self._set_gain()
                continue
            return self.lux(full, ir, self.GAINS[self.gain_index][1], 100.0)
        raise SensorError("TSL25911: guadagno non stabile")

    @classmethod
    def lux(cls, full: int, ir: int, gain: float, atime_ms: float) -> float:
        if full == 0:
            return 0.0
        cpl = atime_ms * gain / cls.LUX_DF
        return max(0.0, (full - ir) * (1.0 - ir / full) / cpl)


# --- LTR390: indice UV --------------------------------------------------------


class LTR390:
    ADDR = 0x53
    PART_ID = 0xB2
    GAIN_18X = 0x04
    RES_18BIT_100MS = 0x22
    SENSITIVITY_18X_20BIT = 2300.0  # conteggi per unità di indice UV (scheda tecnica)

    def __init__(self, bus: I2CBus, addr: int = ADDR, sleep=time.sleep):
        self.bus = bus
        self.addr = addr
        self.sleep = sleep

    def open(self) -> None:
        pid = self.bus.read_byte_data(self.addr, 0x06)
        if pid != self.PART_ID:
            raise SensorError(f"LTR390 non trovato (id 0x{pid:02x})")
        self.bus.write_byte_data(self.addr, 0x04, self.RES_18BIT_100MS)
        self.bus.write_byte_data(self.addr, 0x05, self.GAIN_18X)
        self.bus.write_byte_data(self.addr, 0x00, 0x0A)  # attivo, modo UVS

    def measure(self) -> float:
        for _ in range(10):
            self.sleep(0.05)
            if self.bus.read_byte_data(self.addr, 0x07) & 0x08:
                break
        d = self.bus.read_i2c_block_data(self.addr, 0x10, 3)
        raw = (d[0] | (d[1] << 8) | (d[2] << 16)) & 0xFFFFF
        return self.uv_index(raw)

    @classmethod
    def uv_index(cls, raw: int) -> float:
        # sensibilità scalata da 20 a 18 bit; nessuna finestra davanti al sensore (WFAC 1)
        return raw / (cls.SENSITIVITY_18X_20BIT / 4.0)


# --- SGP40: VOC ---------------------------------------------------------------


def sensirion_crc(data: bytes) -> int:
    crc = 0xFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0x31) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


class SGP40:
    ADDR = 0x59

    def __init__(self, bus: I2CBus, addr: int = ADDR, sleep=time.sleep):
        self.bus = bus
        self.addr = addr
        self.sleep = sleep

    def open(self) -> None:
        self.bus.write_raw(self.addr, bytes([0x28, 0x0E]))  # autotest
        self.sleep(0.32)
        resp = self.bus.read_raw(self.addr, 3)
        if sensirion_crc(resp[:2]) != resp[2]:
            raise SensorError("SGP40: CRC dell'autotest errato")
        if resp[0] != 0xD4:
            raise SensorError("SGP40: autotest fallito")

    def measure_raw(self, humidity: float = 50.0, temperature: float = 25.0) -> int:
        rh = int(max(0.0, min(100.0, humidity)) * 65535 / 100)
        t = int((max(-45.0, min(130.0, temperature)) + 45) * 65535 / 175)
        rh_b = rh.to_bytes(2, "big")
        t_b = t.to_bytes(2, "big")
        cmd = bytes([0x26, 0x0F]) + rh_b + bytes([sensirion_crc(rh_b)]) + t_b + bytes([sensirion_crc(t_b)])
        self.bus.write_raw(self.addr, cmd)
        self.sleep(0.03)
        resp = self.bus.read_raw(self.addr, 3)
        if sensirion_crc(resp[:2]) != resp[2]:
            raise SensorError("SGP40: CRC errato")
        return (resp[0] << 8) | resp[1]


class VocIndex:
    """Indice VOC da 1 a 500 con 100 = media delle ultime ore.

    È un'approssimazione dell'algoritmo di Sensirion (Gas Index Algorithm), non
    una sua copia: media e deviazione del logaritmo del segnale grezzo seguite
    con medie mobili esponenziali. Più gas = segnale grezzo più basso = indice
    più alto. Nelle prime ore il valore resta vicino a 100.
    """

    def __init__(self, sample_s: float = 60.0, tau_mean_h: float = 12.0, tau_var_h: float = 12.0, blackout: int = 5):
        self.alpha_m = min(1.0, sample_s / (tau_mean_h * 3600))
        self.alpha_v = min(1.0, sample_s / (tau_var_h * 3600))
        self.mean: float | None = None
        self.var = 0.0
        self.count = 0
        self.blackout = blackout

    def update(self, raw: int) -> int:
        x = math.log(max(raw, 1))
        self.count += 1
        if self.mean is None:
            self.mean = x
            return 100
        d = x - self.mean
        # la media sale lentamente e scende ancora più lentamente: i picchi di gas non la trascinano
        self.mean += (self.alpha_m if d > 0 else self.alpha_m / 4) * d
        self.var = (1 - self.alpha_v) * self.var + self.alpha_v * d * d
        if self.count <= self.blackout:
            return 100
        std = max(math.sqrt(self.var), 0.01)
        z = (self.mean - x) / std
        index = 100 + 100 * math.tanh(z / 3) * (4 if z > 0 else 1)
        return int(max(1, min(500, round(index))))


# --- HAT completo -------------------------------------------------------------


class EnvHat:
    """I quattro sensori dell'Environment Sensor HAT dietro ``EnvSensors``."""

    def __init__(self, bus: I2CBus | None = None, bus_number: int = 1, sample_s: float = 60.0):
        self._bus = bus
        self.bus_number = bus_number
        self.bme: BME280 | None = None
        self.tsl: TSL25911 | None = None
        self.ltr: LTR390 | None = None
        self.sgp: SGP40 | None = None
        self.voc = VocIndex(sample_s=sample_s)
        self.open_errors: dict[str, str] = {}

    def open(self) -> None:
        if self._bus is None:
            try:
                self._bus = SMBusAdapter(self.bus_number)
            except (ImportError, OSError) as exc:
                raise SensorError(f"bus I2C {self.bus_number} non disponibile: {exc}") from exc
        bus = self._bus
        self.open_errors = {}
        for attr, cls in (("bme", BME280), ("tsl", TSL25911), ("ltr", LTR390), ("sgp", SGP40)):
            dev = cls(bus)
            try:
                dev.open()
                setattr(self, attr, dev)
            except (OSError, SensorError) as exc:
                self.open_errors[cls.__name__] = str(exc)
        if not any((self.bme, self.tsl, self.ltr, self.sgp)):
            raise SensorError("nessun sensore dell'Environment HAT risponde: " + "; ".join(self.open_errors.values()))

    def read(self, sensors: tuple[str, ...]) -> EnvReading:
        out = EnvReading()
        wanted = set(sensors)
        t = h = None
        if wanted & {"temperature", "humidity", "pressure", "voc_index"}:
            try:
                if self.bme is None:
                    raise SensorError("BME280 assente")
                t, h, p = self.bme.measure()
                for name, value in (("temperature", t), ("humidity", h), ("pressure", p)):
                    if name in wanted:
                        out.values[name] = value
            except (OSError, SensorError) as exc:
                for name in ("temperature", "humidity", "pressure"):
                    if name in wanted:
                        out.errors[name] = str(exc)
        for name, attr, fn in (
            ("illuminance", "tsl", lambda d: d.measure()),
            ("uv_index", "ltr", lambda d: d.measure()),
        ):
            if name in wanted:
                try:
                    dev = getattr(self, attr)
                    if dev is None:
                        raise SensorError(f"sensore per {name} assente")
                    out.values[name] = fn(dev)
                except (OSError, SensorError) as exc:
                    out.errors[name] = str(exc)
        if "voc_index" in wanted:
            try:
                if self.sgp is None:
                    raise SensorError("SGP40 assente")
                raw = self.sgp.measure_raw(h if h is not None else 50.0, t if t is not None else 25.0)
                out.values["voc_index"] = self.voc.update(raw)
            except (OSError, SensorError) as exc:
                out.errors["voc_index"] = str(exc)
        return out

    def close(self) -> None:
        if self.sgp is not None:
            try:
                self.sgp.bus.write_raw(self.sgp.addr, bytes([0x36, 0x15]))  # riscaldatore spento
            except OSError:
                pass
        close = getattr(self._bus, "close", None)
        if close:
            close()
        # il driver viene riusato: la prossima open() deve aprire un bus nuovo
        self._bus = None
        self.bme = self.tsl = self.ltr = self.sgp = None
