"""Upstream decisions — the local baseline of what was decided on each discovered item.

`seen.json` sits in the audit folder, next to `sources.json`, and is never committed. It holds
one decision per item ID (`OWNER/REPO/PATH`) and the last release read from each source. The
baseline starts from a seed file: a `## Seed` table of rows, then the adapted ledger, then the
installed skills, and `watch` for the rest. A hand-edited file that fails the checks in `load`
is a named error; the run writes nothing. No LLM runs.
"""

from __future__ import annotations

import fnmatch
import json
import re
from datetime import date
from pathlib import Path

import upstream

DECISIONS = ("adapt", "input", "install", "watch", "skip")
SCHEMA = 1
_SEPARATOR = re.compile(r"^:?-+:?$")
_HEADING = re.compile(r"^##\s+Seed\s*$")


def _path(root: Path) -> Path:
    return upstream.folder(root) / "seen.json"


def _check(label: str, decision: object, handoff: object, where: str) -> None:
    if decision not in DECISIONS:
        raise ValueError(
            "%s: %s has decision %r, allowed: %s"
            % (where, label, decision, ", ".join(DECISIONS))
        )
    if decision == "input" and not handoff:
        raise ValueError("%s: %s has decision input and no handoff" % (where, label))


def load(root: Path) -> dict:
    path = _path(root)
    if not path.exists():
        return {"schema": SCHEMA, "sources": {}, "items": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        raise ValueError("%s: cannot read (%s)" % (path, e))
    if not isinstance(data, dict):
        raise ValueError("%s: not a JSON object" % path)
    sources = data.setdefault("sources", {})
    items = data.setdefault("items", {})
    data.setdefault("schema", SCHEMA)
    if not isinstance(sources, dict) or not isinstance(items, dict):
        raise ValueError("%s: sources and items must be objects" % path)
    for item_id, e in items.items():
        if not isinstance(e, dict):
            raise ValueError("%s: %s is not an object" % (path, item_id))
        _check(item_id, e.get("decision"), e.get("handoff"), str(path))
        if e["decision"] == "install" and e.get("kind") != "skill":
            raise ValueError(
                "%s: %s has decision install on a %s, only a skill installs"
                % (path, item_id, e.get("kind"))
            )
    return data


def save(root: Path, data: dict) -> None:
    upstream.write_atomic(_path(root), json.dumps(data, indent=1, sort_keys=True))


def _entry(
    item: dict, decision: str, reason: str, handoff: str | None, today: date
) -> dict:
    if "release" not in item:
        raise ValueError("%s: item has no release" % item.get("id"))
    e = {
        "repo": item["repo"],
        "path": item["path"],
        "kind": item["kind"],
        "tree": item["tree"],
        "release": item["release"],
        "decision": decision,
        "reason": reason,
        "date": today.isoformat(),
    }
    if decision == "input":
        e["handoff"] = handoff
    return e


def decide(
    data: dict,
    item: dict,
    decision: str,
    reason: str,
    handoff: str | None,
    today: date,
) -> None:
    where = item["id"]
    if decision not in DECISIONS:
        raise ValueError(
            "%s: decision %r, allowed: %s" % (where, decision, ", ".join(DECISIONS))
        )
    if not reason or not reason.strip():
        raise ValueError("%s: a decision needs a reason" % where)
    if decision == "input" and not handoff:
        raise ValueError("%s: input needs a handoff id" % where)
    if decision == "install" and item["kind"] != "skill":
        raise ValueError(
            "%s: install applies to a skill, not to a %s" % (where, item["kind"])
        )
    data["items"][item["id"]] = _entry(item, decision, reason.strip(), handoff, today)


def parse_seed(text: str) -> list[dict]:
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if _HEADING.match(ln)), None)
    if start is None:
        raise ValueError("no '## Seed' heading")
    rows = []
    for line in lines[start + 1 :]:
        if line.startswith("#"):
            break
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if all(_SEPARATOR.match(c) for c in cells if c) and any(cells):
            continue
        if cells[0].lower() == "item":
            continue
        pattern = cells[0].strip("`").strip()
        if len(cells) < 3 or not pattern:
            raise ValueError(
                "seed row needs Item, Decision and Reason: %s" % line.strip()
            )
        decision = cells[1].strip().lower()
        if not cells[2]:
            raise ValueError("seed row %s has an empty Reason" % pattern)
        handoff = (cells[3] if len(cells) > 3 else "").strip("`").strip() or None
        _check("seed row %s" % pattern, decision, handoff, "seed")
        rows.append(
            {
                "pattern": pattern,
                "decision": decision,
                "reason": cells[2],
                "handoff": handoff,
            }
        )
    return rows


def seed(
    data: dict,
    rows: list[dict],
    items: list[dict],
    ledger_ids: set[str],
    installed_ids: set[str],
    today: date,
) -> dict:
    counts: dict = {}
    for it in items:
        row = next(
            (r for r in rows if fnmatch.fnmatchcase(it["id"], r["pattern"])), None
        )
        if row:
            decision, reason, handoff = row["decision"], row["reason"], row["handoff"]
            if decision == "install" and it["kind"] != "skill":
                raise ValueError(
                    "seed row %s says install for %s, a %s; only a skill installs"
                    % (row["pattern"], it["id"], it["kind"])
                )
        elif it["id"] in ledger_ids:
            decision, reason, handoff = "adapt", "in the adapted ledger", None
        elif it["id"] in installed_ids and it["kind"] == "skill":
            decision, reason, handoff = "install", "installed", None
        else:
            decision, reason, handoff = "watch", "baseline %s" % today.isoformat(), None
        data["items"][it["id"]] = _entry(it, decision, reason, handoff, today)
        counts[decision] = counts.get(decision, 0) + 1
    return counts
