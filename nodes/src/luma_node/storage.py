"""File del nodo nella cartella dei dati (predefinita ``/var/lib/luma-node``).

``identity.json``   identità e credenziali dell'abbinamento (permessi 0600)
``config.json``     configurazione attiva; ``config.prev.json`` la precedente
``trial.json``      prova in corso di parametri radio o uplink, con scadenza
``seq.counter``     ``seq`` dei messaggi, a blocchi di 64
``tx.counter``      contatore radio, a blocchi di 64
``replay.json``     contatori radio più alti visti per mittente
``outbox.jsonl``    letture ed eventi non ancora confermati
``camera/``         clip da mandare all'hub
``gateway.json``    stato del ponte: configurazioni confermate e ``seq`` visti per peer
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = ["DataDir", "read_json", "write_json"]


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError):
        return default


def write_json(path: Path, data: Any, private: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(tmp, flags, 0o600 if private else 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


@dataclass
class DataDir:
    root: Path

    def __post_init__(self) -> None:
        self.root = Path(self.root)
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, name: str) -> Path:
        return self.root / name

    @property
    def identity(self) -> Path:
        return self.root / "identity.json"

    @property
    def config(self) -> Path:
        return self.root / "config.json"

    @property
    def config_prev(self) -> Path:
        return self.root / "config.prev.json"

    @property
    def trial(self) -> Path:
        return self.root / "trial.json"

    @property
    def seq_counter(self) -> Path:
        return self.root / "seq.counter"

    @property
    def tx_counter(self) -> Path:
        return self.root / "tx.counter"

    @property
    def replay(self) -> Path:
        return self.root / "replay.json"

    @property
    def outbox(self) -> Path:
        return self.root / "outbox.jsonl"

    @property
    def gateway(self) -> Path:
        return self.root / "gateway.json"

    @property
    def clips(self) -> Path:
        return self.root / "camera"

    @property
    def eink(self) -> Path:
        return self.root / "eink"
