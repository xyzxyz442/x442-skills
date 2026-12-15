"""Finding identity and content hashes for the suite audit.

A finding's identity is `rule|file|key`, where the key is SkillSpector's `match_fingerprint`, else
a hash of the collapsed `code_snippet`, else `line:N`. A folder hash covers every file's relative
path and bytes in sorted order; symlinks add their target text and are not followed. Compiled
Python in `__pycache__` is hashed too, because Python runs it.
"""

from __future__ import annotations

import hashlib
import os
from collections import Counter
from pathlib import Path

SKIP = {".git", ".DS_Store"}


def identity(issue: dict) -> str:
    rule = issue.get("id") or issue.get("rule_id") or "?"
    loc = issue.get("location") if isinstance(issue.get("location"), dict) else {}
    file = loc.get("file") or issue.get("file") or ""
    key = issue.get("match_fingerprint")
    if not key:
        snippet = " ".join((issue.get("code_snippet") or "").split())
        if snippet:
            key = hashlib.sha256(snippet.encode("utf-8")).hexdigest()[:12]
        else:
            key = "line:%s" % loc.get("start_line")
    return "%s|%s|%s" % (rule, file, key)


def findings(report: dict) -> dict[str, int]:
    return dict(Counter(identity(i) for i in report.get("issues") or []))


def folder_hash(path: Path) -> str:
    h = hashlib.sha256()
    entries = []
    unreadable: set[Path] = (
        set()
    )  # a folder os.walk cannot list still counts in the hash

    def note(err: OSError) -> None:
        unreadable.add(Path(err.filename))

    for dirpath, dirnames, filenames in os.walk(path, followlinks=False, onerror=note):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP)
        for d in dirnames:  # a symlinked folder is recorded, never entered
            full = Path(dirpath) / d
            if full.is_symlink():
                entries.append(full)
        dirnames[:] = [d for d in dirnames if not (Path(dirpath) / d).is_symlink()]
        entries.extend(Path(dirpath) / f for f in filenames if f not in SKIP)
    entries.extend(unreadable)
    for full in sorted(entries, key=lambda p: p.relative_to(path).as_posix()):
        rel = full.relative_to(path).as_posix()
        h.update(rel.encode("utf-8") + b"\0")
        if full in unreadable:
            h.update(b"<unreadable folder>")
        elif full.is_symlink():
            h.update(os.readlink(full).encode("utf-8"))
        else:
            try:
                h.update(full.read_bytes())
            except OSError:
                h.update(b"<unreadable>")
        h.update(b"\n")
    return h.hexdigest()


def install_hash(rows: list[dict], plugins: list[dict]) -> str:
    lines = ["%s|%s" % (r.get("skill"), r.get("hash")) for r in rows]
    lines += [
        "%s|%s|%s|%s"
        % (p.get("key"), p.get("version"), p.get("git_commit"), p.get("enabled"))
        for p in plugins
    ]
    return hashlib.sha256("\n".join(sorted(lines)).encode("utf-8")).hexdigest()
