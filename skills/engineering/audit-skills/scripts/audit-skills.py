#!/usr/bin/env python3
"""audit-skills — snapshot the installed skill set, diff two snapshots, gate a third-party source.

No LLM runs anywhere. The only network use is SkillSpector's static stage (dependency names and
versions to OSV.dev), `git clone` when `gate` gets a URL, and `gh api` in `upstream`.

    audit-skills.py snapshot [--project DIR] [--context FILE] [--skill-doctor FILE]
                             [--skip-security] [--jobs N] [--rescan] [--reuse-days N]
                             [--scan-timeout S]
    audit-skills.py import DIR
    audit-skills.py diff [OLD NEW]
    audit-skills.py gate SOURCE [--scan-timeout S]
    audit-skills.py accept IDENTITY --skill NAME --reason TEXT
    audit-skills.py check
    audit-skills.py upstream [check] [--ledger FILE] [--lock FILE] [--jobs N]
    audit-skills.py upstream accept ID [--commit SHA]
    audit-skills.py upstream decide ID WORD --reason TEXT [--handoff ID]
    audit-skills.py upstream seed FILE
    audit-skills.py upstream install-reminder [--remove] [--yes] [--settings FILE]

Every command takes --audit-dir DIR (default ~/.agents/audit). Exit codes: 0 ok; 1 check failed
or gate verdict not SAFE; 2 usage error, missing input, or an incomplete gate.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

# The folder hash covers __pycache__, so the audit must not write bytecode into its own folder.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import accepted  # noqa: E402
import compare  # noqa: E402
import dependencies  # noqa: E402
import gate as gate_mod  # noqa: E402
import inventory  # noqa: E402
import quality  # noqa: E402
import security  # noqa: E402
import seen  # noqa: E402
import sources  # noqa: E402
import store  # noqa: E402
import upstream  # noqa: E402
import use  # noqa: E402

SKILL_DIR = Path(__file__).resolve().parent.parent
PARTS = ("inventory", "cost", "use", "security", "quality")
MCP_KEYS = {"name", "scope", "transport"}
OSV_NOTICE = (
    "SkillSpector static runs locally and sends dependency names and versions to OSV.dev. "
    "No LLM runs and no file content leaves the machine."
)


def _home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def _err(msg: str) -> int:
    print("audit-skills: " + msg, file=sys.stderr)
    return 2


def _part_line(name: str, part: dict) -> str:
    status = (
        part.get("status")
        if name != "use"
        else "context %s, skill-doctor %s"
        % (part["context"]["status"], part["skill_doctor"]["status"])
    )
    extra = ""
    if name == "inventory":
        extra = " — %d skills, %d plugins, %d MCP servers" % (
            len(part["skills"]),
            len(part["plugins"] or []),
            len(part["mcp"] or []),
        )
    elif name == "security" and part.get("skills"):
        states: dict = {}
        for s in part["skills"].values():
            states[s["state"]] = states.get(s["state"], 0) + 1
        extra = " — " + ", ".join("%d %s" % (n, k) for k, n in sorted(states.items()))
    elif part.get("reason"):
        extra = " — " + part["reason"]
    return "%-9s %s%s" % (name + ":", status, extra)


def _scanned(snaps: list[Path]) -> list[Path]:
    """The snapshots whose security part ran, oldest first."""
    return [
        s for s in snaps if (store.read(s).get("security") or {}).get("status") == "ok"
    ]


def cmd_snapshot(a, root: Path) -> int:
    project = Path(a.project or os.getcwd()).resolve()
    for label, path in (("--context", a.context), ("--skill-doctor", a.skill_doctor)):
        if path and not Path(path).is_file():
            return _err("%s: no such file: %s" % (label, path))
    snaps = store.list_snapshots(root)
    # The reuse base is the newest snapshot that scanned; a --skip-security one has no reports.
    scanned = _scanned(snaps)
    previous_dir = scanned[-1] if scanned else None
    previous = store.read(previous_dir) if previous_dir else None
    folder = store.new_snapshot_dir(root, date.today())
    print("snapshot: %s" % folder)

    home = _home()
    inv = inventory.inventory_part(home, project)
    snap = {
        "schema": store.SCHEMA,
        "created": datetime.now(timezone.utc).isoformat(),
        "origin": "snapshot",
        "project": str(project),
        "tools": {
            "skillspector": security.skillspector_version(),
            "python": platform.python_version(),
        },
        "inventory": inv,
        "cost": inventory.cost_part(inv["skills"]),
        "use": use.use_part(
            Path(a.context) if a.context else None,
            Path(a.skill_doctor) if a.skill_doctor else None,
            folder,
        ),
    }
    if a.skip_security:
        snap["security"] = {"status": "skipped", "skills": {}}
    else:
        print(OSV_NOTICE)
        snap["security"] = security.security_part(
            inv["skills"],
            folder,
            previous,
            previous_dir,
            a.jobs,
            a.scan_timeout,
            a.reuse_days,
            a.rescan,
            progress=lambda line: print("  " + line, file=sys.stderr, flush=True),
        )
    snap["quality"] = quality.quality_part(inv["skills"], SKILL_DIR, home)
    store.write(folder, snap)
    for name in PARTS:
        print(_part_line(name, snap[name]))
    return 0


def cmd_import(a, root: Path) -> int:
    folder = Path(a.dir)
    if not (folder / "inventory.json").is_file():
        return _err("no inventory.json in %s" % folder)
    snap = store.import_step1(folder)
    print("imported: %s" % (folder / store.NAME))
    for name in PARTS:
        part = snap[name]
        print(
            "%-9s %s"
            % (name + ":", part.get("status", "-") if name != "use" else "notes kept")
        )
    verdicts: dict = {}
    for s in snap["security"]["skills"].values():
        verdicts[s["verdict"]] = verdicts.get(s["verdict"], 0) + 1
    print(
        "skills: %d; verdicts: %s"
        % (
            len(snap["inventory"]["skills"]),
            ", ".join("%s %d" % (k, n) for k, n in sorted(verdicts.items(), key=str)),
        )
    )
    return 0


def cmd_diff(a, root: Path) -> int:
    if a.old and a.new:
        old_dir, new_dir = Path(a.old), Path(a.new)
    elif a.old or a.new:
        return _err("diff takes both OLD and NEW, or neither")
    else:
        snaps = store.list_snapshots(root)
        if len(snaps) < 2:
            return _err(
                "diff needs two snapshots under %s; found %d" % (root, len(snaps))
            )
        # When the newest snapshot scanned, compare it with the newest earlier one that also
        # scanned, so a --skip-security snapshot between them hides no new finding.
        new_dir = snaps[-1]
        earlier = _scanned(snaps[:-1]) if _scanned([new_dir]) else []
        old_dir = earlier[-1] if earlier else snaps[-2]
    for d in (old_dir, new_dir):
        if not (d / store.NAME).is_file():
            return _err("not a snapshot (no %s): %s" % (store.NAME, d))
    d = compare.diff(store.read(old_dir), store.read(new_dir), accepted.load(root))
    report = new_dir / "diff.md"
    report.write_text(compare.render_md(d), encoding="utf-8")
    (new_dir / "diff.json").write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8")
    print(compare.summary(d, report))
    return 0


def cmd_gate(a, root: Path) -> int:
    code, text = gate_mod.gate(a.source, root, a.scan_timeout, date.today())
    print(text)
    return code


def cmd_accept(a, root: Path) -> int:
    snaps = _scanned(store.list_snapshots(root))
    if not snaps:
        return _err("no scanned snapshot under %s" % root)
    scan = (store.read(snaps[-1]).get("security") or {}).get("skills", {}).get(
        a.skill
    ) or {}
    count = (scan.get("findings") or {}).get(a.identity)
    if not count:
        return _err(
            "%s has no finding %s in the newest scanned snapshot (%s)"
            % (a.skill, a.identity, snaps[-1])
        )
    try:
        accepted.add(root, a.skill, a.identity, count, a.reason, date.today())
    except ValueError as e:
        return _err(str(e))
    print("accepted: %s %s x%d — %s" % (a.skill, a.identity, count, a.reason.strip()))
    return 0


def _check_seen(root: Path, check) -> None:
    """The `seen.decisions` check: ok, FAIL with the load error, or a skip line."""
    if not (upstream.folder(root) / "seen.json").is_file():
        print("[skip] seen.decisions — no seen.json under %s" % upstream.folder(root))
        return
    try:
        n = len(seen.load(root)["items"])
        check(True, "seen.decisions", "%d decisions, each valid" % n)
    except ValueError as e:
        check(False, "seen.decisions", str(e))


def cmd_check(a, root: Path) -> int:
    results: list[tuple[str, str, str]] = []

    def check(ok: bool, cid: str, msg: str) -> None:
        results.append(("ok" if ok else "FAIL", cid, msg))

    def finish() -> int:
        for level, cid, msg in results:
            print("[%s] %s — %s" % (level, cid, msg))
        failed = sum(1 for r in results if r[0] == "FAIL")
        print(
            "Summary: %d passed, 0 warnings, %d failed"
            % (len(results) - failed, failed)
        )
        return 1 if failed else 0

    snaps = store.list_snapshots(root)
    if not snaps:
        print("[skip] snapshot.none — no snapshot under %s" % root)
        _check_seen(root, check)
        return finish()
    try:
        snap = store.read(snaps[-1])
    except ValueError as e:
        snap = {}
        check(False, "snapshot.json", "unreadable: %s" % e)
    check(
        snap.get("schema") == store.SCHEMA,
        "snapshot.schema",
        "schema is %s" % snap.get("schema"),
    )
    for name in PARTS:
        part = snap.get(name)
        if name == "use":
            ok = isinstance(part, dict) and all(
                "status" in (part.get(k) or {}) for k in ("context", "skill_doctor")
            )
        else:
            ok = isinstance(part, dict) and "status" in part
        check(
            ok,
            "part." + name,
            "present with a status" if ok else "missing or without a status",
        )
    extra = [
        m
        for m in ((snap.get("inventory") or {}).get("mcp") or [])
        if set(m) != MCP_KEYS
    ]
    check(
        not extra,
        "mcp.keys",
        (
            "MCP entries hold only name, scope, transport"
            if not extra
            else "%d MCP entries hold other keys: %s"
            % (len(extra), ", ".join(str(m.get("name")) for m in extra))
        ),
    )
    try:
        entries = accepted.load(root)
        bad = [e for e in entries if not str(e.get("reason") or "").strip()]
        check(
            not bad,
            "accepted.reason",
            (
                "%d accepted entries, each with a reason" % len(entries)
                if not bad
                else "%d accepted entries have no reason" % len(bad)
            ),
        )
    except ValueError as e:
        check(False, "accepted.json", "unreadable: %s" % e)

    print("Snapshot: %s" % snaps[-1])
    _check_seen(root, check)
    return finish()


def _git_root(cwd: Path) -> Path | None:
    p = subprocess.run(
        ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
    )
    return Path(p.stdout.strip()) if p.returncode == 0 else None


def cmd_upstream(a, root: Path) -> int:
    if a.action == "accept":
        return _upstream_accept(a, root)
    if a.action == "decide":
        return _upstream_decide(a, root)
    if a.action == "seed":
        return _upstream_seed(a, root)
    if a.action == "install-reminder":
        return _upstream_reminder(a)
    if a.action != "check":
        return _err("unknown upstream action: %s" % a.action)
    try:
        data = seen.load(root)
        srcs = sources.load_sources(root)
    except (OSError, ValueError) as e:
        return _err(str(e))
    ledger = Path(a.ledger) if a.ledger else None
    if ledger is None:
        top = _git_root(Path.cwd())
        if top and (top / ".agents" / "upstream.json").is_file():
            ledger = top / ".agents" / "upstream.json"
    lock = Path(a.lock) if a.lock else _home() / ".agents" / ".skill-lock.json"
    if not lock.is_file():
        lock = None
    if ledger is None and lock is None and not srcs:
        return _err("no ledger and no lock: pass --ledger FILE or --lock FILE")
    try:
        adapted = upstream.load_ledger(ledger) if ledger else []
        deps = dependencies.load(ledger) if ledger else []
        skip = upstream.load_skip(root)
        locked = upstream.load_lock(lock) if lock else []
        kept = [e for e in locked if str(e["repo"]).split("/")[0].lower() not in skip]
        entries = adapted + kept
        accepted_trees = upstream.load_accepted(root)
    except (OSError, ValueError) as e:
        return _err(str(e))
    today = date.today()
    clones, items = [], []
    for src in srcs:
        clone, found = _read_source(src, data)
        clones.append(clone)
        items += found
    live = {
        c["repo"].lower(): {"path": Path(c["path"]), "release": c["release"]}
        for c in clones
        if c["release"]
    }
    checked = upstream.check(entries, accepted_trees, jobs=a.jobs, clones=live)
    installed = seen.plugins(_home())
    ahead = {
        (str(e["repo"]).lower(), e["path"])
        for e in checked
        if e["kind"] == "installed" and e["state"] == "ahead"
    }
    for it in items:
        it["labels"] = seen.labels(it, adapted, kept, installed)
        if (it["repo"].lower(), it["path"]) in ahead:
            it["state"] = "ahead"
    groups = seen.classify(items, data, {c["repo"] for c in clones if c["release"]})
    by_id = {i["id"]: i for i in items}
    # A moved item is ahead when the lock entry at its old path is: the lock still names that path.
    for m in groups["moved"]:
        old_repo = "/".join(m["from"].split("/")[:2])
        if (old_repo.lower(), m["from"][len(old_repo) + 1 :]) in ahead:
            by_id[m["id"]]["state"] = "ahead"
    _add_commands(items, groups, data)
    removed, keep = _removed(groups, data, adapted, kept, installed)
    meta = {
        c["repo"]: {
            "release": c["release"]["sha"],
            "name": c["release"]["name"],
            "kind": c["release"]["kind"],
            "date": today.isoformat(),
        }
        for c in clones
        if c["release"]
    }
    seen.apply_run(data, groups, keep, meta, today)
    for m in groups["moved"]:
        if m["id"] in data["items"]:
            data["items"][m["id"]]["release"] = by_id[m["id"]]["release"]
    # The source scan runs in the repo that holds the ledger. A ledger outside a repo skips it.
    repo = _git_root(ledger.resolve().parent) if ledger else None
    report = {
        "schema": 2,
        "created": datetime.now(timezone.utc).isoformat(),
        "date": today.isoformat(),
        "ledger": str(ledger) if ledger else None,
        "lock": str(lock) if lock else None,
        "entries": checked,
        "dependencies": dependencies.check(deps, live),
        "skipped": len(locked) - len(kept),
        "sources": (upstream.source_lines(repo, adapted) if ledger and repo else None),
        "clones": clones,
        "items": items,
        "groups": groups,
        "removed_items": removed,
    }
    # A run that reached nothing is not a completed run: `due` counts only `YYYY-MM-DD.json`, so
    # that run goes to its own file and never overwrites a good report from the same day.
    # A run that read a source did reach something, so it is a normal report. A normal report
    # never overwrites an earlier one: the second run of a day is `YYYY-MM-DD.2.json`.
    name = today.isoformat()
    read = any(c["release"] for c in clones)
    if checked and not read and all(e["state"] == "unreachable" for e in checked):
        path = upstream.folder(root) / ("%s.unreachable.json" % name)
    else:
        path = upstream.next_report(root, name)
    # The report goes first: seen.json moves on only once the report that shows why is on disk.
    try:
        text = upstream.render_md(report)
        upstream.write_atomic(path.with_suffix(".md"), text)
        upstream.write_atomic(path, json.dumps(report, indent=1) + "\n")
        if srcs:
            seen.save(root, data)
    except OSError as e:
        return _err("cannot write the report or seen.json: %s" % e)
    print(upstream.summary(report, path))
    return 0


def _readable(skipped: str | None) -> bool:
    """True when the clone is clean and readable even though the pull did not run to the end."""
    return (
        skipped is None
        or skipped.startswith("fetch failed")
        or skipped == "no upstream branch"
    )


def _read_source(src: dict, data: dict) -> tuple[dict, list]:
    """Pull one clone, then resolve its release and discover its items when it can be read.

    Returns (clone record for the report, items). A clone that is not read has no release and no
    items, so its seen entries stay as they are.
    """
    path, scope = src["path"], src["subdir"]
    pulled = sources.pull(path)
    clone = {
        "path": str(path),
        "repo": pulled["repo"],
        "scope": scope,
        "pull": pulled,
        "release": None,
        "unreleased": 0,
        "other": [],
        "plugins": [],
    }
    repo = pulled["repo"]
    if not repo or not _readable(pulled["skipped"]):
        return clone, []
    try:
        rel = sources.release(path, scope)
        scanned = sources.scan_tree(path, scope, rel["sha"])
        found = sources.discover(path, scope, rel["sha"], repo, scanned)
        clone["unreleased"] = sources.unreleased(path, scope, rel["sha"])
        clone["plugins"] = sources.plugin_extras(path, scope, rel["sha"], scanned)
    except sources.GitError as e:
        pulled["skipped"] = "cannot read the release — %s" % e
        return clone, []
    clone["release"] = rel
    for it in found:
        it["release"] = rel["sha"]
        it["release_kind"] = rel["kind"]
        it["github"] = pulled["github"]
    before = data["sources"].get(repo)
    earlier = before.get("release") if isinstance(before, dict) else None
    if earlier and earlier != rel["sha"]:
        try:
            clone["other"] = sources.other_changes(
                path, scope, earlier, rel["sha"], [i["path"] for i in found]
            )
        except sources.GitError:
            pass
    return clone, found


def _add_commands(items: list, groups: dict, data: dict) -> None:
    """Give each new, changed or moved skill its install command, when one applies.

    A new skill always gets one. A changed or moved skill gets one when it is decided `install`
    or the skills lock holds it. The command is None for an agent or a command.
    """
    decided = {i: e.get("decision") for i, e in data["items"].items()}
    for m in groups["moved"]:
        decided[m["id"]] = decided.get(m["from"])
    listed = (
        set(groups["new"]) | set(groups["changed"]) | {m["id"] for m in groups["moved"]}
    )
    for it in items:
        wanted = it["id"] in groups["new"] or decided.get(it["id"]) == "install"
        wanted = wanted or "installed (skills lock)" in it["labels"]
        listed_here = it["id"] in listed and wanted
        # The printed command names `OWNER/REPO` for the `skills` CLI, which reads GitHub only.
        github = it.get("github", True)
        it["command"] = (
            upstream.install_command(it, it["release"])
            if listed_here and github
            else None
        )
        if listed_here and it["kind"] == "skill":
            if not github:
                it["note"] = upstream.NOT_GITHUB_NOTE
            elif upstream.unsafe(it["repo"], it["name"]):
                it["note"] = upstream.UNSAFE_NOTE


def _removed(groups, data, adapted, kept, installed) -> tuple[list, set]:
    """The removed rows of the report, and the removed ids to keep in `seen.json`.

    A removed id is not a discovered item, so its labels come from its seen entry. An entry the
    user installed or adapted stays; the lock entry gives the remove command. An entry in a folder
    that discovery now skips is still in the release: it is listed once, with no command, and
    dropped.
    """
    rows, keep = [], set()
    for rid in groups["removed"]:
        e = data["items"][rid]
        ref = {"repo": str(e.get("repo", "")), "path": e.get("path", "")}
        labels = seen.labels(ref, adapted, kept, installed)
        skipped = sources.in_skipped_folder(e.get("kind", "skill"), ref["path"])
        if labels and not skipped:
            keep.add(rid)
        lock = next(
            (
                k
                for k in kept
                if str(k.get("repo") or "").lower() == ref["repo"].lower()
                and k.get("path") == ref["path"]
            ),
            None,
        )
        cmd = upstream.remove_command(lock["id"]) if lock and not skipped else None
        rows.append(
            {
                "id": rid,
                "kind": e.get("kind", "skill"),
                "labels": labels,
                "command": cmd,
                "note": (
                    upstream.UNSAFE_NOTE
                    if lock and cmd is None and not skipped
                    else None
                ),
                **({"description": "now skipped (test folder)"} if skipped else {}),
            }
        )
    return rows, keep


def _upstream_reminder(a) -> int:
    settings = Path(a.settings) if a.settings else _home() / ".claude" / "settings.json"
    # absolute(), not resolve(): keep the installed symlink path, not the checkout behind it.
    script = Path(__file__).absolute().parent / upstream.MARK
    command = 'python3 -I "%s" || true' % script
    verb = "Remove the" if a.remove else "Add a"
    if not a.yes:
        if not sys.stdin.isatty():
            return _err("no terminal to ask on: pass --yes to change %s" % settings)
        answer = input("%s SessionStart hook in %s? [y/N] " % (verb, settings))
        if answer.strip().lower() not in ("y", "yes"):
            print("unchanged: %s" % settings)
            return 0
    try:
        result = upstream.install_reminder(settings, command, remove=a.remove)
    except (OSError, ValueError) as e:
        return _err(str(e))
    print("%s: %s" % (result, settings))
    return 0


def _utc_stamp(report: dict) -> str | None:
    """The report's creation time as `YYYY-MM-DDTHH:MM:SSZ`, the form the commits API takes."""
    try:
        made = datetime.fromisoformat(report["created"])
    except (KeyError, TypeError, ValueError):
        return None
    if made.tzinfo is None:
        made = made.replace(tzinfo=timezone.utc)
    return made.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _accept_dependency(report: dict, dep: dict) -> int:
    if dep["state"] == "unreachable":
        return _err("%s was not checked: %s" % (dep["id"], dep["reason"]))
    ledger = Path(report["ledger"])
    try:
        dependencies.accept(ledger, dep["id"], dep["release"], date.today())
    except (OSError, ValueError, KeyError) as e:
        return _err(str(e))
    name = dep["release"]["name"] or dep["release"]["sha"][:7]
    print("accepted: %s at %s in %s" % (dep["id"], name, ledger))
    return 0


