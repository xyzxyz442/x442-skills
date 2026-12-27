"""guard — keep an unattended session off every branch and tag but its own, for run-afk.

The guard is a barrier against mistakes. It is not a sandbox, and a program that means to get
around it can. It stops the usual slips of a session and of its sub-agents, and the runner checks
the protected branches after each session as the second layer.

`install` copies the hook into a folder and returns the environment of one session. The session
sets `core.hooksPath` through GIT_CONFIG_*, so no config file of any repository changes. The hook
(`guard-hook.sh`) refuses a ref update outside the work branch and every push, in the guarded
repository only. A push that skips the hook (`git push --no-verify`) meets a second barrier: for
each remote URL of the guarded repository, `url.SCHEME.pushInsteadOf` rewrites a push to a helper
that does not exist, and the push fails. A fetch is not affected. `snapshot` and `moved` are the
second check: the protected branches before and after a session.

Known gaps, which a test pins or the runner check catches:
- `git send-pack` pushes without the hook and without the rewrite.
- A remote with an explicit `pushurl` is not rewritten, because the rewrite reads `remote.*.url`.
- `git -c core.hooksPath=...` replaces the hook folder of the session.
- A program that installs a git hook writes into the hook folder of the session, because
  `core.hooksPath` names it. `altered` finds that after the session. `verify` can do it too, and
  then only the branch check is left. The folder belongs to one handoff, so the next one is whole.
- A remote added after `install`, or a URL typed in another form, is not rewritten. A rewrite
  matches the start of a URL, so it also stops a push to a URL that starts with a remote URL.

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


# A scheme that no remote helper handles: git runs `git-remote-afk-guard-refuses-push`, finds none
# and fails the push. The `::` form makes git read the scheme as a helper name.
PUSH_SCHEME = "afk-guard-refuses-push::"
PUSH_KEY = f"url.{PUSH_SCHEME}.pushInsteadOf"


def _run(repo: Path, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            ["git", "-C", os.fspath(repo), *args],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as err:
        raise GuardError(f"git {args[0]} in {repo}: {err}") from err


def _git(repo: Path, *args: str) -> str:
    r = _run(repo, *args)
    if r.returncode != 0:
        raise GuardError(f"git {args[0]} in {repo} failed: {r.stderr.strip()}")
    return r.stdout


def remote_default(repo: Path) -> str | None:
    """The default branch that the clone records in `origin/HEAD`, or None when it records none.

    A missing `origin/HEAD` is the only quiet case. Any other failure raises GuardError.
    """
    r = _run(repo, "symbolic-ref", "-q", "refs/remotes/origin/HEAD")
    if r.returncode == 1:  # -q: the ref does not exist, or it is not a symbolic ref
        return None
    if r.returncode != 0:
        raise GuardError(f"git symbolic-ref in {repo} failed: {r.stderr.strip()}")
    prefix = "refs/remotes/origin/"
    full = r.stdout.strip()
    return full[len(prefix) :] if full.startswith(prefix) else None


def protected_patterns(repo: Path, cfg: Config) -> tuple[str, ...]:
    """The protected patterns, plus the default branch of `origin` when `origin/HEAD` exists."""
    patterns = tuple(cfg.protected)
    name = remote_default(repo)
    if name and name not in patterns:
        patterns += (name,)
    return patterns


def _remote_urls(repo: Path) -> list[str]:
    """The raw `remote.*.url` values, before any insteadOf rewrite, without a repeat."""
    r = _run(repo, "config", "--null", "--get-regexp", r"^remote\..+\.url$")
    if r.returncode == 1:  # no match: the repository has no remote
        return []
    if r.returncode != 0:
        raise GuardError(f"git config in {repo} failed: {r.stderr.strip()}")
    urls: list[str] = []
    for item in r.stdout.split("\0"):
        _, _, url = item.partition("\n")
        if url and url not in urls:
            urls.append(url)
    return urls


def install(dest: Path, repo: Path, branch: str | None) -> dict[str, str]:
    """Copy the hook into dest. Return the variables that put the guard on a session.

    The session may move `branch` only. With None it may move no branch and no tag.

    The result holds only what to add or change. A GIT_CONFIG_COUNT in os.environ is kept. The
    push entries of the remotes come next, and the `core.hooksPath` entry goes last.
    """
    if branch is not None and not branch.strip():
        raise GuardError("the work branch is empty")
    raw = os.environ.get("GIT_CONFIG_COUNT", "0") or "0"
    if not (raw.isascii() and raw.isdigit()):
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

    env = {
        "AFK_GUARD_COMMON_DIR": os.path.realpath(common),
        "AFK_GUARD_REF": "" if branch is None else f"refs/heads/{branch}",
    }
    entries = [(PUSH_KEY, url) for url in _remote_urls(repo)]
    entries.append(("core.hooksPath", os.fspath(dest)))
    env["GIT_CONFIG_COUNT"] = str(count + len(entries))
    for offset, (key, value) in enumerate(entries):
        env[f"GIT_CONFIG_KEY_{count + offset}"] = key
        env[f"GIT_CONFIG_VALUE_{count + offset}"] = value
    return env


def altered(dest: Path) -> list[str]:
    """The hooks in dest that are not as `install` left them: edited, removed or switched off."""
    want = HOOK.read_bytes()

    def intact(hook: Path) -> bool:
        return hook.is_file() and os.access(hook, os.X_OK) and hook.read_bytes() == want

    return sorted(name for name in HOOK_NAMES if not intact(dest / name))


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
