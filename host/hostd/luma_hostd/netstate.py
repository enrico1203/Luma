"""Stato della rete per il display (piano, sezione 7 "Primo avvio e rete").

- `no_link`: nessun collegamento (cavo staccato e WiFi non associato);
- `no_internet`: collegato, ma internet non risponde;
- `online`: internet raggiungibile.

Un'interruzione breve non deve far comparire la schermata WiFi: `state` passa a
`no_link` solo dopo `grace_s` secondi senza collegamento, oppure subito se dal
suo avvio hostd non ha mai visto un collegamento (prima accensione o avvio senza
cavo). `raw_state` è invece il valore istantaneo.
"""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

NO_LINK = "no_link"
NO_INTERNET = "no_internet"
ONLINE = "online"


def iso(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


class NetworkStateTracker:
    def __init__(
        self,
        grace_s: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
    ):
        self.grace_s = grace_s
        self._clock = clock
        self._wall = wall
        self._lock = threading.Lock()
        self.had_link = False
        self.raw_state: str | None = None
        self.raw_since: float | None = None  # monotono
        self.state: str | None = None
        self.state_since: float | None = None

    def update(self, link: bool, internet: bool) -> dict[str, Any]:
        with self._lock:
            now = self._clock()
            raw = NO_LINK if not link else (ONLINE if internet else NO_INTERNET)
            if raw != self.raw_state:
                self.raw_state = raw
                self.raw_since = now
            if link:
                self.had_link = True

            if raw == NO_LINK and self.had_link and self.state not in (None, NO_LINK):
                # Collegamento perso: si aspetta la finestra di tolleranza.
                if now - (self.raw_since or now) >= self.grace_s:
                    target = NO_LINK
                else:
                    target = self.state
            else:
                target = raw
            if target != self.state:
                self.state = target
                # Quando no_link scatta dopo la tolleranza, conta da quando il
                # collegamento è sparito, non da quando è finita l'attesa.
                self.state_since = self.raw_since if target == raw else now
            return self.snapshot_locked(now)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self.snapshot_locked(self._clock())

    def snapshot_locked(self, now: float) -> dict[str, Any]:
        offset = self._wall() - now
        pending = None
        if self.raw_state == NO_LINK and self.state != NO_LINK:
            pending = {
                "state": NO_LINK,
                "for_s": round(now - (self.raw_since or now), 1),
                "after_s": self.grace_s,
            }
        return {
            "state": self.state,
            "state_since": iso(self.state_since + offset) if self.state_since is not None else None,
            "state_for_s": round(now - self.state_since, 1) if self.state_since is not None else None,
            "raw_state": self.raw_state,
            "raw_since": iso(self.raw_since + offset) if self.raw_since is not None else None,
            "pending": pending,
            "grace_s": self.grace_s,
        }


class InternetProbe:
    """Verifica di internet con connessioni TCP a indirizzi pubblici noti.

    Non usa il DNS, così un DNS locale guasto non confonde le due cose.
    """

    def __init__(
        self,
        targets: list[tuple[str, int]],
        timeout_s: float = 2.0,
        interval_s: float = 10.0,
        clock: Callable[[], float] = time.monotonic,
        connect: Callable[[tuple[str, int], float], None] | None = None,
    ):
        self.targets = targets
        self.timeout_s = timeout_s
        self.interval_s = interval_s
        self._clock = clock
        self._connect = connect or _tcp_connect
        self._lock = threading.Lock()
        self.reachable: bool | None = None
        self.latency_ms: float | None = None
        self.checked_at: float | None = None  # tempo reale
        self._checked_mono: float | None = None
        self.target: str | None = None

    def check(self, force: bool = False) -> bool:
        with self._lock:
            now = self._clock()
            if (
                not force
                and self._checked_mono is not None
                and now - self._checked_mono < self.interval_s
                and self.reachable is not None
            ):
                return self.reachable
            ok = False
            self.target = None
            self.latency_ms = None
            for host, port in self.targets:
                t0 = time.monotonic()
                try:
                    self._connect((host, port), self.timeout_s)
                except OSError:
                    continue
                ok = True
                self.latency_ms = round((time.monotonic() - t0) * 1000, 1)
                self.target = f"{host}:{port}"
                break
            self.reachable = ok
            self._checked_mono = now
            self.checked_at = time.time()
            return ok

    def mark_down(self) -> None:
        with self._lock:
            self.reachable = False
            self._checked_mono = None
            self.checked_at = time.time()

    def info(self) -> dict[str, Any]:
        return {
            "reachable": bool(self.reachable),
            "checked_at": iso(self.checked_at),
            "latency_ms": self.latency_ms,
            "target": self.target,
        }


def _tcp_connect(addr: tuple[str, int], timeout: float) -> None:
    family = socket.AF_INET6 if ":" in addr[0] else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(addr)
