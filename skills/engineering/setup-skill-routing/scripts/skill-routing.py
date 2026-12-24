#!/usr/bin/env python3
"""Render the .agents/skills.json cascade into Claude Code settings, and check for drift.

  skill-routing.py sync   [--repo PATH] [--dry-run] [--discard]   exit 0 done, 1 error, 2 drift
  skill-routing.py import [--repo PATH [--place]]                 exit 0 done, 1 error
  skill-routing.py check  [--repo PATH]                           read-only; exit 1 on a FAIL

--repo defaults to the git top level of the current folder, else the current folder.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

if sys.version_info < (3, 9):
    sys.exit(
        f"skill-routing.py needs Python 3.9 or newer; this is {sys.version.split()[0]}"
    )

sys.path.insert(0, str(Path(__file__).resolve().parent))
import copilot  # noqa: E402
import owned  # noqa: E402
import pointer  # noqa: E402
import routing  # noqa: E402

LOCAL_KEYS = ("skillOverrides", "enabledPlugins")
PACK_IGNORE = ".claude/skills/pack-*/"


@dataclass
class Target:
    file: Path
    key: str
    kind: str
    new: object
    current: object
    kept: list[str] = field(default_factory=list)  # Copilot names that are not ours

    @property
    def rkey(self) -> str:
        return f"{self.file}#{self.key}"

    @property
    def pointer(self) -> Path:
        return self.file.parent / "skills" / self.key / "SKILL.md"


def _copilot_target(home: Path, file: Path, new: list[str] | None) -> Target:
    """One Copilot list. `new` is None for a list that the map no longer writes.

    A name that the last render did not write is the person's own when no installed skill has it.
    The map cannot say anything about such a name, so it is kept and is never drift.
    """
    t = Target(file, copilot.KEY, "copilot", new or [], [])
    listed = owned.read_list(file, copilot.KEY)
    ours = {*t.new, *owned.load_record(home).get(t.rkey, [])}
    t.kept = [name for name in listed if name not in ours]
    if new is not None:
        repo = None if file == copilot.user_file(home) else file.parents[2]
        t.kept = copilot.unrecognized(home, repo, t.kept)
    t.current = [name for name in listed if name not in t.kept]
    return t


def _pack_target(local: Path, key: str, new: str | None) -> Target:
    t = Target(local, key, "pack", new, None)
    t.current = owned.read_pointer(t.pointer)
    return t


def _home() -> Path:
    return Path(os.environ["HOME"]).resolve()


def _repo(arg: str | None) -> Path:
    if arg:
        return Path(arg).expanduser().resolve()
    proc = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True
    )
    return Path(proc.stdout.strip() if proc.returncode == 0 else Path.cwd()).resolve()


def _settings(home: Path) -> Path:
    return home / ".claude" / "settings.json"


def _memory_md(home: Path) -> Path:
    return home / ".claude" / "CLAUDE.md"


def _empty(value: object) -> bool:
    return value is None or value == {} or value == []


def _some(paths: list[Path]) -> str:
    """At most three of `paths`, then how many more there are."""
    more = f" and {len(paths) - 3} more" if len(paths) > 3 else ""
    return ", ".join(str(p) for p in paths[:3]) + more


def _plan_copilot(home: Path, repo: Path) -> tuple[list[Target], list[tuple[str, str]]]:
    """The user list, one list for each git repo, and a warning for the other folders."""
    names, by_target = copilot.resolve(home, routing.repo_targets(home, repo))
    targets = [_copilot_target(home, copilot.user_file(home), names)]
    no_repo = []
    for target, new in by_target.items():
        if (target / ".git").exists():
            targets.append(_copilot_target(home, copilot.local_file(target), new))
        elif new:
            no_repo.append(target)
    if not no_repo:
        return targets, []
    msg = f"{len(no_repo)} not the top of a git repo, so Copilot reads no list there: "
    return targets, [("copilot.no_repo", msg + _some(no_repo))]


def plan(
    home: Path, repo: Path, user: routing.Layer
) -> tuple[list[Target], list[tuple[str, str]]]:
    """Every target with its new and current value, and the pack warnings. Reads only."""
    settings, md = _settings(home), _memory_md(home)
    targets = [
        Target(
            settings,
            "skillOverrides",
            "user",
            routing.resolve_user(home),
            owned.read_key(settings, "skillOverrides"),
        ),
        Target(
            md, "memory", "memory", owned.memory_line(user.memory), owned.read_block(md)
        ),
    ]
    warnings: list[tuple[str, str]] = []
    for target in routing.repo_targets(home, repo):
        skills, plugins = routing.resolve_repo(target, home)
        local = target / ".claude" / "settings.local.json"
        for key, new in zip(LOCAL_KEYS, (skills, plugins)):
            targets.append(Target(local, key, "repo", new, owned.read_key(local, key)))
        pointers, found = routing.resolve_packs(target, home)
        warnings += found
        for p in pointers:
            text, unreadable = pointer.render(p)
            warnings += [
                (
                    "pack.member_description",
                    f"{target}: {name} has no readable description",
                )
                for name in unreadable
            ]
            targets.append(
                _pack_target(local, f"{routing.POINTER_PREFIX}{p.name}", text)
            )
    if "copilot" in user.tools:
        found_targets, found = _plan_copilot(home, repo)
        targets += found_targets
        warnings += found
    seen = {t.rkey for t in targets}
    for rkey in owned.load_record(home):
        file, _, key = rkey.rpartition("#")
        if rkey in seen:
            continue
        path = Path(file)
        if key in LOCAL_KEYS:
            targets.append(Target(path, key, "repo", {}, owned.read_key(path, key)))
        elif key.startswith(routing.POINTER_PREFIX):
            targets.append(_pack_target(path, key, None))
        elif key == copilot.KEY:
            targets.append(_copilot_target(home, path, None))
    return targets, warnings


def _copilot_edits(t: Target, record: dict) -> tuple[list[str], list[str]]:
    """The names that a person added against the map, and the names that they removed."""
    current, new, last = set(t.current), set(t.new), set(record.get(t.rkey, []))
    return sorted(current - new - last), sorted((new & last) - current)


def _hand_edit(t: Target, record: dict) -> bool:
    if t.kind == "copilot":
        return any(_copilot_edits(t, record))
    if t.kind == "pack" and t.current is None:
        return False  # a deleted pointer holds no edit; the next sync writes it again
    if t.rkey in record:
        return owned.fingerprint(t.current) != record[t.rkey]
    return not _empty(t.current)


def _drift(t: Target, record: dict) -> bool:
    return t.current != t.new and _hand_edit(t, record)


def _git_ok(repo: Path, *args: str) -> bool:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True
    )
    return proc.returncode == 0


def _unignored(targets: list[Target]) -> list[Path]:
    """Pointer paths the render would write that git would track."""
    out = []
    for t in targets:
        if t.kind != "pack" or t.new is None:
            continue
        repo = t.file.parent.parent
        if (
            repo.is_dir()
            and _git_ok(repo, "rev-parse", "--is-inside-work-tree")
            and not _git_ok(repo, "check-ignore", "-q", str(t.pointer))
        ):
            out.append(t.pointer)
    return out


def _unignored_copilot(home: Path, targets: list[Target]) -> list[Path]:
    """Copilot local files that hold a list, or will, and that git tracks or does not ignore."""
    out = []
    for t in targets:
        if t.kind != "copilot" or t.file == copilot.user_file(home):
            continue
        repo = t.file.parents[2]
        if (
            (t.current or t.new)
            and _git_ok(repo, "rev-parse", "--is-inside-work-tree")
            and not _git_ok(repo, "check-ignore", "-q", copilot.IGNORE)
        ):
            out.append(t.file)
    return out


def _untrusted(home: Path, targets: list[Target]) -> list[Path]:
    """Repos with a Copilot list that Copilot ignores, because it does not trust the folder."""
    trusted = copilot.trusted(home)
    repos = [
        t.file.parents[2]
        for t in targets
        if t.kind == "copilot" and t.new and t.file != copilot.user_file(home)
    ]
    return [repo for repo in repos if not copilot.is_trusted(repo, trusted)]


def _tracked_local(repo: Path) -> bool:
    """True when git tracks the repo's settings.local.json and it is not marked skip-worktree.

    A sync write to such a file shows in `git status`, so a commit would carry the routing map
    into that repo. Skip-worktree is the owner's opt-in to keep a local copy.
    """
    proc = subprocess.run(
        ["git", "-C", str(repo), "ls-files", "-v", "--", ".claude/settings.local.json"],
        capture_output=True,
        text=True,
    )
    tag = proc.stdout[:1] if proc.returncode == 0 else ""
    return bool(tag) and tag != "S"


def _tracked(targets: list[Target]) -> list[Path]:
    """Local settings files the render would change that git tracks."""
    files = {
        t.file
        for t in targets
        if t.kind == "repo" and (t.current or {}) != (t.new or {})
    }
    return sorted(
        f for f in files if f.parent.parent.is_dir() and _tracked_local(f.parent.parent)
    )


def _missing_places(user: routing.Layer) -> list[Path]:
    return [p for place in user.places for p in place.paths if not p.is_dir()]


def _load(
    home: Path, repo: Path
) -> tuple[routing.Layer, list[Target], list[tuple[str, str]]]:
    user = routing.user_layer(home)
    if user is None:
        raise LookupError("no ~/.agents/skills.json; run import first")
    return (user, *plan(home, repo, user))


def cmd_sync(args: argparse.Namespace) -> int:
    home = _home()
    try:
        user, targets, warnings = _load(home, _repo(args.repo))
    except LookupError as exc:
        print(exc)
        return 1
    except ValueError as exc:
        print(f"error: {exc}")
        return 1
    for path in _missing_places(user):
        print(f"[warn] place.missing {path} does not exist; skipped")
    for check_id, msg in warnings:
        print(f"[warn] {check_id} {msg}")
    unignored, tracked = _unignored(targets), _tracked(targets)
    unignored_copilot = _unignored_copilot(home, targets)
    if unignored or tracked or unignored_copilot:
        for path in unignored:
            print(
                f"refused: {path} is not ignored by git. Add {PACK_IGNORE} to .gitignore "
                "or the global ignore file."
            )
        for path in tracked:
            print(
                f"refused: {path} is tracked by git, so a commit would carry the routing "
                "map. Untrack it (git rm --cached), or keep it local with "
                "git update-index --skip-worktree."
            )
        for path in unignored_copilot:
            print(
                f"refused: {path} is tracked or not ignored by git. Untrack it, and add "
                f"**/{copilot.IGNORE} to the global ignore file."
            )
        print("Nothing written.")
        return 1
    record = owned.load_record(home)
    drifted = [t for t in targets if _drift(t, record)]
    if drifted and not args.discard:
        for t in drifted:
            where = t.pointer if t.kind == "pack" else f"{t.file} {t.key}"
            print(f"drift: {where} changed since the last render")
            if t.kind == "copilot":
                extra, lost = _copilot_edits(t, record)
                if extra:
                    print(f"  the map does not hide: {', '.join(extra)}")
                if lost:
                    print(f"  the map hides, but the file lacks: {', '.join(lost)}")
        if any(t.kind == "pack" for t in drifted):
            print(
                "A pointer is generated: move the edit into ~/.agents/skills.json, or "
                "rerun with --discard."
            )
        if any(t.kind == "copilot" for t in drifted):
            print(
                "The map rules these names. To hide a skill, set its folder name to off "
                "under 'skills' in ~/.agents/skills.json, or rerun with --discard to drop "
                "the edit."
            )
        if any(t.kind != "copilot" for t in drifted):
            print(
                "Import the entries you want to keep, or rerun with --discard. "
                "Nothing written."
            )
        else:
            print("Nothing written.")
        return 2
    changed = 0
    for t in targets:
        try:
            if t.kind == "memory":
                did = owned.write_block(t.file, t.new, args.dry_run)
            elif t.kind == "pack":
                did = owned.write_pointer(t.pointer, t.new, args.dry_run)
            elif t.kind == "copilot":
                names = sorted({*t.new, *t.kept})
                did = t.current != t.new and owned.write_key(
                    t.file, t.key, names, args.dry_run
                )
            else:
                did = owned.write_key(t.file, t.key, t.new, args.dry_run)
        except OSError as exc:
            # Earlier targets stay written; a rerun finishes the rest, since a target that already
            # holds its new value is never drift.
            print(f"error: {t.file} {t.key}: {exc}. Fix it and run sync again.")
            return 1
        if did:
            changed += 1
            where = t.pointer if t.kind == "pack" else f"{t.file} {t.key}"
            if t.kind == "pack" and t.new is None:
                verb = "would remove" if args.dry_run else "removed"
            else:
                verb = "would write" if args.dry_run else "wrote"
            print(f"{verb} {where}")
    if not changed:
        print("no change")
    if not args.dry_run:
        new_record = dict(record)
        for t in targets:
            if _empty(t.new):
                new_record.pop(t.rkey, None)
            elif t.kind == "copilot":
                new_record[t.rkey] = t.new  # the names, so a later sync knows its own
            else:
                new_record[t.rkey] = owned.fingerprint(t.new)
        if new_record != record:
            owned.save_record(home, new_record)
    return 0


def _object(parent: dict, key: str, path: Path) -> dict:
    value = parent.get(key, {})
    if not isinstance(value, dict):
        raise ValueError(f"{path}: '{key}' must be an object")
    return value


def _tilde(path: Path, home: Path) -> str:
    return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else str(path)


def cmd_import(args: argparse.Namespace) -> int:
    home = _home()
    try:
        if args.repo is None:
            source, dest_path = _settings(home), home / routing.LAYER_FILE
            data = owned.load_json(dest_path)
            dest, new_place = data, None
        elif args.place:
            repo = _repo(args.repo)
            source, dest_path = (
                repo / ".claude" / "settings.local.json",
                home / routing.LAYER_FILE,
            )
            data = owned.load_json(dest_path)
            places = data.get("places", [])
            if not isinstance(places, list):
                raise ValueError(f"{dest_path}: 'places' must be a list")
            dest = next(
                (
                    p
                    for p in places
                    if repo in routing.parse_place(dest_path, p, home).paths
                ),
                None,
            )
            new_place = None
            if dest is None:
                dest = new_place = {"paths": [_tilde(repo, home)]}
        else:
            repo = _repo(args.repo)
            source = repo / ".claude" / "settings.local.json"
            dest_path = repo / routing.LAYER_FILE
            data = owned.load_json(dest_path)
            dest, new_place = data, None
        skills = _object(dest, "skills", dest_path)
        plugins = _object(dest, "plugins", dest_path) if args.repo else {}
        entries = owned.read_key(source, "skillOverrides")
        plugin_entries = owned.read_key(source, "enabledPlugins") if args.repo else {}
        record = owned.load_record(home)
    except ValueError as exc:
        print(f"error: {exc}")
        return 1
    dropped = [k for k in entries if ":" in k or entries[k] not in routing.STATES]
    added = [k for k in entries if k not in dropped and k not in skills]
    conflicts = [
        k
        for k in entries
        if k not in dropped and k in skills and skills[k] != entries[k]
    ]
    plugins_on = [k for k, v in plugin_entries.items() if v is not False]
    plugins_added = [
        k for k in plugin_entries if k not in plugins_on and k not in plugins
    ]
    if added:
        dest["skills"] = {**skills, **{k: entries[k] for k in added}}
    if plugins_added:
        dest["plugins"] = {**plugins, **{k: False for k in plugins_added}}
    if added or plugins_added:
        if new_place is not None:
            data.setdefault("places", []).append(new_place)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_text(json.dumps(data, indent=2) + "\n")
    for key, value in (("skillOverrides", entries), ("enabledPlugins", plugin_entries)):
        if value:
            record[f"{source}#{key}"] = owned.fingerprint(value)
    if entries or plugin_entries:
        owned.save_record(home, record)
    count = len(added) + len(plugins_added)
    print(f"imported {count} entries from {source} into {dest_path}")
    for key in conflicts:
        print(
            f"kept layer value {skills[key]} for {key}; the hand value {entries[key]} "
            "is replaced at the next sync"
        )
    for key in dropped:
        print(
            f"dropped {key}: a plugin skill or an unknown state; skillOverrides cannot use it"
        )
    for key in plugins_on:
        print(
            f"dropped {key}: a layer can only turn a plugin off, so the next sync removes "
            "this true entry"
        )
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    home = _home()
    repo = _repo(args.repo)
    counts = {"PASS": 0, "warn": 0, "FAIL": 0}

    def line(tag: str, check_id: str, msg: str) -> None:
        counts[tag] = counts.get(tag, 0) + 1
        print(f"[{tag}] {check_id} {msg}")

    def summary() -> int:
        print(
            f"Summary: {counts['PASS']} passed, {counts['warn']} warnings, "
            f"{counts['FAIL']} failed"
        )
        return 1 if counts["FAIL"] else 0

    try:
        owned.load_record(home)
    except ValueError as exc:
        line("FAIL", "record.valid", str(exc))
        return summary()
    try:
        user, targets, warnings = _load(home, repo)
    except LookupError as exc:
        line("skip", "layer.none", str(exc))
        return summary()
    except ValueError as exc:
        line("FAIL", "layer.valid", str(exc))
        return summary()
    line("PASS", "layer.valid", "every layer parses")
    record = owned.load_record(home)
    for check_id, msg in warnings:
        line("warn", check_id, msg)
    for t in targets:
        if t.kind == "memory":
            check_id, where = "memory.block", t.file
        elif t.kind == "pack":
            check_id, where = "repo.pack", t.pointer
        elif t.kind == "copilot":
            is_user = t.file == copilot.user_file(home)
            check_id, where = f"copilot.{'user' if is_user else 'repo'}", t.file
        else:
            check_id, where = f"{t.kind}.{t.key}", t.file
        if t.current == t.new:
            line("PASS", check_id, str(where))
        else:
            why = "hand edit" if _hand_edit(t, record) else "stale, run sync"
            line("FAIL", check_id, f"{where}: {why}")
    for path in _unignored(targets):
        line("FAIL", "repo.pack_ignored", f"{path}: git does not ignore it")
    for path in _unignored_copilot(home, targets):
        line(
            "FAIL", "copilot.local_ignored", f"{path}: git tracks or does not ignore it"
        )
    untrusted = _untrusted(home, targets)
    if untrusted:
        line(
            "warn",
            "copilot.untrusted",
            f"{len(untrusted)} not trusted in Copilot, so it ignores the list there: "
            + _some(untrusted),
        )
    for target in routing.repo_targets(home, repo):
        states = routing.repo_states(target, home)
        for p in routing.resolve_packs(target, home)[0]:
            for name, _ in p.members:
                state = states.get(name, "on")
                if state != "off":
                    line(
                        "warn",
                        "pack.member_on",
                        f"{target}: {name} is {state}, so "
                        f"{routing.POINTER_PREFIX}{p.name} lists it twice",
                    )
    installed = routing.installed_skills(home / ".claude" / "skills")
    if "copilot" in user.tools:
        installed |= set(copilot.installed(home, None))
    missing = {k for k in user.skills if not routing.is_pattern(k)} - installed
    for p in user.places:
        # A place repo's own .claude/skills folder holds skills that only it lists.
        here = installed | routing.installed_skills(
            *(path / ".claude" / "skills" for path in p.paths)
        )
        if "copilot" in user.tools:
            for path in p.paths:
                here |= set(copilot.installed(home, path))
        missing |= {k for k in p.skills if not routing.is_pattern(k)} - here
    if missing:
        line("warn", "skill.not_installed", ", ".join(sorted(missing)))
    for path in _missing_places(user):
        line("warn", "place.missing", f"{path} does not exist")
    for target in routing.repo_targets(home, repo):
        local = target / ".claude" / "settings.local.json"
        if target.is_dir() and _tracked_local(target):
            line("FAIL", "repo.local_tracked", f"{local}: tracked by git")
        elif _git_ok(target, "rev-parse", "--is-inside-work-tree") and not _git_ok(
            target, "check-ignore", "-q", ".claude/settings.local.json"
        ):
            line("warn", "repo.local_ignored", f"{target}: git does not ignore it")
    return summary()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sync = sub.add_parser("sync")
    sync.add_argument("--repo")
    sync.add_argument("--dry-run", action="store_true")
    sync.add_argument("--discard", action="store_true")
    imp = sub.add_parser("import")
    imp.add_argument("--repo")
    imp.add_argument("--place", action="store_true")
    check = sub.add_parser("check")
    check.add_argument("--repo")
    args = parser.parse_args()
    if args.cmd == "import" and args.place and args.repo is None:
        parser.error("--place needs --repo")
    return {"sync": cmd_sync, "import": cmd_import, "check": cmd_check}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
