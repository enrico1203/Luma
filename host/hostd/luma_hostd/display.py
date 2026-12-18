"""Display: luminosità e accensione.

Sul Pi 5 di sviluppo (7" HDMI MPI7002, tocco USB 0484:5750) la luminosità non è
regolabile: /sys/class/backlight è vuoto e il monitor non risponde a DDC/CI
(`ddcutil detect` vede l'EDID su /dev/i2c-14 ma la comunicazione fallisce).
Quindi `brightness=auto` sceglie /sys/class/backlight se esiste, altrimenti
`xrandr --brightness`: la retroilluminazione resta uguale, X scurisce i colori
(punto H-03). `ddcutil` si usa solo se configurato.

L'accensione usa il DPMS di X (`xset dpms force on|off`) sull'X server del
display. Con X attivo né `vcgencmd display_power` (non registrato con il driver
KMS) né `kmsblank` (X tiene il controllo del DRM) sono utilizzabili.
"""

from __future__ import annotations

import os
import re
from typing import Any

from . import errors
from .config import Config
from .errors import HostdError
from .runner import Runner


class Display:
    def __init__(self, cfg: Config, runner: Runner):
        self.cfg = cfg
        self.runner = runner

    # -- luminosità

    def _backlight_dir(self) -> str | None:
        base = self.cfg.path("/sys/class/backlight")
        try:
            names = sorted(os.listdir(base))
        except OSError:
            return None
        for n in names:
            d = os.path.join(base, n)
            if os.path.exists(os.path.join(d, "max_brightness")):
                return d
        return None

    def brightness_method(self) -> str:
        m = self.cfg.brightness
        if m == "auto":
            return "sysfs" if self._backlight_dir() else "xrandr"
        return m

    def brightness(self, percent: int | None) -> dict[str, Any]:
        method = self.brightness_method()
        if method == "sysfs":
            d = self._backlight_dir()
            if d is None:
                raise _unsupported_brightness()
            mx = int(open(os.path.join(d, "max_brightness")).read().strip() or 0)
            if percent is not None:
                value = round(percent * mx / 100)
                with open(os.path.join(d, "brightness"), "w") as f:
                    f.write(str(value))
            cur = int(open(os.path.join(d, "brightness")).read().strip() or 0)
            return {"percent": round(cur * 100 / mx) if mx else 0, "method": "sysfs"}
        if method == "ddcutil":
            bus = self.cfg.ddc_bus
            if not bus.isdigit():
                raise _unsupported_brightness()
            if percent is not None:
                r = self.runner.run(["ddcutil", "--bus", bus, "setvcp", "10", str(percent)], timeout=15)
                if not r.ok:
                    raise _unsupported_brightness()
            r = self.runner.run(["ddcutil", "--bus", bus, "--brief", "getvcp", "10"], timeout=15)
            m = re.search(r"VCP 10 C (\d+) (\d+)", r.stdout)
            if not r.ok or not m:
                raise _unsupported_brightness()
            cur, mx = int(m.group(1)), int(m.group(2))
            return {"percent": round(cur * 100 / mx) if mx else 0, "method": "ddcutil"}
        if method == "xrandr":
            return self._xrandr_brightness(percent)
        raise _unsupported_brightness()

    def _xrandr_brightness(self, percent: int | None) -> dict[str, Any]:
        """Luminosità software sul primo schermo collegato. Mai sotto il 10%, altrimenti diventa nero.

        Sul Pi 5 (driver KMS) xrandr applica la luminosità e poi esce con BadMatch,
        quando riprova a impostare il CRTC: conta il valore riletto, non il codice di uscita.
        """
        output, current = self._xrandr_read()
        if percent is not None:
            value = max(percent, 10) / 100
            argv = ["xrandr", "--output", output, "--brightness", f"{value:.2f}"]
            self.runner.run(argv, timeout=10, env=self._xenv())
            output, current = self._xrandr_read()
            if abs(current - value) > 0.01:
                raise _unsupported_brightness()
        return {"percent": round(current * 100), "method": "xrandr"}

    def _xrandr_read(self) -> tuple[str, float]:
        r = self.runner.run(["xrandr", "--verbose", "--current"], timeout=10, env=self._xenv())
        m = re.search(r"^(\S+) connected.*?^\s+Brightness: ([\d.]+)", r.stdout, re.M | re.S)
        if not r.ok or not m:
            raise _unsupported_brightness()
        return m.group(1), float(m.group(2))

    # -- accensione

    def _xenv(self) -> dict[str, str]:
        return {"DISPLAY": self.cfg.x_display, "XAUTHORITY": self.cfg.xauthority}

    def _xset(self, *args: str) -> str:
        r = self.runner.run(["xset", *args], timeout=10, env=self._xenv())
        if not r.ok:
            raise HostdError(
                errors.DISPLAY_UNAVAILABLE,
                "Il display non risponde: lo schermo grafico non è avviato",
                {"detail": r.stderr.strip()[:200]},
            )
        return r.stdout

    def power(self, on: bool | None) -> dict[str, Any]:
        if on is True:
            self._xset("dpms", "force", "on")
            self._xset("s", "reset")
            # Nessuno spegnimento automatico: lo decide LUMA.
            self._xset("-dpms")
            self._xset("s", "off")
        elif on is False:
            self._xset("+dpms")
            self._xset("dpms", "0", "0", "0")
            self._xset("dpms", "force", "off")
        out = self._xset("q")
        m = re.search(r"Monitor is (\w+)", out)
        state = m.group(1).lower() if m else "on"
        return {"on": state == "on", "method": "x11-dpms"}


def _unsupported_brightness() -> HostdError:
    return HostdError(
        errors.UNSUPPORTED,
        "La luminosità di questo display non è regolabile dall'hub",
        {"hint": "H-03"},
    )
