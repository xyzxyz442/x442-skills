#!/usr/bin/env python3
"""Read and write only what the skill routing render owns.

The owned parts are one key in a JSON settings file, the marked memory block in a markdown file,
and the fingerprint record of the last render. Every other byte stays as it is.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
from pathlib import Path

# Same marker shape as every other managed-block splice under skills/ (the agents-md-blocks
# harness holds them to one behavior). BEGIN is open-ended, so the begin line can carry a note.
BEGIN = "<!-- skill-routing:begin"
END = "<!-- skill-routing:end -->"
OPEN = f"{BEGIN} (managed by x442-setup-skill-routing; edit ~/.agents/skills.json) -->"
RECORD = Path(".agents") / "skills.rendered.json"


def _write(path: Path, text: str) -> None:
    """Replace `path` atomically: a crash leaves the old file or the new one, never half of one.

    A symlinked file (a dotfiles checkout) is written through: the link stays, its target changes.
    The temporary file is the only file this ever removes, and only when the write failed.
    """
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(text)
        if target.exists():
            os.chmod(tmp, stat.S_IMODE(target.stat().st_mode))
        os.replace(tmp, target)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise


def load_json(settings: Path) -> dict:
    """The JSON object in `settings`, or {} when there is no file. Errors name the file."""
    if not settings.is_file():
        return {}
    try:
        data = json.loads(settings.read_text())
    except ValueError as exc:
        raise ValueError(f"{settings}: {exc}") from None
    if not isinstance(data, dict):
        raise ValueError(f"{settings}: the top level must be an object")
    return data


def read_key(settings: Path, key: str) -> dict:
    value = load_json(settings).get(key, {})
    return value if isinstance(value, dict) else {}


def read_list(settings: Path, key: str) -> list[str]:
    """The sorted list of text at `key`, or [] when it is absent. Another shape is refused."""
    value = load_json(settings).get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError(f"{settings}: '{key}' must be a list of text")
    return sorted(value)


def _indent(settings: Path) -> str:
    """The indent of the first indented line, so a rewrite keeps the file's own style."""
    if settings.is_file():
        for line in settings.read_text().splitlines()[1:]:
            body = line.lstrip(" \t")
            if body:
                return line[: len(line) - len(body)] or "  "
    return "  "


def write_key(settings: Path, key: str, value: dict | list, dry_run: bool) -> bool:
    data = load_json(settings)
    if data.get(key, type(value)()) == value:
        return False
    if value:
        data[key] = value
    else:
        data.pop(key, None)
    if not dry_run:
        text = json.dumps(data, indent=_indent(settings), ensure_ascii=False)
        _write(settings, text + "\n")
    return True


def read_pointer(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def write_pointer(path: Path, text: str | None, dry_run: bool) -> bool:
    """Write a pack pointer, or remove it when `text` is None.

    A removal deletes only this one named file, then its folder when nothing else is left in it
    (ADR 0028). The caller removes only a pointer the render recorded.
    """
    if read_pointer(path) == text:
        return False
    if dry_run:
        return True
    if text is not None:
        _write(path, text)
        return True
    path.unlink()
    if not any(path.parent.iterdir()):
        path.parent.rmdir()
    return True


def memory_line(memory: dict[str, str] | None) -> str | None:
    if not memory:
        return None
    parts = [
        f"{key} uses {'no tool' if tool == 'none' else tool}."
        for key, tool in sorted(memory.items())
    ]
    parts = [parts[0]] + [p[0].upper() + p[1:] for p in parts[1:]]
    return "Memory: " + " ".join(parts)


def splice(existing: str, block: str) -> str:
    """Put `block` in place of the managed block in `existing`, or append it after one blank line.

    The same contract as the AGENTS.md splices: the separator above a sibling block below is owned
    here, so a re-run is byte-stable. Raises ValueError on unpaired or repeated markers.
    """
    n_begin, n_end = existing.count(BEGIN), existing.count(END)
    if n_begin != n_end or n_begin > 1:
        raise ValueError(
            f"malformed skill-routing block ({n_begin} begin / {n_end} end markers)"
        )
    if n_begin == 0:
        sep = (
            ""
            if existing.endswith("\n\n")
            else ("\n" if existing.endswith("\n") else "\n\n")
        )
        return (existing + sep + block) if existing.strip() else block
    head = existing[: existing.index(BEGIN)]
    rest = existing[existing.index(END) + len(END) :].lstrip("\n")
    return head + block.rstrip("\n") + "\n" + ("\n" + rest if rest else "")


def _split(text: str, md: Path) -> tuple[str, str, str] | None:
    n_begin, n_end = text.count(BEGIN), text.count(END)
    if n_begin != n_end or n_begin > 1:
        raise ValueError(
            f"{md}: malformed skill-routing block ({n_begin} begin / {n_end} end markers); "
            "fix it by hand"
        )
    if not n_begin:
        return None
    start, inner_end = text.index(BEGIN), text.index(END)
    inner = text[text.find("\n", start) + 1 : inner_end].strip()
    end = inner_end + len(END)
    if text[end : end + 1] == "\n":
        end += 1
    return text[:start], inner, text[end:]


def read_block(md: Path) -> str | None:
    parts = _split(md.read_text(), md) if md.is_file() else None
    return parts[1] if parts else None


def write_block(md: Path, line: str | None, dry_run: bool) -> bool:
    text = md.read_text() if md.is_file() else ""
    parts = _split(text, md)
    if line is None:
        if not parts:
            return False
        before, _, after = parts
        if before.endswith("\n\n") and (not after or after.startswith("\n")):
            before = before[:-1]
        new = before + after
    else:
        if parts and parts[1] == line:
            return False
        new = splice(text, f"{OPEN}\n{line}\n{END}\n")
    if not dry_run:
        _write(md, new)
    return True


def fingerprint(value: object) -> str:
    canon = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode()).hexdigest()[:16]


def load_record(home: Path) -> dict[str, str]:
    return load_json(home / RECORD)


def save_record(home: Path, record: dict[str, str]) -> None:
    _write(home / RECORD, json.dumps(dict(sorted(record.items())), indent=2) + "\n")


def _selftest() -> int:
    """python3 owned.py --selftest — the splice contract the agents-md-blocks harness checks."""
    block = f"{OPEN}\nMemory: recall uses claude-mem.\n{END}\n"
    sibling = "<!-- other:begin -->\nx\n<!-- other:end -->\n"
    cases = []
    once = splice("Prose.\n", block)
    cases.append(("append after one blank line", once == "Prose.\n\n" + block))
    cases.append(("re-splice is byte-stable", splice(once, block) == once))
    above = splice(block + sibling, block)
    cases.append(
        ("a sibling below keeps one blank line", above == block + "\n" + sibling)
    )
    try:
        splice(f"{BEGIN} -->\n", block)
        cases.append(("unpaired markers are refused", False))
    except ValueError:
        cases.append(("unpaired markers are refused", True))
    failed = [name for name, ok in cases if not ok]
    for name in failed:
        print(f"FAIL {name}")
    print(f"owned.py selftest: {len(cases) - len(failed)} passed, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__" and "--selftest" in sys.argv:
    sys.exit(_selftest())
