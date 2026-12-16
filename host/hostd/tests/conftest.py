from __future__ import annotations

import os
import sys
from collections.abc import Callable, Sequence
from typing import Any

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from luma_hostd.config import Config  # noqa: E402
from luma_hostd.runner import Result  # noqa: E402


class FakeRunner:
    """Runner finto: risponde in base al prefisso degli argomenti."""

    def __init__(self, programs: Sequence[str] = ()):
        self.calls: list[list[str]] = []
        self.envs: list[dict[str, str] | None] = []
        self.rules: list[tuple[tuple[str, ...], Callable[[list[str]], Result] | Result]] = []
        self.programs = set(programs)

    def on(
        self, *prefix: str, rc: int = 0, out: str = "", err: str = "", fn: Callable[[list[str]], Result] | None = None
    ) -> None:
        # Le regole aggiunte dopo hanno la precedenza.
        self.rules.insert(0, (tuple(prefix), fn or Result(rc, out, err)))

    def which(self, name: str) -> str | None:
        return f"/usr/bin/{name}" if name in self.programs else None

    def run(
        self, argv: Sequence[str], timeout: float = 30, env: dict[str, str] | None = None, input: str | None = None
    ) -> Result:
        argv = list(argv)
        assert all(isinstance(a, str) for a in argv)
        self.calls.append(argv)
        self.envs.append(env)
        for prefix, r in self.rules:
            if tuple(argv[: len(prefix)]) == prefix:
                return r(argv) if callable(r) else r
        return Result(127, "", f"nessuna regola per {argv}")

    def find(self, *prefix: str) -> list[list[str]]:
        return [c for c in self.calls if tuple(c[: len(prefix)]) == prefix]


@pytest.fixture
def fake_root(tmp_path: Any) -> Any:
    """Radice finta con /sys, /proc, /boot, /etc."""
    root = tmp_path / "root"

    def w(rel: str, content: str) -> None:
        p = root / rel.lstrip("/")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)

    def iface(name: str, carrier: bool, wireless: bool = False, speed: int = 1000, physical: bool = True) -> None:
        d = f"/sys/class/net/{name}"
        w(f"{d}/carrier", "1\n" if carrier else "0\n")
        w(f"{d}/operstate", "up\n" if carrier else "down\n")
        w(f"{d}/speed", f"{speed if carrier else -1}\n")
        if physical:
            (root / d.lstrip("/") / "device").mkdir(parents=True, exist_ok=True)
        if wireless:
            (root / d.lstrip("/") / "wireless").mkdir(parents=True, exist_ok=True)

    root.mkdir()

    class FakeRoot:
        def __init__(self, path):
            self.path = path
            self.w = w
            self.iface = iface

        def __truediv__(self, other):
            return self.path / other

        def __str__(self):
            return str(self.path)

        def __fspath__(self):
            return str(self.path)

    return FakeRoot(root)


@pytest.fixture
def cfg(fake_root: Any, tmp_path: Any) -> Config:
    c = Config()
    c.root = str(fake_root)
    c.socket_path = str(tmp_path / "run" / "hostd.sock")
    c.socket_group = ""
    c.state_dir = str(tmp_path / "state")
    c.nm_conn_dir = str(tmp_path / "nm")
    c.compose_dir = str(tmp_path / "opt-luma")
    c.probe_targets = [("192.0.2.1", 443)]
    c.power_delay_s = 0
    return c
