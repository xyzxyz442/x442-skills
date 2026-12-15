"""The audit folder: snapshot folders, snapshot.json, and the import of the step-1 folder.

A snapshot is a folder under the audit root that holds a `snapshot.json`. Other folders there
(a measurement folder, for example) are not snapshots and are ignored.
"""

from __future__ import annotations

import json
import os
import platform
from datetime import date, datetime, timezone
from pathlib import Path

import fingerprint
import inventory
import security

SCHEMA = 1
NAME = "snapshot.json"


def new_snapshot_dir(root: Path, today: date) -> Path:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    base = today.isoformat()
    n = 1
    while True:
        folder = root / (base if n == 1 else "%s-%d" % (base, n))
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            n += 1


def read(folder: Path) -> dict:
    return json.loads((Path(folder) / NAME).read_text(encoding="utf-8"))


def write(folder: Path, snap: dict) -> None:
    path = Path(folder) / NAME
    tmp = path.with_name(NAME + ".tmp")
    tmp.write_text(json.dumps(snap, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def list_snapshots(root: Path) -> list[Path]:
    found = []
    for child in Path(root).iterdir() if Path(root).is_dir() else []:
        if (child / NAME).is_file():
            try:
                created = read(child).get("created") or ""
            except ValueError:
                continue
            found.append((created, child.name, child))
    return [c for _created, _name, c in sorted(found)]


def import_step1(folder: Path) -> dict:
    folder = Path(folder)
    inv = json.loads((folder / "inventory.json").read_text(encoding="utf-8"))
    reports = {p.stem: p for p in sorted((folder / "skillspector").glob("*/*.json"))}

    rows, scans, version = [], {}, None
    for r in inv.get("skills") or []:
        skill_dir = os.path.dirname(r.get("file") or "")
        row = {
            k: r.get(k)
            for k in (
                "source",
                "skill",
                "override",
                "disable_model_invocation",
                "paths",
                "context",
                "listed",
                "description_chars",
                "listing_chars",
                "body_chars",
            )
        }
        row.update(
            folder=os.path.basename(skill_dir),
            real_path=skill_dir,
            hash=None,
            plugin=None,
        )
        rows.append(row)

        scan = {
            "state": "failed",
            "verdict": None,
            "score": None,
            "folder_bytes": None,
            "findings": {},
            "report": None,
        }
        path = reports.get(security.safe_name(row["skill"]))
        if path is not None:
            scan["report"] = path.relative_to(folder).as_posix()
            try:
                rep = json.loads(path.read_text(encoding="utf-8"))
                risk = rep["risk_assessment"]
                verdict, score = risk.get("recommendation"), risk.get("score")
                if not isinstance(verdict, (str, type(None))):
                    raise TypeError("verdict is not text")
                found = fingerprint.findings(rep)
                scan.update(
                    state="scanned", verdict=verdict, score=score, findings=found
                )
                version = version or (rep.get("metadata") or {}).get(
                    "skillspector_version"
                )
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass  # a report of an unexpected shape leaves the skill not scanned
        scans[row["skill"]] = scan

    notes_path = folder / "skill-doctor.md"
    created = datetime.fromtimestamp(
        (folder / "inventory.json").stat().st_mtime, timezone.utc
    )
    snap = {
        "schema": SCHEMA,
        "created": created.isoformat(),
        "origin": "import",
        "project": inv.get("project"),
        "tools": {"skillspector": version, "python": platform.python_version()},
        "inventory": {
            "status": "ok",
            "skills": rows,
            "plugins": None,
            "mcp": None,
            "copilot": inv.get("copilot_sources"),
            "install_hash": None,
        },
        "cost": inventory.cost_part(rows),
        "use": {
            "context": {"status": "not provided"},
            "skill_doctor": {"status": "not provided"},
            "notes": (
                notes_path.read_text(encoding="utf-8") if notes_path.is_file() else None
            ),
        },
        "security": {"status": "ok", "skills": scans},
        "quality": {"status": "not available", "tried": [], "skills": {}},
    }
    write(folder, snap)
    return snap
