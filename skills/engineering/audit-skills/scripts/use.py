"""Use part of a suite-audit snapshot: the person's pasted /context and /skill-doctor output.

Neither command can be captured by a script, so the person saves each output to a file. A paste
that does not parse is still kept as raw text beside the snapshot.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path


def _cells(line: str) -> list[str] | None:
    line = line.strip()
    if not (line.startswith("|") and line.endswith("|")):
        return None
    return [c.strip() for c in line[1:-1].split("|")]


def _is_rule(cells: list[str]) -> bool:
    return all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c)


def _tables(text: str) -> list[list[list[str]]]:
    """Each markdown table as a list of rows (header first), separator rows dropped."""
    tables, cur = [], []
    for line in text.splitlines():
        cells = _cells(line)
        if cells is None:
            if cur:
                tables.append(cur)
                cur = []
            continue
        if not _is_rule(cells):
            cur.append(cells)
    if cur:
        tables.append(cur)
    return tables


def _aligned_tables(text: str) -> list[list[list[str]]]:
    """Each table of space-aligned columns, as the terminal prints `/skill-doctor`.

    Cells are split on two or more spaces, so a value may hold single spaces ("7d tokens",
    "2 days ago"). A table is a header line and the lines below it that split into the same
    number of cells; it ends at the first line that does not.
    """
    tables = []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        header = re.split(r"\s{2,}", line.strip())
        if len(header) < 2:
            continue
        rows = [header]
        for nxt in lines[i + 1 :]:
            cells = re.split(r"\s{2,}", nxt.strip())
            if len(cells) != len(header):
                break
            rows.append(cells)
        if len(rows) > 1:
            tables.append(rows)
    return tables


def parse_context(text: str) -> dict:
    skills_row = None
    for line in text.splitlines():
        cells = _cells(line)
        if cells and len(cells) >= 2 and cells[0] == "Skills":
            skills_row = cells[1]
            break
    m = re.search(r"^###\s+Skills\s*$(.*?)(?=^###\s|\Z)", text, re.M | re.S)
    if skills_row is None or not m:
        return {"status": "not parsed"}
    rows = [r for t in _tables(m.group(1)) for r in t[1:]]  # t[0] is the header
    name_only = sum(1 for r in rows if r and r[-1].replace(" ", "") == "<20")
    return {
        "status": "ok",
        "skills_row": skills_row,
        "rows": len(rows),
        "name_only_rows": name_only,
    }


def parse_skill_doctor(text: str) -> dict:
    for table in _tables(text) + _aligned_tables(text):
        header = [h.lower() for h in table[0]]
        if "skill" not in header or "uses" not in header:
            continue
        si, ui = header.index("skill"), header.index("uses")
        li = header.index("last used") if "last used" in header else None
        skills = {}
        for row in table[1:]:
            if len(row) <= max(si, ui):
                continue
            try:
                uses = int(row[ui].replace(",", ""))
            except ValueError:
                continue
            skills[row[si]] = {
                "uses": uses,
                "last_used": row[li] if li is not None and li < len(row) else None,
            }
        if skills:
            return {"status": "ok", "skills": skills}
    return {"status": "not parsed"}


def use_part(context: Path | None, doctor: Path | None, dest: Path) -> dict:
    out: dict = {"notes": None}
    for key, src, name, parse in (
        ("context", context, "use-context.txt", parse_context),
        ("skill_doctor", doctor, "use-skill-doctor.txt", parse_skill_doctor),
    ):
        if src is None:
            out[key] = {"status": "not provided"}
            continue
        shutil.copyfile(src, Path(dest) / name)
        out[key] = parse(Path(src).read_text(encoding="utf-8", errors="replace"))
    return out
