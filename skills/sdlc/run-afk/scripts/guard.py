"""guard — keep an unattended session off every branch and tag but its own, for run-afk.

`install` copies the hook into a folder and returns the environment of one session. The session
sets `core.hooksPath` through GIT_CONFIG_*, so no config file of any repository changes. The hook
(`guard-hook.sh`) refuses a ref update outside the work branch and every push, in the guarded
repository only. `snapshot` and `moved` are the second check: the protected branches before and
after a session.

The module runs `git` and writes the hook folder. It never touches a repository.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Iterable

from afkconfig import matches

if TYPE_CHECKING:
    from afkconfig import Config

HOOK = Path(__file__).resolve().parent / "guard-hook.sh"

# The client-side hooks of githooks(5). The guard folder replaces the hook folder of the
# repository, so each name a client can run needs a copy, to pass on to the repository's hook.
# The server-side hooks (pre-receive, update, proc-receive, post-receive, post-update,
# receive-report, push-to-checkout) are left out, as a session never receives a push.
# Source: https://git-scm.com/docs/githooks
HOOK_NAMES = (
    "applypatch-msg",
    "pre-applypatch",
    "post-applypatch",
    "pre-commit",
    "pre-merge-commit",
    "prepare-commit-msg",
    "commit-msg",
    "post-commit",
    "pre-rebase",
    "post-checkout",
    "post-merge",
    "pre-push",
    "reference-transaction",
    "pre-auto-gc",
    "post-rewrite",
    "sendemail-validate",
    "fsmonitor-watchman",
    "post-index-change",
    "p4-changelist",
    "p4-prepare-changelist",
    "p4-post-changelist",
    "p4-pre-submit",
)


class GuardError(Exception):
    """The guard cannot be installed, or a snapshot cannot be taken."""


def _git(repo: Path, *args: str) -> str:
    try:
        r = subprocess.run(
            ["git", "-C", os.fspath(repo), *args],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as err:
        raise GuardError(f"git {args[0]} in {repo}: {err}") from err
    if r.returncode != 0:
        raise GuardError(f"git {args[0]} in {repo} failed: {r.stderr.strip()}")
    return r.stdout


def protected_patterns(repo: Path, cfg: Config) -> tuple[str, ...]:
    """The protected patterns, plus the default branch of `origin` when `origin/HEAD` exists."""
    patterns = tuple(cfg.protected)
    try:
        head = _git(repo, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").strip()
    except GuardError:
        return patterns
    name = head[len("origin/") :] if head.startswith("origin/") else ""
    if name and name not in patterns:
        patterns += (name,)
    return patterns


def install(dest: Path, repo: Path, branch: str) -> dict[str, str]:
    """Copy the hook into dest. Return the variables that put the guard on a session.

    The result holds only what to add or change. A GIT_CONFIG_COUNT in os.environ is kept, and the
    guard entry goes after it.
    """
    if not branch.strip():
        raise GuardError("the work branch is empty")
    raw = os.environ.get("GIT_CONFIG_COUNT", "0") or "0"
    if not raw.isdigit():
        raise GuardError(f"GIT_CONFIG_COUNT is not a number: {raw!r}")
    count = int(raw)

    common = _git(
        repo, "rev-parse", "--path-format=absolute", "--git-common-dir"
    ).strip()
    dest = dest.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    for name in HOOK_NAMES:
        target = dest / name
        shutil.copyfile(HOOK, target)
        target.chmod(0o755)

    return {
        "AFK_GUARD_COMMON_DIR": os.path.realpath(common),
        "AFK_GUARD_REF": f"refs/heads/{branch}",
        "GIT_CONFIG_COUNT": str(count + 1),
        f"GIT_CONFIG_KEY_{count}": "core.hooksPath",
        f"GIT_CONFIG_VALUE_{count}": os.fspath(dest),
    }


def snapshot(repo: Path, patterns: Iterable[str]) -> dict[str, str]:
    """Each local branch that a pattern protects, with its commit."""
    patterns = tuple(patterns)
    out = _git(repo, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads")
    found: dict[str, str] = {}
    for line in out.splitlines():
        ref, _, commit = line.rpartition(" ")
        branch = ref[len("refs/heads/") :]
        if matches(branch, patterns):
            found[branch] = commit
    return found


def moved(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """The protected branches that a session created, deleted or moved, sorted."""
    return sorted(
        b for b in before.keys() | after.keys() if before.get(b) != after.get(b)
    )
