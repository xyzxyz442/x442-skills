"""Security part of a suite-audit snapshot: SkillSpector static, once per skill folder.

Only the static stage runs (`--no-llm`). It sends dependency names and versions to OSV.dev and
nothing else. A report is reused from the previous snapshot when the folder hash, the scanner
version and a finished scan all match and the previous snapshot is recent enough; the age limit
exists because a new advisory can flag a folder that did not change.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import fingerprint

INSTALL_HINT = (
    "SkillSpector is not on PATH. Install it with: "
    "uv tool install git+https://github.com/NVIDIA/skillspector.git"
)
FINISHED = ("scanned", "reused")


def safe_name(skill: str) -> str:
    """The step-1 report file stem; only the import uses it to find those reports."""
    return skill.replace(":", "__").replace(" ", "_")


def report_name(skill: str) -> str:
    """A report file name that cannot leave its folder or collide; the name is untrusted."""
    readable = re.sub(r"[^A-Za-z0-9._-]", "_", skill.replace(":", "__"))[:80]
    digest = hashlib.sha256(skill.encode("utf-8")).hexdigest()[:8]
    return "%s-%s.json" % (readable, digest)


def skillspector_version() -> str | None:
    exe = shutil.which("skillspector")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "--version"], capture_output=True, text=True, timeout=60
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"v?(\d[\w.\-+]*)", out)
    return m.group(1) if m else out.strip() or None


def folder_bytes(folder: Path) -> int:
    total = 0
    for dirpath, _dirs, files in os.walk(folder, followlinks=False):
        for f in files:
            try:
                total += os.lstat(os.path.join(dirpath, f)).st_size
            except OSError:
                pass
    return total


def scan_dir(folder: Path, out: Path, timeout: int) -> dict:
    """Scan one folder. A non-zero exit with a readable report is a verdict, not a crash."""
    scan = {
        "state": "failed",
        "verdict": None,
        "score": None,
        "folder_bytes": folder_bytes(folder),
        "findings": {},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "skillspector",
        "scan",
        str(folder),
        "--no-llm",
        "--format",
        "json",
        "--output",
        str(out),
    ]
    try:
        subprocess.run(cmd, capture_output=True, timeout=timeout or None)
    except subprocess.TimeoutExpired:
        scan["state"] = "timed out"
        return scan
    except OSError:
        return scan
    try:
        report = json.loads(out.read_text(encoding="utf-8"))
        risk = report["risk_assessment"]
        verdict, score = risk.get("recommendation"), risk.get("score")
        if not isinstance(verdict, (str, type(None))):
            raise TypeError("verdict is not text")
        found = fingerprint.findings(report)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return scan  # a report of an unexpected shape is a failed scan, never a crash
    scan.update(
        state="scanned",
        scanned_at=datetime.now(timezone.utc).isoformat(),
        verdict=verdict,
        score=score,
        findings=found,
    )
    return scan


def _parse_time(text: str | None) -> datetime | None:
    try:
        t = datetime.fromisoformat((text or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _reusable(
    row: dict,
    previous: dict | None,
    previous_dir: Path | None,
    version: str,
    reuse_days: int,
):
    if not previous or previous_dir is None or not row.get("hash"):
        return None
    if (previous.get("tools") or {}).get("skillspector") != version:
        return None
    prev_rows = {
        r.get("skill"): r for r in (previous.get("inventory") or {}).get("skills") or []
    }
    prev_row = prev_rows.get(row["skill"])
    if not prev_row or prev_row.get("hash") != row["hash"]:
        return None
    prev_scan = ((previous.get("security") or {}).get("skills") or {}).get(row["skill"])
    if (
        not prev_scan
        or prev_scan.get("state") not in FINISHED
        or not prev_scan.get("report")
    ):
        return None
    # A reused scan keeps its first scan time, so the age limit holds across a chain of reuses.
    scanned = _parse_time(prev_scan.get("scanned_at") or previous.get("created"))
    if scanned is None or datetime.now(timezone.utc) - scanned > timedelta(
        days=reuse_days
    ):
        return None
    src = Path(previous_dir) / prev_scan["report"]
    return (prev_scan, src) if src.is_file() else None


def security_part(
    rows: list[dict],
    dest: Path,
    previous: dict | None,
    previous_dir: Path | None,
    jobs: int,
    timeout: int,
    reuse_days: int,
    rescan: bool,
    progress: Callable[[str], None],
) -> dict:
    version = skillspector_version()
    if version is None:
        return {"status": "not available", "reason": INSTALL_HINT, "skills": {}}
    dest = Path(dest)

    def one(row: dict) -> tuple[str, dict]:
        rel = "skillspector/%s/%s" % (row["source"], report_name(row["skill"]))
        reuse = (
            None
            if rescan
            else _reusable(row, previous, previous_dir, version, reuse_days)
        )
        if reuse:
            prev_scan, src = reuse
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest / rel)
            scan = dict(prev_scan, state="reused", report=rel)
        else:
            scan = scan_dir(Path(row["real_path"]), dest / rel, timeout)
            scan["report"] = rel if (dest / rel).is_file() else None
        progress("%-9s %s" % (scan["state"], row["skill"]))
        return row["skill"], scan

    # Rows come in load order (user before project), so the first row of a name is the copy that
    # loads; a shadowed copy is never scanned and cannot replace the loaded copy's result.
    loaded = list({r["skill"]: r for r in reversed(rows)}.values())[::-1]
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        results = dict(pool.map(one, loaded))
    return {"status": "ok", "skills": results}
