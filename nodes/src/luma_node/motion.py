"""Movimento: differenza tra due fotogrammi piccoli in scala di grigi.

Ogni punto del fotogramma ridotto è la media di una zona dell'immagine, quindi
il rumore del sensore quasi sparisce. Il cambio di luce generale (una nuvola,
l'esposizione automatica) si toglie sottraendo la differenza media.
"""

from __future__ import annotations

from collections.abc import Iterable

__all__ = ["WIDTH", "HEIGHT", "MotionDetector"]

WIDTH, HEIGHT = 64, 36
PIXEL_CHANGE = 12  # differenza minima, su 255, perché un punto conti come cambiato


class MotionDetector:
    def __init__(self, sensitivity: int, ignore_zones: Iterable[tuple[float, float, float, float]] = ()):
        zones = list(ignore_zones)
        self._points = [
            y * WIDTH + x
            for y in range(HEIGHT)
            for x in range(WIDTH)
            if not any(_inside((x + 0.5) / WIDTH, (y + 0.5) / HEIGHT, zone) for zone in zones)
        ]
        # quota di immagine che deve cambiare: 10% con sensibilità minima, 1% a metà, 0,1% al massimo
        self._min_changed = max(1, len(self._points) * 0.1 * 10 ** (-sensitivity / 50))
        self._previous: bytes | None = None

    def moved(self, frame: bytes) -> bool:
        previous, self._previous = self._previous, frame
        if previous is None or not self._points:
            return False
        diffs = [frame[i] - previous[i] for i in self._points]
        light = sum(diffs) / len(diffs)
        return sum(abs(d - light) > PIXEL_CHANGE for d in diffs) >= self._min_changed


def _inside(x: float, y: float, zone: tuple[float, float, float, float]) -> bool:
    """Le zone sono ``[x, y, larghezza, altezza]``, in frazioni dell'immagine."""
    left, top, width, height = zone
    return left <= x < left + width and top <= y < top + height