def _upstream_accept(a, root: Path) -> int:
    if not a.id:
        return _err("upstream accept needs an ID")
    newest = upstream.newest_report(root)
    if newest is None:
        return _err(
            "no upstream report under %s; run upstream first" % upstream.folder(root)
        )
    try:
        report = json.loads(newest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return _err("cannot read %s: %s" % (newest, e))
    hits = [e for e in report["entries"] if e["id"] == a.id]
    hits.sort(key=lambda e: e["kind"] != "adapted")
    dep = next((d for d in report.get("dependencies", []) if d["id"] == a.id), None)
    if dep and not hits:
        return _accept_dependency(report, dep)
    if hits and hits[0]["state"] == "gone" and hits[0]["kind"] == "adapted":
        if not report.get("ledger"):
            return _err("the newest report names no ledger")
        try:
            upstream.accept_gone(Path(report["ledger"]), a.id, date.today())
        except (OSError, ValueError, KeyError) as e:
            return _err(str(e))
        print("accepted: %s is gone upstream, marked in %s" % (a.id, report["ledger"]))
        return 0
    if not hits or hits[0]["state"] != "changed":
        return _err("%s is not changed in the newest report (%s)" % (a.id, newest))
    e = hits[0]
    if e["kind"] == "adapted":
        sha = a.commit or (e["commits"][0]["sha"] if e["commits"] else None)
        if not sha:
            return _err("%s lists no commit; pass --commit SHA" % a.id)
        if not report.get("ledger"):
            return _err("the newest report names no ledger")
        try:
            upstream.accept_adapted(Path(report["ledger"]), a.id, sha, date.today())
        except (OSError, ValueError, KeyError) as e:
            return _err(str(e))
        print("accepted: %s at %s in %s" % (a.id, sha[:7], report["ledger"]))
        print("Update the Source: line in each file the entry lists.")
    else:
        upstream.accept_installed(
            root, a.id, e["tree"], e["head_tree"], date.today(), _utc_stamp(report)
        )
        print("accepted: %s at upstream tree %s" % (a.id, e["head_tree"][:7]))
    return 0


def _newest_items(root: Path) -> tuple[Path, list] | int:
    """The newest report and its items, or an exit code after the error is printed."""
    newest = upstream.newest_report(root)
    if newest is None:
        return _err(
            "no upstream report under %s; run upstream first" % upstream.folder(root)
        )
    try:
        report = json.loads(newest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return _err("cannot read %s: %s" % (newest, e))
    if not isinstance(report, dict) or not isinstance(report.get("items"), list):
        return _err(
            "%s has no items (schema %s); run upstream again"
            % (newest, report.get("schema") if isinstance(report, dict) else "?")
        )
    return newest, report["items"]


def _upstream_decide(a, root: Path) -> int:
    if not a.id or not a.word:
        return _err("upstream decide needs ID and WORD")
    found = _newest_items(root)
    if isinstance(found, int):
        return found
    newest, items = found
    item = next((i for i in items if i["id"] == a.id), None)
    if item is None:
        return _err("%s is not in the items of the newest report (%s)" % (a.id, newest))
    try:
        data = seen.load(root)
        seen.decide(data, item, a.word, a.reason or "", a.handoff, date.today())
    except ValueError as e:
        return _err(str(e))
    seen.save(root, data)
    print("decided: %s %s" % (a.id, a.word))
    return 0


def _upstream_seed(a, root: Path) -> int:
    if not a.id:
        return _err("upstream seed needs a FILE")
    found = _newest_items(root)
    if isinstance(found, int):
        return found
    _newest, items = found
    try:
        rows = seen.parse_seed(Path(a.id).read_text(encoding="utf-8"))
        data = seen.load(root)
        counts = seen.seed(
            data,
            rows,
            items,
            {i["id"] for i in items if "adapted" in i["labels"]},
            {
                i["id"]: ", ".join(
                    x for x in i["labels"] if x.startswith("installed (")
                )
                for i in items
                if any(x.startswith("installed (") for x in i["labels"])
            },
            date.today(),
        )
    except (OSError, ValueError) as e:
        return _err(str(e))
    seen.save(root, data)
    print(
        "seeded %d items: %s"
        % (
            sum(counts.values()),
            ", ".join("%s %d" % (k, counts[k]) for k in sorted(counts)),
        )
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--audit-dir", help="audit root (default ~/.agents/audit)")
    p = argparse.ArgumentParser(prog="audit-skills", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("snapshot", parents=[common])
    s.add_argument("--project")
    s.add_argument("--context")
    s.add_argument("--skill-doctor")
    s.add_argument("--skip-security", action="store_true")
    s.add_argument("--jobs", type=int, default=4)
    s.add_argument("--rescan", action="store_true")
    s.add_argument("--reuse-days", type=int, default=30)
    s.add_argument("--scan-timeout", type=int, default=120)
    s.set_defaults(fn=cmd_snapshot)

    s = sub.add_parser("import", parents=[common])
    s.add_argument("dir")
    s.set_defaults(fn=cmd_import)

    s = sub.add_parser("diff", parents=[common])
    s.add_argument("old", nargs="?")
    s.add_argument("new", nargs="?")
    s.set_defaults(fn=cmd_diff)

    s = sub.add_parser("gate", parents=[common])
    s.add_argument("source")
    s.add_argument("--scan-timeout", type=int, default=120)
    s.set_defaults(fn=cmd_gate)

    s = sub.add_parser("accept", parents=[common])
    s.add_argument("identity")
    s.add_argument("--skill", required=True)
    s.add_argument("--reason", required=True)
    s.set_defaults(fn=cmd_accept)

    s = sub.add_parser("check", parents=[common])
    s.set_defaults(fn=cmd_check)

    s = sub.add_parser("upstream", parents=[common])
    s.add_argument(
        "action",
        nargs="?",
        default="check",
        choices=("check", "accept", "decide", "seed", "install-reminder"),
    )
    s.add_argument("id", nargs="?", help="an item ID, or the seed FILE for seed")
    s.add_argument("word", nargs="?")
    s.add_argument("--reason")
    s.add_argument("--handoff")
    s.add_argument("--ledger")
    s.add_argument("--lock")
    s.add_argument("--jobs", type=int, default=8)
    s.add_argument("--commit")
    s.add_argument("--settings")
    s.add_argument("--remove", action="store_true")
    s.add_argument("--yes", action="store_true")
    s.set_defaults(fn=cmd_upstream)

    a = p.parse_args(argv)
    root = Path(a.audit_dir) if a.audit_dir else _home() / ".agents" / "audit"
    return a.fn(a, root)


if __name__ == "__main__":
    sys.exit(main())
