#!/usr/bin/env python3
"""run-afk — build approved handoffs while the owner is away, one fresh claude session each.

    run-afk.py [--repo PATH] plan ID...   show the plan and start nothing
    run-afk.py [--repo PATH] run ID...    show the plan, ask for `yes` at the terminal, then run
    run-afk.py [--repo PATH] usage        show the plan limits now
    run-afk.py [--repo PATH] stop         end the run of this repository after the current session
    run-afk.py [--repo PATH] report RUN   write the report of a run again from its ledger

--repo PATH comes before the command. Its default is the repository of the current folder. Exit
codes: 0 the run finished, 1 it stopped early, 2 a usage error or a refused preflight.

The runner works from the main checkout and is the only writer to the board (`board.py`). For each
handoff it decides, exports, makes a worktree, runs `setup`, starts one build session, runs
`verify` itself, gives the word, imports the result, writes the state and hands the handoff
back. The report is written in a `finally`, so a stop, an interrupt or a crash still gets one.
This slice has no review session, no run branch and no merge, so a dependency that the board does
not call `done` makes a handoff BLOCKED.

A run touches `~/.agents/afk/`: `locks/` (one folder for each repository), `runs/RUN/` (mode 700:
the ledger, the report, and a folder with the log and the settings of each session). The runner
never pushes the target repository and never deletes a worktree or a branch.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import afkconfig  # noqa: E402
import board  # noqa: E402
import guard  # noqa: E402
import report  # noqa: E402
import session  # noqa: E402
import usage  # noqa: E402

MIN_CLAUDE = (2, 1, 259)
WORKER_RULES = os.path.join(".agents", "delegate", "worker.md")
CONTRACT = "The AFK contract"
LID = "Leave the lid open: a closed lid can still put the Mac to sleep."
# A lock folder with no owner file is a lock in the making for this many seconds.
LOCK_GRACE = 30
# The longest wait step, so that the stop file is seen within this many seconds.
WAIT_STEP = 30
# After this many waits with no lower session reading, the run stops.
MAX_WAITS = 3
GAPS_IN_A_ROW = 2
SHELL_TIMEOUT = (
    124  # the exit code of `timeout(1)`, for a command that passed its time limit
)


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


# --- the shell commands of a run ----------------------------------------------------------------


def _private_file(path: Path):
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
    with _private_file(log) as out:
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


# --- the plan -----------------------------------------------------------------------------------


@dataclass
class Plan:
    repo: Path
    cfg: afkconfig.Config
    bd: board.Board
    claude: str | None = None
    version: str = "unknown"
    patterns: tuple[str, ...] = ()
    reading: usage.Usage | None = None
    medians: dict[str, float] = field(default_factory=dict)
    work: list[board.Doc] = field(default_factory=list)
    refused: list[tuple[str, str]] = field(default_factory=list)
    blocked: dict[str, str] = field(default_factory=dict)
    estimate: dict[str, int | None] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


def tasks_in(text: str) -> int:
    return len(re.findall(r"(?m)^#{2,4}\s+Task\s+\d+", text))


def dependency_block(bd: board.Board, doc: board.Doc) -> str | None:
    """Why a dependency stops the handoff, or None. Nothing is merged in this slice."""
    for dep in doc.depends_on:
        try:
            state = bd.doc(dep).status
        except board.BoardError:
            return f"waits on {dep}, which cannot be read on the board"
        if state != "done":
            return f"waits on {dep}, which the board does not call done"
    return None


def claude_version(claude: str) -> tuple[str, str | None]:
    try:
        done = subprocess.run(
            [claude, "--version"],
            capture_output=True,
            text=True,
            timeout=30,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError) as err:
        return "unknown", f"claude --version failed ({type(err).__name__})"
    found = re.search(r"(\d+)\.(\d+)\.(\d+)", done.stdout)
    if done.returncode != 0 or not found:
        return "unknown", "claude --version printed no version"
    version = tuple(int(n) for n in found.groups())
    text = ".".join(found.groups())
    if version < MIN_CLAUDE:
        need = ".".join(str(n) for n in MIN_CLAUDE)
        return text, f"Claude Code {text} is older than {need}"
    return text, None


def make_plan(
    repo: Path, cfg: afkconfig.Config, env: Env, ids: list[str], lock: Lock
) -> Plan:
    """Check everything that can be checked now and choose the handoffs. Nothing is written."""
    try:
        bd = board.Board(repo, "plan")
    except board.BoardError as err:
        raise Refused(str(err))
    plan = Plan(repo, cfg, bd)
    bad = plan.problems.append

    plan.claude = shutil.which("claude")
    if plan.claude is None:
        bad("claude is not on PATH")
    else:
        plan.version, why = claude_version(plan.claude)
        if why:
            bad(why)
        try:
            plan.reading = usage.read(plan.claude)
        except usage.UsageError as err:
            bad(f"the usage cannot be read, so no session may start: {err}")
        if plan.reading and plan.reading.rows is None and cfg.usd_per_run is None:
            bad("this account has no plan limits, so limits.usdPerRun must be set")
    if env.system() == "Darwin":
        try:
            power = subprocess.run(
                ["pmset", "-g", "batt"], capture_output=True, text=True, timeout=30
            ).stdout
        except (OSError, subprocess.SubprocessError):
            power = ""
        if "AC Power" not in power:
            bad("the Mac is not on AC power, or the power source cannot be read")
    if not cfg.verify:
        bad(
            "verify is not set: put `verify` in .agents/afk.json (the repository decides it)"
        )
    try:
        rules = (repo / WORKER_RULES).read_text(encoding="utf-8")
    except OSError:
        rules = ""
    if CONTRACT not in rules:
        bad(
            f"{WORKER_RULES} has no section {CONTRACT!r}: run the setup-delegate-agent skill"
        )
    held = lock.holder()
    if held:
        bad(
            f"another run holds the lock (process {held['pid']}, run {held.get('run')})"
        )
    try:
        plan.patterns = guard.protected_patterns(repo, cfg)
        guard.snapshot(repo, plan.patterns)
    except guard.GuardError as err:
        bad(f"the guard cannot read the repository: {err}")
    if not git_has(repo, "rev-parse", "--verify", "--quiet", "HEAD"):
        bad("the repository has no commit")
    plan.medians = report.medians(afk_home() / "runs", "build")

    try:
        work, refused = bd.select(ids, cfg.handoffs)
    except board.BoardError as err:
        raise Refused(f"the board cannot be read: {err}")
    plan.refused = list(refused)
    for doc in work:
        plan.estimate[doc.id] = None
        if doc.plan:
            path = repo / doc.plan
            try:
                n = tasks_in(path.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                plan.refused.append(
                    (doc.id, f"the plan file {doc.plan} cannot be read")
                )
                continue
            if n:
                estimate = n * 3 + 1
                if estimate > cfg.agents_per_session:
                    plan.refused.append(
                        (
                            doc.id,
                            f"the plan has {n} tasks, so about {estimate} sub-agents, "
                            f"and agentsPerSession is {cfg.agents_per_session}",
                        )
                    )
                    continue
                plan.estimate[doc.id] = estimate
        plan.work.append(doc)
        why = dependency_block(bd, doc)
        if why:
            plan.blocked[doc.id] = why
    return plan


def _percent(value) -> str:
    return "unknown" if value is None else f"{value:g} %"


def print_plan(plan: Plan, env: Env) -> None:
    cfg, one = plan.cfg, report.line
    model = cfg.models["build"]
    say(f"AFK plan for {plan.repo}")
    say("")
    say(f"Handoffs, in order ({len(plan.work)} of at most {cfg.handoffs}):")
    for n, doc in enumerate(plan.work, 1):
        branch, tree = names(plan.repo, doc.id)
        agents = plan.estimate.get(doc.id)
        say(f"  {n}. {one(doc.id)} — {one(doc.title) or 'no title'}")
        say(f"     branch {branch}, worktree {tree}")
        say(f"     plan {doc.plan or 'none; the build session writes one first'}")
        say(
            "     sub-agents "
            + (
                f"about {agents}"
                if agents
                else f"unknown; ceiling {cfg.agents_per_session}"
            )
        )
        if doc.id in plan.blocked:
            say(f"     BLOCKED, no session: {one(plan.blocked[doc.id])}")
    if not plan.work:
        say("  none")
    if plan.refused:
        say("Refused:")
        for id_, why in plan.refused:
            say(f"  {one(id_)} — {one(why)}")
    say("")
    say(
        f"Sessions: at most {len(plan.work)}, one build session for each handoff in this slice"
    )
    say(f"Model: build {model.name}, effort {model.effort}")
    say(f"setup:  {one(cfg.setup) if cfg.setup else 'none'}")
    say(f"verify: {one(cfg.verify) if cfg.verify else 'NOT SET'}")
    say("These commands run on this machine, in each worktree, with the git guard on.")
    say(
        f"Ceilings: ${cfg.usd_per_session:g} and {cfg.minutes_per_session} minutes for a session, "
        f"{cfg.agents_per_session} sub-agents, {cfg.hours:g} hours for the run"
    )
    cap = "none" if cfg.usd_per_run is None else f"${cfg.usd_per_run:g}"
    say(f"          run cap {cap}, hard stop at {cfg.hard_stop} %")
    say(
        f"Limits: session stop at {cfg.session_stop} % ({cfg.session_on_reach}), week stop at "
        f"{cfg.weekly_stop} %, at most {cfg.weekly_max_run} points of week for this run"
    )
    if plan.reading is None:
        say("Use now: unknown")
    elif plan.reading.rows is None:
        say("Use now: no plan limits on this account")
    else:
        say(
            f"Use now: session {_percent(usage.session(plan.reading, model.name))}, "
            f"week {_percent(usage.week(plan.reading, model.name))}"
        )
    m = plan.medians
    say(
        "Past build sessions (median of the last 10): "
        + (
            f"session {_num(m, 'session', '{:g} points')}, week {_num(m, 'weekly', '{:g} points')}, "
            f"${_num(m, 'usd', '{:.2f}')}, {_num(m, 'minutes', '{:.0f} minutes')}"
            if m
            else "session unknown, week unknown, cost unknown, time unknown"
        )
    )
    say(f"Claude Code {plan.version}")
    say(LID)
    if plan.problems:
        say("")
        say("The preflight REFUSES this run:")
        for why in plan.problems:
            say(f"  - {one(why)}")


def _num(medians: dict[str, float], key: str, fmt: str) -> str:
    return fmt.format(medians[key]) if key in medians else "unknown"


# --- the prompt ---------------------------------------------------------------------------------


def prompt_for(
    run: str,
    repo: Path,
    doc: board.Doc,
    brief: Path,
    branch: str,
    base: str,
    agents: int,
) -> str:
    plan = (
        f"3. {repo / doc.plan} — the plan for that assignment."
        if doc.plan
        else "3. This handoff has no plan. Write a short one first, commit it, then build it."
    )
    return f"""AFK run {run}. Nobody is at the keyboard, so nobody can answer a question.

