"""afkconfig — the .agents/afk.json cascade for run-afk.

Layers are the ancestors of the scope, root to leaf, with the home folder always included, as in
the delegate manifest resolver. The home layer is the user layer: it replaces a default, even if
the home folder is itself a git work tree. Every other layer only tightens a limit, so a planted
file in a repo can lower a limit and never raise one. A layer inside a git work tree is committable,
so it may not set the models, the run branch or the plugins that a review turns off.

The cascade reads files and runs `git rev-parse`. It never writes.
"""

from __future__ import annotations

import fnmatch
import json
import math
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

MANIFEST = os.path.join(".agents", "afk.json")
ROLES = ("build", "review", "retro")
# Stands in for the run id when a run branch pattern is checked against the protected patterns.
SAMPLE_RUN = "20260101-000000"


class ConfigError(Exception):
    """A config file is unreadable or holds a value the cascade refuses."""


@dataclass(frozen=True)
class Model:
    name: str
    effort: str


@dataclass(frozen=True)
class Config:
    session_stop: int
    session_on_reach: str
    weekly_stop: int
    weekly_max_run: int
    hard_stop: int
    usd_per_session: float
    usd_per_run: float | None
    agents_per_session: int
    handoffs: int
    fix_rounds: int
    minutes_per_session: int
    hours: float
    models: dict[str, Model]
    run_branch: str
    protected: tuple[str, ...]
    judges: tuple[str, ...]
    frozen: tuple[str, ...]
    review_plugins_off: tuple[str, ...]
    setup: str | None
    verify: str | None
    sources: tuple[str, ...]


def _defaults() -> dict:
    return {
        "session_stop": 80,
        "session_on_reach": "wait",
        "weekly_stop": 60,
        "weekly_max_run": 15,
        "hard_stop": 95,
        "usd_per_session": 10.0,
        "usd_per_run": None,
        "agents_per_session": 20,
        "handoffs": 3,
        "fix_rounds": 1,
        "minutes_per_session": 180,
        "hours": 10.0,
        "models": {
            "build": Model("claude-sonnet-5-5", "high"),
            "review": Model("claude-opus-5-6", "high"),
            "retro": Model("claude-opus-5-6", "high"),
        },
        "run_branch": "wip/afk-{run}",
        "protected": ("main", "master", "develop", "release/*"),
        "judges": ("harness/**/grade*.py", "harness/**/evals/**", "**/verify-*.sh"),
        "frozen": ("skills/sdlc/run-afk/**", "**/afk.json", ".claude/**", ".husky/**"),
        "review_plugins_off": (),
        "setup": None,
        "verify": None,
    }


def matches(branch: str, patterns: Iterable[str]) -> bool:
    """True when the whole branch name matches one pattern. Case-sensitive, `*` crosses `/`."""
    return any(fnmatch.fnmatchcase(branch, p) for p in patterns)


# --- one file -------------------------------------------------------------------------------


def _object(value, where: str, allowed: tuple[str, ...]) -> dict:
    if not isinstance(value, dict):
        raise ConfigError(f"{where}: expected an object")
    for key in value:
        if key not in allowed:
            raise ConfigError(f"{where}: unknown key {key!r}")
    return value


def _percent(value, where: str) -> int:
    # bool is an int in Python, and it is not a number here.
    if type(value) is not int or not 1 <= value <= 95:
        raise ConfigError(
            f"{where}: expected a whole percent from 1 to 95, got {value!r}"
        )
    return value


def _count(value, where: str, minimum: int = 1) -> int:
    if type(value) is not int or value < minimum:
        raise ConfigError(
            f"{where}: expected a whole number of at least {minimum}, got {value!r}"
        )
    return value


