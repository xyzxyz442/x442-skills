"""Upstream watch — what changed upstream in the skills x442 adapted or installed.

Two kinds of entry. An adapted entry comes from the committed ledger (`.agents/upstream.json`):
x442 restated upstream text in its own files. An installed entry comes from the `npx skills` lock
(`~/.agents/.skill-lock.json`). Each is checked the same way: the git tree SHA of the upstream
folder as recorded, against the tree SHA at upstream HEAD. The lock's `skillFolderHash` is that
tree SHA at install. GitHub is reached only through `gh api`. No LLM runs.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from urllib.parse import quote

LEDGER_KEYS = ("id", "repo", "path", "commit", "licence", "checked", "files")
PAGE = 100
STATES = ("current", "changed", "unreachable")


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
            ["gh", "api"] + args,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=60,
        )
    except FileNotFoundError:
        return 127, "", "gh not found"
    except subprocess.TimeoutExpired:
        return 124, "", "gh timed out after 60 s"
    except OSError as e:
        return 126, "", "gh could not run: %s" % e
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
            # Any error becomes an unreachable answer, and the event is always set, so a thread
            # waiting on the same path never waits for ever.
            try:
                self.results[path] = self.gh([path])
            except Exception as e:  # noqa: BLE001 - one bad call must not stop the run
                self.results[path] = (1, "", str(e) or type(e).__name__)
            finally:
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


def _why_404(cache: _Cache, repo: str, ref: str, path: str) -> str:
    """Name what a 404 on a tree lookup means: the repo, or the path or commit inside it."""
    try:
        cache.get("repos/%s" % repo)
    except _Unreachable as x:
        if "HTTP 404" in str(x):
            return "HTTP 404: repo %s not found, or no access to it" % repo
        return "HTTP 404 on %s; the repo check failed too: %s" % (path or ref, x)
    at = ref[:7] if re.fullmatch(r"[0-9a-f]{40}", ref) else ref
    return "HTTP 404: repo %s exists, but %s is missing at %s" % (
        repo,
        path or "the root folder",
        at,
    )


def _tree_sha(cache: _Cache, repo: str, ref: str, path: str) -> str:
    try:
        return cache.get(_ref(repo, ref, path))["sha"]
    except _Unreachable as x:
        if "HTTP 404" in str(x):
            raise _Unreachable(_why_404(cache, repo, ref, path))
        raise


def _commits(
    e: dict, acc: dict | None, sha: str | None, cache: _Cache, repo: str, path: str
) -> list[dict]:
    """Commits to the folder since the recorded point. `since` comes from the accept when there is one."""
    if acc and acc.get("since"):
        since = acc["since"]
    elif sha:
        since = cache.get("repos/%s/commits/%s" % (repo, sha))["commit"]["committer"][
            "date"
        ]
    else:
        since = e.get("since")
    if not since:
        raise _Unreachable("no date to list commits from")
    query = (
        "path=%s&" % quote(path, safe="/") if path else ""
    ) + "since=%s&per_page=%d" % (quote(since, safe=":"), PAGE)
    return [
        {
            "sha": c["sha"],
            "date": c["commit"]["committer"]["date"],
            "subject": ((c["commit"]["message"] or "").splitlines() or [""])[0],
        }
        for c in cache.get("repos/%s/commits?%s" % (repo, query))
        if c["sha"] != sha
    ]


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
    acc = None
    try:
        if e["kind"] == "adapted":
            recorded = _tree_sha(cache, repo, sha, path)
        else:
            recorded = e["tree"]
            acc = accepted.get(e["id"])
            if acc and acc.get("lock_tree") == e["tree"]:
                recorded = acc["tree"]
            else:
                acc = None
        head = _tree_sha(cache, repo, "HEAD", path)
        r["head_tree"] = head
        if head == recorded:
            r["state"] = "current"
            return r
    except _Unreachable as x:
        r["reason"] = str(x)
        return r
    except (ValueError, KeyError, TypeError) as x:
        r["reason"] = "unexpected answer from gh: %s" % x
        return r
    r["state"] = "changed"
    r["url"] = (
        "https://github.com/%s/compare/%s...HEAD" % (repo, sha)
        if sha
        else "https://github.com/%s/commits/HEAD/%s" % (repo, path)
    )
    # The trees already differ, so the entry is changed even when the commit list fails.
    try:
        r["commits"] = _commits(e, acc, sha, cache, repo, path)
    except _Unreachable as x:
        r["reason"] = "commit list not available: %s" % x
    except (ValueError, KeyError, TypeError) as x:
        r["reason"] = "commit list not available: unexpected answer from gh: %s" % x
    # A full page that holds the recorded commit reaches back to it, so nothing was cut off.
    r["more"] = len(r["commits"]) >= PAGE
    return r


def check(entries: list[dict], accepted: dict, gh=run_gh, jobs: int = 8) -> list[dict]:
    cache = _Cache(gh)
    with ThreadPoolExecutor(max(1, jobs)) as pool:
        return list(pool.map(lambda e: _one(e, accepted, cache), entries))


_SOURCE = re.compile(r"^Source:.*?\b([0-9a-f]{40})\b")


def source_lines(repo: Path, ledger: list[dict]) -> dict:
    """`Source:` lines naming a commit: in no entry's files (unlisted), or another commit (stale)."""
    owners: dict[str, list] = {}
    for e in ledger:
        for f in e["files"]:
            owners.setdefault(f, []).append(e)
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
            entries = owners.get(rel)
            if entries is None:
                out["unlisted"].append(where)
                continue
            # A line is checked against the entries whose folder it names. Entries from one repo
            # often share a commit, so matching on the SHA alone would hide a stale sibling.
            named = [e for e in entries if e["path"].rsplit("/", 1)[-1] in line]
            if m.group(1) not in {e["commit"] for e in (named or entries)}:
                out["stale"].append(where)
    return out


