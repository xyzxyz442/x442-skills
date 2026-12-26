"""lock — one lock folder for each target repository, so that two runs never share one.

The lock lives in `~/.agents/afk/locks/`. A run takes it at the start and lets go at the end.
The stop request of `run-afk.py stop` is a sibling file of the lock.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

from common import Refused

# A lock folder with no owner file is a lock in the making for this many seconds.
LOCK_GRACE = 30


# --- the lock -----------------------------------------------------------------------------------


def _started(pid: int) -> str:
    """The start time of a process as `ps` prints it, or an empty string."""
    try:
        done = subprocess.run(
            ["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True
        )
    except OSError:
        return ""
    return " ".join(done.stdout.split())


def _alive(pid: int, started: str) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    # A process of the same number that started later is not the owner of the lock.
    now = _started(pid)
    return not (started and now and started != now)


class Lock:
    """One lock folder for each target repository, in `locks/`, with an `owner` file in it.

    The runner creates the folder with `mkdir`, so only one process can. The owner file holds the
    process id, the start time of that process and the run id. A lock is stale, and a new run takes
    it over, when the process is gone, or when a process of that number started at another time.
    A folder with no readable owner file is stale after 30 seconds. A runner looks at the lock,
    takes over a stale one and writes its owner file while it holds an exclusive `flock` on the
    `locks/` folder, so two runners that see the same stale lock cannot both win.
    The stop request is a sibling file `KEY.stop` that names the run to end.
    """

    def __init__(self, base: Path, repo: Path):
        real = os.path.realpath(repo)
        key = re.sub(r"[^A-Za-z0-9._-]+", "-", repo.name) or "repo"
        self.dir = base / f"{key}-{hashlib.sha1(real.encode()).hexdigest()[:10]}"
        self.stop_file = self.dir.with_name(self.dir.name + ".stop")
        self.mine = False

    def _owner(self) -> dict | None:
        try:
            data = json.loads((self.dir / "owner").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        ok = isinstance(data, dict) and type(data.get("pid")) is int
        return data if ok else None

    def holder(self) -> dict | None:
        """The owner of a live lock (`pid`, `run`), or None when there is none or it is stale."""
        if not self.dir.is_dir():
            return None
        owner = self._owner()
        if owner is None:
            try:
                age = time.time() - self.dir.stat().st_mtime
            except FileNotFoundError:  # the folder went away since the first look
                return None
            return {"pid": 0, "run": "unknown"} if age < LOCK_GRACE else None
        started = owner.get("started")
        if _alive(owner["pid"], started if isinstance(started, str) else ""):
            return owner
        return None

    @contextlib.contextmanager
    def _serial(self):
        """An exclusive `flock` on the `locks/` folder: one runner at a time looks at a lock."""
        self.dir.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.dir.parent, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)  # closing the descriptor lets go of the lock

    def acquire(self, run: str) -> None:
        with self._serial():
            self._take(run)

    def _take(self, run: str) -> None:
        for _ in range(2):
            try:
                os.mkdir(self.dir, 0o700)
                break
            except FileExistsError:
                held = self.holder()
                if held:
                    raise Refused(
                        f"another run holds the lock for this repository "
                        f"(process {held['pid']}, run {held.get('run')})"
                    )
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(self.dir / "owner")
                try:
                    os.rmdir(self.dir)
                except FileNotFoundError:
                    pass
                except OSError as err:
                    raise Refused(f"the stale lock {self.dir} cannot be taken: {err}")
        else:
            raise Refused(f"the lock {self.dir} could not be taken")
        owner = {"pid": os.getpid(), "started": _started(os.getpid()), "run": run}
        try:
            with open(self.dir / "owner", "x", encoding="utf-8") as fh:
                fh.write(json.dumps(owner) + "\n")
        except OSError as err:
            raise Refused(f"the lock {self.dir} was taken by another run: {err}")
        self.mine = True

    def release(self) -> None:
        if not self.mine:
            return
        self.mine = False
        with contextlib.suppress(OSError):
            os.unlink(self.dir / "owner")
        with contextlib.suppress(OSError):
            os.rmdir(self.dir)

    def request_stop(self, run: str) -> None:
        self.stop_file.parent.mkdir(parents=True, exist_ok=True)
        self.stop_file.write_text(run + "\n", encoding="utf-8")

    def stop_requested(self, run: str) -> bool:
        try:
            return self.stop_file.read_text(encoding="utf-8").strip() == run
        except OSError:
            return False
