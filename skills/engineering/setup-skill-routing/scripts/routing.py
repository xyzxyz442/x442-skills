#!/usr/bin/env python3
"""Resolve the .agents/skills.json cascade into the values each target must hold.

Pure: reads layer files and skill folders, writes nothing. See SKILL.md for the cascade and the
resolution rule.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

STATES = ("on", "off", "name-only", "user-invocable-only")
TOOLS = ("claude", "copilot")
LAYER_FILE = Path(".agents") / "skills.json"
_KEYS = {
    "user": {"skills", "memory", "places", "packs", "tools"},
    "workspace": {"skills", "plugins", "packs"},
    "repo": {"skills", "plugins", "packs"},
}
_PLACE_KEYS = {"paths", "skills", "plugins", "packs"}
_PACK_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
POINTER_PREFIX = "pack-"


class LayerError(ValueError):
    """A layer file that cannot be used. The message starts with the file path."""


@dataclass
class PackDef:
    skills: list[str]
    description: str | None = None


@dataclass
class Pointer:
    """One pack pointer to render: the pack, its globs, and each member's SKILL.md."""

    name: str
    globs: list[str]
    description: str | None
    members: list[tuple[str, Path]]


@dataclass
class Place:
    paths: list[Path]
    skills: dict[str, str] = field(default_factory=dict)
    plugins: dict[str, bool] = field(default_factory=dict)
    packs: dict[str, list[str] | bool] = field(default_factory=dict)


@dataclass
class Layer:
    path: Path
    kind: str
    skills: dict[str, str] = field(default_factory=dict)
    plugins: dict[str, bool] = field(default_factory=dict)
    memory: dict[str, str] | None = None
    places: list[Place] = field(default_factory=list)
    packs: dict = field(default_factory=dict)
    tools: tuple[str, ...] = ("claude",)


def _norm(path: Path) -> Path:
    return path.expanduser().resolve()


def _skills(path: Path, data: object) -> dict[str, str]:
    if not isinstance(data, dict):
        raise LayerError(f"{path}: 'skills' must be an object")
    for name, state in data.items():
        if ":" in name:
            raise LayerError(
                f"{path}: '{name}' is a plugin skill; skillOverrides cannot reach it, use plugins"
            )
        if state not in STATES:
            raise LayerError(
                f"{path}: '{name}' has state '{state}', expected one of {STATES}"
            )
    return dict(data)


def _plugins(path: Path, data: object) -> dict[str, bool]:
    if not isinstance(data, dict) or any(v is not False for v in data.values()):
        raise LayerError(f"{path}: 'plugins' must map plugin ids to false")
    return dict(data)


def _tools(path: Path, data: object) -> tuple[str, ...]:
    if (
        not isinstance(data, list)
        or "claude" not in data
        or any(tool not in TOOLS for tool in data)
    ):
        raise LayerError(
            f"{path}: 'tools' must be a list of {list(TOOLS)} that holds 'claude'"
        )
    return tuple(data)


def _pack_name(path: Path, name: object) -> None:
    if not isinstance(name, str) or not _PACK_NAME.fullmatch(name):
        raise LayerError(f"{path}: pack name '{name}' must be lowercase kebab-case")


def _pack_defs(path: Path, data: object) -> dict[str, PackDef]:
    if not isinstance(data, dict):
        raise LayerError(f"{path}: 'packs' must be an object")
    out = {}
    for name, entry in data.items():
        _pack_name(path, name)
        if isinstance(entry, list):
            raise LayerError(
                f"{path}: pack '{name}' in the user layer is a definition with 'skills' "
                "and 'description'; a list of globs belongs in a place, workspace or "
                "repo layer"
            )
        if not isinstance(entry, dict) or set(entry) - {"skills", "description"}:
            raise LayerError(
                f"{path}: pack '{name}' takes only 'skills' and 'description'"
            )
        skills = entry.get("skills")
        if (
            not isinstance(skills, list)
            or not skills
            or not all(isinstance(s, str) and s for s in skills)
        ):
            raise LayerError(f"{path}: pack '{name}' needs a non-empty 'skills' list")
        if any(s.startswith(POINTER_PREFIX) for s in skills):
            raise LayerError(
                f"{path}: pack '{name}' lists a {POINTER_PREFIX}* skill; that name is "
                "kept for pointers"
            )
        description = entry.get("description")
        if description is not None and not isinstance(description, str):
            raise LayerError(f"{path}: pack '{name}' description must be text")
        out[name] = PackDef(list(skills), description)
    return out