_REPORT = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")


def folder(root: Path) -> Path:
    return root / "upstream"


def newest_report(root: Path) -> Path | None:
    d = folder(root)
    names = (
        sorted(p.name for p in d.iterdir() if _REPORT.match(p.name))
        if d.is_dir()
        else []
    )
    return d / names[-1] if names else None


def write_atomic(path: Path, text: str) -> None:
    """Write through a temp file in the same folder, so a reader never sees half a file."""
    # Write behind a symlink (a dotfiles-managed file stays linked), and keep the file's mode.
    path = path.resolve() if path.is_symlink() else path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(".%s.tmp" % path.name)
    tmp.write_text(text, encoding="utf-8")
    if path.exists():
        os.chmod(tmp, stat.S_IMODE(os.stat(path).st_mode))
    os.replace(tmp, path)


def load_skip(root: Path) -> set[str]:
    """Owners whose repos the watch leaves out, from the local, uncommitted skip.json."""
    p = folder(root) / "skip.json"
    if not p.is_file():
        return set()
    data = json.loads(p.read_text(encoding="utf-8"))
    owners = data.get("owners") or [] if isinstance(data, dict) else None
    if not isinstance(owners, list) or not all(isinstance(o, str) for o in owners):
        raise ValueError('%s: expected {"owners": ["OWNER", ...]}' % p)
    return {o.lower() for o in owners}


def load_accepted(root: Path) -> dict:
    p = folder(root) / "accepted.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


def accept_installed(
    root: Path,
    id: str,
    lock_tree: str,
    tree: str,
    today: date,
    since: str | None = None,
) -> None:
    """`since` is when the accepted report was made: the next listing starts there."""
    data = load_accepted(root)
    data[id] = {"lock_tree": lock_tree, "tree": tree, "date": today.isoformat()}
    if since:
        data[id]["since"] = since
    write_atomic(
        folder(root) / "accepted.json",
        json.dumps(data, indent=1, sort_keys=True) + "\n",
    )


