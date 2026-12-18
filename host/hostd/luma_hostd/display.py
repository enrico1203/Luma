"""Display: luminosità e accensione.

Sul Pi 5 di sviluppo (7" HDMI MPI7002, tocco USB 0484:5750) la luminosità non è
regolabile: /sys/class/backlight è vuoto e il monitor non risponde a DDC/CI
(`ddcutil detect` vede l'EDID su /dev/i2c-14 ma la comunicazione fallisce).
Non funziona neanche `xrandr --brightness`: il CRTC non ha la tabella gamma,
xrandr esce con BadMatch e X ricorda il valore senza applicarlo. Quindi
`brightness=auto` usa /sys/class/backlight se esiste, altrimenti risponde
`unsupported`; il display lo dice e, con il tema automatico, la sera passa al
tema scuro (punto H-03). `ddcutil` si usa solo se configurato.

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
            return "sysfs" if self._backlight_dir() else "none"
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
        raise _unsupported_brightness()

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
