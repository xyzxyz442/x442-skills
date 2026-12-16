"""Compare two suite-audit snapshots. The diff is the report.

A field that one side did not record (`null`, as in an import of the hand-made step-1 folder) is
reported as unknown, never as changed. A scan that timed out or failed is listed on its own line,
never as "no findings".
"""

from __future__ import annotations

from pathlib import Path

FINISHED = ("scanned", "reused")
INCOMPLETE = ("timed out", "failed")
SUMMARY_LINES = 40


def _rows(s: dict, skip_project: bool = False) -> dict:
    """Rows by skill name. Rows come in load order, so the first row of a name is the copy that
    loads; a shadowed copy never replaces it. skip_project drops project rows first."""
    rows = (s.get("inventory") or {}).get("skills") or []
    return {
        r["skill"]: r
        for r in reversed(rows)
        if not (skip_project and r.get("source") == "project")
    }


def _plugins(old: dict, new: dict):
    a = (old.get("inventory") or {}).get("plugins")
    b = (new.get("inventory") or {}).get("plugins")
    if a is None or b is None:
        return "unknown"
    a, b = {p["key"]: p for p in a}, {p["key"]: p for p in b}
    ver = lambda p: "%s@%s" % (p.get("version"), p.get("git_commit"))  # noqa: E731
    common = sorted(set(a) & set(b))
    return {
        "added": sorted(set(b) - set(a)),
        "removed": sorted(set(a) - set(b)),
        "enabled_changed": [
            {"key": k, "from": a[k].get("enabled"), "to": b[k].get("enabled")}
            for k in common
            if a[k].get("enabled") != b[k].get("enabled")
        ],
        "moved": [
            {"key": k, "from": ver(a[k]), "to": ver(b[k])}
            for k in common
            if ver(a[k]) != ver(b[k])
        ],
    }


def _security(old: dict, new: dict, accepted: list[dict]) -> dict:
    ns = new.get("security") or {}
    if ns.get("status") != "ok":
        return {
            "status": ns.get("status") or "not available",
            "new": [],
            "accepted": 0,
            "verdict_changed": [],
            "incomplete": [],
            "no_earlier": [],
        }
    if (old.get("security") or {}).get("status") != "ok":
        return {
            "status": "old snapshot has no security part",
            "new": [],
            "accepted": 0,
            "verdict_changed": [],
            "incomplete": [],
            "no_earlier": [],
        }
    olds = (old.get("security") or {}).get("skills") or {}
    acc: dict = {}
    for e in accepted:
        key = (e.get("skill"), e.get("identity"))
        acc[key] = max(acc.get(key, 0), int(e.get("count") or 0))
    out = {
        "status": "ok",
        "new": [],
        "accepted": 0,
        "verdict_changed": [],
        "incomplete": [],
        "no_earlier": [],
    }
    for skill in sorted(ns.get("skills") or {}):
        cur = ns["skills"][skill]
        if cur.get("state") in INCOMPLETE:
            out["incomplete"].append({"skill": skill, "state": cur["state"]})
            continue
        prev = olds.get(skill) or {}
        prev_done = prev.get("state") in FINISHED
        if prev and not prev_done:
            # The skill was there, but its old scan did not finish: there is nothing to compare
            # with, so its findings are not new since anything.
            out["no_earlier"].append(
                {
                    "skill": skill,
                    "was": prev.get("state"),
                    "findings": sum((cur.get("findings") or {}).values()),
                }
            )
            continue
        before = prev.get("findings") or {} if prev_done else {}
        for ident in sorted(cur.get("findings") or {}):
            count = cur["findings"][ident]
            covered = acc.get((skill, ident), 0)
            out["accepted"] += min(count, covered)
            extra = count - max(before.get(ident, 0), covered)
            if extra > 0:
                out["new"].append({"skill": skill, "identity": ident, "count": extra})
        if prev_done and prev.get("verdict") != cur.get("verdict"):
            out["verdict_changed"].append(
                {"skill": skill, "from": prev.get("verdict"), "to": cur.get("verdict")}
            )
    return out