def _pack_globs(path: Path, data: object) -> dict[str, list[str] | bool]:
    if not isinstance(data, dict):
        raise LayerError(f"{path}: 'packs' must be an object")
    for name, globs in data.items():
        _pack_name(path, name)
        if globs is False:
            continue
        if (
            not isinstance(globs, list)
            or not globs
            or not all(isinstance(g, str) and g and ":" not in g for g in globs)
        ):
            raise LayerError(
                f"{path}: pack '{name}' takes a non-empty list of globs without ':', "
                "or false"
            )
    return dict(data)


def parse_place(path: Path, data: object, home: Path) -> Place:
    if not isinstance(data, dict) or set(data) - _PLACE_KEYS:
        raise LayerError(f"{path}: a place entry takes only {sorted(_PLACE_KEYS)}")
    raw_paths = data.get("paths", [])
    if not isinstance(raw_paths, list):
        raise LayerError(f"{path}: a place entry's 'paths' must be a list")
    paths = []
    for raw in raw_paths:
        if not isinstance(raw, str) or not raw.startswith(("~", "/")):
            raise LayerError(f"{path}: place path '{raw}' must start with ~ or /")
        expanded = home / raw[2:] if raw.startswith("~/") else Path(raw)
        paths.append(_norm(expanded) if raw != "~" else _norm(home))
    return Place(
        paths,
        _skills(path, data.get("skills", {})),
        _plugins(path, data.get("plugins", {})),
        _pack_globs(path, data.get("packs", {})),
    )


def load_layer(path: Path, kind: str, home: Path) -> Layer:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise LayerError(f"{path}: {exc}") from None
    if not isinstance(data, dict):
        raise LayerError(f"{path}: the top level must be an object")
    extra = set(data) - _KEYS[kind]
    if extra:
        raise LayerError(f"{path}: {sorted(extra)} not allowed in a {kind} layer")
    memory = data.get("memory")
    if memory is not None and not (
        isinstance(memory, dict) and all(isinstance(v, str) for v in memory.values())
    ):
        raise LayerError(f"{path}: 'memory' must map capabilities to tool names")
    places = data.get("places", [])
    if not isinstance(places, list):
        raise LayerError(f"{path}: 'places' must be a list")
    packs = (_pack_defs if kind == "user" else _pack_globs)(path, data.get("packs", {}))
    if kind == "user" and packs:
        user_dir = home / ".claude" / "skills"
        clash = sorted(
            n for n in installed_skills(user_dir) if n.startswith(POINTER_PREFIX)
        )
        if clash:
            raise LayerError(
                f"{user_dir}: {', '.join(clash)} uses the {POINTER_PREFIX} prefix, "
                "which is kept for pack pointers; rename it"
            )
    return Layer(
        path,
        kind,
        _skills(path, data.get("skills", {})),
        _plugins(path, data.get("plugins", {})),
        memory,
        [parse_place(path, p, home) for p in places],
        packs,
        _tools(path, data.get("tools", ["claude"])),
    )


def installed_skills(*dirs: Path) -> set[str]:
    names = set()
    for d in dirs:
        if d.is_dir():
            names.update(
                e.name for e in d.iterdir() if e.is_dir() and not e.name.startswith(".")
            )
    return names


def is_pattern(key: str) -> bool:
    return any(c in key for c in "*?[")


def expand(skills: dict[str, str], installed: set[str]) -> dict[str, str]:
    patterns = sorted((k for k in skills if is_pattern(k)), key=len, reverse=True)
    out = {k: v for k, v in skills.items() if not is_pattern(k)}
    for name in installed - out.keys():
        if name.startswith(POINTER_PREFIX):
            continue
        for pattern in patterns:
            if fnmatchcase(name, pattern):
                out[name] = skills[pattern]
                break
    return out


def user_layer(home: Path) -> Layer | None:
    path = home / LAYER_FILE
    return load_layer(path, "user", home) if path.is_file() else None


