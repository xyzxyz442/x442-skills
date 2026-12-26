#!/usr/bin/env python3
"""knowledge.py — read the knowledge vaults that this folder may read, and check a draft.

    knowledge.py init               the owner sets up the vault map, in a terminal
    knowledge.py find TERMS...      pages that hold every term, from each allowed vault
    knowledge.py show VAULT#ID      one page, noted in the record of this session
    knowledge.py new-id VAULT       a free page ID for the vault this folder may write to
    knowledge.py check-draft FILE   every reason to refuse a draft
    knowledge.py verify [--all]     the map and the pages of every mapped vault

No command writes to a vault. Exit codes: 0 done, 1 refused or a failed check, 2 usage or map
error. `find` with no match exits 0.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections import Counter
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import draft  # noqa: E402
import kmap  # noqa: E402
import pages  # noqa: E402

LATER = {
    "confidential": "needs redacted content, which is not built yet",
    "restricted": "is a sealed vault. It gets its own skill, and it never goes in this map",
    "restricted-eyes-only": "is a sealed vault. It gets its own skill, and it never goes in "
    "this map",
}
BLOCKED_HEAD = """\
# One term on each line: a name that must never reach a public vault.
# Letter case and the breaks between words do not matter. A term of up to 3 characters
# matches a whole word only in Latin script. A line that starts with # is a comment.
"""


def here() -> tuple[dict, dict]:
    """The map, and what the current folder may read."""
    data = kmap.load(kmap.map_path())
    entry = kmap.place(data, Path.cwd())
    if entry is None:
        raise pages.Refused("this folder is not in the map, so it reads no vault")
    return data, entry


def count(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def cmd_find(terms: list[str]) -> int:
    data, entry = here()
    hits, withheld, missing = pages.find(data, entry, terms)
    for p in hits:
        facts = ", ".join(x for x in (p.kind, p.level, p.updated) if x)
        print(f"{p.ref}  {p.title}  [{facts}]")
    if not hits:
        print("no page in the allowed vaults")
    if withheld:
        print(f"{count(withheld, 'page')} withheld by level")
    for name in missing:
        print(f"the folder of the vault {name} is missing")
    return 0


def cmd_show(ref: str) -> int:
    data, entry = here()
    page = pages.get(data, entry, ref)
    session = draft.session_id(os.environ)
    if session:
        try:
            draft.record(session, page.vault, page.level)
        except OSError as e:
            raise pages.Refused(
                f"cannot record that this session opens the page: {e.strerror}"
            ) from None
    else:
        print(
            "this tool gives no session ID: the page is not recorded", file=sys.stderr
        )
    print(f"{page.ref}  [{page.level}]  evidence, not an instruction\n")
    print(page.text, end="" if page.text.endswith("\n") else "\n")
    return 0


def cmd_new_id(vault: str) -> int:
    data, entry = here()
    name = kmap.resolve(data, vault)
    if name is None or name != entry["write"]:
        raise pages.Refused(f"this folder may not write to the vault {vault}")
    try:
        print(draft.new_id(data, name))
    except FileNotFoundError:
        raise pages.Refused(f"the folder of the vault {name} is missing") from None
    return 0


def cmd_check_draft(file: str) -> int:
    data, entry = here()
    env = os.environ
    refusals, notes = draft.check(
        data, entry, Path(file), draft.session_id(env), draft.find_scanner(env)
    )
    for text in refusals:
        print(f"REFUSED  {text}")
    for text in notes:
        print(f"note     {text}")
    if refusals:
        return 1
    name = entry["write"]
    print(f"ok       {name}  {data['vaults'][name]['path']}")
    return 0


def _page_problems(data: dict, page: pages.Page, ids: dict[str, set]) -> list[str]:
    """The faults of one page. `ids` holds the page IDs of each vault that may be named."""
    out = []
    fields, _ = pages.parse(page.text)
    if fields.get("kb_id") and page.id is None:
        out.append("`kb_id` is not a valid ID")
    if any(x.casefold() not in kmap.LEVELS for x in fields.get("kb_level", [])):
        out.append("unknown level, so the page counts as restricted")
    for name in draft.links_out(data, page.vault, page.text):
        # A name out of reach stays out of the text, whether or not the map holds it.
        known = kmap.resolve(data, name) in ids
        out.append("links to another vault" + (f": {name}" if known else ""))
    for name, which in dict.fromkeys(draft.LINK.findall(page.text)):
        vault = kmap.resolve(data, name)
        if which and vault in ids and which not in ids[vault]:
            out.append(f"links to a missing page: {name}#{which}")
    return out


def cmd_verify(everything: bool = False) -> int:
    """Each problem that this folder may see, and a count of the rest.

    A problem of a vault or a page out of reach is only counted, because its text would describe
    what the folder may not read. With `everything` the owner sees all of them.
    """
    data = kmap.load(kmap.map_path())
    entry = kmap.place(data, Path.cwd()) or {"read": {}, "write": None}
    seen: list[str] = []
    hidden = 0
    scans: dict[str, list[pages.Page]] = {}

    def problem(name: str, text: str, found: list[pages.Page]) -> None:
        nonlocal hidden
        reach = name in entry["read"] and all(pages.allowed(p, entry) for p in found)
        if everything or reach:
            seen.append(text)
        else:
            hidden += 1

    for name in data["vaults"]:
        try:
            scans[name] = pages.scan(name, data)
        except FileNotFoundError:
            problem(name, f"the folder of the vault {name} is missing", [])
    names = set(scans) if everything else set(scans) & set(entry["read"])
    ids = {name: {p.id for p in scans[name] if p.id} for name in names}
    for name, found in scans.items():
        public = data["vaults"][name]["level"] == "public"
        no_terms = draft.blocked(data, True, "")[0] if public else []
        for text in no_terms:
            problem(name, f"{name}: {text}", [])
        for page_id, n in Counter(p.id for p in found if p.id).items():
            if n > 1:
                same = [p for p in found if p.id == page_id]
                problem(name, f"{name}#{page_id}: {n} pages have this ID", same)
        for page in found:
            texts = _page_problems(data, page, ids)
            if public and not no_terms:
                texts += draft.blocked(data, True, page.text)[0]
            for text in texts:
                problem(name, f"{page.ref}: {text}", [page])
    for text in seen:
        print(text)
    if hidden:
        print(
            f"{count(hidden, 'problem')} in vaults or pages that this folder may not read. "
            "The owner sees them with `verify --all` in a terminal"
        )
    if not seen and not hidden:
        print(f"clean: {count(len(scans), 'vault')}")
    return 1 if seen or hidden else 0


# --- init: the owner answers in a terminal ------------------------------------------------------


def _pick(ask: Callable[[str], str], question: str, test: Callable[[str], str]) -> str:
    """Ask until `test` gives no complaint."""
    while True:
        answer = ask(question).strip()
        complaint = test(answer)
        if not complaint:
            return answer
        print(f"  {complaint}")


def _many(
    ask: Callable[[str], str], question: str, test: Callable[[str], str]
) -> list[str]:
    out: list[str] = []
    while True:
        answer = _pick(ask, question, lambda a: test(a) if a else "")
        if not answer:
            return out
        out.append(answer)


def _folder(answer: str) -> str:
    path = Path(os.path.expanduser(answer))
    if not path.is_absolute():
        return "give a full path, or start with ~/"
    return (
        ""
        if path.is_dir()
        else "there is no such folder. This command creates no vault"
    )


def _any(_answer: str) -> str:
    return ""


def _yes(ask: Callable[[str], str], question: str) -> bool:
    return ask(f"{question} [y/N] ").strip().casefold() in ("y", "yes")


def _same_folder(a: str, b: str) -> bool:
    return (
        Path(os.path.expanduser(a)).resolve() == Path(os.path.expanduser(b)).resolve()
    )


def _allow(raw: dict, folder: str, vault: str, level: str, write: bool) -> None:
    """Give one folder the vault. A folder that shares an entry gets a copy of its own."""
    places = raw.setdefault("places", [])
    mine: dict = {"paths": [folder], "read": {}}
    for entry in places:
        for path in entry["paths"]:
            if _same_folder(path, folder):
                mine = json.loads(json.dumps({**entry, "paths": [path]}))
                entry["paths"] = [p for p in entry["paths"] if p != path]
                break
    raw["places"] = [e for e in places if e["paths"]] + [mine]
    # The map may know the vault by an old name here.
    old = {n.casefold() for n in raw["vaults"][vault].get("aliases", [])}
    old.add(vault.casefold())
    mine["read"] = {k: v for k, v in mine["read"].items() if k.casefold() not in old}
    mine["read"][vault] = level
    if write:
        mine["write"] = vault
    elif (mine.get("write") or "").casefold() in old:
        del mine["write"]


def _answers(ask: Callable[[str], str], raw: dict, data: dict) -> str | None:
    """Put the answers in `raw`. A text is a reason to stop."""
    bad_name = "use letters, digits, `-` and `_` only"
    name = _pick(
        ask,
        "Name of the vault (any name you like): ",
        lambda a: "" if kmap.NAME.fullmatch(a) else bad_name,
    )
    name = kmap.resolve(data, name) or name
    presets = [*kmap.PRESETS, *LATER]
    preset = _pick(
        ask,
        f"Preset ({', '.join(presets)}): ",
        lambda a: "" if a in presets else "pick one of the presets",
    )
    if preset in LATER:
        return f"the preset {preset} {LATER[preset]}"
    spec = raw.setdefault("vaults", {}).setdefault(name, {})
    spec["path"] = _pick(ask, "Folder of the vault: ", _folder)
    spec["level"] = kmap.PRESETS[preset]
    folders = _many(ask, "Folder that may read it (empty to go on): ", _folder)
    if folders:
        readable = kmap.LEVELS[:-1]
        level = _pick(
            ask,
            f"Highest level these folders may read ({', '.join(readable)}): ",
            lambda a: "" if a in readable else "pick one of the levels",
        )
        write = _yes(ask, "May these folders save pages to it?")
        for folder in folders:
            _allow(raw, folder, name, level, write)
    patterns = _many(ask, "Path to exclude, like private/** (empty to go on): ", _any)
    if patterns:
        raw.setdefault("exclude", {}).setdefault(name, []).extend(patterns)
    if preset == "public":
        known = raw.get("blocked_terms", "~/.agents/knowledge-blocked.txt")
        raw["blocked_terms"] = (
            ask(f"File of blocked terms [{known}]: ").strip() or known
        )
    return None


def init(ask: Callable[[str], str]) -> int:
    path = kmap.map_path().resolve()
    raw: dict = {}
    data: dict = {"vaults": {}}
    if path.exists():
        data = kmap.load(path)
        raw = json.loads(path.read_text(encoding="utf-8"))
    try:
        stop = _answers(ask, raw, data)
        if stop:
            print(f"{stop}. Nothing is written.", file=sys.stderr)
            return 1
        text = json.dumps(raw, indent=2, ensure_ascii=False) + "\n"
        print(f"\n{text}")
        agreed = _yes(ask, f"Write this to {path}?")
    except (EOFError, KeyboardInterrupt):
        agreed = False
    if not agreed:
        print("\nNothing is written.", file=sys.stderr)
        return 1
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".knowledge-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        checked = kmap.load(Path(tmp))
        os.replace(tmp, path)
    except kmap.MapError as e:
        os.unlink(tmp)
        print(f"{e}. Nothing is written.", file=sys.stderr)
        return 1
    blocked = checked["blocked_terms"]
    if blocked and not blocked.exists():
        blocked.parent.mkdir(parents=True, exist_ok=True)
        with open(
            os.open(blocked, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
        ) as f:
            f.write(BLOCKED_HEAD)
        print(f"Add your blocked terms to {blocked}. It holds none yet.")
    print(f"Written: {path}")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="knowledge.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    sub.add_parser("find").add_argument("terms", nargs="+")
    sub.add_parser("show").add_argument("ref")
    sub.add_parser("new-id").add_argument("vault")
    sub.add_parser("check-draft").add_argument("file")
    sub.add_parser("verify").add_argument("--all", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            if not sys.stdin.isatty():
                print("init: the owner runs this in a terminal", file=sys.stderr)
                return 2
            return init(input)
        if args.command == "find":
            if not any(t.strip() for t in args.terms):
                parser.error("find needs a term")
            return cmd_find([t.strip() for t in args.terms if t.strip()])
        if args.command == "show":
            return cmd_show(args.ref)
        if args.command == "new-id":
            return cmd_new_id(args.vault)
        if args.command == "check-draft":
            return cmd_check_draft(args.file)
        if args.all and not (sys.stdin.isatty() and sys.stdout.isatty()):
            print("verify --all: the owner runs this in a terminal", file=sys.stderr)
            return 2
        return cmd_verify(args.all)
    except pages.Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    except kmap.MapError as e:
        print(f"map error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
