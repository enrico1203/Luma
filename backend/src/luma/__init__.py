"""Backend dell'hub LUMA."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("luma-backend")
except PackageNotFoundError:  # pragma: no cover - sorgenti non installati
    __version__ = "0.0.0"
