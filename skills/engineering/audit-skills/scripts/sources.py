"""Upstream sources — local git clones of upstream skill repos, pulled and resolved to a release.

`upstream/sources.json` under the audit folder lists the clones. `pull` brings one clone up to
date without ever touching local work: it fast-forwards or it skips with a reason. `release`
finds the commit that counts as the release. Git commands used on a clone are `fetch --tags`,
`pull --ff-only` and read-only plumbing. Nothing else writes. No LLM runs.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

VERSION_TAG = re.compile(r"^v?\d+(\.\d+)*$")


class GitError(Exception):
    """A git command failed. The message is its first line of error output."""


def load_sources(root: Path) -> list[dict]:
    """Read `root/upstream/sources.json`. Each item is {"path": Path, "subdir": str}."""
    f = root / "upstream" / "sources.json"
    if not f.is_file():
        return []
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError("%s: cannot read — %s" % (f, e))
    entries = data.get("sources") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ValueError("%s: no sources list" % f)
    out = []
    for i, e in enumerate(entries):
        if (
            not isinstance(e, dict)
            or not isinstance(e.get("path"), str)
            or not e["path"]
        ):
            raise ValueError("%s: source %d needs a path string" % (f, i))
        subdir = e.get("subdir", "")
        if not isinstance(subdir, str):
            raise ValueError("%s: source %d subdir is not a string" % (f, i))
        out.append({"path": Path(e["path"]).expanduser(), "subdir": subdir})
    return out


def repo_id(url: str) -> str | None:
    """OWNER/REPO from an https, ssh or local-path remote, without `.git`."""
    url = url.strip().rstrip("/")
    if url.endswith(".git"):
        url = url[: -len(".git")]
    parts = [p for p in re.split(r"[/:]", url) if p]
    if len(parts) < 2:
        return None
    return "%s/%s" % (parts[-2], parts[-1])


def git(clone: Path, *args: str) -> str:
    """Run `git -C clone ARGS` and return stripped stdout. A non-zero exit raises GitError."""
    try:
        p = subprocess.run(
            ["git", "-C", str(clone)] + list(args),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=300,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise GitError(str(e))
    if p.returncode != 0:
        msg = (p.stderr.strip() or p.stdout.strip()).splitlines()
        raise GitError(msg[0] if msg else "git exited %d" % p.returncode)
    return p.stdout.strip()


def _head(clone: Path) -> str:
    try:
        return git(clone, "rev-parse", "HEAD")
    except GitError:
        return ""


def pull(clone: Path) -> dict:
    """Fast-forward one clone. Every check before the fetch is read-only.

    Returns {"repo", "before", "after", "skipped", "pulled"}. `skipped` is None when the clone
    was read and, if upstream had news, fast-forwarded.
    """
    result = {"repo": None, "before": "", "after": "", "skipped": None, "pulled": False}
    try:
        if git(clone, "rev-parse", "--show-prefix"):
            raise GitError("inside a repo, not its root")
    except GitError:
        result["skipped"] = "not a git repo"
        return result
    try:
        result["repo"] = repo_id(git(clone, "remote", "get-url", "origin"))
    except GitError:
        pass
    before = _head(clone)
    result["before"] = result["after"] = before

    def skip(reason: str) -> dict:
        result["skipped"] = reason
        return result

    try:
        git(clone, "symbolic-ref", "-q", "HEAD")
    except GitError:
        return skip("detached HEAD")
    if git(clone, "status", "--porcelain"):
        return skip("local changes")
    try:
        git(clone, "rev-parse", "@{u}")
    except GitError:
        return skip("no upstream branch")
    try:
        git(clone, "fetch", "--tags", "--quiet")
    except GitError as e:
        return skip("fetch failed — %s" % e)
    try:
        git(clone, "merge-base", "--is-ancestor", "HEAD", "@{u}")
    except GitError:
        return skip("diverged from upstream")
    try:
        git(clone, "pull", "--ff-only", "--quiet")
    except GitError as e:
        return skip("pull failed — %s" % e)
    result["after"] = _head(clone)
    result["pulled"] = result["after"] != before
    return result


def release(clone: Path, scope: str) -> dict:
    """The release commit: newest version tag, else last manifest change in scope, else HEAD."""
    tags = []
    for t in git(clone, "tag", "--merged", "HEAD").splitlines():
        if VERSION_TAG.match(t):
            nums = tuple(int(n) for n in t.lstrip("v").split("."))
            tags.append((nums, t))
    if tags:
        name = max(tags)[1]
        return {
            "kind": "tag",
            "name": name,
            "sha": git(clone, "rev-parse", "refs/tags/%s^{commit}" % name),
        }
    base = scope.strip("/")
    prefix = base + "/" if base else ""
    sha = git(
        clone,
        "log",
        "-1",
        "--format=%H",
        "HEAD",
        "--",
        ":(glob)%s**/plugin.json" % prefix,
        ":(glob)%s**/package.json" % prefix,
    )
    if sha:
        return {"kind": "manifest", "name": sha[:7], "sha": sha}
    head = git(clone, "rev-parse", "HEAD")
    return {"kind": "untagged", "name": head[:7], "sha": head}


def unreleased(clone: Path, scope: str, release_sha: str) -> int:
    """Commits in `release_sha..HEAD` that touch `scope` (all commits when scope is empty)."""
    args = ["rev-list", "--count", "%s..HEAD" % release_sha]
    base = scope.strip("/")
    if base:
        args += ["--", base]
    return int(git(clone, *args))
