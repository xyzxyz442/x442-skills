"""procs — the git calls, the shell commands and the signals of a run.

`git` and its helpers read a repository. `shell` runs one command of the repository (`setup`
or `verify`) in its own process group, with a time limit, and kills what is left at the end.
`Interrupts` turns SIGINT, SIGTERM and SIGHUP into KeyboardInterrupt, except inside a shield.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import time
from pathlib import Path
from typing import Callable

from common import GitFailed

# the exit code of `timeout(1)`, for a command that passed its time limit
SHELL_TIMEOUT = 124


# --- git ----------------------------------------------------------------------------------------


def git(where: Path, *args: str) -> str:
    try:
        done = subprocess.run(
            ["git", "-C", os.fspath(where), *args],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=120,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError) as err:
        raise GitFailed(f"git {args[0]}: {type(err).__name__}") from err
    if done.returncode != 0:
        why = " ".join((done.stderr or done.stdout).split())[-200:]
        raise GitFailed(f"git {args[0]} failed: {why}")
    return done.stdout


def git_has(where: Path, *args: str) -> bool:
    try:
        return (
            subprocess.run(
                ["git", "-C", os.fspath(where), *args],
                capture_output=True,
                timeout=60,
                stdin=subprocess.DEVNULL,
            ).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        return False


def names(repo: Path, id_: str) -> tuple[str, Path]:
    """The work branch and the worktree of a handoff: `feature/ID` and `REPO-afk-ID`, or `-2`."""
    n = 1
    while True:
        tail = "" if n == 1 else f"-{n}"
        branch = f"feature/{id_}{tail}"
        tree = repo.parent / f"{repo.name}-afk-{id_}{tail}"
        taken = git_has(repo, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}")
        if not taken and not os.path.lexists(tree):
            return branch, tree
        n += 1


def changes(worktree: Path, base: str, branch: str) -> list[tuple[str, str]]:
    """`(status, path)` for each file that the branch changed since the base."""
    out = git(
        worktree, "diff", "--name-status", "--no-renames", "-z", f"{base}..{branch}"
    )
    items = out.split("\0")
    return [(items[i][:1], items[i + 1]) for i in range(0, len(items) - 1, 2)]


def current_branch(worktree: Path) -> str:
    try:
        return git(worktree, "symbolic-ref", "--quiet", "--short", "HEAD").strip()
    except GitFailed:
        return "a detached HEAD"


def unsaved(worktree: Path, id_: str) -> list[str]:
    """The files that git does not ignore and a commit does not hold.

    The brief copy of the handoff, `.agents/afk/ID.brief.md`, is the one file that is left out.
    """
    items = git(
        worktree, "status", "--porcelain=v1", "-z", "--untracked-files=all"
    ).split("\0")
    found, i = [], 0
    while i < len(items):
        entry = items[i]
        i += 1
        if len(entry) < 4:
            continue
        code, path = entry[:2], entry[3:]
        if code[0] in "RC":
            i += 1  # the original path follows
        if path != f".agents/afk/{id_}.brief.md":
            found.append(path)
    return found


# --- signals ------------------------------------------------------------------------------------


class Interrupts:
    """SIGINT, SIGTERM and SIGHUP raise KeyboardInterrupt, except inside `shield()`.

    A signal that arrives in a shield is not lost: `pending` becomes true, and the loop stops the
    run after the step.
    """

    SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)

    def __init__(self) -> None:
        self.pending = False
        self._depth = 0
        self._old: dict[int, object] = {}

    def install(self) -> None:
        for sig in self.SIGNALS:
            self._old[sig] = signal.signal(sig, self._on)

    def restore(self) -> None:
        for sig, old in self._old.items():
            signal.signal(sig, old)  # type: ignore[arg-type]
        self._old.clear()

    def _on(self, signum, frame) -> None:  # noqa: ARG002
        if self._depth:
            self.pending = True
            return
        raise KeyboardInterrupt

    @contextlib.contextmanager
    def shield(self):
        self._depth += 1
        try:
            yield
        finally:
            self._depth -= 1


# --- one call with a time limit ------------------------------------------------------------------


def run_group(
    argv: list[str], *, timeout: float, **popen
) -> subprocess.CompletedProcess:
    """Run argv in its own process group, and capture its output as text.

    `subprocess.run` kills only the child on a time limit, so a grandchild goes on and can hold the
    pipes. Here the whole group is killed on a time limit and on any other exit by exception.
    Raises `subprocess.TimeoutExpired` after the kill, and `OSError` when argv cannot start.
    """
    proc = subprocess.Popen(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        start_new_session=True,
        **popen,
    )
    try:
        out, err = proc.communicate(timeout=timeout)
    except BaseException:
        kill_group(proc)
        raise
    return subprocess.CompletedProcess(argv, proc.returncode, out, err)


def kill_group(proc: subprocess.Popen) -> None:
    """Kill the process group of a call, so that no part of it goes on in the background."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signal.SIGKILL)
    # A helper in a group of its own outlives the kill and can hold the pipes. Close them and never
    # read to their end: that read has no time limit.
    for pipe in (proc.stdout, proc.stderr):
        if pipe:
            pipe.close()
    proc.wait()


# --- the shell commands of a run ----------------------------------------------------------------


def private_file(path: Path):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    return os.fdopen(fd, "wb")


def shell(
    command: str,
    cwd: Path,
    env: dict[str, str],
    log: Path,
    minutes: float,
    *,
    tick: Callable[[], None] | None = None,
    tick_seconds: float = 300,
    poll: float = 1.0,
    grace: float = 10.0,
    clock: Callable[[], float] = time.time,
) -> int:
    """Run `sh -c command` in its own process group and return its exit code.

    The output goes to the log file. The limit is `minutes` on the wall clock, and a command that
    passes it gets SHELL_TIMEOUT. Whatever is left in the process group is killed at the end, an
    interrupt included.
    """
    log.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with private_file(log) as out:
        proc = subprocess.Popen(
            ["/bin/sh", "-c", command],
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            deadline = clock() + minutes * 60
            next_tick = time.monotonic() + tick_seconds
            while True:
                try:
                    return proc.wait(timeout=poll)
                except subprocess.TimeoutExpired:
                    pass
                if clock() >= deadline:
                    return SHELL_TIMEOUT
                if tick and time.monotonic() >= next_tick:
                    next_tick = time.monotonic() + tick_seconds
                    tick()
        finally:
            _end_group(proc, grace)


def _end_group(proc: subprocess.Popen, grace: float) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=grace)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            pass
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()
