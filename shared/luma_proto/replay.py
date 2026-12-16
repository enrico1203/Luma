"""Protezione dalle ripetizioni.

Il contratto (contracts/lora.md) chiede di scartare tutto ciò che non supera il
contatore più alto visto per mittente: è il comportamento con ``size=1``, il
predefinito. Con ``size > 1`` la finestra accetta anche contatori leggermente
fuori ordine non ancora visti (utile solo se un giorno il canale riordinasse i
pacchetti; la radio seriale non lo fa).
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

__all__ = ["ReplayWindow", "ReplayGuard"]


class ReplayWindow:
    def __init__(self, size: int = 1, highest: int = -1, bitmap: int = 0):
        if size < 1 or size > 1024:
            raise ValueError("dimensione della finestra fuori intervallo")
        self.size = size
        self.highest = highest
        self.bitmap = bitmap  # bit i = contatore (highest - i) già visto

    def check(self, counter: int) -> bool:
        """True se il contatore è nuovo (non modifica lo stato)."""
        if counter > self.highest:
            return True
        delta = self.highest - counter
        if delta >= self.size:
            return False
        return not (self.bitmap >> delta) & 1

    def accept(self, counter: int) -> bool:
        """Registra il contatore. Restituisce False se è una ripetizione."""
        if not self.check(counter):
            return False
        if counter > self.highest:
            shift = counter - self.highest
            self.bitmap = ((self.bitmap << shift) | 1) & ((1 << self.size) - 1) if shift < self.size else 1
            self.highest = counter
        else:
            self.bitmap |= 1 << (self.highest - counter)
        return True

    def to_dict(self) -> dict[str, Any]:
        return {"size": self.size, "highest": self.highest, "bitmap": self.bitmap}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ReplayWindow":
        return cls(int(d.get("size", 1)), int(d.get("highest", -1)), int(d.get("bitmap", 0)))


class ReplayGuard:
    """Una finestra per mittente, salvata su file a ogni modifica (scrittura atomica)."""

    def __init__(self, path: str | os.PathLike | None = None, size: int = 1):
        self.path = Path(path) if path else None
        self.size = size
        self._windows: dict[str, ReplayWindow] = {}
        self._lock = threading.Lock()
        if self.path and self.path.exists():
            try:
                data = json.loads(self.path.read_text("utf-8"))
                self._windows = {k: ReplayWindow.from_dict(v) for k, v in data.items()}
            except (OSError, ValueError):
                self._windows = {}

    @staticmethod
    def key(network: int, src: int, dst: int | None = None) -> str:
        return f"{network}:{src}" if dst is None else f"{network}:{src}:{dst}"

    def check(self, key: str, counter: int) -> bool:
        w = self._windows.get(key)
        return True if w is None else w.check(counter)

    def accept(self, key: str, counter: int) -> bool:
        with self._lock:
            w = self._windows.setdefault(key, ReplayWindow(self.size))
            ok = w.accept(counter)
            if ok:
                self._save()
            return ok

    def highest(self, key: str) -> int:
        w = self._windows.get(key)
        return -1 if w is None else w.highest

    def forget(self, key: str) -> None:
        with self._lock:
            if self._windows.pop(key, None) is not None:
                self._save()

    def _save(self) -> None:
        if not self.path:
            return
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps({k: w.to_dict() for k, w in self._windows.items()}), "utf-8")
        os.replace(tmp, self.path)