def accept_adapted(ledger: Path, id: str, commit: str, today: date) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("not a full commit SHA (40 hex characters): %s" % commit)
    data = json.loads(ledger.read_text(encoding="utf-8"))
    hits = [e for e in data["entries"] if e.get("id") == id]
    if not hits:
        raise ValueError("%s has no entry %s" % (ledger, id))
    hits[0]["commit"] = commit
    hits[0]["checked"] = today.isoformat()
    write_atomic(ledger, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def _counts(entries: list[dict]) -> str:
    n = {s: sum(1 for e in entries if e["state"] == s) for s in STATES}
    parts = ", ".join("%d %s" % (n[s], s) for s in STATES if n[s])
    return "%d (%s)" % (len(entries), parts) if parts else "0"


def _entry_md(e: dict, head: str) -> list[str]:
    line = "%s — %s" % (head, e["state"])
    if e.get("reason"):
        line += " (%s)" % e["reason"]
    out = [line]
    if e["state"] == "changed":
        if e.get("url"):
            out.append("  - %s" % e["url"])
        for c in e["commits"]:
            out.append("  - `%s` %s %s" % (c["sha"][:7], c["date"][:10], c["subject"]))
        if e.get("more"):
            out.append("  - 100+ commits; the list stops at 100")
    return out


def render_md(report: dict) -> str:
    adapted = [e for e in report["entries"] if e["kind"] == "adapted"]
    installed = [e for e in report["entries"] if e["kind"] == "installed"]
    lines = [
        "# Upstream watch — %s" % report["created"][:10],
        "",
        "Ledger: %s" % (report["ledger"] or "none"),
        "Lock: %s" % (report["lock"] or "none"),
        "",
        "Adapted: %s. Installed: %s." % (_counts(adapted), _counts(installed)),
        "Skipped: %d installed entries from owners in skip.json."
        % report.get("skipped", 0),
        "",
        "## Adapted",
        "",
    ]
    for e in adapted:
        lines += _entry_md(e, "- **%s** `%s/%s`" % (e["id"], e["repo"], e["path"]))
    if not adapted:
        lines.append("None.")
    lines += ["", "## Installed", ""]
    for repo in sorted({str(e["repo"]) for e in installed}):
        lines += ["### %s" % repo, ""]
        for e in (x for x in installed if str(x["repo"]) == repo):
            lines += _entry_md(e, "- **%s**" % e["id"])
        lines.append("")
    src = report.get("sources")
    if src is not None:
        lines += ["## Source lines", ""]
        for key, title in (
            ("unlisted", "Not in the ledger"),
            ("stale", "Commit differs from the ledger"),
        ):
            lines.append("%s: %s" % (title, ", ".join(src[key]) or "none"))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def summary(report: dict, path: Path) -> str:
    adapted = [e for e in report["entries"] if e["kind"] == "adapted"]
    installed = [e for e in report["entries"] if e["kind"] == "installed"]
    lines = [
        "Upstream watch: adapted %s; installed %s"
        % (_counts(adapted), _counts(installed))
    ]
    changed = [e for e in report["entries"] if e["state"] == "changed"]
    for e in changed[:20]:
        lines.append(
            "  changed  %s (%d commits%s)"
            % (e["id"], len(e["commits"]), "+" if e["more"] else "")
        )
    if len(changed) > 20:
        lines.append("  ... %d more" % (len(changed) - 20))
    if report.get("skipped"):
        n = report["skipped"]
        lines.append(
            "Skipped: %d installed %s from owners in skip.json"
            % (n, "entry" if n == 1 else "entries")
        )
    src = report.get("sources")
    if src is None:
        lines.append("Source lines: not checked (no ledger)")
    else:
        lines.append(
            "Source lines: %d not in the ledger, %d with another commit"
            % (len(src["unlisted"]), len(src["stale"]))
        )
    lines.append("Full report: %s" % path.with_suffix(".md"))
    return "\n".join(lines)


DUE_DAYS = 30
MARK = "upstream-due.py"


def due(root: Path, today: date, days: int = DUE_DAYS) -> str | None:
    """One reminder line when the newest report is older than `days`. Reads only file names."""
    newest = newest_report(root)
    run = "Run audit-skills.py upstream"
    if newest is None:
        return "upstream check due — no upstream report yet. " + run
    last = date.fromisoformat(newest.stem)
    age = (today - last).days
    if age <= days:
        return None
    return "upstream check due — last report %s (%d days ago). %s" % (last, age, run)


def install_reminder(settings: Path, command: str, remove: bool = False) -> str:
    """Add or take out the SessionStart hook that runs the reminder. Other hooks stay as they are."""
    if settings.is_file():
        try:
            data = json.loads(settings.read_text(encoding="utf-8"))
        except ValueError as e:
            raise ValueError("%s is not JSON (%s); nothing written" % (settings, e))
        if not isinstance(data, dict):
            raise ValueError("%s is not a JSON object; nothing written" % settings)
    else:
        data = {}
    hooks = data.get("hooks", {})
    starts = hooks.get("SessionStart", []) if isinstance(hooks, dict) else None
    if not isinstance(starts, list) or not all(isinstance(e, dict) for e in starts):
        raise ValueError(
            "%s has hooks of an unexpected shape; nothing written" % settings
        )

    def ours(entry) -> bool:
        return any(MARK in str(h.get("command", "")) for h in entry.get("hooks") or [])

    present = [e for e in starts if ours(e)]
    if remove:
        if not present:
            return "absent"
        kept = [e for e in starts if not ours(e)]
        if kept:
            data["hooks"]["SessionStart"] = kept
        else:
            del data["hooks"]["SessionStart"]
            if not data["hooks"]:
                del data["hooks"]
        result = "removed"
    else:
        entry = {"hooks": [{"type": "command", "command": command, "timeout": 10}]}
        if present:
            if present == [entry]:
                return "present"
            # The skill moved: point the hook at the script where it is now.
            data["hooks"]["SessionStart"] = [e for e in starts if not ours(e)] + [entry]
            result = "updated"
        else:
            data.setdefault("hooks", {}).setdefault("SessionStart", []).append(entry)
            result = "added"
    write_atomic(settings, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return result


def _selftest() -> int:
    """python3 upstream.py --selftest — the hook-ownership contract the agents-md-blocks harness checks.

    The merge owns only the SessionStart entry whose command names upstream-due.py. Every other
    hook, in any event, must survive an install, a re-install, a move and a removal.
    """
    import tempfile

    mine = 'python3 -I "/a/upstream-due.py" || true'
    moved = 'python3 -I "/b/upstream-due.py" || true'
    other = {
        "model": "acme",
        "hooks": {
            "SessionStart": [{"hooks": [{"type": "command", "command": "acme-start"}]}],
            "Stop": [{"hooks": [{"type": "command", "command": "acme-stop"}]}],
        },
    }
    p = Path(tempfile.mkdtemp()) / "settings.json"
    p.write_text(json.dumps(other, indent=2) + "\n", encoding="utf-8")
    cases = [("install adds one entry", install_reminder(p, mine) == "added")]
    data = json.loads(p.read_text(encoding="utf-8"))
    cases.append(
        (
            "other SessionStart hook kept",
            data["hooks"]["SessionStart"][0] == other["hooks"]["SessionStart"][0],
        )
    )
    cases.append(("other events kept", data["hooks"]["Stop"] == other["hooks"]["Stop"]))
    cases.append(("re-install is present", install_reminder(p, mine) == "present"))
    cases.append(("a moved script is updated", install_reminder(p, moved) == "updated"))
    data = json.loads(p.read_text(encoding="utf-8"))
    cases.append(
        (
            "one entry is ours after a move",
            sum(MARK in json.dumps(e) for e in data["hooks"]["SessionStart"]) == 1,
        )
    )
    cases.append(
        ("remove takes only ours", install_reminder(p, moved, remove=True) == "removed")
    )
    cases.append(
        (
            "the file is back to what it was",
            json.loads(p.read_text(encoding="utf-8")) == other,
        )
    )
    bad = p.with_name("bad.json")
    bad.write_text("{ not json", encoding="utf-8")
    try:
        install_reminder(bad, mine)
        cases.append(("bad JSON is refused", False))
    except ValueError:
        cases.append(
            ("bad JSON is refused", bad.read_text(encoding="utf-8") == "{ not json")
        )
    failed = [name for name, ok in cases if not ok]
    for name in failed:
        print("FAIL %s" % name)
    print(
        "upstream.py selftest: %d passed, %d failed"
        % (len(cases) - len(failed), len(failed))
    )
    return 1 if failed else 0


if __name__ == "__main__" and "--selftest" in sys.argv:
    sys.exit(_selftest())
