#!/usr/bin/env python3
# splice-governance-block.py — splice the AGENTS.md governance block into a target repo's
# AGENTS.md in place, touching not one byte outside the markers.
#
#   splice-governance-block.py --file AGENTS.md --block agents-block.md
#       [--dry-run] [--replace-old-section]
#
# Self-test:  python3 -I splice-governance-block.py --selftest
#
# Exit codes: 0 done (or already current), 1 malformed markers or an unreadable file, 3 an
# unmarked "## Coding guidelines" section that names Karpathy is present and
# --replace-old-section was not given.
#
# The splice rules mirror setup-graph-hooks' splice-agents-block.py on purpose. Each skill installs
# on its own, so a shared module would have to be copied into every payload anyway.
#   - exactly one begin/end pair  -> replace the span
#   - no markers                  -> append after one blank line at EOF
#   - unbalanced / duplicated     -> refuse, exit 1 (a human must fix it)
# The block is managed: the installer owes it a rewrite on every run. Writes only when the bytes
# change, so a re-run leaves `git status --porcelain` empty.
from __future__ import annotations

import argparse
import difflib
import re
import sys
from typing import Optional, Tuple

BEGIN = "<!-- governance:begin"
END = "<!-- governance:end -->"

# A heading line, "## Coding guidelines", and the next "## " heading that ends its section.
_OLD_HEADING = re.compile(r"^## Coding guidelines[ \t]*$", re.MULTILINE)
_NEXT_HEADING = re.compile(r"^## ", re.MULTILINE)


def splice(existing: str, block: str) -> str:
    n_begin, n_end = existing.count(BEGIN), existing.count(END)
    if n_begin != n_end or n_begin > 1:
        raise ValueError(
            f"malformed managed block in AGENTS.md ({n_begin} begin / {n_end} end markers) — fix by hand"
        )
    if n_begin == 0:
        sep = (
            ""
            if existing.endswith("\n\n")
            else ("\n" if existing.endswith("\n") else "\n\n")
        )
        return (existing + sep + block) if existing.strip() else block
    head = existing[: existing.index(BEGIN)]
    tail = existing[existing.index(END) + len(END) :]
    rest = tail.lstrip("\n")
    # The separator is owned here, not by the tail: a sibling skill's block below this one keeps
    # exactly one blank line, on the first pass and on every later one.
    block = block.rstrip("\n") + "\n"
    return head + block + ("\n" + rest if rest else "")


def find_old_section(existing: str) -> Optional[Tuple[int, int]]:
    """The span of an unmarked "## Coding guidelines" section that names Karpathy.

    The span runs from the heading to the next "## " heading, or to the end of the file. It is None
    when no such section exists, and when the governance block is already present.
    """
    if BEGIN in existing:
        return None
    for m in _OLD_HEADING.finditer(existing):
        nxt = _NEXT_HEADING.search(existing, m.end())
        end = nxt.start() if nxt else len(existing)
        if "karpathy" in existing[m.start() : end].lower():
            return (m.start(), end)
    return None


def replace_old_section(existing: str, block: str) -> str:
    """Put the block in the old section's span. Text before and after stays as it was.

    The blank lines that closed the old section stay where they were, so the next heading keeps
    the gap it had.
    """
    span = find_old_section(existing)
    if span is None:
        raise ValueError("no old Coding guidelines section to replace")
    start, end = span
    kept = len(
        existing[start:end].rstrip()
    )  # the section text, minus its closing whitespace
    block = block.rstrip("\n")
    after = existing[start + kept :]
    return existing[:start] + block + (after if after else "\n")


