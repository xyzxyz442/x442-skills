"""Pages of the knowledge vaults — parse them, search them, and open one.

A page that a folder may not read is counted, never listed. A page is as strict as the strictest
of its own level lines and the default level of its vault. Nothing here writes.
"""

from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

import kmap

# The files at the root of a vault that hold rules for an agent. Their text is not knowledge.
AGENT_FILES = ("agents.md", "antigravity.md", "claude.md", "gemini.md")
PAGE_ID = re.compile(r"KB-[0-9a-z]{6}")
_KEY = re.compile(r"""^\s*["']?([\w-]+)["']?\s*:\s*(.*)$""")
_ITEM = re.compile(r"^\s*-\s+(.*)$")


class Refused(Exception):
    """The page stays closed. The text is shown to the user."""


@dataclass
class Page:
    vault: str
    id: str | None
    rel: str
    title: str
    kind: str
    level: str
    updated: str
    tags: list[str]
    links: list[str]
    body: str
    text: str

    @property
    def ref(self) -> str:
        return f"{self.vault}#{self.id or self.rel}"


def fold(text: str) -> str:
    """One form for text that looks the same: Unicode form and letter case do not matter."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", text).casefold())


def _scalar(raw: str) -> str:
    raw = raw.strip()
    if raw[:1] in ("'", '"'):
        end = raw.find(raw[0], 1)
        if end > 0:
            return raw[1:end]
    return re.split(r"(?:^|\s)#", raw, maxsplit=1)[0].strip()


def _values(raw: str) -> list[str]:
    raw = raw.strip()
    if raw.startswith("[") and "]" in raw:
        items = [_scalar(x) for x in raw[1 : raw.rindex("]")].split(",")]
    else:
        items = [_scalar(raw)]
    return [x for x in items if x]


def parse(text: str) -> tuple[dict[str, list[str]], str]:
    """The fields of the page head and the body. A repeated key keeps every value.

    A head that never closes is read to the end of the file, so a level line in it still counts.
    """
    lines = text.lstrip("\ufeff \t\r\n").splitlines(keepends=True)
    if not lines or lines[0].rstrip() != "---":
        return {}, text
    end = next(
        (i for i, x in enumerate(lines[1:], 1) if x.rstrip() in ("---", "...")), None
    )
    fields: dict[str, list[str]] = {}
    key = None
    for line in lines[1:end]:
        item = _ITEM.match(line.rstrip())
        if item and key:
            fields[key] += _values(item.group(1))
            continue
        pair = _KEY.match(line.rstrip())
        if pair:
            key = pair.group(1).casefold()
            fields.setdefault(key, []).extend(_values(pair.group(2)))
    return fields, text if end is None else "".join(lines[end + 1 :])


def _excluded(rel: str, patterns: list[str]) -> bool:
    path = fold(rel)
    names = [path, *(p.as_posix() for p in Path(path).parents if p.name)]
    for pattern in patterns:
        want = fold(pattern).rstrip("/")
        # The leading slash lets `**/x` match a folder `x` at the top as well.
        if any(fnmatchcase(n, want) or fnmatchcase("/" + n, want) for n in names):
            return True
    return False


def _files(root: Path, patterns: list[str]) -> list[Path]:
    out = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        if Path(folder) == root:
            dirs[:] = [d for d in dirs if d.casefold() != "inbox"]
        for name in files:
            f = Path(folder, name)
            if name.startswith(".") or f.suffix.lower() != ".md":
                continue
            if Path(folder) == root and name.casefold() in AGENT_FILES:
                continue
            # A symlink can point out of the vault, or at an excluded page inside it.
            # A named pipe would hang the read.
            if f.is_symlink() or not f.is_file():
                continue
            if _excluded(f.relative_to(root).as_posix(), patterns):
                continue
            out.append(f)
    return sorted(out)


def scan(name: str, data: dict) -> list[Page]:
    """Every page of one vault, whatever its level."""
    spec = data["vaults"][name]
    root = spec["path"]
    if not root.is_dir():
        raise FileNotFoundError(root)
    out = []
    for f in _files(root, data["exclude"].get(name, [])):
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        fields, body = parse(text)

        def first(key: str) -> str:
            return (fields.get(key) or [""])[0]

        if first("type").casefold() == "meta":
            continue
        page_id = first("kb_id")
        ranks = map(kmap.rank, [spec["level"], *fields.get("kb_level", [])])
        out.append(
            Page(
                vault=name,
                id=page_id if PAGE_ID.fullmatch(page_id) else None,
                rel=f.relative_to(root).as_posix(),
                title=first("title") or f.stem,
                kind=first("kb_kind"),
                level=kmap.LEVELS[max(ranks)],
                updated=first("updated"),
                tags=fields.get("tags", []),
                links=fields.get("kb_links", []),
                body=body,
                text=text,
            )
        )
    return out


def allowed(page: Page, entry: dict) -> bool:
    if page.level == "restricted":
        return False
    return kmap.rank(page.level) <= kmap.rank(entry["read"][page.vault])


def find(
    data: dict, entry: dict, terms: list[str]
) -> tuple[list[Page], int, list[str]]:
    """The pages that hold every term, the number held back, and the vaults with no folder."""
    want = [fold(t) for t in terms]
    hits: list[tuple[int, Page]] = []
    withheld, missing = 0, []
    for name in entry["read"]:
        try:
            found = scan(name, data)
        except FileNotFoundError:
            missing.append(name)
            continue
        for page in found:
            title = fold(page.title)
            text = "\n".join([title, *map(fold, page.tags), fold(page.body)])
            if not all(t in text for t in want):
                continue
            if allowed(page, entry):
                hits.append((sum(t in title for t in want), page))
            else:
                withheld += 1
    hits.sort(key=lambda h: h[1].ref)
    hits.sort(key=lambda h: (h[0], h[1].updated), reverse=True)
    return [page for _, page in hits], withheld, missing


def get(data: dict, entry: dict, ref: str) -> Page:
    """One page by `VAULT#ID` or `VAULT#PATH`."""
    asked, mark, which = ref.partition("#")
    if not (asked and mark and which):
        raise Refused("name a page as VAULT#ID, or VAULT#PATH for a page with no ID")
    name = kmap.resolve(data, asked)
    if name not in entry["read"]:
        # The same words for a vault that exists and one that does not.
        raise Refused(f"this folder may not read the vault {asked}")
    try:
        found = scan(name, data)
    except FileNotFoundError:
        raise Refused(f"the folder of the vault {name} is missing") from None
    same = [p for p in found if which == p.id or fold(which) == fold(p.rel)]
    if not same:
        raise Refused(f"no page {which} in the vault {name}")
    if any(p.level == "restricted" for p in same):
        raise Refused(f"{ref} is restricted: only the owner opens it, in Obsidian")
    if not all(allowed(p, entry) for p in same):
        level = max((p.level for p in same), key=kmap.rank)
        raise Refused(f"{ref} is {level}, above what this folder may read")
    if len(same) > 1:
        files = ", ".join(p.rel for p in same)
        raise Refused(f"{ref} names more than one page: {files}")
    return same[0]
