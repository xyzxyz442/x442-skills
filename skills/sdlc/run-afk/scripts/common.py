"""common — what every part of run-afk shares: the errors, the clock and the output line.

`Env` holds what a test replaces (the clock, the sleep, the OS name, the answer and the timings).
The errors say how a command ends. `Refused` ends it with exit code 2, `RunStop` ends a run before
the next handoff, `GitFailed` is a failed git call and `Moved` says that a protected branch moved.
This module imports no other module of run-afk.
"""

from __future__ import annotations

import platform
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable


class Refused(Exception):
    """A usage error or a refused preflight. The command exits 2."""


class RunStop(Exception):
    """The run ends here, before the next handoff starts. The message is the reason."""


class GitFailed(Exception):
    pass


@dataclass
class Env:
    """What a test replaces: the clock, the sleep, the OS name, the answer and the timings."""

    clock: Callable[[], float] = time.time
    sleep: Callable[[float], None] = time.sleep
    system: Callable[[], str] = platform.system
    ask: Callable[[str], str] | None = None
    tick_seconds: float = 300
    poll: float = 1.0
    grace: float = 30.0

    def now(self) -> datetime:
        return datetime.fromtimestamp(self.clock(), timezone.utc)

    def stamp(self) -> str:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(self.clock()))


def afk_home() -> Path:
    return Path.home() / ".agents" / "afk"


def say(text: str) -> None:
    print(text, flush=True)


class Moved(Exception):
    """A protected branch moved."""