def _selftest() -> int:
    """python3 -I splice-governance-block.py --selftest"""
    blk = BEGIN + " initial-project 1 -->\nbody\n" + END + "\n"

    # Append at EOF, whichever of the shapes the file ends in.
    assert splice("", blk) == blk, "an empty AGENTS.md gets exactly the block"
    assert splice("# A\n", blk) == "# A\n\n" + blk
    assert splice("# A\n\n", blk) == "# A\n\n" + blk
    assert splice("# A", blk) == "# A\n\n" + blk

    # A second pass with the same block changes nothing.
    one = splice("# A\n", blk)
    assert splice(one, blk) == one, "must be idempotent"
    old = "# A\n\n" + BEGIN + " initial-project 0 -->\nold\n" + END + "\n"
    assert splice(old, blk) == "# A\n\n" + blk

    # A sibling block below keeps exactly one blank line, on the first and the second pass.
    sib = "<!-- graph-hooks:begin x -->\nsib\n<!-- graph-hooks:end -->\n"
    for gap in ("\n", "\n\n", "\n\n\n\n"):
        text = "# A\n\n" + BEGIN + " initial-project 0 -->\nold\n" + END + gap + sib
        first = splice(text, blk)
        assert first == "# A\n\n" + blk + "\n" + sib, repr(first)
        assert splice(first, blk) == first, "idempotent with a sibling block below"
    # A block asset that ends in a blank line must not widen the gap on every run.
    assert splice(first, blk + "\n") == first

    # Malformed marker sets are refused, never guessed at.
    for bad in (
        BEGIN + " -->\n",
        END + "\n",
        BEGIN + " -->\n" + BEGIN + " -->\n" + END + END,
    ):
        try:
            splice(bad, blk)
        except ValueError:
            pass
        else:
            raise AssertionError(f"must refuse malformed input: {bad!r}")

    # find_old_section: a Coding guidelines section that links karpathy-guidelines is found.
    before = "# A\n\n## Overview\n\nText.\n\n"
    section = (
        "## Coding guidelines\n\nFollow the [Karpathy guidelines](x/karpathy-guidelines.md).\n\n"
        "### Sub\n\nKeep this subsection with the section.\n\n"
    )
    after = "## Commit conventions\n\nMore.\n"
    doc = before + section + after
    span = find_old_section(doc)
    assert span == (len(before), len(before) + len(section)), span
    plain = doc.replace("Karpathy", "Someone").replace("karpathy", "someone")
    assert find_old_section(plain) is None, "no Karpathy, no match"
    assert find_old_section("# A\n\n## Coding guidelines\n\nKARPATHY rules.\n") == (
        5,
        len("# A\n\n## Coding guidelines\n\nKARPATHY rules.\n"),
    ), "case-insensitive, section to end of file"
    assert find_old_section(doc + "\n" + blk) is None, "None once the block is present"
    assert find_old_section("# A\n\n## Other\n\nkarpathy\n") is None

    # replace_old_section keeps the text before and after byte for byte.
    got = replace_old_section(doc, blk)
    assert got.startswith(before + BEGIN), repr(got)
    assert got.endswith(END + "\n\n" + after), repr(got)
    assert "Karpathy guidelines" not in got and "## Coding guidelines" not in got
    assert splice(got, blk) == got, "the replaced file is already current"
    eof = "# A\n\n## Coding guidelines\n\nkarpathy\n"
    assert replace_old_section(eof, blk) == "# A\n\n" + blk
    assert replace_old_section(eof.rstrip("\n"), blk) == "# A\n\n" + blk

    print("splice-governance-block selftest OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True, help="target repo's AGENTS.md")
    ap.add_argument("--block", required=True, help="assets/governance/agents-block.md")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--replace-old-section", action="store_true")
    a = ap.parse_args()

    try:
        with open(a.block, encoding="utf-8") as f:
            block = f.read()
    except OSError as e:
        print(f"initial-project: cannot read block asset: {e}", file=sys.stderr)
        return 1

    try:
        with open(a.file, encoding="utf-8") as f:
            existing = f.read()
    except FileNotFoundError:
        existing = ""
    except OSError as e:
        print(f"initial-project: cannot read {a.file}: {e}", file=sys.stderr)
        return 1

    try:
        if find_old_section(existing) is not None:
            if not a.replace_old_section:
                print(
                    "initial-project: AGENTS.md has an unmarked '## Coding guidelines' section "
                    "that names Karpathy. Re-run with --replace-old-section to replace it with "
                    "the governance block.",
                    file=sys.stderr,
                )
                return 3
            updated = replace_old_section(existing, block)
        else:
            updated = splice(existing, block)
    except ValueError as e:
        print(f"initial-project: {e}", file=sys.stderr)
        return 1

    if updated == existing:
        print("  = AGENTS.md governance block already current")
        return 0
    if a.dry_run:
        sys.stdout.writelines(
            difflib.unified_diff(
                existing.splitlines(keepends=True),
                updated.splitlines(keepends=True),
                fromfile=a.file,
                tofile=a.file,
            )
        )
        print("  would: refresh AGENTS.md governance block (--dry-run)")
        return 0

    try:
        with open(a.file, "w", encoding="utf-8") as f:
            f.write(updated)
    except OSError as e:
        print(f"initial-project: cannot write {a.file}: {e}", file=sys.stderr)
        return 1

    print(
        "  + AGENTS.md governance block injected"
        if BEGIN not in existing
        else "  ~ AGENTS.md governance block refreshed"
    )
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    sys.exit(main())
