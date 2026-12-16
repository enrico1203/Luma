"""Limite di tentativi in memoria, a finestra mobile."""

from __future__ import annotations

import math
import time
from collections import defaultdict, deque

from luma.errors import LumaError


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def hit(self, scope: str, key: str, limit: int, window_s: float) -> None:
        """Registra un tentativo; solleva rate_limited oltre il limite."""
        now = time.monotonic()
        q = self._hits[(scope, key)]
        while q and q[0] <= now - window_s:
            q.popleft()
        if len(q) >= limit:
            retry = max(1, math.ceil(q[0] + window_s - now))
            raise LumaError(
                "rate_limited", details={"retry_after_s": retry}, headers={"Retry-After": str(retry)}
            )
        q.append(now)

    def reset(self, scope: str, key: str) -> None:
        self._hits.pop((scope, key), None)

    def clear(self) -> None:
        self._hits.clear()