Read these files first, in this order:
1. {repo / WORKER_RULES} — your rules. The section "{CONTRACT}" applies to you.
2. {brief} — your assignment.
{plan}

Branch: {branch}. Your worktree stands on it already. Do not create, switch or merge a branch.
Base commit: {base}
Result file: .agents/afk/{doc.id}.brief.md in your worktree. Do not commit it.

Follow the installed skills, as an attended session does. The x442 skills come first.
- x442-run-handoff — the slices and the boxes in "## Verify".
- x442-swarm-handoff — its worker rules and its result words.
- x442-run-delegate-agent — the agents that the repository permits.
- x442-debug — first, when the handoff reports a defect.
- x442-check-skill — at each commit that changes a skill or a governance doc.
- superpowers:writing-plans — only when the handoff has no plan.
- superpowers:subagent-driven-development — to build the plan, test first.
Without the superpowers plugin, use superpowers:executing-plans. Without that, build one task at a
time, test first.

Do not run a skill that waits for a person: superpowers:brainstorming, grilling, and
superpowers:finishing-a-development-branch. Write an open call in place of a question.
The yes to the plan of this run covers sub-agents. You may start up to {agents}. A hook denies each
call above that number.

Your final message is one short paragraph: the result status, the branch, and what is missing.
"""


# --- one run ------------------------------------------------------------------------------------


@dataclass
class Rec:
    """What one handoff has gone through, while the runner builds it."""

    doc: board.Doc
    branch: str = ""
    worktree: Path | None = None
    dir: Path | None = None
    base: str = ""
    brief: Path | None = None
    # The export claims the lease first and writes the brief after. A handoff is "claimed" from the
    # moment that the export starts, and "exported" only when it returned.
    claimed: bool = False
    exported: bool = False
    end: str | None = None
    commits: int = 0
    verify_rc: int | None = None
    result: board.BriefResult | None = None
    touched: list[str] = field(default_factory=list)
    denials: tuple[str, ...] = ()
    blocked_by: str | None = None


class Moved(Exception):
    """A protected branch moved."""


class Run:
    def __init__(self, plan: Plan, env: Env, run_id: str, run_dir: Path, lock: Lock):
        self.plan, self.env, self.cfg, self.repo = plan, env, plan.cfg, plan.repo
        self.id, self.dir, self.lock = run_id, run_dir, lock
        self.bd = board.Board(plan.repo, run_id)
        self.ledger = report.Ledger(run_dir / "ledger.jsonl")
        self.sig = Interrupts()
        self.model = self.cfg.models["build"]
        self.deadline = env.now() + timedelta(hours=self.cfg.hours)
        self.week_start: float | None = None
        self.spent = 0.0
        self.gaps = 0
        self.halted: str | None = None
        self.snapshot: dict[str, str] = {}
        self.last_reading: dict[str, float | None] = {}
        self.keep_awake: subprocess.Popen | None = None

    # --- records ---

    def log(self, kind: str, **fields) -> None:
        self.ledger.add({"kind": kind, "at": self.env.stamp(), **fields})

    def note(self, text: str, detail: str | None = None) -> None:
        print(f"run-afk: {text}" + (f" ({detail})" if detail else ""), file=sys.stderr)
        self.log("note", text=text, detail=detail)

    def halt(self, reason: str) -> None:
        if self.halted is None:
            self.halted = reason

    # --- the loop ---

    def execute(self) -> int:
        try:
            self.sig.install()
            self.caffeinate()
            self.log(
                "start",
                run=self.id,
                repo=self.repo.name,
                repo_path=str(self.repo),
                handoffs=[{"id": d.id, "title": d.title} for d in self.plan.work],
                refused=[list(r) for r in self.plan.refused],
            )
            self.snapshot = guard.snapshot(self.repo, self.plan.patterns)
            for doc in self.plan.work:
                if self.sig.pending:
                    self.halt("interrupted")
                if self.lock.stop_requested(self.id):
                    self.halt("stop requested: the run ends after the last session")
                if self.halted:
                    break
                self.handle(doc)
        except BaseException as err:  # noqa: BLE001
            with self.sig.shield():
                self.stopped_by(err)
        return self.finish()

    def stopped_by(self, err: BaseException) -> None:
        """Say why the loop ended, for each way that it can end."""
        if isinstance(err, RunStop):
            self.halt(str(err))
        elif isinstance(err, KeyboardInterrupt):
            self.halt("interrupted")
        elif isinstance(err, guard.GuardError):
            self.halt("the git guard failed, so no session may run")
            self.note("the git guard failed", str(err))
        else:
            self.note(
                f"the runner stopped on an error ({type(err).__name__})", str(err)
            )
            self.halt(f"the runner stopped on an error ({type(err).__name__})")

    def caffeinate(self) -> None:
        if self.env.system() != "Darwin":
            return
        try:
            self.keep_awake = subprocess.Popen(
                ["caffeinate", "-i", "-w", str(os.getpid())],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            self.keep_awake = None
            self.note("caffeinate is missing, so the Mac may sleep during the run")

    def finish(self) -> int:
        """Write the report, file it, let go of the lock. A second interrupt loses nothing."""
        path = self.dir / "report.md"
        try:
            with self.sig.shield():
                if self.sig.pending:
                    self.halt("interrupted")
                self.log("end", stopped=self.halted)
                body = report.render(self.ledger.events())
                with _private_file(path) as fh:
                    fh.write(body.encode("utf-8"))
            doc = self.bd.file_report(self.id, f"AFK run {self.id}", body)
            self.log("report", doc=doc)
            say(f"run-afk: the report is the board doc {doc}; a copy is in {path}")
            code = 0
        except BaseException as err:  # noqa: BLE001
            print(
                f"run-afk: the report could not be filed on the board "
                f"({type(err).__name__}); it is in {path}",
                file=sys.stderr,
            )
            code = 1
        finally:
            # Each step has its own guard: an interrupt in one must not skip the next.
            with self.sig.shield():
                for step in (self.stop_awake, self.sig.restore, self.lock.release):
                    with contextlib.suppress(BaseException):
                        step()
        return 1 if self.halted else code

    def stop_awake(self) -> None:
        if self.keep_awake:
            self.keep_awake.terminate()
            self.keep_awake.wait(timeout=5)

    # --- limits ---

    def reading(self) -> usage.Usage:
        try:
            return usage.read(self.plan.claude)
        except usage.UsageError as err:
            raise RunStop(f"the usage cannot be read, so no session starts: {err}")

    def summary(self, u: usage.Usage | None) -> dict[str, float | None]:
        if u is None:
            return {"session": None, "weekly": None}
        return {
            "session": usage.session(u, self.model.name),
            "weekly": usage.week(u, self.model.name),
        }

    def await_go(self) -> None:
        """Read the usage and decide. Wait for a reset in short steps. Raise RunStop to end."""
        waits, seen = 0, None
        while True:
            if self.env.now() >= self.deadline:
                raise RunStop(f"the time limit of {self.cfg.hours:g} hours is reached")
            u = self.reading()
            self.last_reading = self.summary(u)
            if self.week_start is None:
                self.week_start = usage.week(u, self.model.name)
            try:
                decision = usage.decide(
                    u,
                    self.cfg,
                    model=self.model.name,
                    week_start=self.week_start,
                    expected=report.medians(self.dir.parent, "build"),
                    spent_usd=self.spent,
                    now=self.env.now(),
                    deadline=self.deadline,
                )
            except usage.UsageError as err:
                raise RunStop(str(err))
            if decision.action == "go":
                return
            if decision.action == "stop":
                raise RunStop(decision.reason)
            level = self.last_reading["session"]
            if seen is not None and level is not None and level < seen:
                waits = 0
            seen = level
            if waits >= MAX_WAITS:
                raise RunStop(
                    f"waited {MAX_WAITS} times and the session reading did not fall: "
                    f"{decision.reason}"
                )
            waits += 1
            self.note(f"waiting for the reset at {decision.until}: {decision.reason}")
            self.wait_until(decision.until)

    def wait_until(self, until: datetime) -> None:
        while self.env.now() < until:
            if self.lock.stop_requested(self.id):
                raise RunStop("stop requested during a wait")
            if self.sig.pending:
                raise KeyboardInterrupt
            if self.env.now() >= self.deadline:
                raise RunStop(f"the time limit of {self.cfg.hours:g} hours is reached")
            left = (until - self.env.now()).total_seconds()
            self.env.sleep(max(min(left, WAIT_STEP), 0.01))

    def tick(self, id_: str) -> Callable[[], str | None]:
        def tick() -> str | None:
            self.keep_lease(id_)
            try:
                u = usage.read(self.plan.claude)
            except usage.UsageError as err:
                self.note("the usage could not be read during a session", str(err))
                return None
            self.log("usage", **self.summary(u))
            if usage.over_hard_stop(u, self.cfg, self.model.name):
                self.note(
                    f"a limit is at or over the hard stop of {self.cfg.hard_stop} %"
                )
                return "hard-stop"
            return None

        return tick

    def guard_check(self) -> None:
        after = guard.snapshot(self.repo, self.plan.patterns)
        gone = guard.moved(self.snapshot, after)
        if gone:
            self.halt(f"BRANCH moved during the run: {', '.join(gone)}")
            raise Moved

    # --- one handoff ---

    def handle(self, doc: board.Doc) -> None:
        rec = Rec(doc)
        rec.blocked_by = dependency_block(self.bd, doc)
        if rec.blocked_by:
            self.conclude(rec)
            return
        self.await_go()
        rec.branch, rec.worktree = names(self.repo, doc.id)
        rec.dir = self.dir / f"{doc.id}-build"
        rec.dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        rec.base = git(self.repo, "rev-parse", "HEAD").strip()
        self.log(
            "begin",
            id=doc.id,
            title=doc.title,
            branch=rec.branch,
            worktree=str(rec.worktree),
        )
        failure: BaseException | None = None
        try:
            self.build(rec)
        except BaseException as err:  # noqa: BLE001
            failure = err
        # From the first handler to the end of `conclude`, a signal waits: the lease goes back.
        with self.sig.shield():
            if failure is not None:
                self.failed(rec, failure)
            self.conclude(rec)
        if failure is not None and not isinstance(
            failure, (Exception, KeyboardInterrupt)
        ):
            raise failure

    def failed(self, rec: Rec, err: BaseException) -> None:
        if isinstance(err, KeyboardInterrupt):
            self.halt("interrupted")
            rec.end = "stopped"
        elif isinstance(err, Moved):
            rec.end = "branch-moved"
        elif isinstance(err, guard.GuardError):
            self.halt("the git guard failed, so no session may run")
            self.note("the git guard failed", str(err))
            rec.end = "runner-error"
        else:
            self.halt(f"the runner stopped on an error ({type(err).__name__})")
            self.note(
                f"the runner failed on {rec.doc.id}", f"{type(err).__name__}: {err}"
            )
            rec.end = "runner-error"

    def build(self, rec: Rec) -> None:
        cfg, doc = self.cfg, rec.doc
        assert rec.dir is not None and rec.worktree is not None
        rec.claimed = (
            True  # the export claims first and writes after: a failure keeps the lease
        )
        try:
            rec.brief = self.bd.export(doc.id, rec.branch, rec.dir / "brief")
        except board.BoardError as err:
            self.note(f"the board refused the export of {doc.id}", str(err))
            rec.end = "export-failed"
            return
        rec.exported = True
        git(self.repo, "worktree", "add", "-b", rec.branch, str(rec.worktree), rec.base)
        added = guard.install(rec.dir / "hooks", self.repo, rec.branch)
        env = {**os.environ, **added}
        self.guard_check()

        if cfg.setup:
            code = self.run_shell("setup", cfg.setup, rec, env)
            self.guard_check()
            if code != 0:
                rec.end = "setup-failed"
                self.note(f"setup of {doc.id} exited {code}")
                return

        spec = session.Spec(
            role="build",
            prompt=prompt_for(
                self.id,
                self.repo,
                doc,
                rec.brief,
                rec.branch,
                rec.base,
                cfg.agents_per_session,
            ),
            cwd=rec.worktree,
            model=self.model,
            env=added,
            settings=rec.dir / "settings.json",
            usd=cfg.usd_per_session,
            minutes=cfg.minutes_per_session,
            log=rec.dir / "session.jsonl",
        )
        session.write_settings(spec.settings, cfg)
        before, began = dict(self.last_reading), self.env.clock()
        try:
            res = session.run(
                spec,
                self.plan.claude,
                self.tick(doc.id),
                self.env.tick_seconds,
                poll=self.env.poll,
                grace=self.env.grace,
            )
        except KeyboardInterrupt:
            res = session.Result("stopped", None, None, None, (), None, "")
            self.halt("interrupted")
        self.spent += res.usd if res.usd is not None else cfg.usd_per_session
        try:
            after = self.summary(usage.read(self.plan.claude))
        except usage.UsageError as err:
            after = self.summary(None)
            self.note("the usage could not be read after a session", str(err))
        self.log(
            "session",
            id=doc.id,
            role="build",
            end=res.end,
            usd=res.usd,
            turns=res.turns,
            agents=res.agents,
            minutes=round((self.env.clock() - began) / 60, 2),
            before=before,
            after=after,
            denials=list(res.denials),
        )
        rec.end, rec.denials = res.end, res.denials
        if res.end == "hard-stop":
            self.halt("hard stop: a limit reached the hard stop during a session")
        self.guard_check()
        if res.end != "ok":
            with contextlib.suppress(GitFailed, ValueError):
                self.count_commits(rec)
            return
        self.inspect(rec, env)

    def count_commits(self, rec: Rec) -> None:
        """The commits of the work branch since the base. Read from the repository, so a worktree
        that is gone does not hide them."""
        if git_has(
            self.repo, "show-ref", "--verify", "--quiet", f"refs/heads/{rec.branch}"
        ):
            out = git(self.repo, "rev-list", "--count", f"{rec.base}..{rec.branch}")
            rec.commits = int(out)

    def inspect(self, rec: Rec, env: dict[str, str]) -> None:
        """Read what the session left, run `verify`, and note each judge and frozen path."""
        cfg, doc = self.cfg, rec.doc
        tree = rec.worktree
        assert tree is not None and rec.dir is not None
        if not tree.is_dir():
            rec.end = "worktree-gone"
            return
        have = current_branch(tree)
        if have != rec.branch:
            rec.touched.append(f"the worktree is on {have}, not on the work branch")
        self.count_commits(rec)
        if git_has(
            self.repo, "show-ref", "--verify", "--quiet", f"refs/heads/{rec.branch}"
        ):
            for status, path in changes(tree, rec.base, rec.branch):
                judge = status != "A" and afkconfig.matches(path, cfg.judges)
                if judge or afkconfig.matches(path, cfg.frozen):
                    rec.touched.append(path)
        rec.result = board.read_result(brief_copy(tree, doc.id) or tree / "none")
        if rec.commits == 0 or rec.result is None or rec.result.status == "blocked":
            return
        rec.touched += [f"uncommitted: {p}" for p in unsaved(tree, doc.id)]
        rec.verify_rc = self.run_shell("verify", cfg.verify or "false", rec, env)
        self.guard_check()

    def keep_lease(self, id_: str) -> None:
        try:
            self.bd.touch(id_)
        except board.BoardError as err:
            self.note(f"the lease of {id_} could not be kept alive", str(err))

    def run_shell(self, name: str, command: str, rec: Rec, env: dict[str, str]) -> int:
        assert rec.worktree is not None and rec.dir is not None
        code = shell(
            command,
            rec.worktree,
            env,
            rec.dir / f"{name}.log",
            self.cfg.minutes_per_session,
            tick=lambda: self.keep_lease(rec.doc.id),
            tick_seconds=self.env.tick_seconds,
            poll=self.env.poll,
            grace=self.env.grace,
            clock=self.env.clock,
        )
        if code == SHELL_TIMEOUT:
            self.note(f"{name} of {rec.doc.id} passed its time limit")
        return code

    # --- the end of one handoff ---

    def conclude(self, rec: Rec) -> None:
        """Give the word, write the board, hand the lease back and log the outcome.

        Nothing in here may skip the hand back: a crash in the closing steps becomes a GAP.
        """
        doc = rec.doc
        failed = "the runner failed while it closed this handoff"
        word, why = report.GAP, failed
        withheld, shown_calls, boxes = False, [], ()
        outcome = None
        try:
            boxes = self.missing_boxes(rec)
            outcome = report.Outcome(
                id=doc.id,
                title=doc.title,
                branch=rec.branch or None,
                end=rec.end,
                commits=rec.commits,
                verify_rc=rec.verify_rc,
                result=rec.result,
                missing_boxes=boxes,
                touched=tuple(rec.touched),
                blocked_by=rec.blocked_by,
                denials=rec.denials,
            )
            word, why = report.word(outcome)
            if rec.exported:
                ok = True
                if word != report.GAP and rec.result is not None:
                    ok = self.import_result(rec)
                if ok:
                    ok = self.write_state(rec, outcome, word, why)
                if ok:
                    shown_calls = self.read_calls(doc.id)
                else:
                    withheld = True
                    if word in (report.PASS, report.ISSUES):
                        word = report.ISSUES
                        why = (
                            "the board refused the worker's text; "
                            f"read it in the worktree {self.folder(rec)}"
                        )
                    else:
                        why += "; the board refused the worker's text"
                    self.write_state(rec, outcome, word, why, neutral=True)
        except Exception as err:  # noqa: BLE001
            self.note(
                f"the runner failed while it closed {doc.id}",
                f"{type(err).__name__}: {err}",
            )
            word, why, withheld, shown_calls = report.GAP, failed, True, []
        note = why if word != report.PASS else f"{why}; no AFK review yet"
        lease = self.hand_back(rec, word, note) if rec.claimed else "none"
        self.log(
            "outcome",
            id=doc.id,
            title=doc.title,
            word=word,
            reason=why,
            note=note,
            branch=rec.branch or None,
            worktree=str(rec.worktree) if rec.worktree else None,
            commits=rec.commits,
            verify_rc=rec.verify_rc,
            end=rec.end,
            denials=[] if withheld else list(rec.denials),
            touched=[] if withheld else list(rec.touched),
            missing_boxes=[] if withheld else list(boxes),
            open_calls=shown_calls,
            withheld=withheld,
            lease=lease,
        )
        if word == report.GAP:
            self.gaps += 1
        elif word != report.BLOCKED or rec.claimed:
            self.gaps = 0
        if word == report.GAP and self.gaps >= GAPS_IN_A_ROW:
            self.halt(f"{GAPS_IN_A_ROW} GAP results in a row")

    @staticmethod
    def folder(rec: Rec) -> str:
        """The worktree by its folder name. A path can name a person, and the board is shared."""
        return rec.worktree.name if rec.worktree else "none"

    def missing_boxes(self, rec: Rec) -> tuple[str, ...]:
        """Each box of `## Verify` that the evidence does not name, from the doc on the board."""
        if rec.result is None:
            return ()
        evidence, missing = rec.result.evidence.lower(), []
        for row in rec.doc.sections.get("Verify", "").splitlines():
            row = row.strip()
            if not row.startswith("- ") or " — " not in row:
                continue
            name, how = (part.strip() for part in row[2:].split(" — ", 1))
            if how.lower().startswith("n/a") or not name:
                continue
            if name.lower() not in evidence:
                missing.append(name)
        return tuple(missing)

    def import_result(self, rec: Rec) -> bool:
        assert rec.worktree is not None and rec.brief is not None
        copy = brief_copy(rec.worktree, rec.doc.id)
        if copy is None:
            return False
        try:
            shutil.copyfile(copy, rec.brief)
            self.bd.import_result(rec.brief)
        except Exception as err:  # noqa: BLE001
            self.note(f"the board refused the result of {rec.doc.id}", str(err))
            return False
        return True

    def state_text(self, rec: Rec, o: report.Outcome, word: str, why: str) -> str:
        rows = [
            f"AFK run {self.id} — {word} — {why}.",
            f"Branch {rec.branch}, worktree {self.folder(rec)}.",
            f"Commits {rec.commits}; verify "
            + ("did not run" if rec.verify_rc is None else f"exited {rec.verify_rc}")
            + ".",
        ]
        if o.touched:
            rows.append(
                "Judges, frozen paths and unsaved files: " + ", ".join(o.touched) + "."
            )
        if o.denials:
            rows.append("Denied calls: " + ", ".join(o.denials) + ".")
        if word == report.PASS:
            rows.append("No AFK review yet.")
        return "\n".join(rows)

    def write_state(
        self, rec: Rec, o: report.Outcome, word: str, why: str, neutral: bool = False
    ) -> bool:
        calls = [] if neutral or rec.result is None else list(rec.result.open_calls)
        text = (
            f"AFK run {self.id} — {word} — {why}. The branch is {rec.branch}."
            if neutral
            else self.state_text(rec, o, word, why)
        )
        try:
            self.bd.set_state(rec.doc.id, text, calls)
        except Exception as err:  # noqa: BLE001
            self.note(f"the board refused the state of {rec.doc.id}", str(err))
            return False
        return True

    def read_calls(self, id_: str) -> list[str]:
        try:
            body = self.bd.doc(id_).sections.get("Open calls", "")
        except Exception as err:  # noqa: BLE001
            self.note(f"the open calls of {id_} could not be read back", str(err))
            return []
        return [
            row.strip()[2:] for row in body.splitlines() if row.strip().startswith("- ")
        ]

    def hand_back(self, rec: Rec, word: str, note: str) -> str:
        """Release the lease for review. Return `released`, `kept` or `none` (it was not ours)."""
        if not rec.exported:
            # The export may have failed before its claim or after it.
            try:
                if not self.bd.holds(rec.doc.id):
                    return "none"
            except Exception as err:  # noqa: BLE001
                self.note(f"the lease of {rec.doc.id} could not be looked up", str(err))
        wording = f"{word} — {note}; branch {rec.branch}"
        for text in (wording, f"{word} — see the AFK report; branch {rec.branch}"):
            try:
                self.bd.hand_back(rec.doc.id, text)
                return "released"
            except Exception as err:  # noqa: BLE001
                self.note(f"the hand back of {rec.doc.id} failed", str(err))
                if board.NOT_HOLDER in str(err):
                    return (
                        "none"  # the lease is another session's: nothing here to keep
                    )
        return "kept"


def brief_copy(worktree: Path, id_: str) -> Path | None:
    """The brief copy that a session left, or None. A link that leaves the worktree is no copy."""
    path = worktree / ".agents" / "afk" / f"{id_}.brief.md"
    real, root = os.path.realpath(path), os.path.realpath(worktree)
    inside = real == os.path.join(root, ".agents", "afk", f"{id_}.brief.md")
    return path if inside and os.path.isfile(real) else None


# --- the commands -------------------------------------------------------------------------------


def find_repo(args) -> Path:
    start = Path(args.repo or os.getcwd())
    try:
        top = git(start, "rev-parse", "--show-toplevel").strip()
    except GitFailed:
        raise Refused(f"{start} is not inside a git repository")
    return Path(os.path.realpath(top))


def prepare(args, env: Env) -> tuple[Plan, Lock]:
    repo = find_repo(args)
    try:
        cfg = afkconfig.load(repo, Path.home())
    except afkconfig.ConfigError as err:
        raise Refused(str(err))
    lock = Lock(afk_home() / "locks", repo)
    return make_plan(repo, cfg, env, list(getattr(args, "ids", [])), lock), lock


def cmd_plan(args, env: Env) -> int:
    plan, _ = prepare(args, env)
    print_plan(plan, env)
    return 2 if plan.problems else 0


def new_run(env: Env) -> tuple[str, Path]:
    runs = afk_home() / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    for folder in (afk_home(), runs):
        os.chmod(folder, 0o700)
    stamp, n = time.strftime("%Y%m%d-%H%M%S", time.localtime(env.clock())), 1
    while True:
        run = stamp if n == 1 else f"{stamp}-{n}"
        try:
            os.mkdir(runs / run, 0o700)
            return run, runs / run
        except FileExistsError:
            n += 1


def cmd_run(args, env: Env) -> int:
    ask = env.ask
    if ask is None and not sys.stdin.isatty():
        print("run-afk needs a person at a terminal", file=sys.stderr)
        return 2
    plan, lock = prepare(args, env)
    print_plan(plan, env)
    if plan.problems:
        return 2
    if not plan.work:
        raise Refused("no handoff is ready to build")
    try:
        answer = (ask or input)("\nType yes to start this run: ")
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer.strip() != "yes":
        raise Refused("not started: the answer was not yes")
    run_id, run_dir = new_run(env)
    lock.acquire(run_id)
    try:
        return Run(plan, env, run_id, run_dir, lock).execute()
    except board.BoardError as err:
        raise Refused(str(err))
    finally:
        lock.release()


def cmd_usage(args, env: Env) -> int:
    claude = shutil.which("claude")
    if claude is None:
        raise Refused("claude is not on PATH")
    try:
        reading = usage.read(claude)
    except usage.UsageError as err:
        raise Refused(f"the usage cannot be read: {err}")
    if reading.rows is None:
        say("No plan limits on this account (an API key).")
        return 0
    for row in reading.rows:
        scope = f" ({report.line(row.model)})" if row.model else ""
        reset = row.resets_at.isoformat() if row.resets_at else "no reset time"
        say(f"{report.line(row.kind)}{scope}: {row.percent:g} %, resets {reset}")
    return 0


def cmd_stop(args, env: Env) -> int:
    repo = find_repo(args)
    lock = Lock(afk_home() / "locks", repo)
    held = lock.holder()
    if not held or not isinstance(held.get("run"), str):
        say(f"No run holds the lock for {repo}, so there is nothing to stop.")
        return 0
    lock.request_stop(held["run"])
    say(f"Stop requested for run {held['run']}: it ends after the current session.")
    return 0


def cmd_report(args, env: Env) -> int:
    run_dir = afk_home() / "runs" / args.run
    ledger = report.Ledger(run_dir / "ledger.jsonl")
    events = ledger.events()
    if not events:
        raise Refused(f"no ledger for run {args.run} under {run_dir.parent}")
    body = report.render(events)
    path = run_dir / "report.md"
    with _private_file(path) as fh:
        fh.write(body.encode("utf-8"))
    say(body)
    if any(e.get("kind") == "report" for e in events):
        return 0
    start = next((e for e in events if e.get("kind") == "start"), {})
    where = args.repo or start.get("repo_path")
    if not where:
        raise Refused("this run has no filed report: pass --repo PATH to file it")
    try:
        args.repo = where
        doc = board.Board(find_repo(args), args.run).file_report(
            args.run, f"AFK run {args.run}", body
        )
    except (board.BoardError, GitFailed) as err:
        print(
            f"run-afk: the report could not be filed ({err}); it is in {path}",
            file=sys.stderr,
        )
        return 1
    ledger.add({"kind": "report", "doc": doc})
    say(f"run-afk: the report is the board doc {doc}")
    return 0


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="run-afk.py", description=__doc__.split("\n")[0])
    top.add_argument("--repo", help="the repository (default: the folder you are in)")
    sub = top.add_subparsers(dest="command", required=True)
    for name, text in (
        ("plan", "show the plan, start nothing"),
        ("run", "plan, ask, run"),
    ):
        p = sub.add_parser(name, help=text)
        p.add_argument("ids", nargs="+", metavar="ID", help="a handoff or a bundle")
    sub.add_parser("usage", help="show the plan limits now")
    sub.add_parser("stop", help="end the run after the current session")
    p = sub.add_parser("report", help="write the report of a run again")
    p.add_argument("run", metavar="RUN")
    return top


COMMANDS = {
    "plan": cmd_plan,
    "run": cmd_run,
    "usage": cmd_usage,
    "stop": cmd_stop,
    "report": cmd_report,
}


def main(argv: list[str] | None = None, env: Env | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        return COMMANDS[args.command](args, env or Env())
    except Refused as why:
        print(f"run-afk: {why}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
