"""Gate: scan a third-party source before it is installed.

The source (a git URL, a local folder or a zip) is copied into the audit folder and kept there as
evidence of what was scanned. Every folder holding a SKILL.md is scanned, and the copy's root is
scanned once as a whole, which covers a plugin's hooks, scripts and MCP configs. Nothing from the
source is ever run. The verdict is the worst of all scans; an incomplete scan exits 2, so it never
reads as SAFE. Accepted findings do not apply: a gate is the first look.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import stat
import subprocess
import zipfile
from datetime import date
from pathlib import Path

import security

ORDER = {"SAFE": 0, "CAUTION": 1, "DO_NOT_INSTALL": 2}
CLONE_TIMEOUT = 300  # seconds
ZIP_LIMIT = 512 * 1024 * 1024  # bytes, uncompressed
URL = re.compile(r"^(https?|git|ssh|file)://|^[\w.-]+@[\w.-]+:")


class GateError(Exception):
    pass


def _name(source: str) -> str:
    base = source.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    for suffix in (".git", ".zip"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
    return re.sub(r"[^\w.-]", "_", base) or "source"


def _new_dir(root: Path, name: str, today: date) -> Path:
    base = Path(root) / "gate"
    base.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        folder = base / (
            "%s-%s" % (name, today.isoformat()) + ("" if n == 1 else "-%d" % n)
        )
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            n += 1


def _links_out(copy: Path) -> list[str]:
    """Symlinks in the copy whose target is absolute or resolves outside the copy."""
    top = copy.resolve()
    out = []
    for dirpath, dirnames, filenames in os.walk(copy, followlinks=False):
        for n in dirnames + filenames:
            p = Path(dirpath) / n
            if not p.is_symlink():
                continue
            target = os.readlink(p)
            r = (p.parent / target).resolve()
            if os.path.isabs(target) or (r != top and top not in r.parents):
                out.append("%s -> %s" % (p.relative_to(copy).as_posix(), target))
    return out


def _fetch(source: str, dest: Path) -> list[str]:
    """Copy the source into dest; return zip members that unzip would make into symlinks."""
    if URL.match(source):
        # A new session has no terminal, so neither git nor ssh can prompt, and the person's own
        # ssh settings still apply. A timeout kills the whole group, helpers included.
        proc = subprocess.Popen(
            [
                "git",
                "clone",
                "--depth",
                "1",
                "--quiet",
                "--no-recurse-submodules",
                "--",
                source,
                str(dest),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=dict(os.environ, GIT_TERMINAL_PROMPT="0"),
            start_new_session=True,
        )
        try:
            _out, err = proc.communicate(timeout=CLONE_TIMEOUT)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
            raise GateError("git clone timed out after %d s" % CLONE_TIMEOUT)
        if proc.returncode != 0:
            raise GateError("git clone failed: %s" % err.strip())
    elif source.endswith(".zip") and Path(source).is_file():
        dest.mkdir()
        with zipfile.ZipFile(source) as z:
            size = sum(i.file_size for i in z.infolist())
            if size > ZIP_LIMIT:
                raise GateError(
                    "zip is larger than %d bytes uncompressed (%d)" % (ZIP_LIMIT, size)
                )
            top = dest.resolve()
            for member in z.namelist():
                target = (dest / member).resolve()
                if target != top and top not in target.parents:
                    raise GateError("zip member escapes the target folder: %s" % member)
            links = [
                "%s (a symlink in the zip)" % i.filename
                for i in z.infolist()
                if stat.S_ISLNK(i.external_attr >> 16)
            ]
            z.extractall(dest)
            return links
    elif Path(source).is_dir():
        shutil.copytree(source, dest, symlinks=True)
    else:
        raise GateError("not a git URL, a folder or a zip: %s" % source)
    return []


def gate(source: str, root: Path, timeout: int, today: date) -> tuple[int, str]:
    if security.skillspector_version() is None:
        return 2, security.INSTALL_HINT
    folder = _new_dir(root, _name(source), today)
    copy = folder / "source"
    try:
        links = _fetch(source, copy) + _links_out(copy)
    except (GateError, OSError, zipfile.BadZipFile) as e:
        return 2, "Gate stopped: %s" % e

    targets = sorted(
        {p.parent for p in copy.rglob("SKILL.md") if ".git" not in p.parts}
    )
    scans = {}
    for i, target in enumerate([copy] + [t for t in targets if t != copy]):
        label = (
            "(whole source)" if target == copy else target.relative_to(copy).as_posix()
        )
        scans[label] = security.scan_dir(
            target, folder / "reports" / ("%03d.json" % i), timeout
        )

    incomplete = [
        k
        for k, s in scans.items()
        if s["state"] != "scanned" or s["verdict"] not in ORDER
    ]
    worst = max(
        (s["verdict"] for s in scans.values() if s["verdict"] in ORDER),
        key=ORDER.get,
        default=None,
    )
    if links and worst == "SAFE":
        worst = "CAUTION"
    verdict = "INCOMPLETE" if incomplete else worst
    lines = ["Verdict: %s" % verdict]
    if links:
        lines.append("Links that leave the source (an install could read outside it):")
        lines += ["  " + link for link in sorted(links)]
    for label, s in scans.items():
        state = s["verdict"] if s["state"] == "scanned" else s["state"]
        lines.append(
            "  %s: %s (%d findings)" % (label, state, sum(s["findings"].values()))
        )
        for ident, n in sorted(s["findings"].items()):
            lines.append("    %s x%d" % (ident, n))
    lines.append("Copy and reports kept at: %s" % folder)
    (folder / "verdict.json").write_text(
        json.dumps(
            {
                "source": source,
                "verdict": verdict,
                "links_out": sorted(links),
                "scans": scans,
            },
            indent=1,
        )
        + "\n"
    )
    if incomplete:
        return 2, "\n".join(lines)
    return (0 if verdict == "SAFE" else 1), "\n".join(lines)
