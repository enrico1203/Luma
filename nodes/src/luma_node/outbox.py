"""Messaggi in uscita non ancora confermati, salvati su disco.

Le letture restano qui finché l'hub (MQTT) o il ponte (LoRa) non le
conferma. Il file si riscrive al più ogni ``save_every_s`` secondi per non
consumare la scheda SD: dopo uno spegnimento improvviso si possono perdere le
ultime letture, non quelle vecchie.
"""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

__all__ = ["Outbox"]


class Outbox:
    def __init__(self, path: Path | None, max_items: int = 20000, save_every_s: float = 10.0):
        self.path = path
        self.max_items = max_items
        self.save_every_s = save_every_s
        self.items: dict[int, dict[str, Any]] = {}  # seq -> voce
        self.dropped = 0
        self._dirty = False
        self._last_save = 0.0
        self._load()

    def _load(self) -> None:
        if not self.path or not self.path.exists():
            return
        try:
            for line in self.path.read_text("utf-8").splitlines():
                if line.strip():
                    item = json.loads(line)
                    self.items[int(item["seq"])] = item
        except (OSError, ValueError, KeyError) as exc:
            log.error("coda in uscita illeggibile, si riparte vuoti: %s", exc)
            self.items = {}

    def __len__(self) -> int:
        return len(self.items)

    def __contains__(self, seq: int) -> bool:
        return seq in self.items

    def add(self, item: dict[str, Any]) -> None:
        self.items[int(item["seq"])] = item
        while len(self.items) > self.max_items:
            oldest = min(self.items)
            # si scartano prima le letture, gli eventi sono più preziosi
            readings = [s for s, i in self.items.items() if i.get("kind") == "telemetry"]
            victim = min(readings) if readings else oldest
            del self.items[victim]
            self.dropped += 1
        self._dirty = True
        self.maybe_save()

    def remove(self, seqs) -> None:
        changed = False
        for s in seqs:
            if self.items.pop(int(s), None) is not None:
                changed = True
        if changed:
            self._dirty = True
            self.maybe_save()

    def get(self, seq: int) -> dict[str, Any] | None:
        return self.items.get(seq)

    def ordered(self) -> list[dict[str, Any]]:
        return [self.items[s] for s in sorted(self.items)]

    def maybe_save(self, force: bool = False) -> None:
        if not self._dirty or not self.path:
            return
        now = time.monotonic()
        if not force and now - self._last_save < self.save_every_s:
            return
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                for item in self.ordered():
                    # i campi che iniziano con "_" sono stato in memoria (tentativi, invii)
                    fh.write(json.dumps({k: v for k, v in item.items() if not k.startswith("_")}, ensure_ascii=False))
                    fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self.path)
            self._dirty = False
            self._last_save = now
        except OSError as exc:
            log.error("impossibile salvare la coda in uscita: %s", exc)

    def flush(self) -> None:
        self.maybe_save(force=True)