def cascade(target: Path, home: Path) -> list[Layer]:
    home, target = _norm(home), _norm(target)
    layers = []
    user = user_layer(home)
    if user:
        layers.append(user)
    for parent in reversed(target.parents):
        if parent != home and (parent / LAYER_FILE).is_file():
            layers.append(load_layer(parent / LAYER_FILE, "workspace", home))
    if user:
        for place in user.places:
            if target in place.paths:
                layers.append(
                    Layer(
                        user.path,
                        "place",
                        place.skills,
                        place.plugins,
                        packs=place.packs,
                    )
                )
    if target != home and (target / LAYER_FILE).is_file():
        layers.append(load_layer(target / LAYER_FILE, "repo", home))
    return layers


def resolve_user(home: Path) -> dict[str, str]:
    user = user_layer(home)
    if not user:
        return {}
    expanded = expand(user.skills, installed_skills(home / ".claude" / "skills"))
    return {k: v for k, v in sorted(expanded.items()) if v != "on"}


def _repo_installed(target: Path, home: Path) -> set[str]:
    return installed_skills(home / ".claude" / "skills", target / ".claude" / "skills")


def repo_states(
    target: Path, home: Path, installed: set[str] | None = None
) -> dict[str, str]:
    """Each named or matched skill's state in `target`. A skill absent here is `on`.

    `installed` is the set of skill folders that patterns expand to; None means the folders that
    Claude Code reads.
    """
    if installed is None:
        installed = _repo_installed(target, home)
    skills: dict[str, str] = {}
    for layer in cascade(target, home):
        skills.update(expand(layer.skills, installed))
    return skills


def resolve_repo(target: Path, home: Path) -> tuple[dict[str, str], dict[str, bool]]:
    skills = repo_states(target, home)
    plugins: dict[str, bool] = {}
    for layer in cascade(target, home):
        plugins.update(layer.plugins)
    user = resolve_user(home)
    diff = {k: v for k, v in sorted(skills.items()) if v != user.get(k, "on")}
    return diff, dict(sorted(plugins.items()))


def repo_targets(home: Path, current: Path | None) -> list[Path]:
    user = user_layer(home)
    found: list[Path] = []
    for place in user.places if user else []:
        for path in place.paths:
            if path.is_dir() and path not in found:
                found.append(path)
    if current is not None:
        current = _norm(current)
        if current not in found and any(
            layer.kind != "user" for layer in cascade(current, home)
        ):
            found.append(current)
    return found


def resolve_packs(
    target: Path, home: Path
) -> tuple[list[Pointer], list[tuple[str, str]]]:
    """The pointers `target` needs, sorted by pack, and (check_id, message) warnings."""
    home, target = _norm(home), _norm(target)
    user_dir, repo_dir = home / ".claude" / "skills", target / ".claude" / "skills"
    layers = cascade(target, home)
    defs = next((layer.packs for layer in layers if layer.kind == "user"), {})
    globs: dict[str, list[str]] = {}
    for layer in layers:
        if layer.kind == "user":
            continue
        for name, value in layer.packs.items():
            if value is False:
                globs.pop(name, None)
            else:
                globs[name] = list(value)
    installed = {
        n
        for n in installed_skills(user_dir, repo_dir)
        if not n.startswith(POINTER_PREFIX)
    }
    pointers, warnings = [], []
    for name in sorted(globs):
        pack = defs.get(name)
        if pack is None:
            warnings.append(
                ("pack.undefined", f"{target}: pack '{name}' is not defined; skipped")
            )
            continue
        names = sorted(expand({s: "on" for s in pack.skills}, installed))
        members = []
        for pattern in pack.skills:
            if is_pattern(pattern) and not any(
                fnmatchcase(n, pattern) for n in installed
            ):
                warnings.append(
                    (
                        "pack.member_missing",
                        f"{target}: {pattern} of pack '{name}' matches no installed skill",
                    )
                )
        for member in names:
            found = next(
                (
                    d / member / "SKILL.md"
                    for d in (user_dir, repo_dir)
                    if (d / member / "SKILL.md").is_file()
                ),
                None,
            )
            if found is None:
                warnings.append(
                    (
                        "pack.member_missing",
                        f"{target}: {member} of pack '{name}' has no SKILL.md",
                    )
                )
            else:
                members.append((member, found))
        if not members:
            warnings.append(
                (
                    "pack.empty",
                    f"{target}: pack '{name}' has no installed member; no pointer",
                )
            )
            continue
        pointers.append(Pointer(name, globs[name], pack.description, members))
    return pointers, warnings
