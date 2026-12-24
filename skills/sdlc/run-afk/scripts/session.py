"""session — one unattended `claude -p` session for run-afk: start it, bound it, say what happened.

`run` starts the child in its own process group, with the log file as its stdout and a sibling
`.err` file as its stderr. The prompt reaches stdin through a temporary file, so no pipe can block.
The child is bounded in time by the wall clock, so a sleeping Mac counts. A `tick` callback bounds
it in money and in plan limits. The child is bounded in sub-agents by the hook of the settings file.

Every end, a normal one too, ends with a kill of what is left in the process group. When `run`
itself is interrupted, it stops the session in the same way and raises again.

After the end, `run` reads the log. One session can send more than one `result` event, because a
background sub-agent starts a new turn. The cost and the sub-agent count are totals, so the last
event that holds one counts. The turns and the denials belong to one event, so they are joined.
A value that the log does not hold is None. A denial is the tool name, and for `Bash` the program
name, never the command line, which can hold a secret.

The module starts one process and writes the log, the settings file and the count file.
"""

from __future__ import annotations

import json
import math
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from afkconfig import Config, Model

CEILING = "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"
CAP_HOOK = Path(__file__).resolve().parent / "agent-cap.py"
COUNT_FILE = "agent-count"

# The settings file of a session denies these, so a session cannot publish.
DENY = (
    "Bash(git push)",
    "Bash(git push *)",
    "Bash(gh pr *)",
    "Bash(gh release *)",
    "Bash(npm publish *)",
    "Bash(pnpm publish *)",
    "Bash(yarn publish *)",
    "Bash(cargo publish *)",
    "Bash(uv publish *)",
    "Bash(pnpm run release*)",
)

# The most characters of a program name or a tool name that a denial shows.
SHOWN = 40
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
_UNSAFE = re.compile(r"[^\w.+-]")


@dataclass(frozen=True)
class Spec:
    role: str
    prompt: str
    cwd: Path
    model: Model
    env: dict[str, str]
    settings: Path
    usd: float
    minutes: int
    log: Path


@dataclass(frozen=True)
class Result:
    end: str  # ok, error, timeout, hard-stop or stopped
    usd: float | None
    turns: int | None
    agents: int | None
    denials: tuple[str, ...]
    session_id: str | None
    text: str


def err_path(log: Path) -> Path:
    """The file that holds the stderr of the session: the log name with `.err` added."""
    return log.with_name(log.name + ".err")


def write_settings(dest: Path, cfg: Config) -> Path:
    """Write the settings file of one session at dest, mode 600, and reset its sub-agent count.

    The count file sits next to dest, so each session needs its own folder. The hook command holds
    absolute paths only, because it runs in the worktree of the session, with a PATH that may lack
    python3. An exit code of 127 does not block a call, so a bare `python3` would let each call pass.
    """
    if not sys.executable:
        raise RuntimeError(
            "cannot write the hook command: the Python interpreter path is unknown"
        )
    dest = dest.absolute()
    dest.parent.mkdir(parents=True, exist_ok=True)
    count = dest.parent / COUNT_FILE
    command = " ".join(
        shlex.quote(word)
        for word in (
            sys.executable,
            "-I",
            str(CAP_HOOK),
            str(count),
            str(cfg.agents_per_session),
        )
    )
    settings = {
        "permissions": {"deny": list(DENY)},
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Agent|Task",
                    "hooks": [{"type": "command", "command": command}],
                }
            ]
        },
    }
    _private(count, "")
    _private(dest, json.dumps(settings, indent=2) + "\n")
    return dest


