"""usage — read the plan limits and decide go, wait or stop, for run-afk.

`read` runs `claude -p /usage` once, which costs no model turn. `decide` turns the rows into one
action before a session starts. `over_hard_stop` is the check during a session.

A row counts by its `group`. A row of an unknown group counts as weekly, because an unknown meter
must not be ignored. Nothing here writes a file or prints a command's raw output.
"""

from __future__ import annotations

import json
import math
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from afkconfig import Config

USAGE_ARGS = (
    "-p",
    "/usage",
    "--output-format",
    "stream-json",
    "--verbose",
    "--no-session-persistence",
    "--setting-sources",
    "",
)


# The shortest wait for a session reset, so a reset in the past does not end the wait at once.
MIN_WAIT_SECONDS = 60
# The most characters of an untrusted kind that an error message shows.
KIND_SHOWN = 40


class UsageError(Exception):
    """The limits cannot be read, or the report cannot be trusted."""


@dataclass(frozen=True)
class Row:
    kind: str
    percent: float
    resets_at: datetime | None
    model: str | None
    # The `group` of the report. A row built without one counts by its kind.
    group: str = ""


@dataclass(frozen=True)
class Usage:
    # None means the account has no plan limits (an API key).
    rows: tuple[Row, ...] | None


@dataclass(frozen=True)
class Decision:
    action: str  # go, wait or stop
    reason: str
    until: datetime | None = None


# --- read and parse -------------------------------------------------------------------------


def _time(value, where: str) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise UsageError(f"{where}: reset time is not text")
    # Python before 3.11 cannot read a trailing Z.
    text = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
    try:
        when = datetime.fromisoformat(text)
    except ValueError as err:
        raise UsageError(f"{where}: reset time is not ISO 8601") from err
    if when.tzinfo is None:
        raise UsageError(f"{where}: reset time has no offset")
    return when.astimezone(timezone.utc)


def _row(raw, index: int) -> Row:
    where = f"limit {index}"
    if not isinstance(raw, dict):
        raise UsageError(f"{where}: not an object")
    kind = raw.get("kind")
    if not isinstance(kind, str) or not kind:
        raise UsageError(f"{where}: no kind")
    where = f"limit {kind[:KIND_SHOWN]}"
    percent = raw.get("percent")
    # bool is an int in Python, and it is not a measure here.
    if type(percent) not in (int, float) or not math.isfinite(percent):
        raise UsageError(
            f"{where}: percent is a {type(percent).__name__}, not a finite number"
        )
    # A negative percent would understate the use. A percent above 100 only overstates it.
    if percent < 0:
        raise UsageError(f"{where}: percent is below 0")
    group = raw.get("group")
    scope = raw.get("scope")
    model = None
    if isinstance(scope, dict) and isinstance(scope.get("model"), dict):
        name = scope["model"].get("display_name")
        model = name if isinstance(name, str) and name else None
    return Row(
        kind=kind,
        percent=percent,
        resets_at=_time(raw.get("resets_at"), where),
        model=model,
        group=group if isinstance(group, str) else "",
    )


def parse(stream: str) -> Usage:
    """Read the stream-json of `/usage`. Lines that are not JSON are skipped."""
    key_source = None
    report = None
    for line in stream.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "system" and event.get("subtype") == "init":
            key_source = event.get("apiKeySource")
        elif report is None and "usage_report" in event:
            report = event["usage_report"]
    if not isinstance(report, dict):
        raise UsageError("no usage report in the output")

    limits = report.get("rate_limits")
    if limits is None:
        # No limits is normal for an API key. On a subscription it means the read failed.
        if key_source is None or key_source == "none":
            raise UsageError(
                "the report holds no plan limits, and the account is not an API key"
            )
        return Usage(None)
    rows = limits.get("limits") if isinstance(limits, dict) else None
    if not isinstance(rows, list):
        raise UsageError("the plan limits are not a list")
    return Usage(tuple(_row(raw, i) for i, raw in enumerate(rows)))


