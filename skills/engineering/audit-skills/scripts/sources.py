"""Upstream sources — local git clones of upstream skill repos, pulled and resolved to a release.

`upstream/sources.json` under the audit folder lists the clones. `pull` brings one clone up to
date without ever touching local work: it fast-forwards or it skips with a reason. `release`
finds the commit that counts as the release. Git commands used on a clone are `fetch --tags`,
`pull --ff-only` and read-only plumbing. Nothing else writes. No LLM runs.

`discover` lists the items of a clone at one commit: skill folders, and the agent and command
files at the scope root or at a plugin root. It reads the commit, never the worktree.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

VERSION_TAG = re.compile(r"^v?\d+(\.\d+)*$")
# A repo URL on github.com: https, `git@github.com:` or `ssh://git@github.com/`. The host ends at
# the next `/` or `:`, so `github.com.evil.net` and a `github.com` path part do not match.
GITHUB_URL = re.compile(
    r"^(?:https://(?:[^@/]+@)?|ssh://(?:[^@/]+@)?|git@)github\.com[/:]", re.IGNORECASE
)
# Discovery skips an item whose path has a folder part with one of these exact names.
NON_ITEM_FOLDERS = frozenset(("test", "tests", "fixtures", "testdata"))


def in_skipped_folder(kind: str, path: str) -> bool:
    """True when discovery leaves the item out: a folder part of its path is a test folder."""
    return bool(
        NON_ITEM_FOLDERS.intersection(
            path.split("/")[: None if kind == "skill" else -1]
        )
    )


class GitError(Exception):
    """A git command failed. The message is its first line of error output."""


def load_sources(root: Path) -> list[dict]:
    """Read `root/upstream/sources.json`. Each item is {"path": Path, "subdir": str}.

    Two entries may share one clone path with different subdirs. Two different clone paths for
    one repo are refused, because a run keeps one clone per repo.
    """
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
    clones: dict = {}
    for src in out:
        try:
            repo = repo_id(git(src["path"], "remote", "get-url", "origin"))
        except GitError:
            continue
        if not repo:
            continue
        first = clones.setdefault(repo.lower(), src["path"])
        if first.resolve() != src["path"].resolve():
            raise ValueError(
                "%s: %s and %s are both clones of %s; list one clone path for each repo"
                % (f, first, src["path"], repo)
            )
    return out


def is_github(url: str) -> bool:
    """True when `url` is an https or ssh URL on github.com."""
    return bool(GITHUB_URL.match(url.strip()))


def repo_id(url: str) -> str | None:
    """OWNER/REPO from an https, ssh or local-path remote, without `.git`."""
    url = url.strip().rstrip("/")
    if url.endswith(".git"):
        url = url[: -len(".git")]
    parts = [p for p in re.split(r"[/:]", url) if p]
    if len(parts) < 2:
        return None
    return "%s/%s" % (parts[-2], parts[-1])


def _exec(clone: Path, *args: str) -> subprocess.CompletedProcess:
    """Run `git -C clone ARGS`. Only a git that cannot run raises GitError.

    Git never waits on a prompt: stdin is closed and the terminal prompt is off, so a remote
    that wants credentials fails at once.
    """
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        return subprocess.run(
            ["git", "-C", str(clone)] + list(args),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=300,
            stdin=subprocess.DEVNULL,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise GitError(str(e))


def _fail(p: subprocess.CompletedProcess) -> GitError:
    msg = (p.stderr.strip() or p.stdout.strip()).splitlines()
    return GitError(msg[0] if msg else "git exited %d" % p.returncode)


def _run(clone: Path, *args: str) -> str:
    """Run `git -C clone ARGS` and return stdout as it is. A non-zero exit raises GitError."""
    p = _exec(clone, *args)
    if p.returncode != 0:
        raise _fail(p)
    return p.stdout


def git(clone: Path, *args: str) -> str:
    """Run `git -C clone ARGS` and return stripped stdout. A non-zero exit raises GitError."""
    return _run(clone, *args).strip()


def object_id(clone: Path, rev: str, path: str) -> str | None:
    """The object ID of `path` at commit `rev`, or None when `rev` holds no such path.

    The root folder is the empty path. Only a missing path gives None. Any other git failure,
    such as an unreadable tree, raises GitError, so the caller never reads it as a missing path.
    `rev-parse` cannot tell the two apart: with `--quiet` it exits 1 for both.
    """
    path = path.rstrip("/")
    if not path:
        return git(clone, "rev-parse", "%s^{tree}" % rev)
    for rec in _run(clone, "ls-tree", "-z", "--full-tree", rev, "--", path).split("\0"):
        head, sep, name = rec.partition("\t")
        if sep and name == path:
            return head.split(" ")[2]
    return None


def _head(clone: Path) -> str:
    try:
        return git(clone, "rev-parse", "HEAD")
    except GitError:
        return ""


def pull(clone: Path) -> dict:
    """Fast-forward one clone. Every check before the fetch is read-only.

    Returns {"repo", "github", "before", "after", "skipped", "pulled"}. `github` is True when
    the origin URL is on github.com. `skipped` is None when the clone was read and, if upstream
    had news, fast-forwarded.
    """
    result = {
        "repo": None,
        "github": False,
        "before": "",
        "after": "",
        "skipped": None,
        "pulled": False,
    }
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
    try:
        # The URL as written in the config: a local `insteadOf` rule does not change it.
        result["github"] = is_github(git(clone, "config", "--get", "remote.origin.url"))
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
    try:
        dirty = git(clone, "status", "--porcelain")
    except GitError as e:
        return skip("cannot read status — %s" % e)
    if dirty:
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
        try:
            git(clone, "merge-base", "--is-ancestor", "@{u}", "HEAD")
        except GitError:
            return skip("diverged from upstream")
        return skip("ahead of upstream")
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


NO_DESCRIPTION = "(no description)"
DESCRIPTION_MAX = 160
PLUGIN_MANIFESTS = (
    ".claude-plugin/plugin.json",
    ".cursor-plugin/plugin.json",
    "plugin.json",
)
BLOCK_SCALAR = re.compile(r"^[>|][+-]?\d*$")
KEY_LINE = re.compile(r"^([A-Za-z0-9_-]+):(?:\s+(.*))?$")


def _frontmatter(text: str) -> dict:
    """Top-level `key: value` pairs of a leading `---` block, each folded to one line.

    Block scalars (`>-`, `|`) and indented continuation lines join with single spaces. This
    is not a YAML parser: it reads the shapes a skill frontmatter uses and nothing else.
    """
    lines = text.lstrip("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    out = {}
    i = 1
    while i < len(lines) and lines[i].strip() != "---":
        m = KEY_LINE.match(lines[i].rstrip())
        i += 1
        if not m:
            continue
        value = (m.group(2) or "").strip()
        parts = []
        while i < len(lines) and (not lines[i].strip() or lines[i][0] in " \t"):
            parts.append(lines[i].strip())
            i += 1
        if BLOCK_SCALAR.match(value):
            value = ""
        elif len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[m.group(1)] = " ".join([value] + [x for x in parts if x]).strip()
    return out


def describe(text: str) -> str:
    """The frontmatter `description` as one line, cut to 160 characters with an ellipsis."""
    value = " ".join(_frontmatter(text).get("description", "").split())
    if not value:
        return NO_DESCRIPTION
    if len(value) > DESCRIPTION_MAX:
        value = value[: DESCRIPTION_MAX - 1].rstrip() + "\u2026"
    return value


def _join(folder: str, name: str) -> str:
    return "%s/%s" % (folder, name) if folder else name


def scan_tree(clone: Path, scope: str, rev: str) -> tuple:
    """Read the tree of `rev` under `scope` once.

    Returns (folders, plugin_roots). `folders` maps a folder path to {entry name: (type, sha)}
    and holds only the entries `ls-tree` lists for `scope`. `plugin_roots` is the sorted list
    of folders in the scope that hold a plugin manifest.
    """
    base = scope.strip("/")
    args = ["ls-tree", "-r", "-t", "-z", "--full-tree", rev]
    if base:
        args += ["--", base]
    folders: dict = {}
    plugin_roots = set()
    for rec in _run(clone, *args).split("\0"):
        head, sep, path = rec.partition("\t")
        if not sep:
            continue
        _mode, kind, sha = head.split(" ")
        folder, _, name = path.rpartition("/")
        folders.setdefault(folder, {})[name] = (kind, sha)
        if kind != "blob":
            continue
        for manifest in PLUGIN_MANIFESTS:
            if path == manifest or path.endswith("/" + manifest):
                plugin_roots.add(path[: len(path) - len(manifest)].rstrip("/"))
                break
    return folders, sorted(plugin_roots)


def _entry(folders: dict, path: str) -> tuple:
    folder, _, name = path.rpartition("/")
    return folders[folder][name]


def _file_items(folders: dict, root: str) -> list:
    """(kind, path, name) of the `*.md` files directly in `root/agents` and `root/commands`."""
    out = []
    for kind, folder in (("agent", "agents"), ("command", "commands")):
        for entry, (etype, _sha) in folders.get(_join(root, folder), {}).items():
            if etype == "blob" and entry.endswith(".md") and len(entry) > 3:
                out.append((kind, _join(_join(root, folder), entry), entry[:-3]))
    return out


def discover(
    clone: Path, scope: str, rev: str, repo: str, scanned: tuple | None = None
) -> list:
    """The items of `clone` at commit `rev` inside `scope`, sorted by id.

    A skill is a folder with a `SKILL.md` directly in it. An agent or a command is a `*.md`
    file directly in `agents/` or `commands/` at the scope root or at a plugin root. Each item
    is {"id", "repo", "path", "kind", "name", "tree", "description"}. `tree` is the git SHA of
    the skill folder, or of the file for an agent or a command. An item whose path has a folder
    named `test`, `tests`, `fixtures` or `testdata` is left out.

    `scanned` is the `scan_tree` result for the same clone, scope and rev. Pass it to read the
    tree once for several calls.
    """
    if scanned is None:
        scanned = scan_tree(clone, scope, rev)
    folders, plugin_roots = scanned
    roots = sorted(set(plugin_roots) | {scope.strip("/")})
    items = []

    def add(kind: str, path: str, default_name: str, tree: str, blob: str) -> None:
        if in_skipped_folder(kind, path):
            return
        text = _run(clone, "cat-file", "blob", blob)
        name = " ".join(_frontmatter(text).get("name", "").split()) or default_name
        items.append(
            {
                "id": _join(repo, path),
                "repo": repo,
                "path": path,
                "kind": kind,
                "name": name,
                "tree": tree,
                "description": describe(text),
            }
        )

    for folder, entries in folders.items():
        if entries.get("SKILL.md", ("", ""))[0] != "blob":
            continue
        tree = (
            _entry(folders, folder)[1]
            if folder
            else git(clone, "rev-parse", rev + "^{tree}")
        )
        default = folder.rpartition("/")[2] or repo.rpartition("/")[2]
        add("skill", folder, default, tree, entries["SKILL.md"][1])
    for root in roots:
        for kind, path, stem in _file_items(folders, root):
            sha = _entry(folders, path)[1]
            add(kind, path, stem, sha, sha)
    return sorted(items, key=lambda i: i["id"])


def other_changes(
    clone: Path, scope: str, old: str, new: str, item_paths: list
) -> list:
    """Paths in `scope` that changed between `old` and `new` and sit in no item.

    `item_paths` are the item paths from `discover`. A path sits in an item when it is that
    path or lies under it. Hooks and scripts land here.
    """
    base = scope.strip("/")
    args = ["diff", "--no-renames", "--name-only", "-z", old, new]
    if base:
        args += ["--", ":(literal)%s" % base]
    changed = [p for p in _run(clone, *args).split("\0") if p]
    return sorted(
        p
        for p in changed
        if not any(not ip or p == ip or p.startswith(ip + "/") for ip in item_paths)
    )


def plugin_extras(
    clone: Path, scope: str, rev: str, scanned: tuple | None = None
) -> list:
    """Per plugin root, what the `skills` CLI does not install: {"root", "drops": [path]}.

    Drops are the files under `hooks/`, `hooks.json`, `.mcp.json`, `.lsp.json`, and the agent
    and command files. A plugin root with no drops is left out. `scanned` is as for `discover`.
    """
    if scanned is None:
        scanned = scan_tree(clone, scope, rev)
    folders, plugin_roots = scanned
    out = []
    for root in plugin_roots:
        drops = [path for _kind, path, _stem in _file_items(folders, root)]
        for name in ("hooks.json", ".mcp.json", ".lsp.json"):
            if folders.get(root, {}).get(name, ("",))[0] == "blob":
                drops.append(_join(root, name))
        hooks = _join(root, "hooks")
        for folder, entries in folders.items():
            if folder == hooks or folder.startswith(hooks + "/"):
                drops += [
                    _join(folder, n) for n, (k, _s) in entries.items() if k == "blob"
                ]
        if drops:
            out.append({"root": root, "drops": sorted(drops)})
    return out