def _use(old: dict, new: dict) -> dict:
    a = (old.get("use") or {}).get("skill_doctor") or {}
    b = (new.get("use") or {}).get("skill_doctor") or {}
    ctx = {
        k: ((s.get("use") or {}).get("context"))
        for k, s in (("old", old), ("new", new))
    }
    if a.get("status") != "ok" or b.get("status") != "ok":
        return {"status": "not available", "became_unused": [], "context": ctx}
    unused = sorted(
        k
        for k, v in b["skills"].items()
        if v.get("uses") == 0 and (a["skills"].get(k) or {}).get("uses", 0) > 0
    )
    return {"status": "ok", "became_unused": unused, "context": ctx}


def _quality(old: dict, new: dict) -> dict:
    a = (old.get("quality") or {}).get("skills") or {}
    b = (new.get("quality") or {}).get("skills") or {}
    out = {"rose": [], "fell": []}
    for k in sorted(set(a) & set(b)):
        x, y = a[k].get("count"), b[k].get("count")
        if x is None or y is None or x == y:
            continue
        out["rose" if y > x else "fell"].append({"skill": k, "from": x, "to": y})
    return out


def _cost(old: dict, new: dict) -> dict:
    a = (old.get("cost") or {}).get("totals") or {}
    b = (new.get("cost") or {}).get("totals") or {}
    totals = {}
    for k in sorted(set(a) | set(b)):
        x, y = (a.get(k) or {}).get("chars", 0), (b.get(k) or {}).get("chars", 0)
        totals[k] = {"old": x, "new": y, "delta": y - x}
    delta = sum(t["delta"] for t in totals.values())
    return {
        "totals": totals,
        "chars_delta": delta,
        "tokens_delta": delta // 4 if delta >= 0 else -((-delta) // 4),
    }


def diff(old: dict, new: dict, accepted: list[dict]) -> dict:
    notes = []
    same_project = old.get("project") == new.get("project")
    if not same_project:
        notes.append(
            "Snapshots of different projects: %s and %s. Listed states and project skills "
            "depend on the project, so they are not compared. Cost totals and security findings "
            "still include each project's own skills."
            % (old.get("project"), new.get("project"))
        )
    for label, s in (("old", old), ("new", new)):
        if s.get("origin") == "import":
            notes.append(
                "The %s snapshot is an import of a hand-made folder: folder hashes, plugins and "
                "MCP servers were not recorded and read as unknown." % label
            )
    if (old.get("security") or {}).get("status") != "ok":
        notes.append(
            "The old snapshot has no security part, so no finding is reported as new."
        )
    a, b = _rows(old, not same_project), _rows(new, not same_project)
    common = sorted(set(a) & set(b))
    unknown = [
        k for k in common if a[k].get("hash") is None or b[k].get("hash") is None
    ]
    return {
        "old": old.get("created"),
        "new": new.get("created"),
        "notes": notes,
        "inventory": {
            "added": sorted(set(b) - set(a)),
            "removed": sorted(set(a) - set(b)),
            "listed_changed": [
                {"skill": k, "from": a[k].get("listed"), "to": b[k].get("listed")}
                for k in common
                if same_project and a[k].get("listed") != b[k].get("listed")
            ],
        },
        "plugins": _plugins(old, new),
        "sources": {
            "hash_changed": [
                k
                for k in common
                if k not in unknown and a[k].get("hash") != b[k].get("hash")
            ],
            "unknown": len(unknown),
        },
        "cost": _cost(old, new),
        "use": _use(old, new),
        "security": _security(old, new, accepted),
        "quality": _quality(old, new),
    }


