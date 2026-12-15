"""Accepted findings: a finding that stays, recorded with a reason. Entries are never removed.

An entry matches by skill and identity, and covers the count of that identity at the time it was
accepted: three accepted findings cover three, and a fourth later is new.
"""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

NAME = "accepted.json"


def load(root: Path) -> list[dict]:
    path = Path(root) / NAME
    if not path.is_file():
        return []
    return list(json.loads(path.read_text(encoding="utf-8")).get("entries") or [])


def add(
    root: Path, skill: str, identity: str, count: int, reason: str, today: date
) -> None:
    if not reason or not reason.strip():
        raise ValueError("an accepted finding needs a reason")
    if count < 1:
        raise ValueError("count must be at least 1")
    entries = load(root)
    entries.append(
        {
            "skill": skill,
            "identity": identity,
            "count": count,
            "reason": reason.strip(),
            "date": today.isoformat(),
        }
    )
    path = Path(root) / NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(NAME + ".tmp")
    tmp.write_text(json.dumps({"entries": entries}, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)
