#!/usr/bin/env python3
"""Read and write only what the skill routing render owns.

The owned parts are one key in a JSON settings file, the marked memory block in a markdown file,
and the fingerprint record of the last render. Every other byte stays as it is.
"""

import hashlib
import json
from pathlib import Path

BEGIN = "<!-- x442-skill-routing:begin -->"
END = "<!-- x442-skill-routing:end -->"
RECORD = Path(".agents") / "skills.rendered.json"


def _load(settings: Path) -> dict:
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
    value = _load(settings).get(key, {})
    return value if isinstance(value, dict) else {}


def write_key(settings: Path, key: str, value: dict, dry_run: bool) -> bool:
    data = _load(settings)
    if data.get(key, {}) == value:
        return False
    if value:
        data[key] = value
    else:
        data.pop(key, None)
    if not dry_run:
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return True


def memory_line(memory: dict[str, str] | None) -> str | None:
    if memory is None:
        return None
    parts = [
        f"{key} uses {'no tool' if tool == 'none' else tool}."
        for key, tool in sorted(memory.items())
    ]
    parts = [parts[0]] + [p[0].upper() + p[1:] for p in parts[1:]] if parts else []
    return "Memory: " + " ".join(parts)


def _split(text: str) -> tuple[str, str, str] | None:
    start = text.find(BEGIN)
    inner_end = text.find(END, start)
    if start < 0 or inner_end < 0:
        return None
    inner = text[start + len(BEGIN) : inner_end].strip()
    end = inner_end + len(END)
    if text[end : end + 1] == "\n":
        end += 1
    return text[:start], inner, text[end:]


def read_block(md: Path) -> str | None:
    parts = _split(md.read_text()) if md.is_file() else None
    return parts[1] if parts else None


def write_block(md: Path, line: str | None, dry_run: bool) -> bool:
    text = md.read_text() if md.is_file() else ""
    parts = _split(text)
    block = f"{BEGIN}\n{line}\n{END}\n" if line is not None else ""
    if parts:
        before, current, after = parts
        if line == current:
            return False
        if line is None and not after and before.endswith("\n\n"):
            before = before[:-1]
        new = before + block + after
    else:
        if line is None:
            return False
        sep = "" if not text else ("\n" if text.endswith("\n") else "\n\n")
        new = text + sep + block
    if not dry_run:
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_text(new)
    return True


def fingerprint(value: object) -> str:
    canon = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode()).hexdigest()[:16]


def load_record(home: Path) -> dict[str, str]:
    path = home / RECORD
    return json.loads(path.read_text()) if path.is_file() else {}


def save_record(home: Path, record: dict[str, str]) -> None:
    path = home / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(sorted(record.items())), indent=2) + "\n")
