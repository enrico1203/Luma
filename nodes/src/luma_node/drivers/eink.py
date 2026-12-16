"""Display e-ink: interfaccia e driver.

Il modello dei due e-ink non è ancora noto (H-08): la misura predefinita
250x122 è provvisoria e si cambia nel file di installazione. Finché il modello
non c'è, sul nodo vero si usa ``PngEink`` (``sim-eink``) oppure ``NullEink``.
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

    def open(self) -> None: ...

    def show(self, image: Image.Image, full: bool = True) -> None: ...

    def close(self) -> None: ...


class PngEink:
    """Salva ogni aggiornamento come PNG monocromatico (simulatore ``sim-eink``).

    ``current.png`` è sempre l'ultima pagina; con ``keep`` > 0 si tengono anche
    le ultime ``keep`` immagini numerate.
    """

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
    raise EinkError(f"driver e-ink {kind!r} non disponibile: il modello del display non è ancora noto (H-08)")
