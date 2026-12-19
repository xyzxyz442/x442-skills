"""Upstream decisions — the local baseline of what was decided on each discovered item.

`seen.json` sits in the audit folder, next to `sources.json`, and is never committed. It holds
one decision per item ID (`OWNER/REPO/PATH`) and the last release read from each source. The
baseline starts from a seed file: a `## Seed` table of rows, then the adapted ledger, then the
installed skills, and `watch` for the rest. A hand-edited file that fails the checks in `load`
is a named error; the run writes nothing. No LLM runs.

Each run groups the discovered items against the baseline (`classify`), labels the ones the user
already has (`labels`), and updates the baseline (`apply_run`). A repo name compares without case;
a path compares with case.
"""

from __future__ import annotations

import fnmatch
import json
import re
from datetime import date
from pathlib import Path

import sources
import upstream

DECISIONS = ("adapt", "input", "install", "watch", "skip")
SCHEMA = 1
_SEPARATOR = re.compile(r"^:?-+:?$")
_ROW_EDGE = re.compile(r"^\||(?<!\\)\|+$")
_CELL_BREAK = re.compile(r"(?<!\\)\|")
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


def _cells(line: str) -> list[str]:
    """The cells of one table row. `\\|` inside a cell is a literal `|`, not a cell break."""
    body = _ROW_EDGE.sub("", line.strip())
    return [c.replace("\\|", "|").strip() for c in _CELL_BREAK.split(body)]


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
        cells = _cells(line)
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
    installed: dict[str, str],
    today: date,
) -> dict:
    """Write one decision for each item. `installed` maps an installed item ID to its labels."""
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
        elif it["id"] in installed and it["kind"] == "skill":
            decision, reason, handoff = "install", installed[it["id"]], None
        else:
            decision, reason, handoff = "watch", "baseline %s" % today.isoformat(), None
        data["items"][it["id"]] = _entry(it, decision, reason, handoff, today)
        counts[decision] = counts.get(decision, 0) + 1
    return counts


def classify(items: list[dict], data: dict, read_repos: set[str]) -> dict:
    """Group discovered items against the baseline.

    `removed` holds only seen ids whose repo was read this run: a source that was not read says
    nothing about its items. A move pairs one new item with one removed entry of the same tree
    SHA; when either side has more than one, nothing pairs.
    """
    seen_items = data["items"]
    read = {r.lower() for r in read_repos}
    found = {it["id"] for it in items}
    new = [it for it in items if it["id"] not in seen_items]
    changed = [
        it["id"]
        for it in items
        if it["id"] in seen_items and seen_items[it["id"]].get("tree") != it["tree"]
    ]
    gone = sorted(
        i
        for i, e in seen_items.items()
        if i not in found and str(e.get("repo", "")).lower() in read
    )
    new_by_tree: dict = {}
    for it in new:
        new_by_tree.setdefault(it["tree"], []).append(it["id"])
    gone_by_tree: dict = {}
    for i in gone:
        gone_by_tree.setdefault(seen_items[i].get("tree"), []).append(i)
    moved = []
    for tree, news in new_by_tree.items():
        olds = gone_by_tree.get(tree, [])
        if tree and len(news) == 1 and len(olds) == 1:
            moved.append({"id": news[0], "from": olds[0]})
    moved_new = {m["id"] for m in moved}
    moved_old = {m["from"] for m in moved}
    return {
        "new": [it["id"] for it in new if it["id"] not in moved_new],
        "changed": changed,
        "moved": moved,
        "removed": [i for i in gone if i not in moved_old],
    }


def _json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _source_repo(source: object) -> str | None:
    """The repo a plugin or marketplace source names, or None for a path or an odd shape."""
    if not isinstance(source, dict):
        return None
    repo = source.get("repo")
    if isinstance(repo, str) and repo:
        return repo
    url = source.get("url")
    return sources.repo_id(url) if isinstance(url, str) and url else None


def plugins(home: Path) -> list[dict]:
    """Installed Claude Code plugins as {"name", "repo", "path", "root"}.

    `path` is an install folder of the plugin. `root` is the plugin's folder inside its repo, ""
    when it is the repo root. A plugin with more than one install entry (a scope, or an older
    version) gives one record for each. A plugin whose files are missing or unreadable is
    skipped.
    """
    base = home / ".claude" / "plugins"
    installed = _json(base / "installed_plugins.json")
    markets = _json(base / "known_marketplaces.json")
    found = installed.get("plugins") if isinstance(installed, dict) else None
    if not isinstance(found, dict) or not isinstance(markets, dict):
        return []
    out = []
    for key in sorted(found):
        runs = found[key]
        if not isinstance(runs, list) or not runs or "@" not in key:
            continue
        name, _, market_name = key.rpartition("@")
        market = markets.get(market_name)
        if not isinstance(market, dict):
            continue
        location = market.get("installLocation")
        if not isinstance(location, str):
            continue
        listing = _json(Path(location) / ".claude-plugin" / "marketplace.json")
        entries = listing.get("plugins") if isinstance(listing, dict) else None
        if not isinstance(entries, list):
            continue
        entry = next(
            (e for e in entries if isinstance(e, dict) and e.get("name") == name), None
        )
        if entry is None:
            continue
        source = entry.get("source")
        root = ""
        if isinstance(source, str):
            repo = _source_repo(market.get("source"))
            root = source[2:] if source.startswith("./") else source
            root = "" if root == "." else root.strip("/")
        else:
            repo = _source_repo(source)
        if not repo:
            continue
        for run in runs:
            install = run.get("installPath") if isinstance(run, dict) else None
            if isinstance(install, str) and install:
                out.append({"name": name, "repo": repo, "path": install, "root": root})
    return out


def labels(
    item: dict, ledger: list[dict], lock: list[dict], plugins: list[dict]
) -> list[str]:
    """What the user already has of this item, in the fixed texts of the report."""
    repo = item["repo"].lower()
    path = item["path"]
    out = []
    if any(
        str(e.get("repo") or "").lower() == repo and e.get("path") == path for e in lock
    ):
        out.append("installed (skills lock)")
    named = set()
    for p in plugins:
        root = p.get("root", "")
        if str(p.get("repo") or "").lower() != repo or p["name"] in named:
            continue
        if root and path != root and not path.startswith(root + "/"):
            continue
        rel = path[len(root) :].lstrip("/") if root else path
        if (Path(p["path"]) / rel).exists():
            named.add(p["name"])
            out.append("installed (plugin %s)" % p["name"])
    if any(
        str(e.get("repo") or "").lower() == repo and e.get("path") == path
        for e in ledger
    ):
        out.append("adapted")
    return out


def apply_run(
    data: dict, groups: dict, keep: set[str], sources_meta: dict, today: date
) -> None:
    """Update the baseline after a run.

    A moved entry takes its new id and keeps its decision. A removed entry is dropped unless it
    is in `keep` (the installed or adapted ids). New and changed items stay for the user to
    decide. `sources_meta` is merged into `data["sources"]`, so an unread source keeps its last
    release. `today` is not used yet; the signature keeps room for a run date.
    """
    items = data["items"]
    for m in groups["moved"]:
        entry = items.pop(m["from"], None)
        if entry is None:
            continue
        repo = "/".join(m["id"].split("/")[:2])
        entry["repo"] = repo
        entry["path"] = m["id"][len(repo) + 1 :]
        items[m["id"]] = entry
    for item_id in groups["removed"]:
        if item_id not in keep:
            items.pop(item_id, None)
    data["sources"].update(sources_meta)
