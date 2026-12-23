"""Display e-ink: interfaccia e driver.

Il nodo 1 ha il Waveshare 2.13" (B) V4, in ``eink_2in13b.py``. Il modello del
nodo 2 non è ancora noto (H-08): fino ad allora si usa ``PngEink``
(``sim-eink``) oppure ``NullEink``.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol

from PIL import Image

__all__ = ["EinkDisplay", "PngEink", "NullEink", "EinkError", "make_display"]


class EinkError(RuntimeError):
    pass


class EinkDisplay(Protocol):
    width: int
    height: int
    min_refresh_s: float  # pausa minima tra due aggiornamenti automatici

    def open(self) -> None: ...

    def show(self, image: Image.Image, full: bool = True) -> None: ...

    def close(self) -> None: ...


class PngEink:
    """Salva ogni aggiornamento come PNG monocromatico (simulatore ``sim-eink``).

    ``current.png`` è sempre l'ultima pagina; con ``keep`` > 0 si tengono anche
    le ultime ``keep`` immagini numerate.
    """

    min_refresh_s = 0.0

    def __init__(self, directory: str | os.PathLike, width: int = 250, height: int = 122, keep: int = 20):
        self.dir = Path(directory)
        self.width = width
        self.height = height
        self.keep = keep
        self.count = 0
        self.refreshes = 0

    def open(self) -> None:
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise EinkError(f"cartella del simulatore e-ink non scrivibile: {exc}") from exc

    def show(self, image: Image.Image, full: bool = True) -> None:
        if image.size != (self.width, self.height):
            raise EinkError(f"immagine {image.size}, il display è {self.width}x{self.height}")
        img = image.convert("1")
        tmp = self.dir / "current.png.tmp"
        img.save(tmp, format="PNG")
        os.replace(tmp, self.dir / "current.png")
        self.refreshes += 1
        if self.keep > 0:
            self.count += 1
            img.save(self.dir / f"page-{self.count:05d}.png")
            old = self.dir / f"page-{self.count - self.keep:05d}.png"
            if old.exists():
                old.unlink()

    def close(self) -> None:
        pass


class NullEink:
    """Nessun display: le pagine si generano ma non si mostrano."""

    min_refresh_s = 0.0

    def __init__(self, width: int = 250, height: int = 122):
        self.width = width
        self.height = height
        self.last: Image.Image | None = None

    def open(self) -> None:
        pass

    def show(self, image: Image.Image, full: bool = True) -> None:
        self.last = image

    def close(self) -> None:
        pass


def make_display(kind: str, width: int, height: int, png_dir: str | None = None) -> EinkDisplay:
    match kind:
        case "png" | "sim":
            return PngEink(png_dir or "/var/lib/luma-node/eink", width, height)
        case "none" | "":
            return NullEink(width, height)
        case "waveshare-2in13b-v4":
            from .eink_2in13b import Waveshare2in13B

            return Waveshare2in13B()
    raise EinkError(f"driver e-ink {kind!r} sconosciuto")
