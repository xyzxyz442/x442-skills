"""Upstream watch — what changed upstream in the skills x442 adapted or installed.

Two kinds of entry. An adapted entry comes from the committed ledger (`.agents/upstream.json`):
x442 restated upstream text in its own files. An installed entry comes from the `npx skills` lock
(`~/.agents/.skill-lock.json`). Each is checked the same way: the git tree SHA of the upstream
folder as recorded, against the tree SHA at upstream HEAD. The lock's `skillFolderHash` is that
tree SHA at install. GitHub is reached only through `gh api`. No LLM runs.
"""

from __future__ import annotations

import json
import re
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

LEDGER_KEYS = ("id", "repo", "path", "commit", "licence", "checked", "files")
PAGE = 100


def load_ledger(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ValueError("%s: no entries list" % path)
    seen: set[str] = set()
    out = []
    for e in entries:
        missing = [k for k in LEDGER_KEYS if k not in e]
        if missing:
            raise ValueError(
                "%s: entry %s lacks %s" % (path, e.get("id"), ", ".join(missing))
            )
        if e["id"] in seen:
            raise ValueError("%s: duplicate id %s" % (path, e["id"]))
        seen.add(e["id"])
        out.append(dict(e, kind="adapted"))
    return out


def load_lock(path: Path) -> list[dict]:
    skills = json.loads(path.read_text(encoding="utf-8")).get("skills") or {}
    out = []
    for name in sorted(skills):
        s = skills[name]
        folder = str(Path(s.get("skillPath") or "SKILL.md").parent)
        out.append(
            {
                "id": name,
                "kind": "installed",
                "repo": s.get("source"),
                "path": "" if folder == "." else folder,
                "commit": s.get("commit") or None,
                "tree": s.get("skillFolderHash") or None,
                "since": s.get("updatedAt") or s.get("installedAt"),
                "type": s.get("sourceType"),
            }
        )
    return out


def run_gh(args: list[str]) -> tuple[int, str, str]:
    try:
        p = subprocess.run(
            ["gh", "api"] + args, capture_output=True, text=True, timeout=60
        )
    except FileNotFoundError:
        return 127, "", "gh not found"
    except subprocess.TimeoutExpired:
        return 124, "", "gh timed out after 60 s"
    return p.returncode, p.stdout, p.stderr


class _Cache:
    """One gh call per API path per run, even when threads ask for it at the same time."""

    def __init__(self, gh):
        self.gh = gh
        self.lock = threading.Lock()
        self.events: dict[str, threading.Event] = {}
        self.results: dict[str, tuple[int, str, str]] = {}

    def get(self, path: str):
        with self.lock:
            ev = self.events.get(path)
            owner = ev is None
            if owner:
                ev = self.events[path] = threading.Event()
        if owner:
            self.results[path] = self.gh([path])
            ev.set()
        else:
            ev.wait()
        code, out, err = self.results[path]
        if code != 0:
            first = (err or "").strip().splitlines()
            raise _Unreachable(first[0] if first else "gh exited %d" % code)
        return json.loads(out)


class _Unreachable(Exception):
    pass


def _ref(repo: str, ref: str, path: str) -> str:
    return "repos/%s/git/trees/%s" % (
        repo,
        ref + (":" + quote(path, safe="/") if path else ""),
    )


def _one(e: dict, accepted: dict, cache: _Cache) -> dict:
    r = dict(
        e,
        state="unreachable",
        head_tree=None,
        commits=[],
        more=False,
        url=None,
        reason=None,
    )
    repo, path, sha = e["repo"], e["path"], e.get("commit")
    if e["kind"] == "installed":
        if e.get("type") != "github":
            r["reason"] = "not a github source"
            return r
        if not e.get("tree"):
            r["reason"] = "lock records no folder hash"
            return r
    try:
        if e["kind"] == "adapted":
            recorded = cache.get(_ref(repo, sha, path))["sha"]
        else:
            recorded = e["tree"]
            acc = accepted.get(e["id"])
            if acc and acc.get("lock_tree") == e["tree"]:
                recorded = acc["tree"]
        head = cache.get(_ref(repo, "HEAD", path))["sha"]
        r["head_tree"] = head
        if head == recorded:
            r["state"] = "current"
            return r
        since = (
            cache.get("repos/%s/commits/%s" % (repo, sha))["commit"]["committer"][
                "date"
            ]
            if sha
            else e.get("since")
        )
        query = (
            "path=%s&" % quote(path, safe="/") if path else ""
        ) + "since=%s&per_page=%d" % (
            since,
            PAGE,
        )
        listed = cache.get("repos/%s/commits?%s" % (repo, query))
        commits = [
            {
                "sha": c["sha"],
                "date": c["commit"]["committer"]["date"],
                "subject": ((c["commit"]["message"] or "").splitlines() or [""])[0],
            }
            for c in listed
            if c["sha"] != sha
        ]
    except _Unreachable as x:
        r["reason"] = str(x)
        return r
    except (ValueError, KeyError, TypeError) as x:
        r["reason"] = "unexpected answer from gh: %s" % x
        return r
    r["state"] = "changed"
    r["more"] = len(listed) >= PAGE
    r["commits"] = commits
    r["url"] = (
        "https://github.com/%s/compare/%s...HEAD" % (repo, sha)
        if sha
        else "https://github.com/%s/commits/HEAD/%s" % (repo, path)
    )
    return r


def check(entries: list[dict], accepted: dict, gh=run_gh, jobs: int = 8) -> list[dict]:
    cache = _Cache(gh)
    with ThreadPoolExecutor(max(1, jobs)) as pool:
        return list(pool.map(lambda e: _one(e, accepted, cache), entries))


_SOURCE = re.compile(r"^Source:.*?\b([0-9a-f]{40})\b")


def source_lines(repo: Path, ledger: list[dict]) -> dict:
    """`Source:` lines naming a commit: in no entry's files (unlisted), or another commit (stale)."""
    owner = {f: e for e in ledger for f in e["files"]}
    out: dict = {"unlisted": [], "stale": []}
    listed = subprocess.run(
        ["git", "-C", str(repo), "ls-files", "-z", "--", "*.md"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    for rel in sorted(f for f in listed.split("\0") if f):
        if rel.startswith("harness/"):
            continue
        try:
            text = (repo / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            m = _SOURCE.match(line)
            if not m:
                continue
            where = "%s:%d" % (rel, n)
            e = owner.get(rel)
            if e is None:
                out["unlisted"].append(where)
            elif m.group(1) != e["commit"]:
                out["stale"].append(where)
    return out
