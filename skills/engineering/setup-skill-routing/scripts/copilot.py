#!/usr/bin/env python3
"""Work out which skill names GitHub Copilot must hide, and in which settings file.

Reads only. Copilot matches the `name` in a SKILL.md, not its folder, and takes no pattern. Its
user, repo and local lists are a union, so a repo cannot show a name that the user file hides.
See SKILL.md, section "GitHub Copilot".
"""

from __future__ import annotations

import json
from pathlib import Path

import pointer
import routing

KEY = "disabledSkills"
IGNORE = ".github/copilot/settings.local.json"
_HOME_ROOTS = (".copilot/skills", ".agents/skills")
_REPO_ROOTS = (".github/skills", ".agents/skills", ".claude/skills")


def user_file(home: Path) -> Path:
    return home / ".copilot" / "settings.json"


def local_file(repo: Path) -> Path:
    return repo / IGNORE


def installed(home: Path, repo: Path | None) -> dict[str, set[str]]:
    """Each skill folder that Copilot reads, with the names its SKILL.md files declare."""
    roots = [home / root for root in _HOME_ROOTS]
    if repo is not None:
        roots += [repo / root for root in _REPO_ROOTS]
    out: dict[str, set[str]] = {}
    for root in roots:
        for folder in routing.installed_skills(root):
            skill_md = root / folder / "SKILL.md"
            if folder.startswith(routing.POINTER_PREFIX) or not skill_md.is_file():
                continue
            name = pointer.read_field(skill_md, "name") or folder
            out.setdefault(folder, set()).add(name)
    return out


def unrecognized(home: Path, repo: Path | None, names: list[str]) -> list[str]:
    """The `names` that no skill folder declares, such as a built-in or a plugin skill."""
    if not names:
        return []
    found = installed(home, repo).values()
    declared = {name.casefold() for folder in found for name in folder}
    return [name for name in names if name.casefold() not in declared]


def _hidden(home: Path, repo: Path | None) -> set[str]:
    """The declared names whose folders are all `off` in `repo`, or in the user layer for None.

    The user file rules every folder, so a place entry for the home folder must not fill it.
    """
    folders = installed(home, repo)
    if repo is None:
        user = routing.user_layer(home)
        states = routing.expand(user.skills if user else {}, set(folders))
    else:
        states = routing.repo_states(repo, home, set(folders))
    hidden: set[str] = set()
    shown: set[str] = set()
    for folder, names in folders.items():
        (hidden if states.get(folder) == "off" else shown).update(names)
    # Copilot ignores letter case when it matches an entry.
    visible = {name.casefold() for name in shown}
    return {name for name in hidden if name.casefold() not in visible}


def resolve(home: Path, targets: list[Path]) -> tuple[list[str], dict[Path, list[str]]]:
    """The names for the user file, and the names that each target adds to them."""
    hidden = {target: _hidden(home, target) for target in targets}
    user = _hidden(home, None).intersection(*hidden.values())
    return sorted(user), {t: sorted(names - user) for t, names in hidden.items()}


def trusted(home: Path) -> list[Path]:
    """The folders that Copilot trusts. The file is Copilot's own, so this never writes it."""
    try:
        text = (home / ".copilot" / "config.json").read_text(encoding="utf-8")
        lines = [x for x in text.splitlines() if not x.lstrip().startswith("//")]
        folders = json.loads("\n".join(lines)).get("trustedFolders", [])
        return [Path(f).resolve() for f in folders]
    except (OSError, ValueError, AttributeError, TypeError):
        return []


def is_trusted(folder: Path, folders: list[Path]) -> bool:
    return any(folder == f or f in folder.parents for f in folders)