def _amount(value, where: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ConfigError(f"{where}: expected a number above 0, got {value!r}")
    return float(value)


def _text(value, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{where}: expected a non-empty string, got {value!r}")
    return value


def _patterns(value, where: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ConfigError(f"{where}: expected a list of strings")
    return tuple(_text(v, where) for v in value)


def _reject_constant(name: str):
    raise ValueError(f"{name} is not a JSON number")


def _parse(path: str) -> dict:
    """Validate one file. Return only the fields it sets, under the Config field names."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh, parse_constant=_reject_constant)
    except (OSError, ValueError) as err:
        raise ConfigError(f"{path}: cannot read as JSON ({err})") from err

    top = _object(
        data,
        path,
        (
            "version",
            "limits",
            "branches",
            "models",
            "judges",
            "frozen",
            "reviewPluginsOff",
            "setup",
            "verify",
        ),
    )
    if "version" in top and (type(top["version"]) is not int or top["version"] != 1):
        raise ConfigError(f"{path}: unknown version {top['version']!r}, expected 1")

    part: dict = {}

    if "limits" in top:
        where = f"{path} limits"
        limits = _object(
            top["limits"],
            where,
            (
                "session",
                "weekly",
                "hardStopPercent",
                "usdPerSession",
                "usdPerRun",
                "agentsPerSession",
                "handoffs",
                "fixRounds",
                "minutesPerSession",
                "hours",
            ),
        )
        if "session" in limits:
            session = _object(
                limits["session"], f"{where}.session", ("stopAtPercent", "onReach")
            )
            if "stopAtPercent" in session:
                part["session_stop"] = _percent(
                    session["stopAtPercent"], f"{where}.session.stopAtPercent"
                )
            if "onReach" in session:
                if session["onReach"] not in ("wait", "stop"):
                    raise ConfigError(
                        f"{where}.session.onReach: expected 'wait' or 'stop', "
                        f"got {session['onReach']!r}"
                    )
                part["session_on_reach"] = session["onReach"]
        if "weekly" in limits:
            weekly = _object(
                limits["weekly"], f"{where}.weekly", ("stopAtPercent", "maxRunPercent")
            )
            if "stopAtPercent" in weekly:
                part["weekly_stop"] = _percent(
                    weekly["stopAtPercent"], f"{where}.weekly.stopAtPercent"
                )
            if "maxRunPercent" in weekly:
                part["weekly_max_run"] = _percent(
                    weekly["maxRunPercent"], f"{where}.weekly.maxRunPercent"
                )
        if "hardStopPercent" in limits:
            part["hard_stop"] = _percent(
                limits["hardStopPercent"], f"{where}.hardStopPercent"
            )
        if "usdPerSession" in limits:
            part["usd_per_session"] = _amount(
                limits["usdPerSession"], f"{where}.usdPerSession"
            )
        if "usdPerRun" in limits:
            run_cap = limits["usdPerRun"]
            part["usd_per_run"] = (
                None if run_cap is None else _amount(run_cap, f"{where}.usdPerRun")
            )
        for key, field in (
            ("agentsPerSession", "agents_per_session"),
            ("handoffs", "handoffs"),
            ("minutesPerSession", "minutes_per_session"),
        ):
            if key in limits:
                part[field] = _count(limits[key], f"{where}.{key}")
        if "fixRounds" in limits:
            part["fix_rounds"] = _count(
                limits["fixRounds"], f"{where}.fixRounds", minimum=0
            )
        if "hours" in limits:
            part["hours"] = _amount(limits["hours"], f"{where}.hours")

    if "branches" in top:
        where = f"{path} branches"
        branches = _object(top["branches"], where, ("run", "protected"))
        if "run" in branches:
            part["run_branch"] = _text(branches["run"], f"{where}.run")
            if "{run}" not in part["run_branch"]:
                raise ConfigError(f"{where}.run: must hold the literal '{{run}}'")
        if "protected" in branches:
            part["protected"] = _patterns(branches["protected"], f"{where}.protected")

    if "models" in top:
        where = f"{path} models"
        models = _object(top["models"], where, ROLES)
        part["models"] = {}
        for role, entry in models.items():
            entry = _object(entry, f"{where}.{role}", ("model", "effort"))
            for key in ("model", "effort"):
                if key not in entry:
                    raise ConfigError(f"{where}.{role}: missing {key!r}")
            part["models"][role] = Model(
                _text(entry["model"], f"{where}.{role}.model"),
                _text(entry["effort"], f"{where}.{role}.effort"),
            )

    for key in ("judges", "frozen"):
        if key in top:
            part[key] = _patterns(top[key], f"{path} {key}")

    if "reviewPluginsOff" in top:
        where = f"{path} reviewPluginsOff"
        part["review_plugins_off"] = _patterns(top["reviewPluginsOff"], where)
        for plugin in part["review_plugins_off"]:
            # Claude Code ignores an unknown name, so a short name would turn nothing off
            if not re.fullmatch(r"[^@\s]+@[^@\s]+", plugin):
                raise ConfigError(f"{where}: expected NAME@MARKETPLACE, got {plugin!r}")

    for key in ("setup", "verify"):
        if key in top:
            part[key] = None if top[key] is None else _text(top[key], f"{path} {key}")

    return part


# --- the cascade ----------------------------------------------------------------------------

_LOWER = (
    "session_stop",
    "weekly_stop",
    "weekly_max_run",
    "hard_stop",
    "usd_per_session",
    "usd_per_run",
    "agents_per_session",
    "handoffs",
    "fix_rounds",
    "minutes_per_session",
    "hours",
)
_UNION = ("protected", "judges", "frozen", "review_plugins_off")
# A committable file may not set these: Config field -> the name in the file.
_OWNER_ONLY = {
    "models": "models",
    "run_branch": "branches.run",
    "review_plugins_off": "reviewPluginsOff",
}


def _ancestors(scope: str) -> list[str]:
    """Every directory from the filesystem root down to scope."""
    out, cur = [], os.path.realpath(scope)
    while True:
        out.append(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    out.reverse()
    return out


def _in_git_worktree(folder: str) -> bool:
    """True when folder is in a git work tree, and also when git cannot say."""
    try:
        r = subprocess.run(
            ["git", "-C", folder, "rev-parse", "--is-inside-work-tree"],
            capture_output=True,
            text=True,
            timeout=5,
            env={**os.environ, "LC_ALL": "C"},
        )
    except Exception:  # noqa: BLE001
        return True
    if r.returncode == 0:
        return r.stdout.strip() != "false"
    return "not a git repository (or any" not in r.stderr


def _apply_home(cur: dict, part: dict) -> None:
    for key, value in part.items():
        if key == "models":
            cur["models"] = {**cur["models"], **value}
        else:
            cur[key] = value


def _apply_nearer(cur: dict, part: dict) -> None:
    for key, value in part.items():
        if key in _LOWER:
            # A null cap means "no cap", so it cannot tighten anything.
            if value is not None:
                cur[key] = value if cur[key] is None else min(cur[key], value)
        elif key == "session_on_reach":
            if value == "stop":
                cur[key] = "stop"
        elif key in _UNION:
            cur[key] = cur[key] + tuple(v for v in value if v not in cur[key])
        elif key == "models":
            cur["models"] = {**cur["models"], **value}
        else:  # run_branch, setup, verify: the nearest value wins
            cur[key] = value


def load(scope: Path, home: Path) -> Config:
    """Resolve the cascade for scope. Raise ConfigError on a bad file or a refused value."""
    home_dir = os.path.realpath(home)
    # Home goes first, so every other layer can only tighten what home set.
    folders = [home_dir] + [d for d in _ancestors(os.fspath(scope)) if d != home_dir]

    cur = _defaults()
    sources: list[str] = []
    for folder in folders:
        path = os.path.join(folder, MANIFEST)
        if not os.path.isfile(path):
            continue
        part = _parse(path)
        sources.append(path)
        if folder == home_dir:
            _apply_home(cur, part)
            continue
        if _OWNER_ONLY.keys() & part.keys() and _in_git_worktree(folder):
            names = list(_OWNER_ONLY.values())
            raise ConfigError(
                f"{path}: a file inside a git work tree may not set "
                f"{', '.join(names[:-1])} or {names[-1]}"
            )
        _apply_nearer(cur, part)

    run = cur["run_branch"].replace("{run}", SAMPLE_RUN)
    if matches(run, cur["protected"]):
        raise ConfigError(
            f"branches.run {cur['run_branch']!r} matches a protected pattern "
            f"({', '.join(cur['protected'])}); files read: {', '.join(sources) or 'none'}"
        )

    return Config(**cur, sources=tuple(sources))
