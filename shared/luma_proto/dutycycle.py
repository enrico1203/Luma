"""Limite del tempo di trasmissione su finestra mobile (1% in un'ora = 36 s)."""

from __future__ import annotations

from collections import deque

__all__ = ["DutyCycle"]


class DutyCycle:
    def __init__(self, limit: float = 0.01, window_s: float = 3600.0):
        self.limit = limit
        self.window_s = window_s
        self._events: deque[tuple[float, float]] = deque()  # (inizio, durata)
        self._total = 0.0

    @property
    def budget_s(self) -> float:
        return self.limit * self.window_s

    def _expire(self, now: float) -> None:
        while self._events and self._events[0][0] <= now - self.window_s:
            _, d = self._events.popleft()
            self._total -= d
        if not self._events:
            self._total = 0.0

    def used(self, now: float) -> float:
        self._expire(now)
        return max(0.0, self._total)

    def remaining(self, now: float) -> float:
        return max(0.0, self.budget_s - self.used(now))

    def allows(self, airtime: float, now: float) -> bool:
        return self.used(now) + airtime <= self.budget_s + 1e-9

    def record(self, airtime: float, now: float) -> None:
        self._expire(now)
        self._events.append((now, airtime))
        self._total += airtime

    def wait_time(self, airtime: float, now: float) -> float:
        """Secondi da aspettare prima che ``airtime`` rientri nel limite."""
        self._expire(now)
        if self._total + airtime <= self.budget_s + 1e-9:
            return 0.0
        if airtime > self.budget_s:
            return float("inf")
        excess = self._total + airtime - self.budget_s
        freed = 0.0
        for start, d in self._events:
            freed += d
            if freed >= excess - 1e-9:
                return max(0.0, start + self.window_s - now)
        return self.window_s  # pragma: no cover