def _private(path: Path, text: str) -> None:
    """Write text to path, which ends up mode 600 whatever the umask or an older file was."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        os.fchmod(fh.fileno(), 0o600)
        fh.write(text)


def argv(spec: Spec, claude: str) -> list[str]:
    """The command line. The prompt goes through stdin, and `--bare` is never used."""
    return [
        claude,
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--permission-mode",
        "auto",
        "--permission-prompts",
        "none",
        # This flag takes a list, so a flag, never a positional argument, must follow its value.
        "--disallowedTools",
        "Workflow",
        "--model",
        spec.model.name,
        "--effort",
        spec.model.effort,
        "--max-budget-usd",
        str(spec.usd),
        "--settings",
        str(spec.settings),
        "--name",
        f"afk-{spec.role}-{spec.cwd.name}",
    ]


def run(
    spec: Spec,
    claude: str,
    tick: Callable[[], str | None],
    tick_seconds: float = 300,
    *,
    poll: float = 1.0,
    grace: float = 30.0,
    clock: Callable[[], float] = time.time,
) -> Result:
    """Run one session to its end and return what happened.

    `tick` runs every tick_seconds. A word that it returns ends the session with that word. The
    time limit is spec.minutes on `clock`, a wall clock. The loop wakes every `poll` seconds. A
    stop sends SIGTERM to the child, waits `grace` seconds, and then kills the process group.
    """
    spec.log.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(spec.log.parent, 0o700)
    env = {**os.environ, **spec.env, CEILING: str(spec.minutes * 60 * 1000)}
    end = None
    with tempfile.TemporaryFile() as prompt, _private_file(spec.log) as out:
        with _private_file(err_path(spec.log)) as err:
            prompt.write(spec.prompt.encode("utf-8"))
            prompt.seek(0)
            proc = subprocess.Popen(
                argv(spec, claude),
                cwd=spec.cwd,
                env=env,
                stdin=prompt,
                stdout=out,
                stderr=err,
                start_new_session=True,
            )
            try:
                deadline = clock() + spec.minutes * 60
                next_tick = time.monotonic() + tick_seconds
                while end is None:
                    try:
                        proc.wait(timeout=poll)
                        break
                    except subprocess.TimeoutExpired:
                        pass
                    if clock() >= deadline:
                        end = "timeout"
                    elif time.monotonic() >= next_tick:
                        next_tick = time.monotonic() + tick_seconds
                        end = tick()
            finally:
                _stop(proc, grace)
    return _read(spec.log, end, proc.returncode)


def _private_file(path: Path):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    return os.fdopen(fd, "wb")


def _stop(proc: subprocess.Popen, grace: float) -> None:
    """End the child if it still runs, then kill whatever is left in its process group."""
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=grace)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            pass  # a second interrupt means: do not wait longer
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    proc.wait()


# --- the log --------------------------------------------------------------------------------


def _read(log: Path, end: str | None, code: int) -> Result:
    events = _result_events(log)
    last_error = bool(events[-1].get("is_error")) if events else True
    if end is None:
        end = "error" if last_error or code != 0 else "ok"
    return Result(
        end=end,
        usd=_last(events, "total_cost_usd", _usd),
        turns=_sum_turns(events),
        agents=_last(events, "subagent_stats", _spawned),
        denials=tuple(d for ev in events for d in _denials(ev)),
        session_id=_last(
            events, "session_id", lambda v: v if isinstance(v, str) and v else None
        ),
        text=_last(events, "result", lambda v: v if isinstance(v, str) and v else None)
        or "",
    )


def _result_events(log: Path) -> list[dict]:
    events = []
    with open(log, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"result"' not in line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("type") == "result":
                events.append(event)
    return events


def _last(events: list[dict], key: str, valid: Callable):
    """The valid value of the last event that holds one, else None."""
    for event in reversed(events):
        value = valid(event.get(key))
        if value is not None:
            return value
    return None


def _count(value) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _usd(value) -> float | None:
    if type(value) in (int, float) and math.isfinite(value) and value >= 0:
        return float(value)
    return None


def _spawned(value) -> int | None:
    return _count(value.get("spawned")) if isinstance(value, dict) else None


def _sum_turns(events: list[dict]) -> int | None:
    turns = [t for t in (_count(ev.get("num_turns")) for ev in events) if t is not None]
    return sum(turns) if turns else None


def _denials(event: dict) -> list[str]:
    listed = event.get("permission_denials")
    out = []
    for item in listed if isinstance(listed, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("tool_name"), str):
            continue
        tool = _UNSAFE.sub("?", item["tool_name"])[:SHOWN]
        if item["tool_name"] == "Bash":
            tool += _program(item.get("tool_input"))
        out.append(tool)
    return out


def _program(tool_input) -> str:
    """` NAME` for the program of a Bash command, else an empty string. Never the arguments."""
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str):
        return ""
    try:
        words = shlex.split(command)
    except ValueError:  # an open quote: any word could be a part of a value
        return ""
    for word in words:
        if not _ASSIGNMENT.match(word):
            return " " + _UNSAFE.sub("?", os.path.basename(word))[:SHOWN]
    return ""
