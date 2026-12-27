"""chain — the run branch: the work of one run that passed, merged in order.

A run handles one handoff at a time, and each work branch starts from the tip of the run branch. So
the work that passed `verify` already holds everything below it, and its tree is the merged tree. A
merge is then one commit with that tree and two parents. It has no conflict, and it needs no second
`verify`. `why_not` proves the condition, and a work branch that does not meet it is never merged.

Only the runner merges, and only here. The branch moves with `git update-ref REF NEW OLD`, so git
refuses the move when anything else moved it first. No call touches the checkout, its index or any
other branch. The branch is made at the first merge, so a run where nothing passed leaves none.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from afkconfig import matches
from common import GitFailed
from procs import git, git_has

NO_COMMIT = "0" * 40
MOVED = "the run branch moved during the run"
IN_USE = "the run branch is checked out in a worktree"


class ChainMoved(Exception):
    """The run branch is not where the runner left it, or it cannot take the work."""


class Chain:
    def __init__(self, repo: Path, branch: str, start: str):
        self.repo, self.branch, self.start = repo, branch, start
        self.ref = f"refs/heads/{branch}"
        self.tip = start
        self.merged: list[str] = []

    def _now(self) -> str | None:
        """The commit of the run branch, or None when it does not exist."""
        out = git(self.repo, "for-each-ref", "--format=%(objectname)", self.ref)
        return out.strip() or None

    def why_not(self, work: str) -> str | None:
        """Why the commit `work` cannot be merged, or None."""
        if self._now() != (self.tip if self.merged else None):
            return MOVED
        # A move under a checkout would leave the merged work there as a staged revert.
        if git(self.repo, "for-each-ref", "--format=%(worktreepath)", self.ref).strip():
            return IN_USE
        if not git_has(self.repo, "merge-base", "--is-ancestor", self.tip, work):
            return "the work branch does not start from the run branch"
        return None

    def merge(self, work: str, id_: str) -> str:
        """Merge the commit `work` and return the new tip. Raise ChainMoved, and move nothing."""
        why = self.why_not(work)
        if why:
            raise ChainMoved(why)
        subject = f"chore(other): merge {id_}"
        parents = ("-p", self.tip, "-p", work)
        try:
            new = git(
                self.repo, "commit-tree", f"{work}^{{tree}}", *parents, "-m", subject
            ).strip()
            old = self.tip if self.merged else NO_COMMIT
            git(self.repo, "update-ref", "-m", f"afk: {subject}", self.ref, new, old)
        except GitFailed as err:
            raise ChainMoved(f"the run branch cannot take the work: {err}") from err
        self.tip = new
        self.merged.append(id_)
        return new


def refusal(repo: Path, branch: str, patterns: Iterable[str]) -> str | None:
    """Why a run may not use this branch name, or None."""
    for pattern in patterns:
        if matches(branch, (pattern,)):
            return f"{branch} matches the protected pattern {pattern}"
    if not git_has(repo, "check-ref-format", "--branch", branch):
        return f"{branch} is not a valid branch name"
    # git keeps a branch as a file, so `wip` and `wip/x` cannot both exist
    for name in git(
        repo, "for-each-ref", "--format=%(refname:lstrip=2)", "refs/heads"
    ).split():
        if f"{branch}/".startswith(f"{name}/") or name.startswith(f"{branch}/"):
            return f"the branch {name} is in the way of {branch}"
    return None
