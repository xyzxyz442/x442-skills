#!/usr/bin/env python3
"""Resolve the .agents/skills.json cascade into the values each target must hold.

Pure: reads layer files and skill folders, writes nothing. See SKILL.md for the cascade and the
resolution rule.
"""

import json
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

STATES = ("on", "off", "name-only", "user-invocable-only")
LAYER_FILE = Path(".agents") / "skills.json"
_KEYS = {
    "user": {"skills", "memory", "places"},
    "workspace": {"skills", "plugins"},
    "repo": {"skills", "plugins"},
}
_PLACE_KEYS = {"paths", "skills", "plugins"}


class LayerError(ValueError):
    """A layer file that cannot be used. The message starts with the file path."""


@dataclass
class Place:
    paths: list[Path]
    skills: dict[str, str] = field(default_factory=dict)
    plugins: dict[str, bool] = field(default_factory=dict)


@dataclass
class Layer:
    path: Path
    kind: str
    skills: dict[str, str] = field(default_factory=dict)
    plugins: dict[str, bool] = field(default_factory=dict)
    memory: dict[str, str] | None = None
    places: list[Place] = field(default_factory=list)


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


def parse_place(path: Path, data: object, home: Path) -> Place:
    if not isinstance(data, dict) or set(data) - _PLACE_KEYS:
        raise LayerError(f"{path}: a place entry takes only {sorted(_PLACE_KEYS)}")
    paths = []
    for raw in data.get("paths", []):
        if not isinstance(raw, str) or not raw.startswith(("~", "/")):
            raise LayerError(f"{path}: place path '{raw}' must start with ~ or /")
        expanded = home / raw[2:] if raw.startswith("~/") else Path(raw)
        paths.append(_norm(expanded) if raw != "~" else _norm(home))
    return Place(
        paths,
        _skills(path, data.get("skills", {})),
        _plugins(path, data.get("plugins", {})),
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
    return Layer(
        path,
        kind,
        _skills(path, data.get("skills", {})),
        _plugins(path, data.get("plugins", {})),
        memory,
        [parse_place(path, p, home) for p in places],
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
                layers.append(Layer(user.path, "place", place.skills, place.plugins))
    if target != home and (target / LAYER_FILE).is_file():
        layers.append(load_layer(target / LAYER_FILE, "repo", home))
    return layers


def resolve_user(home: Path) -> dict[str, str]:
    user = user_layer(home)
    if not user:
        return {}
    expanded = expand(user.skills, installed_skills(home / ".claude" / "skills"))
    return {k: v for k, v in sorted(expanded.items()) if v != "on"}


def resolve_repo(target: Path, home: Path) -> tuple[dict[str, str], dict[str, bool]]:
    installed = installed_skills(
        home / ".claude" / "skills", target / ".claude" / "skills"
    )
    skills: dict[str, str] = {}
    plugins: dict[str, bool] = {}
    for layer in cascade(target, home):
        skills.update(expand(layer.skills, installed))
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