def _item(x) -> str:
    if isinstance(x, str):
        return x
    if "identity" in x:
        return "%s %s (+%d)" % (x["skill"], x["identity"], x["count"])
    if "state" in x:
        return "%s — %s" % (x["skill"], x["state"])
    if "was" in x:
        return "%s — %d findings now, old scan %s" % (
            x["skill"],
            x["findings"],
            x["was"],
        )
    return "%s: %s -> %s" % (x.get("skill") or x.get("key"), x.get("from"), x.get("to"))


def _sections(d: dict) -> list[tuple[str, list]]:
    plugins = d["plugins"]
    out = [
        ("Skills added", d["inventory"]["added"]),
        ("Skills removed", d["inventory"]["removed"]),
        ("Listed state changed", d["inventory"]["listed_changed"]),
    ]
    if plugins == "unknown":
        out.append(("Plugins (unknown: one side recorded no plugin list)", []))
    else:
        out += [
            ("Plugins added", plugins["added"]),
            ("Plugins removed", plugins["removed"]),
            ("Plugins enabled or disabled", plugins["enabled_changed"]),
            ("Plugin version or commit moved", plugins["moved"]),
        ]
    out += [
        ("Skill folders changed", d["sources"]["hash_changed"]),
        ("New security findings", d["security"]["new"]),
        ("Verdict changed", d["security"]["verdict_changed"]),
        (
            "Scan incomplete (timed out or failed; findings unknown)",
            d["security"]["incomplete"],
        ),
        (
            "No earlier result (the old scan timed out or failed)",
            d["security"]["no_earlier"],
        ),
        ("Skills that became unused", d["use"]["became_unused"]),
        ("Tier 0 count rose", d["quality"]["rose"]),
        ("Tier 0 count fell", d["quality"]["fell"]),
    ]
    return out


def _head(d: dict) -> list[str]:
    lines = ["Suite audit diff: %s -> %s" % (d["old"], d["new"])]
    lines += ["Note: " + n for n in d["notes"]]
    lines.append(
        "Cost: %+d characters (%+d tokens) in the listing."
        % (d["cost"]["chars_delta"], d["cost"]["tokens_delta"])
    )
    if d["sources"]["unknown"]:
        lines.append("Folder hash unknown for %d skills." % d["sources"]["unknown"])
    if d["security"]["status"] != "ok":
        lines.append("Security: %s." % d["security"]["status"])
    if d["security"]["accepted"]:
        lines.append("Accepted findings (not new): %d." % d["security"]["accepted"])
    if d["use"]["status"] != "ok":
        lines.append("Use: not available (needs a /skill-doctor paste on both sides).")
    return lines


def render_md(d: dict) -> str:
    lines = ["# " + _head(d)[0], ""] + ["- " + n for n in _head(d)[1:]] + [""]
    for title, items in _sections(d):
        lines.append("## %s (%d)" % (title, len(items)))
        lines.append("")
        lines += ["- " + _item(x) for x in items] or ["None."]
        lines.append("")
    lines.append("## Cost per source and listed state")
    lines.append("")
    lines.append("| Group | Old chars | New chars | Change |")
    lines.append("| ----- | --------- | --------- | ------ |")
    for k, t in d["cost"]["totals"].items():
        lines.append("| %s | %d | %d | %+d |" % (k, t["old"], t["new"], t["delta"]))
    return "\n".join(lines) + "\n"


def summary(d: dict, report: Path) -> str:
    lines = _head(d)
    budget = SUMMARY_LINES - len(lines) - 1
    for title, items in _sections(d):
        if not items or budget <= 0:
            continue
        lines.append("%s: %d" % (title, len(items)))
        budget -= 1
        shown = items[: max(0, min(5, budget - 1))]
        lines += ["  " + _item(x) for x in shown]
        budget -= len(shown)
        if len(items) > len(shown) and budget > 0:
            lines.append("  ... %d more" % (len(items) - len(shown)))
            budget -= 1
    return "\n".join(lines[: SUMMARY_LINES - 1] + ["Full report: %s" % report])
