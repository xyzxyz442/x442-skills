"""Upstream watch — what changed upstream in the skills x442 adapted or installed.

Two kinds of entry. An adapted entry comes from the committed ledger (`.agents/upstream.json`):
x442 restated upstream text in its own files. An installed entry comes from the `npx skills` lock
(`~/.agents/.skill-lock.json`). Each is checked the same way: the git tree SHA of the upstream
folder as recorded, against the tree SHA at the latest release. The lock's `skillFolderHash` is
that tree SHA at install. A local clone answers when one exists. GitHub is reached only through
`gh api`. No LLM runs.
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
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sources  # noqa: E402

LEDGER_KEYS = ("id", "repo", "path", "commit", "licence", "checked", "files")
PAGE = 100
STATES = ("current", "changed", "ahead", "gone", "unreachable")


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
        quote(ref, safe="/") + (":" + quote(path, safe="/") if path else ""),
    )


class _Missing(_Unreachable):
    """The repo answers, but the path or the commit inside it does not exist."""


def _why_404(cache: _Cache, repo: str, ref: str, path: str) -> _Unreachable:
    """Name what a 404 on a tree lookup means: the repo, or the path or commit inside it."""
    try:
        cache.get("repos/%s" % repo)
    except _Unreachable as x:
        if "HTTP 404" in str(x):
            return _Unreachable(
                "HTTP 404: repo %s not found, or no access to it" % repo
            )
        return _Unreachable(
            "HTTP 404 on %s; the repo check failed too: %s" % (path or ref, x)
        )
    at = ref[:7] if re.fullmatch(r"[0-9a-f]{40}", ref) else ref
    return _Missing(
        "HTTP 404: repo %s exists, but %s is missing at %s"
        % (repo, path or "the root folder", at)
    )


def _tree_sha(cache: _Cache, repo: str, ref: str, path: str) -> str:
    try:
        return cache.get(_ref(repo, ref, path))["sha"]
    except _Unreachable as x:
        if "HTTP 404" in str(x):
            raise _why_404(cache, repo, ref, path)
        raise


def _commits(
    e: dict,
    acc: dict | None,
    sha: str | None,
    cache: _Cache,
    repo: str,
    path: str,
    ref: str = "HEAD",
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
        ("path=%s&" % quote(path, safe="/") if path else "")
        + ("sha=%s&" % quote(ref, safe="") if ref != "HEAD" else "")
        + "since=%s&per_page=%d" % (quote(since, safe=":"), PAGE)
    )
    return [
        {
            "sha": c["sha"],
            "date": c["commit"]["committer"]["date"],
            "subject": ((c["commit"]["message"] or "").splitlines() or [""])[0],
        }
        for c in cache.get("repos/%s/commits?%s" % (repo, query))
        if c["sha"] != sha
    ]


AGENTS = "-a claude-code -a github-copilot -a antigravity -a gemini-cli"
FULL_SHA = re.compile(r"[0-9a-f]{40}")
# A name and each repo part start with a letter or digit: a leading `-` would read as an option of
# `pnpm dlx skills`, and `.` or `..` is a path. Both rules also keep out every other character.
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
SAFE_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*")
UNSAFE_NOTE = "(no command — unsafe name)"
NOT_GITHUB_NOTE = "(no command — not a GitHub origin)"
NO_RELEASE_NOTE = "(no command — release commit not found)"


def unsafe(repo: object, name: object) -> bool:
    """True when a repo or a skill name holds a character that a printed command must not carry."""
    return not (
        isinstance(repo, str)
        and isinstance(name, str)
        and SAFE_REPO.fullmatch(repo)
        and SAFE_NAME.fullmatch(name)
    )


def install_command(item: dict, release_sha: str | None) -> str | None:
    """The pinned `skills add` line for a skill, or None when no safe line exists.

    An agent or a command never gets one, nor an `ahead` entry, nor a `release_sha` that is not
    40 lower-case hex characters, nor a name or repo that fails SAFE_NAME or SAFE_REPO: those
    texts come from a third-party repo, and the line is one a person pastes into a shell.
    """
    if item.get("kind") != "skill" or item.get("state") == "ahead":
        return None
    if unsafe(item.get("repo"), item.get("name")):
        return None
    if not isinstance(release_sha, str) or not FULL_SHA.fullmatch(release_sha):
        return None
    return "pnpm dlx skills add %s@%s --skill %s -g -y --no-telemetry %s" % (
        item["repo"],
        release_sha,
        item["name"],
        AGENTS,
    )


def remove_command(name: str) -> str | None:
    """The `skills remove` line, or None when `name` fails SAFE_NAME."""
    if not isinstance(name, str) or not SAFE_NAME.fullmatch(name):
        return None
    return "pnpm dlx skills remove %s -g --no-telemetry" % name


def _blank(e: dict) -> dict:
    return dict(
        e,
        state="unreachable",
        head_tree=None,
        commits=[],
        more=False,
        url=None,
        reason=None,
        release=None,
    )


def _precheck(e: dict) -> str | None:
    """Why an entry cannot be checked at all, or None."""
    if e["kind"] == "installed":
        if e.get("type") != "github":
            return "not a github source"
        if not e.get("tree"):
            return "lock records no folder hash"
    return None


def _recorded(e: dict, accepted: dict) -> tuple:
    """(recorded tree, accept) of an installed entry. An accept counts while the lock is unchanged."""
    acc = accepted.get(e["id"])
    if acc and acc.get("lock_tree") == e["tree"]:
        return acc["tree"], acc
    return e["tree"], None


def _url(repo: str, sha: str | None, ref: str, path: str) -> str:
    return (
        "https://github.com/%s/compare/%s...%s" % (repo, sha, quote(ref, safe="/"))
        if sha
        else "https://github.com/%s/commits/%s/%s" % (repo, quote(ref, safe="/"), path)
    )


def _release_gh(cache: _Cache, repo: str) -> dict:
    """The newest release that is neither a draft nor a prerelease. None found is `untagged`."""
    try:
        for rel in cache.get("repos/%s/releases?per_page=30" % repo):
            if rel.get("draft") or rel.get("prerelease") or not rel.get("tag_name"):
                continue
            return {
                "kind": "tag",
                "name": rel["tag_name"],
                "sha": _tag_sha(cache, repo, rel["tag_name"]),
            }
    except (_Unreachable, ValueError, TypeError, AttributeError):
        pass
    return {"kind": "untagged", "name": "untagged", "sha": None}


def _tag_sha(cache: _Cache, repo: str, tag: str) -> str | None:
    """The full commit SHA a release tag, or `HEAD`, points at, or None when gh cannot say."""
    try:
        sha = cache.get("repos/%s/commits/%s" % (repo, quote(tag, safe="/")))["sha"]
    except (_Unreachable, ValueError, KeyError, TypeError):
        return None
    return sha if isinstance(sha, str) and FULL_SHA.fullmatch(sha) else None


def _ahead_gh(cache: _Cache, repo: str, ref: str, sha: str) -> bool:
    """True when `sha` is ahead of the release. A failed or odd answer means not ahead."""
    try:
        status = cache.get(
            "repos/%s/compare/%s...%s" % (repo, quote(ref, safe="/"), sha)
        )["status"]
    except (_Unreachable, ValueError, KeyError, TypeError):
        return False
    return status == "ahead"


def _one_gh(e: dict, accepted: dict, cache: _Cache) -> dict:
    r = _blank(e)
    repo, path, sha = e["repo"], e["path"], e.get("commit")
    rel = r["release"] = _release_gh(cache, repo)
    ref = rel["name"] if rel["kind"] == "tag" else "HEAD"
    acc = None
    try:
        if e["kind"] == "adapted":
            recorded = _tree_sha(cache, repo, sha, path)
        else:
            recorded, acc = _recorded(e, accepted)
        try:
            head = _tree_sha(cache, repo, ref, path)
        except _Missing as x:
            if e["kind"] == "adapted" and path:
                r["state"] = "gone"
                r["reason"] = str(x)
                return r
            raise
        r["head_tree"] = head
        if head == recorded:
            r["state"] = "current"
            return r
        if e["kind"] == "installed" and sha and _ahead_gh(cache, repo, ref, sha):
            r["state"] = "ahead"
            return r
    except _Unreachable as x:
        r["reason"] = str(x)
        return r
    except (ValueError, KeyError, TypeError) as x:
        r["reason"] = "unexpected answer from gh: %s" % x
        return r
    r["state"] = "changed"
    r["url"] = _url(repo, sha, ref, path)
    if rel["kind"] == "untagged":
        # No release means the default branch head. Look it up only for a changed entry: it is
        # the commit the printed command pins, so a current entry needs no call.
        rel["sha"] = _tag_sha(cache, repo, "HEAD")
    # The trees already differ, so the entry is changed even when the commit list fails.
    try:
        r["commits"] = _commits(e, acc, sha, cache, repo, path, ref)
    except _Unreachable as x:
        r["reason"] = "commit list not available: %s" % x
    except (ValueError, KeyError, TypeError) as x:
        r["reason"] = "commit list not available: unexpected answer from gh: %s" % x
    # A full page that holds the recorded commit reaches back to it, so nothing was cut off.
    r["more"] = len(r["commits"]) >= PAGE
    return r


def _has_commit(clone: Path, sha: str | None) -> bool:
    if not sha:
        return False
    try:
        sources.git(clone, "cat-file", "-e", "%s^{commit}" % sha)
        return True
    except sources.GitError:
        return False


def _is_ancestor(clone: Path, older: str, newer: str) -> bool:
    try:
        sources.git(clone, "merge-base", "--is-ancestor", older, newer)
        return True
    except sources.GitError:
        return False


def _log(clone: Path, rev: str, path: str, since: str | None) -> list[dict]:
    """At most PAGE commits of `rev` that touch `path`, newest first."""
    args = ["log", "--max-count=%d" % PAGE, "--format=%H%x1f%ct%x1f%s"]
    if since:
        args.append("--since=%s" % since)
    args.append(rev)
    if path:
        args += ["--", ":(literal)%s" % path]
    out = []
    for line in sources.git(clone, *args).splitlines():
        sha, when, subject = (line.split("\x1f", 2) + ["", ""])[:3]
        # UTC with a Z, as the commits API gives it, whatever offset the commit was made at.
        stamp = datetime.fromtimestamp(int(when), timezone.utc)
        out.append(
            {
                "sha": sha,
                "date": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "subject": subject,
            }
        )
    return out


def _one_clone(e: dict, accepted: dict, clone: dict) -> dict | None:
    """Check one entry against a local clone. None means the clone cannot answer: ask gh."""
    r = _blank(e)
    path, sha = e["path"], e.get("commit")
    where, rel = clone["path"], clone["release"]
    rsha = rel["sha"]
    r["release"] = {"kind": rel["kind"], "name": rel["name"], "sha": rsha}
    ref = rel["name"] if rel["kind"] == "tag" else rsha
    acc = None
    try:
        if not _has_commit(where, rsha):
            r["reason"] = "release commit %s is not in the clone" % rsha[:7]
            return r
        if e["kind"] == "adapted":
            if not _has_commit(where, sha):
                return None
            recorded = sources.object_id(where, sha, path)
            if recorded is None:
                r["reason"] = "%s is missing at %s" % (
                    path or "the root folder",
                    sha[:7],
                )
                return r
        else:
            recorded, acc = _recorded(e, accepted)
        head = sources.object_id(where, rsha, path)
        if head is None:
            at = rel["name"] if rel["kind"] == "tag" else rsha[:7]
            r["reason"] = "%s is missing at %s" % (path or "the root folder", at)
            if e["kind"] == "adapted" and path:
                r["state"] = "gone"
            return r
        r["head_tree"] = head
        if head == recorded:
            r["state"] = "current"
            return r
        if e["kind"] == "installed" and sha:
            if not _has_commit(where, sha):
                return None
            if sha != rsha and _is_ancestor(where, rsha, sha):
                r["state"] = "ahead"
                return r
        r["state"] = "changed"
        r["url"] = _url(e["repo"], sha, ref, path)
        # The trees already differ, so the entry is changed even when the commit list fails.
        try:
            if acc and acc.get("since"):
                r["commits"] = _log(where, rsha, path, acc["since"])
            elif sha:
                r["commits"] = _log(where, "%s..%s" % (sha, rsha), path, None)
            elif e.get("since"):
                r["commits"] = _log(where, rsha, path, e["since"])
            else:
                r["reason"] = "commit list not available: no date to list commits from"
        except sources.GitError as x:
            r["reason"] = "commit list not available: %s" % x
        r["more"] = len(r["commits"]) >= PAGE
        return r
    except sources.GitError as x:
        r["state"] = "unreachable"
        r["reason"] = str(x)
        return r


def _one(e: dict, accepted: dict, cache: _Cache, clones: dict) -> dict:
    if e["kind"] == "adapted" and e.get("upstream") == "gone":
        return dict(_blank(e), state="gone", reason="marked gone in the ledger")
    why = _precheck(e)
    if why:
        return dict(_blank(e), reason=why)
    clone = clones.get(str(e["repo"]).lower())
    if clone:
        r = _one_clone(e, accepted, clone)
        if r is not None:
            return r
    return _one_gh(e, accepted, cache)


def check(
    entries: list[dict],
    accepted: dict,
    gh=run_gh,
    jobs: int = 8,
    clones: dict | None = None,
) -> list[dict]:
    """Check each entry against the latest release of its upstream repo.

    `clones` maps a lower-case `owner/repo` to {"path": Path, "release": dict}. An entry whose
    repo has a clone is read from it. gh answers for the rest, and for an entry whose recorded
    commit the clone lacks.
    """
    cache = _Cache(gh)
    clones = clones or {}
    with ThreadPoolExecutor(max(1, jobs)) as pool:
        return list(pool.map(lambda e: _one(e, accepted, cache, clones), entries))


def accept_gone(ledger: Path, id: str, today: date) -> None:
    """Mark one ledger entry as gone upstream. The next check reports it `gone` with no lookup."""
    data = json.loads(ledger.read_text(encoding="utf-8"))
    hits = [e for e in data["entries"] if e.get("id") == id]
    if not hits:
        raise ValueError("%s has no entry %s" % (ledger, id))
    hits[0]["upstream"] = "gone"
    hits[0]["checked"] = today.isoformat()
    write_atomic(ledger, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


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


# `YYYY-MM-DD.json` is the first report of a day. `YYYY-MM-DD.N.json` (N from 2) is a later run
# of the same day. `YYYY-MM-DD.unreachable.json` matches neither: it is not a completed run.
_REPORT = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:\.(\d+))?\.json$")


def folder(root: Path) -> Path:
    return root / "upstream"


def _reports(root: Path) -> list[tuple[str, int, Path]]:
    """(day, run number, path) of each completed report, oldest first."""
    d = folder(root)
    found = []
    for p in d.iterdir() if d.is_dir() else []:
        m = _REPORT.match(p.name)
        if m:
            found.append((m.group(1), int(m.group(2) or 1), p))
    return sorted(found)


def newest_report(root: Path) -> Path | None:
    """The report of the latest run: the latest day, then the highest run number."""
    found = _reports(root)
    return found[-1][2] if found else None


def next_report(root: Path, day: str) -> Path:
    """The JSON path for a new run on `day`. A report that exists is never reused."""
    d = folder(root)
    n = 1
    while True:
        path = d / ("%s.json" % day if n == 1 else "%s.%d.json" % (day, n))
        if not path.exists():
            return path
        n += 1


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


# C0 controls and DEL, C1 controls, and the bidi controls that reorder the text on a screen.
_CONTROL = re.compile(
    "[\x00-\x08\x0e-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069]"
)


def _text(s: object) -> str:
    """Third-party text made safe for one line of the Markdown report.

    Control characters (C0, DEL, C1) and the bidi controls go, so a terminal escape or a
    reordering mark cannot ride along. All whitespace, a
    newline included, folds to one space, so the text cannot start a list line. A backtick
    becomes `'`, so the text cannot open or close a code span. The JSON report keeps the raw text.
    """
    return " ".join(_CONTROL.sub("", str(s)).replace("`", "'").split())


def _entry_md(e: dict, head: str) -> list[str]:
    line = "%s — %s" % (head, e["state"])
    if e.get("reason"):
        line += " (%s)" % _text(e["reason"])
    out = [line]
    if e["state"] == "changed":
        if e.get("url"):
            out.append("  - %s" % _text(e["url"]))
        if e["kind"] == "installed":
            rel = e.get("release") or {}
            skill = {"kind": "skill", "name": e["id"], "repo": e["repo"]}
            cmd = install_command(skill, rel.get("sha"))
            if cmd:
                out.append("  - `%s` (release: %s)" % (cmd, _text(rel.get("kind"))))
            elif unsafe(e["repo"], e["id"]):
                out.append("  - %s" % UNSAFE_NOTE)
            else:
                out.append("  - %s" % NO_RELEASE_NOTE)
        for c in e["commits"]:
            out.append(
                "  - `%s` %s %s"
                % (_text(c["sha"][:7]), _text(c["date"][:10]), _text(c["subject"]))
            )
        if e.get("more"):
            out.append("  - 100+ commits; the list stops at 100")
    return out


def _item_md(item: dict, note: str | None = None) -> list[str]:
    labels = ", ".join(item.get("labels") or []) or "none"
    out = [
        "- `%s` — %s — %s — %s"
        % (
            _text(item["id"]),
            _text(item["kind"]),
            _text(labels),
            _text(item.get("description") or ""),
        )
    ]
    if item.get("command"):
        kind = item.get("release_kind")
        out.append(
            "  `%s`%s" % (item["command"], " (release: %s)" % kind if kind else "")
        )
    elif item.get("note"):
        out.append("  %s" % item["note"])
    if item.get("state") == "ahead":
        out.append("  ahead of release")
    if note:
        out.append("  %s" % note)
    return out


def _source_md(c: dict) -> str:
    name = _text(c["repo"] or str(c["path"]))
    rel, pull = c.get("release"), c["pull"]
    if rel is None:
        # No reason means the pull ran to the end but the clone has no origin to name the repo.
        return "- `%s` — skipped — %s" % (name, _text(pull["skipped"] or "no origin"))
    state = (
        "pulled"
        if pull["skipped"] is None
        else "not pulled — %s" % _text(pull["skipped"])
    )
    return "- `%s` — %s %s — `%s` — %s — unreleased: %d commits" % (
        name,
        _text(rel["kind"]),
        _text(rel["name"]),
        _text(rel["sha"][:7]),
        state,
        c["unreleased"],
    )


def _sources_md(report: dict) -> list[str]:
    """The sections of the sources run, from `## Sources` to `## Plugin migration`."""
    clones = report["clones"]
    items = {i["id"]: i for i in report.get("items") or []}
    groups = report.get("groups") or {}
    lines = ["## Sources", ""] + [_source_md(c) for c in clones]
    for title, key in (("New", "new"), ("Changed", "changed")):
        lines += ["", "## %s" % title, ""]
        for i in groups.get(key) or []:
            lines += _item_md(items[i])
        if not groups.get(key):
            lines.append("None.")
    lines += ["", "## Moved", ""]
    for m in groups.get("moved") or []:
        lines += _item_md(items[m["id"]], "Moved from `%s`." % _text(m["from"]))
    if not groups.get("moved"):
        lines.append("None.")
    lines += ["", "## Removed", ""]
    for r in report.get("removed_items") or []:
        lines += _item_md(
            dict(r, description=r.get("description") or "no longer in the release")
        )
    if not report.get("removed_items"):
        lines.append("None.")
    lines += ["", "## Other files changed", ""]
    other = [c for c in clones if c.get("other")]
    for c in other:
        lines.append(
            "- `%s` — %s"
            % (
                _text(c["repo"] or c["path"]),
                ", ".join("`%s`" % _text(p) for p in c["other"]),
            )
        )
    if not other:
        lines.append("None.")
    lines += ["", "## Plugin migration", ""]
    n = len(lines)
    for c in clones:
        for x in c.get("plugins") or []:
            lines.append(
                "- `%s` — plugin root `%s` — a move to `pnpm dlx skills` drops: %s"
                % (
                    _text(c["repo"] or c["path"]),
                    _text(x["root"] or "."),
                    ", ".join("`%s`" % _text(d) for d in x["drops"]),
                )
            )
    if len(lines) == n:
        lines.append("None.")
    return lines + [""]


def render_md(report: dict) -> str:
    adapted = [e for e in report["entries"] if e["kind"] == "adapted"]
    installed = [e for e in report["entries"] if e["kind"] == "installed"]
    lines = [
        "# Upstream watch — %s" % (report.get("date") or report["created"][:10]),
        "",
        "Ledger: %s" % _text(report["ledger"] or "none"),
        "Lock: %s" % _text(report["lock"] or "none"),
        "",
        "Adapted: %s. Installed: %s." % (_counts(adapted), _counts(installed)),
        "Skipped: %d installed entries from owners in skip.json."
        % report.get("skipped", 0),
        "",
    ]
    if report.get("clones"):
        lines += _sources_md(report)
    if report.get("dependencies"):
        import dependencies  # here, because that module imports this one

        lines += ["## Dependencies", ""] + dependencies.render(report["dependencies"])
    lines += ["## Adapted", ""]
    for e in adapted:
        lines += _entry_md(
            e,
            "- **%s** `%s/%s`" % (_text(e["id"]), _text(e["repo"]), _text(e["path"])),
        )
    if not adapted:
        lines.append("None.")
    lines += ["", "## Installed", ""]
    for repo in sorted({str(e["repo"]) for e in installed}):
        lines += ["### %s" % _text(repo), ""]
        for e in (x for x in installed if str(x["repo"]) == repo):
            lines += _entry_md(e, "- **%s**" % _text(e["id"]))
        lines.append("")
    src = report.get("sources")
    if src is not None:
        lines += ["## Source lines", ""]
        for key, title in (
            ("unlisted", "Not in the ledger"),
            ("stale", "Commit differs from the ledger"),
        ):
            lines.append(
                "%s: %s" % (title, ", ".join(_text(p) for p in src[key]) or "none")
            )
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
            % (_text(e["id"]), len(e["commits"]), "+" if e["more"] else "")
        )
    if len(changed) > 20:
        lines.append("  ... %d more" % (len(changed) - 20))
    if report.get("dependencies"):
        import dependencies  # here, because that module imports this one

        lines += dependencies.summary(report["dependencies"])
    clones = report.get("clones") or []
    if clones:
        read = sum(1 for c in clones if c.get("release"))
        lines.append("Sources: %d read, %d skipped" % (read, len(clones) - read))
        g = report.get("groups") or {}
        lines.append(
            "Items: %d new, %d changed, %d moved, %d removed"
            % tuple(len(g.get(k) or []) for k in ("new", "changed", "moved", "removed"))
        )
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
    """One reminder line when the newest report is older than `days`. Reads only file names.

    Only `YYYY-MM-DD.json` counts. A later run of the same day (`YYYY-MM-DD.2.json`) adds no
    new day, so it is left out.
    """
    days_seen = [day for day, n, _p in _reports(root) if n == 1]
    run = "Run audit-skills.py upstream"
    if not days_seen:
        return "upstream check due — no upstream report yet. " + run
    last = date.fromisoformat(days_seen[-1])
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

    def ours(hook) -> bool:
        return isinstance(hook, dict) and MARK in str(hook.get("command", ""))

    # A person can add a hook to the group that holds ours, so only our hook goes, and its group
    # goes only when nothing else is in it.
    present, kept = [], []
    for group in starts:
        inner = group.get("hooks") or []
        left = [h for h in inner if not ours(h)]
        present += [h for h in inner if ours(h)]
        if len(left) == len(inner):
            kept.append(group)
        elif left:
            kept.append(dict(group, hooks=left))
    if remove:
        if not present:
            return "absent"
        if kept:
            data["hooks"]["SessionStart"] = kept
        else:
            del data["hooks"]["SessionStart"]
            if not data["hooks"]:
                del data["hooks"]
        result = "removed"
    else:
        hook = {"type": "command", "command": command, "timeout": 10}
        entry = {"hooks": [hook]}
        if present:
            if present == [hook]:
                return "present"
            # The skill moved: point the hook at the script where it is now.
            data["hooks"]["SessionStart"] = kept + [entry]
            result = "updated"
        else:
            data.setdefault("hooks", {}).setdefault("SessionStart", []).append(entry)
            result = "added"
    write_atomic(settings, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return result


def _selftest() -> int:
    """python3 upstream.py --selftest — the hook-ownership contract the agents-md-blocks harness checks.

    The merge owns only the SessionStart hook whose command names upstream-due.py. Every other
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
