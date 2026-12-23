"""Driver del Waveshare 2.13inch e-Paper HAT (B) V4: 250x122, bianco, nero e rosso.

Provato sul nodo 1 il 23/12/2026, insieme al modulo LoRa (H-08). Un aggiornamento
dura circa 21 secondi e lo schermo lampeggia: non c'è aggiornamento parziale.
Le pagine sono monocromatiche, quindi il rosso resta vuoto.
"""

from __future__ import annotations

import threading
import time

from PIL import Image

from .eink import EinkError

__all__ = ["Waveshare2in13B"]

RST_PIN = 17
DC_PIN = 25
BUSY_PIN = 24
POWER_PIN = 18
SPI_HZ = 4_000_000
BUSY_TIMEOUT_S = 40.0
BLANK = b"\xff" * 4000  # 250 righe da 122 pixel, arrotondate a 16 byte


class Waveshare2in13B:
    width = 250
    height = 122
    min_refresh_s = 180.0  # pausa consigliata da Waveshare tra due aggiornamenti

    def __init__(self) -> None:
        self._spi = None
        self._pins: list = []
        self._last: bytes | None = None
        # show() gira in un thread e dura a lungo: un comando o close() aspettano la fine
        self._lock = threading.Lock()

    def open(self) -> None:
        try:
            import spidev  # type: ignore[import-not-found]
            from gpiozero import DigitalInputDevice, DigitalOutputDevice  # type: ignore[import-not-found]
        except ImportError as exc:
            raise EinkError(f"librerie per l'e-ink mancanti: {exc}") from exc
        try:
            self._power = self._pin(DigitalOutputDevice(POWER_PIN, initial_value=True))
            self._rst = self._pin(DigitalOutputDevice(RST_PIN, initial_value=True))
            self._dc = self._pin(DigitalOutputDevice(DC_PIN))
            self._busy = self._pin(DigitalInputDevice(BUSY_PIN, pull_up=False))
            self._spi = spidev.SpiDev()
            self._spi.open(0, 0)
            self._spi.max_speed_hz = SPI_HZ
        except Exception as exc:  # gpiozero e spidev sollevano tipi diversi
            self.close()
            raise EinkError(f"e-ink non disponibile: {exc}") from exc

    def _pin(self, device):
        self._pins.append(device)
        return device

    def show(self, image: Image.Image, full: bool = True) -> None:
        if image.size != (self.width, self.height):
            raise EinkError(f"immagine {image.size}, il display è {self.width}x{self.height}")
        black = image.convert("1").rotate(90, expand=True).tobytes()
        with self._lock:
            if self._spi is None:
                raise EinkError("e-ink non aperto")
            if black == self._last:
                return
            self._last = None
            self._init()
            self._command(0x24, black)
            self._command(0x26, BLANK)
            self._command(0x20)
            time.sleep(0.01)
            self._wait()
            self._command(0x10, b"\x01")  # riposo: l'immagine resta visibile
            self._last = black

    def close(self) -> None:
        with self._lock:
            if self._spi is not None:
                self._spi.close()
                self._spi = None
            for pin in self._pins:
                pin.close()
            self._pins.clear()

    def _init(self) -> None:
        for level, pause in ((True, 0.02), (False, 0.002), (True, 0.02)):
            self._rst.value = level
            time.sleep(pause)
        self._wait()
        self._command(0x12)  # reset software
        time.sleep(0.01)
        self._wait()
        self._command(0x01, b"\xf9\x00\x00")  # 250 righe
        self._command(0x11, b"\x03")  # x e y crescenti
        self._command(0x44, b"\x00\x0f")
        self._command(0x45, b"\x00\x00\xf9\x00")
        self._command(0x4E, b"\x00")
        self._command(0x4F, b"\x00\x00")
        self._command(0x3C, b"\x05")  # bordo bianco
        self._command(0x18, b"\x80")  # sensore di temperatura interno
        self._command(0x21, b"\x80\x80")
        self._wait()

    def _command(self, code: int, data: bytes = b"") -> None:
        self._dc.off()
        self._spi.writebytes2([code])
        if data:
            self._dc.on()
            self._spi.writebytes2(data)

    def _wait(self) -> None:
        end = time.monotonic() + BUSY_TIMEOUT_S
        while self._busy.value:
            if time.monotonic() > end:
                raise EinkError("l'e-ink non ha finito l'aggiornamento")
            time.sleep(0.01)
