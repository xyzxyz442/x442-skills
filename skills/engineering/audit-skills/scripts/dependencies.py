"""Upstream dependencies — tools that x442 relies on without copying their text.

The ledger lists them under `dependencies`. Each one records the strengths that x442 relies on and
the limits that it works around, with the upstream paths behind each. `check` compares those paths
at the recorded commit with the latest release. A changed strength may no longer hold. A changed
limit may be gone, and then the workaround can go too. It reads local clones only. No LLM runs.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sources  # noqa: E402
import upstream  # noqa: E402

KEYS = ("id", "repo", "release", "commit", "licence", "checked")
ROWS = {"relies_on": ("what",), "works_around": ("limit", "ours", "drop_when")}


def load(ledger: Path) -> list[dict]:
    """The dependencies of the ledger. A ledger without the key has none."""
    data = json.loads(ledger.read_text(encoding="utf-8"))
    deps = data.get("dependencies", [])
    if not isinstance(deps, list):
        raise ValueError("%s: dependencies is not a list" % ledger)
    ids = {e.get("id") for e in data.get("entries", [])}
    for d in deps:
        where = "%s: dependency %s" % (ledger, d.get("id"))
        missing = [k for k in (*KEYS, *ROWS) if k not in d]
        if missing:
            raise ValueError("%s lacks %s" % (where, ", ".join(missing)))
        if d["id"] in ids:
            raise ValueError("%s: duplicate id %s" % (ledger, d["id"]))
        ids.add(d["id"])
        if not re.fullmatch(r"[0-9a-f]{40}", d["commit"]):
            raise ValueError("%s: commit is not a full SHA" % where)
        for key, fields in ROWS.items():
            for row in d[key]:
                bad = [k for k in (*fields, "paths") if not row.get(k)]
                if bad:
                    raise ValueError(
                        "%s: a %s row lacks %s" % (where, key, ", ".join(bad))
                    )
    return deps


def _changed(clone: Path, old: str, new: str, rows: list[dict]) -> list[dict]:
    """Each row with a changed path. A path that `old` does not hold is an error in the record."""
    out = []
    for row in rows:
        moved = []
        for path in row["paths"]:
            before = sources.object_id(clone, old, path)
            if before is None:
                raise ValueError("%s is not at the recorded commit" % path)
            if sources.object_id(clone, new, path) != before:
                moved.append(path)
        if moved:
            out.append(dict(row, changed=moved))
    return out


def check(deps: list[dict], clones: dict) -> list[dict]:
    """Compare each dependency with the release of its clone. `clones` is keyed by repo."""
    out = []
    for d in deps:
        got = {
            "id": d["id"],
            "repo": d["repo"],
            "state": "unreachable",
            "reason": None,
            "recorded": {"release": d["release"], "commit": d["commit"]},
            "release": None,
            "holds": [],
            "maybe": [],
        }
        out.append(got)
        clone = clones.get(d["repo"].lower())
        if clone is None:
            got["reason"] = "no local clone"
            continue
        got["release"] = clone["release"]
        if not upstream._has_commit(clone["path"], d["commit"]):
            got["reason"] = "commit not in the clone"
            continue
        span = (clone["path"], d["commit"], clone["release"]["sha"])
        try:
            got["holds"] = _changed(*span, d["relies_on"])
            got["maybe"] = _changed(*span, d["works_around"])
        except (ValueError, sources.GitError) as e:
            got["reason"] = str(e)
            continue
        got["state"] = "changed" if got["holds"] or got["maybe"] else "current"
    return out


def accept(ledger: Path, id: str, release: dict, today: date) -> None:
    """Move the record of one dependency to a release that the owner has reviewed."""
    data = json.loads(ledger.read_text(encoding="utf-8"))
    hits = [d for d in data.get("dependencies", []) if d.get("id") == id]
    if not hits:
        raise ValueError("%s has no dependency %s" % (ledger, id))
    hits[0]["release"] = release["name"] or release["sha"][:7]
    hits[0]["commit"] = release["sha"]
    hits[0]["checked"] = today.isoformat()
    upstream.write_atomic(ledger, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def render(checked: list[dict]) -> list[str]:
    """The report lines, one block for each dependency."""
    text = upstream._text
    lines = []
    for c in checked:
        now = c["release"] and (c["release"]["name"] or c["release"]["sha"][:7])
        state = c["state"] + (": %s" % text(c["reason"]) if c["reason"] else "")
        lines.append(
            "- **%s** `%s` — %s. Recorded %s, latest %s."
            % (
                text(c["id"]),
                text(c["repo"]),
                state,
                text(c["recorded"]["release"]),
                text(now or "unknown"),
            )
        )
        if c["holds"]:
            lines += ["", "  Check that this still holds:", ""]
        for row in c["holds"]:
            lines.append("  - %s (%s)" % (text(row["what"]), _paths(row)))
        if c["maybe"]:
            lines += ["", "  Maybe no longer needed:", ""]
        for row in c["maybe"]:
            lines.append(
                "  - %s (%s). Our answer: %s. Drop it when: %s."
                % (
                    text(row["limit"]),
                    _paths(row),
                    text(row["ours"]),
                    text(row["drop_when"]),
                )
            )
        if c["state"] == "changed":
            lines += ["", "  After the review: `upstream accept %s`" % text(c["id"])]
        lines.append("")
    return lines


def _paths(row: dict) -> str:
    return ", ".join("`%s`" % upstream._text(p) for p in row["changed"])


def summary(checked: list[dict]) -> list[str]:
    """One line for each dependency that needs a look."""
    out = []
    for c in checked:
        if c["state"] == "changed":
            counts = "%d to check, %d maybe no longer needed" % (
                len(c["holds"]),
                len(c["maybe"]),
            )
            out.append("  dependency  %s (%s)" % (upstream._text(c["id"]), counts))
        elif c["state"] == "unreachable":
            out.append(
                "  dependency  %s not checked: %s"
                % (upstream._text(c["id"]), upstream._text(c["reason"]))
            )
    return out
