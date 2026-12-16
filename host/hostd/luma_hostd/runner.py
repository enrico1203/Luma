"""Esecuzione di programmi esterni: sempre con lista di argomenti, mai con la shell."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass

from . import errors
from .errors import HostdError

log = logging.getLogger("luma_hostd.runner")

# Ambiente minimo per i processi figli: niente variabili ereditate per caso.
BASE_ENV = {
    "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
    "LANG": "C.UTF-8",
    "LC_ALL": "C.UTF-8",
}


@dataclass
class Result:
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


class Runner:
    def which(self, name: str) -> str | None:
        return shutil.which(name, path=BASE_ENV["PATH"])

    def run(
        self,
        argv: Sequence[str],
        timeout: float = 30,
        env: dict[str, str] | None = None,
        input: str | None = None,
    ) -> Result:
        if not argv or not all(isinstance(a, str) for a in argv):
            raise ValueError("argv deve essere una lista di stringhe")
        full_env = dict(BASE_ENV)
        if env:
            full_env.update(env)
        log.debug("run %s", argv[0])
        try:
            p = subprocess.run(
                list(argv),
                shell=False,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=full_env,
                input=input,
                stdin=None if input is not None else subprocess.DEVNULL,
                close_fds=True,
            )
        except FileNotFoundError:
            raise HostdError(
                errors.UNSUPPORTED,
                "Programma necessario non installato sull'host",
                {"program": os.path.basename(argv[0])},
            ) from None
        except subprocess.TimeoutExpired:
            raise HostdError(
                errors.TIMEOUT,
                "L'operazione sull'host non ha risposto in tempo",
                {"program": os.path.basename(argv[0]), "timeout_s": timeout},
            ) from None
        return Result(p.returncode, p.stdout or "", p.stderr or "")
