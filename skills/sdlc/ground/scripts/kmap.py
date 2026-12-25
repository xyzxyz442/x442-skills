"""The vault map — which knowledge vaults exist, and which of them a folder may read.

The map is one file outside every repo, `~/.agents/knowledge.json`. A vault name is a setting: the
owner picks it, and no rule here looks at a name. The rules look at the level of the vault. An old
name in `aliases` still resolves, so a rename does not break the links that pages hold.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

LEVELS = ("public", "internal", "confidential", "restricted")
# The presets that exist today, with the default level of a page in the vault.
PRESETS = {"public": "public", "internal": "internal"}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")

_TOP = {"vaults", "places", "exclude", "blocked_terms"}


class MapError(Exception):
    """The map is missing or wrong. The message names the part."""


def home() -> Path:
    return Path(os.path.expanduser("~"))


def map_path() -> Path:
    return home() / ".agents" / "knowledge.json"


def rank(level: object) -> int:
    """The index of a level in LEVELS. An unknown value counts as `restricted`."""
    word = level.strip().casefold() if isinstance(level, str) else ""
    return LEVELS.index(word) if word in LEVELS else len(LEVELS) - 1


def resolve(data: dict, name: str) -> str | None:
    """The vault that a name or an old name stands for."""
    want = name.casefold()
    for vault, spec in data["vaults"].items():
        if want in (n.casefold() for n in (vault, *spec["aliases"])):
            return vault
    return None


def _object(value: object, where: str, keys: set[str] | None = None) -> dict:
    if not isinstance(value, dict):
        raise MapError(f"{where} must be an object")
    for key in value:
        if keys is not None and key not in keys:
            raise MapError(f"{where} has an unknown key: {key}")
    return value


def _strings(value: object, where: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise MapError(f"{where} must be a list of strings")
    return value


def _path(value: object, where: str) -> Path:
    path = Path(os.path.expanduser(value)) if isinstance(value, str) else None
    if path is None or not path.is_absolute():
        raise MapError(f"{where} must be a full path, or start with ~/")
    return path.resolve()


def _level(value: object, where: str) -> str:
    word = value.strip().casefold() if isinstance(value, str) else value
    if word not in LEVELS:
        raise MapError(f"{where} has an unknown level: {value}")
    return word


def _vaults(raw: object) -> dict:
    out: dict = {}
    seen: set[str] = set()
    for name, spec in _object(raw, "vaults").items():
        where = f"vaults.{name}"
        _object(spec, where, {"path", "level", "aliases"})
        aliases = _strings(spec.get("aliases", []), f"{where}.aliases")
        for n in (name, *aliases):
            if not NAME.fullmatch(n):
                raise MapError(
                    f"vault name {n!r}: use letters, digits, `-` and `_` only"
                )
            if n.casefold() in seen:
                raise MapError(f"vault name {n!r} is used twice")
            seen.add(n.casefold())
        level = _level(spec.get("level"), f"{where}.level")
        if level == "restricted":
            raise MapError(f"{where}: a sealed vault never goes in this map")
        path = _path(spec.get("path"), f"{where}.path")
        for other, o in out.items():
            if path == o["path"] or path in o["path"].parents:
                raise MapError(f"the folder of {other} is inside the folder of {name}")
            if o["path"] in path.parents:
                raise MapError(f"the folder of {name} is inside the folder of {other}")
        out[name] = {"path": path, "level": level, "aliases": aliases}
    return out


def load(path: Path) -> dict:
    """The checked map. Every path is full, and every vault goes by its current name."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise MapError(f"there is no map at {path}: run init") from None
    except ValueError as e:
        raise MapError(f"{path} is not valid JSON: {e}") from None
    except OSError as e:
        raise MapError(f"cannot read {path}: {e.strerror}") from None
    _object(raw, "the map", _TOP)
    data: dict = {"vaults": _vaults(raw.get("vaults", {})), "places": [], "exclude": {}}

    def vault(name: str, where: str) -> str:
        found = resolve(data, name)
        if found is None:
            raise MapError(f"{where} names an unknown vault: {name}")
        return found

    places = raw.get("places", [])
    if not isinstance(places, list):
        raise MapError("places must be a list")
    seen: set[Path] = set()
    for i, entry in enumerate(places):
        where = f"places[{i}]"
        _object(entry, where, {"paths", "read", "write"})
        paths = [
            _path(p, f"{where}.paths")
            for p in _strings(entry.get("paths"), f"{where}.paths")
        ]
        for p in paths:
            if p in seen:
                raise MapError(f"{where}: the folder {p} is in the map twice")
            seen.add(p)
        read = {}
        for name, level in _object(entry.get("read"), f"{where}.read").items():
            word = _level(level, f"{where}.read.{name}")
            if word == "restricted":
                raise MapError(f"{where}.read.{name}: no folder may read restricted")
            found = vault(name, f"{where}.read")
            if found in read:
                raise MapError(f"{where}.read has two names for the vault {found}")
            read[found] = word
        write = entry.get("write")
        if write is not None:
            if not isinstance(write, str) or vault(write, f"{where}.write") not in read:
                raise MapError(f"{where}.write must also be in {where}.read")
            write = resolve(data, write)
        data["places"].append({"paths": paths, "read": read, "write": write})
    for name, patterns in _object(raw.get("exclude", {}), "exclude").items():
        data["exclude"][vault(name, "exclude")] = _strings(patterns, f"exclude.{name}")
    blocked = raw.get("blocked_terms")
    data["blocked_terms"] = blocked and _path(blocked, "blocked_terms")
    return data


def _main_checkout(cwd: Path) -> Path:
    """In a linked git worktree, the same folder in the main checkout. Otherwise `cwd`."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    cmd = ["git", "rev-parse", "--path-format=absolute"]
    cmd += ["--git-dir", "--git-common-dir", "--show-toplevel"]
    try:
        r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    except OSError:
        return cwd
    lines = r.stdout.splitlines()
    if r.returncode != 0 or len(lines) != 3:
        return cwd
    git_dir, common, top = (Path(x).resolve() for x in lines)
    # A bare repo has no main checkout, so its worktree stands for itself.
    if git_dir == common or common.name != ".git":
        return cwd
    try:
        return common.parent / cwd.relative_to(top)
    except ValueError:
        return common.parent


def _same(a: Path, b: Path) -> bool:
    if a == b:
        return True
    try:
        return a.samefile(b)
    except OSError:
        return False


def place(data: dict, cwd: Path) -> dict | None:
    """What a folder may read and write. The nearest mapped folder decides alone."""
    here = _main_checkout(cwd.resolve())
    for folder in (here, *here.parents):
        for entry in data["places"]:
            if any(_same(p, folder) for p in entry["paths"]):
                return {"read": entry["read"], "write": entry["write"]}
    return None
