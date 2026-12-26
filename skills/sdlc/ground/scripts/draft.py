"""The draft check — what a session opened, and which draft may reach a vault.

`record` notes the vault and the level of each page that a session opens. `check` reads a draft
and gives every reason to refuse it. It never prints a blocked term or a credential. The check is
a guide for an agent that follows it. The owner's yes is the real check.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import string
import subprocess
import unicodedata
from collections.abc import Mapping
from pathlib import Path

import kmap
import pages

REQUIRED = ("title", "type", "status", "created", "updated")
KINDS = ("concept", "preference")
SESSION_VARS = ("CLAUDE_CODE_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID")
# `NAME#` and the start of a page. The names of the map are tested first, then any `#KB-` link.
LINK = re.compile(r"([A-Za-z0-9][A-Za-z0-9_-]*)#(KB-[0-9a-z]{6})?(?=[^\s#]|\b)")


def session_id(env: Mapping[str, str]) -> str | None:
    return next((env[v] for v in SESSION_VARS if env.get(v)), None)


def _session_file(session: str) -> Path:
    name = hashlib.sha256(session.encode()).hexdigest() + ".jsonl"
    return kmap.home() / ".agents" / "knowledge" / "sessions" / name


def record(session: str, vault: str, level: str) -> None:
    """Note that this session opened a page. One write per row, so parallel rows all stay."""
    f = _session_file(session)
    f.parent.mkdir(parents=True, exist_ok=True)
    row = json.dumps({"vault": vault, "level": level}) + "\n"
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, row.encode())
    finally:
        os.close(fd)


def opened(session: str) -> list[tuple[str, str]]:
    """The vault and level of each page this session opened. A damaged row counts as restricted."""
    try:
        text = _session_file(session).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return []
    out = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
            out.append((str(row["vault"]), str(row["level"])))
        except (ValueError, KeyError, TypeError):
            out.append(("", "restricted"))
    return out


def new_id(data: dict, vault: str) -> str:
    used = {p.id for p in pages.scan(vault, data)}
    letters = string.digits + string.ascii_lowercase
    while True:
        got = "KB-" + "".join(secrets.choice(letters) for _ in range(6))
        if got not in used:
            return got


def find_scanner(env: Mapping[str, str]) -> Path | None:
    for var in ("CLAUDE_PROJECT_DIR", "HOME"):
        if env.get(var):
            f = Path(env[var], ".claude", "bin", "secret-scan")
            if f.is_file():
                return f
    return None


def _fold_line(line: str) -> str:
    """One form for text that reads the same. Invisible format characters go away."""
    text = unicodedata.normalize("NFKC", line).casefold()
    return "".join(c for c in text if unicodedata.category(c) != "Cf")


def _term(raw: str) -> re.Pattern[str]:
    """A blocked term. Spaces, line breaks, `-` and `_` between its words do not matter.

    A Latin term of up to three characters matches a whole word only. As a part of a word it would
    refuse most drafts. Other scripts can write no space between words, so they get no such rule.
    """
    term = _fold_line(raw).strip()
    words = [w for w in re.split(r"[\s_-]+", term) if w] or [term]
    text = r"[\s_-]*".join(map(re.escape, words))
    if len(term) <= 3 and all(c <= "\u024f" for c in term):
        text = rf"(?<![a-z\u00df-\u024f]){text}(?![a-z\u00df-\u024f])"
    return re.compile(text)


def blocked(data: dict, public: bool, text: str) -> tuple[list[str], list[str]]:
    f = data["blocked_terms"]
    try:
        raw = f.read_text(encoding="utf-8").splitlines() if f else None
    except FileNotFoundError:
        raw = None
    except (OSError, ValueError):
        return ["cannot read the file of blocked terms"], []
    if raw is None:
        if public:
            return [
                "a public vault needs a file of blocked terms, and there is none"
            ], []
        return [], ["there is no file of blocked terms, so no term was checked"]
    terms = [x for x in raw if x.strip() and not x.lstrip().startswith("#")]
    if not terms:
        return [], ["the file of blocked terms is empty, so no term was checked"]
    folded = "\n".join(map(_fold_line, text.split("\n")))
    lines = sorted(
        {
            folded.count("\n", 0, m.start()) + 1
            for term in terms
            for m in _term(term).finditer(folded)
        }
    )
    return [f"line {n} names a blocked term" for n in lines], []


def links_out(data: dict, target: str, text: str) -> list[str]:
    """Each vault that a page of `target` names and must not. Only a public vault may be a target."""
    out: dict[str, None] = {}
    for name, page_id in LINK.findall(text):
        vault = kmap.resolve(data, name)
        if vault == target or (vault is None and not page_id):
            continue
        if vault is None or data["vaults"][vault]["level"] != "public":
            out[name] = None
    return list(out)


def _fields(fields: dict[str, list[str]], allowed: str) -> list[str]:
    out = [
        f"the field `{k}` is missing or empty" for k in REQUIRED if not fields.get(k)
    ]
    if "tags" not in fields:
        out.append("the field `tags` is missing")
    ids = fields.get("kb_id", [])
    if len(ids) != 1 or not pages.PAGE_ID.fullmatch(ids[0]):
        out.append("`kb_id` must be one ID from `new-id`")
    kinds = fields.get("kb_kind", [])
    if len(kinds) != 1 or kinds[0] not in KINDS:
        out.append("`kb_kind` must be `concept` or `preference`")
    level = max(map(kmap.rank, fields.get("kb_level", [])), default=0)
    if level == kmap.rank("restricted"):
        out.append("the level is restricted, or it is not a known level")
    elif level > kmap.rank(allowed):
        out.append(f"the level {kmap.LEVELS[level]} is above what this folder may read")
    return out


def _session(
    data: dict, target: str, session: str | None
) -> tuple[list[str], list[str]]:
    default = data["vaults"][target]["level"]
    if session is None:
        text = "this tool gives no session ID, so the pages it opened are unknown"
        if default == "public":
            return [f"{text}: a save to a public vault is refused"], []
        return [], [text]
    try:
        rows = opened(session)
    except OSError:
        return ["cannot read the record of this session: start a new session"], []
    for name, level in rows:
        if (kmap.resolve(data, name) or name) != target:
            if kmap.rank(level) > kmap.rank(default):
                return [
                    "this session opened a page that is too private for the vault "
                    f"{target}: start a new session for this save"
                ], []
    return [], []


def _scan(scanner: Path | None, file: Path) -> tuple[list[str], list[str]]:
    if scanner is None:
        return [], ["no secret scanner is installed, so the draft was not scanned"]
    try:
        r = subprocess.run([scanner, file], capture_output=True, text=True)
    except OSError:
        return ["the secret scanner failed to start"], []
    if r.returncode == 1:
        return [], []
    if r.returncode != 0:
        return [f"the secret scanner failed with exit code {r.returncode}"], []
    rules = {line.split("\t")[0] for line in r.stdout.splitlines()}
    named = ", ".join(sorted(x for x in rules if re.fullmatch(r"[\w-]{1,40}", x)))
    return [f"the draft holds a credential ({named or 'no rule name'})"], []


def check(
    data: dict, entry: dict, file: Path, session: str | None, scanner: Path | None
) -> tuple[list[str], list[str]]:
    """Every reason to refuse the draft, and notes for the person who approves it."""
    target = entry["write"]
    if target is None:
        return ["this folder may not write to a vault"], []
    try:
        text = file.read_text(encoding="utf-8")
    except (OSError, ValueError) as e:
        return [f"cannot read the draft as text: {type(e).__name__}"], []
    try:
        existing = pages.scan(target, data)
    except FileNotFoundError:
        return [f"the folder of the vault {target} is missing"], []
    fields, _ = pages.parse(text)
    allowed = entry["read"][target]
    refusals = _fields(fields, allowed)
    refusals += [
        f"the draft links to another vault: {n}" for n in links_out(data, target, text)
    ]
    notes: list[str] = []
    for page in existing:
        if page.id and page.id in fields.get("kb_id", []):
            if kmap.rank(page.level) > kmap.rank(allowed):
                refusals.append(f"{page.ref} is a page that this folder may not read")
            else:
                notes.append(f"this updates {page.ref} ({page.rel})")
    public = data["vaults"][target]["level"] == "public"
    for refused, noted in (
        blocked(data, public, text),
        _session(data, target, session),
        _scan(scanner, file),
    ):
        refusals += refused
        notes += noted
    return refusals, notes
