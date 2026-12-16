"""Driver del Waveshare SX1262 868M LoRa HAT via seriale.

Il modulo si comporta come una seriale senza fili. I pin M0 e M1 scelgono il
modo: entrambi bassi = trasmissione, M0 basso e M1 alto = configurazione
(piano, sezione 11: GPIO 22 e 27, ponticelli tolti).

I valori dei registri seguono l'esempio Python di Waveshare e la tabella dei
registri del manuale del modulo. **Non sono ancora provati sull'hardware
(H-07, H-12)**: in particolare il modo di trasmissione (qui trasparente, con
indirizzo 0xFFFF per ricevere tutto), il byte RSSI in coda ai pacchetti e la
separazione dei pacchetti in base alla pausa sulla seriale.

Il canale ``c`` corrisponde a 850,125 + c MHz (canale 18 = 868,125 MHz).
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time

from luma_proto.airtime import airtime_for_air_rate
from luma_proto.packet import MAX_PACKET

from .radio import RadioError, RadioParams, RxFrame

log = logging.getLogger(__name__)

__all__ = ["Sx126xUart", "build_config_registers", "AIR_RATE_CODES", "POWER_CODES"]

# REG0, bit 2..0 (esempio Waveshare); 0,3 kbps = 000
AIR_RATE_CODES = {0.3: 0x00, 1.2: 0x01, 2.4: 0x02, 4.8: 0x03, 9.6: 0x04, 19.2: 0x05, 38.4: 0x06, 62.5: 0x07}
# REG1, bit 1..0
POWER_CODES = {22: 0x00, 17: 0x01, 13: 0x02, 10: 0x03}
UART_9600 = 0x60  # REG0, bit 7..5 = 011; parità 8N1 = 00
PACKET_240 = 0x00  # REG1, bit 7..6
AMBIENT_NOISE = 0x20  # REG1, bit 5
REG3_RSSI_BYTE = 0x80
REG3_WOR_2000MS = 0x03
CMD_SET_TEMP = 0xC2  # scrittura non salvata in flash
RESP_OK = 0xC1
FRAME_GAP_S = 0.03


def build_config_registers(params: RadioParams, addr: int = 0xFFFF, rssi_byte: bool = True) -> bytes:
    rate = AIR_RATE_CODES.get(round(params.air_rate_kbps, 1))
    if rate is None:
        raise RadioError(f"velocità radio {params.air_rate_kbps} non supportata dal modulo")
    power = POWER_CODES.get(params.power_dbm)
    if power is None:
        raise RadioError(f"potenza {params.power_dbm} dBm non supportata dal modulo")
    if not 0 <= params.channel <= 83:
        raise RadioError("canale fuori intervallo")
    reg3 = REG3_WOR_2000MS | (REG3_RSSI_BYTE if rssi_byte else 0)
    return bytes(
        [
            CMD_SET_TEMP,
            0x00,
            0x09,
            (addr >> 8) & 0xFF,
            addr & 0xFF,
            params.network & 0xFF,
            UART_9600 | rate,
            PACKET_240 | AMBIENT_NOISE | power,
            params.channel,
            reg3,
            0x00,  # chiave del modulo: non usata, la cifratura è nostra (AES-CCM)
            0x00,
        ]
    )


class Sx126xUart:
    def __init__(
        self,
        port: str = "/dev/serial0",
        baud: int = 9600,
        m0_pin: int = 22,
        m1_pin: int = 27,
        rssi_byte: bool = True,
    ):
        self.port_name = port
        self.baud = baud
        self.m0_pin = m0_pin
        self.m1_pin = m1_pin
        self.rssi_byte = rssi_byte
        self.params = RadioParams()
        self._serial = None
        self._m0 = None
        self._m1 = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._queue: asyncio.Queue[RxFrame] = asyncio.Queue()
        self._reader: threading.Thread | None = None
        self._stop = threading.Event()
        self._io_lock = threading.Lock()
        self._config_mode = threading.Event()

    # --- apertura ---------------------------------------------------------

    async def open(self, params: RadioParams) -> None:
        try:
            import serial  # type: ignore[import-not-found]
            from gpiozero import DigitalOutputDevice  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RadioError(f"librerie per il modulo LoRa mancanti: {exc}") from exc
        self._loop = asyncio.get_running_loop()
        try:
            self._m0 = DigitalOutputDevice(self.m0_pin, initial_value=False)
            self._m1 = DigitalOutputDevice(self.m1_pin, initial_value=False)
            self._serial = serial.Serial(self.port_name, self.baud, timeout=0.01)
        except Exception as exc:  # gpiozero e pyserial sollevano tipi diversi
            await self.close()
            raise RadioError(f"modulo LoRa non disponibile su {self.port_name}: {exc}") from exc
        await self.configure(params)
        self._stop.clear()
        self._reader = threading.Thread(target=self._read_loop, name="sx126x-rx", daemon=True)
        self._reader.start()

    async def configure(self, params: RadioParams) -> None:
        regs = build_config_registers(params, rssi_byte=self.rssi_byte)
        await asyncio.to_thread(self._write_config, regs)
        self.params = params

    def _write_config(self, regs: bytes) -> None:
        assert self._serial is not None and self._m0 is not None and self._m1 is not None
        with self._io_lock:
            self._config_mode.set()
            try:
                self._m0.off()
                self._m1.on()
                time.sleep(0.1)
                self._serial.reset_input_buffer()
                for _attempt in range(3):
                    self._serial.write(regs)
                    self._serial.flush()
                    time.sleep(0.2)
                    resp = self._serial.read(len(regs))
                    if len(resp) == len(regs) and resp[0] == RESP_OK and resp[3:] == regs[3:]:
                        break
                else:
                    raise RadioError("il modulo LoRa non conferma la configurazione")
            finally:
                self._m1.off()
                time.sleep(0.1)
                self._serial.reset_input_buffer()
                self._config_mode.clear()

    # --- trasmissione -----------------------------------------------------

    async def send(self, data: bytes) -> float:
        if self._serial is None:
            raise RadioError("radio non aperta")
        if len(data) > MAX_PACKET:
            raise RadioError("pacchetto troppo lungo per il modulo")
        airtime = airtime_for_air_rate(len(data), self.params.air_rate_kbps)

        def write() -> None:
            with self._io_lock:
                self._serial.write(data)
                self._serial.flush()

        await asyncio.to_thread(write)
        # il modulo trasmette dopo aver ricevuto i byte: aspettiamo il tempo in aria
        await asyncio.sleep(airtime)
        return airtime

    # --- ricezione --------------------------------------------------------

    def _read_loop(self) -> None:
        buf = bytearray()
        last = 0.0
        while not self._stop.is_set():
            if self._config_mode.is_set():
                buf.clear()
                time.sleep(0.05)
                continue
            try:
                chunk = self._serial.read(256) if self._serial else b""
            except Exception as exc:  # seriale scollegata
                log.error("lettura seriale fallita: %s", exc)
                time.sleep(1)
                continue
            now = time.monotonic()
            if chunk:
                buf += chunk
                last = now
            elif buf and now - last >= FRAME_GAP_S:
                self._emit(bytes(buf))
                buf.clear()

    def _emit(self, raw: bytes) -> None:
        rssi = None
        data = raw
        if self.rssi_byte and len(raw) > 1:
            rssi = -(256 - raw[-1])
            data = raw[:-1]
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._queue.put_nowait, RxFrame(data, rssi, None))

    async def receive(self) -> RxFrame:
        return await self._queue.get()

    async def close(self) -> None:
        self._stop.set()
        if self._reader is not None:
            await asyncio.to_thread(self._reader.join, 1.0)
        for dev in (self._serial, self._m0, self._m1):
            try:
                if dev is not None:
                    dev.close()
            except Exception:
                pass
        self._serial = self._m0 = self._m1 = None
