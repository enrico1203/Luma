"""Da dove arriva il video: la telecamera CSI del nodo oppure un file in ciclo.

In entrambi i casi è H.264 con un fotogramma chiave al secondo, che il modulo
``camera`` usa per dividere il video e per cercare il movimento.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["CameraSource", "camera_source"]

FPS = 15
SIZES = {"480p": (854, 480), "720p": (1280, 720)}
BITRATE = 2_000_000


@dataclass(frozen=True)
class CameraSource:
    ffmpeg_input: list[str]
    command: list[str] | None = None  # programma che scrive il video su stdout, letto da ffmpeg


def camera_source(resolution: str, sim_video: str | None) -> CameraSource:
    if sim_video:
        return CameraSource(["-re", "-stream_loop", "-1", "-i", sim_video])
    width, height = SIZES[resolution]
    # rpicam-vid riconosce da solo il modello della telecamera (H-03). Da provare sul nodo vero.
    return CameraSource(
        ["-f", "mpegts", "-i", "pipe:0"],
        ["rpicam-vid", "--nopreview", "--timeout", "0", "--width", str(width), "--height", str(height)]
        + ["--framerate", str(FPS), "--intra", str(FPS), "--bitrate", str(BITRATE)]
        + ["--codec", "libav", "--libav-format", "mpegts", "--output", "-"],
    )