def read(claude: str, timeout: int = 60) -> Usage:
    """Run `/usage` once and parse it. A failure raises UsageError without the raw output."""
    try:
        done = subprocess.run(
            [claude, *USAGE_ARGS],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as err:
        raise UsageError(f"/usage timed out after {timeout} s") from err
    except OSError as err:
        raise UsageError(f"cannot run claude ({type(err).__name__})") from err
    if done.returncode != 0:
        raise UsageError(f"/usage exited with status {done.returncode}")
    return parse(done.stdout)


# --- decide ---------------------------------------------------------------------------------


def _is_session(row: Row) -> bool:
    return (row.group or row.kind) == "session"


def _applies(row: Row, model: str) -> bool:
    # A scope without a model name restricts nothing we can read, so the row counts.
    return row.model is None or row.model.lower() in model.lower()


def _weekly(usage: Usage, model: str) -> list[Row]:
    rows = usage.rows or ()
    return [r for r in rows if _applies(r, model) and not _is_session(r)]


def week(usage: Usage, model: str) -> float | None:
    """The highest weekly percent that applies to model, or None when there is none."""
    rows = _weekly(usage, model)
    return max(r.percent for r in rows) if rows else None


def session(usage: Usage, model: str) -> float | None:
    """The highest session percent that applies to model, or None when there is none."""
    rows = [r for r in usage.rows or () if _applies(r, model) and _is_session(r)]
    return max(r.percent for r in rows) if rows else None


def _pct(value: float) -> str:
    return f"{value:g}%"


def _reading(row: Row, extra: float) -> str:
    if extra:
        return f"{row.kind} is at {_pct(row.percent)} plus {_pct(extra)} expected"
    return f"{row.kind} is at {_pct(row.percent)}"


def _over_run_cap(cfg: Config, spent_usd: float) -> Decision | None:
    """A stop when the next session could take the spend past `usd_per_run`, on any account."""
    after = spent_usd + cfg.usd_per_session
    if cfg.usd_per_run is not None and after > cfg.usd_per_run:
        return Decision(
            "stop",
            f"spent ${spent_usd:g} plus ${cfg.usd_per_session:g} for a session "
            f"passes the run limit of ${cfg.usd_per_run:g}",
        )
    return None


def _decide_spend(cfg: Config, spent_usd: float) -> Decision:
    if cfg.usd_per_run is None:
        raise UsageError("an account without plan limits needs usd_per_run")
    return _over_run_cap(cfg, spent_usd) or Decision(
        "go", f"spent ${spent_usd:g} of ${cfg.usd_per_run:g}"
    )


def decide(
    usage: Usage,
    cfg: Config,
    *,
    model: str,
    week_start: float | None,
    expected: dict[str, float],
    spent_usd: float,
    now: datetime,
    deadline: datetime,
) -> Decision:
    """Pick go, wait or stop before a session. `expected` is the median use of past sessions."""
    if usage.rows is None:
        return _decide_spend(cfg, spent_usd)
    capped = _over_run_cap(cfg, spent_usd)
    if capped:
        return capped

    expected_week = expected.get("weekly", 0)
    weekly = _weekly(usage, model)
    if weekly:
        top = max(weekly, key=lambda r: r.percent)
        if top.percent + expected_week >= cfg.weekly_stop:
            return Decision(
                "stop",
                f"{_reading(top, expected_week)}, at or over the weekly ceiling of "
                f"{_pct(cfg.weekly_stop)}",
            )
        if week_start is not None:
            used = top.percent + expected_week - week_start
            if used >= cfg.weekly_max_run:
                return Decision(
                    "stop",
                    f"{_reading(top, expected_week)}, which is {_pct(used)} above the start of "
                    f"{_pct(week_start)}, at or over the run limit of {_pct(cfg.weekly_max_run)}",
                )

    sessions = [r for r in usage.rows if _applies(r, model) and _is_session(r)]
    missing = [
        name for name, found in (("session", sessions), ("weekly", weekly)) if not found
    ]
    if missing:
        return Decision(
            "stop",
            " and ".join(f"{name} use is unknown" for name in missing)
            + ": the report has no "
            + " or ".join(f"{name} row for {model}" for name in missing),
        )

    expected_session = expected.get("session", 0)
    full = [r for r in sessions if r.percent + expected_session >= cfg.session_stop]
    if full:
        top = max(full, key=lambda r: r.percent)
        said = (
            f"{_reading(top, expected_session)}, at or over the session ceiling of "
            f"{_pct(cfg.session_stop)}"
        )
        if cfg.session_on_reach == "stop":
            return Decision("stop", said)
        if any(r.resets_at is None for r in full):
            return Decision("stop", f"{said}, and the reset time is missing")
        until = max(
            max(r.resets_at for r in full), now + timedelta(seconds=MIN_WAIT_SECONDS)
        )
        if until > deadline:
            return Decision(
                "stop",
                f"{said}, and the reset at {until.isoformat()} is after the deadline",
            )
        return Decision("wait", f"{said}; wait for the reset", until)

    return Decision("go", "below every ceiling")


def over_hard_stop(usage: Usage, cfg: Config, model: str) -> bool:
    """True when a measured row that applies to model is at or over the hard stop."""
    rows = usage.rows or ()
    return any(r.percent >= cfg.hard_stop for r in rows if _applies(r, model))
