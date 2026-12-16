"""Contatore persistito a blocchi (contracts/lora.md, "Regole").

Sul disco si salva il limite del blocco riservato. All'avvio si riparte da quel
limite: i numeri del blocco in corso al momento dello spegnimento non si
riusano mai, al prezzo di saltarne al più ``block - 1``. Si scrive su disco una
volta ogni ``block`` valori, con ``fsync`` prima di usare il nuovo blocco.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

__all__ = ["PersistentCounter", "CounterExhausted"]

MAX_COUNTER = 0xFFFFFFFF


class CounterExhausted(RuntimeError):
    """Contatore esaurito: serve una chiave nuova."""


class PersistentCounter:
    def __init__(self, path: str | os.PathLike, block: int = 64, start: int = 0, limit: int = MAX_COUNTER):
        if block < 1:
            raise ValueError("blocco non valido")
        self.path = Path(path)
        self.block = block
        self.limit = limit
        self._lock = threading.Lock()
        stored = self._read()
        self._next = max(start, stored if stored is not None else start)
        self._reserved = self._next  # nessun valore riservato finché non serve

    def _read(self) -> int | None:
        try:
            text = self.path.read_text("ascii").strip()
        except FileNotFoundError:
            return None
        try:
            return int(text)
        except ValueError:
            # file danneggiato: meglio saltare molto avanti che riusare valori
            raise RuntimeError(f"contatore illeggibile in {self.path}") from None

    def _write(self, value: int) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        with open(tmp, "w", encoding="ascii") as fh:
            fh.write(str(value))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.path)
        try:
            dfd = os.open(self.path.parent, os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        except OSError:
            pass

    def next(self) -> int:
        with self._lock:
            value = self._next
            if value > self.limit:
                raise CounterExhausted(str(self.path))
            if value >= self._reserved:
                self._reserved = min(value + self.block, self.limit + 1)
                self._write(self._reserved)
            self._next = value + 1
            return value

    def peek(self) -> int:
        return self._next

    @property
    def reserved_until(self) -> int:
        return self._reserved
