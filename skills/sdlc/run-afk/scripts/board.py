"""board — every read and write of the handoff board for run-afk.

Only the runner writes to the board. A new worktree has no board pointer and no hooks, so a session
cannot claim or release. A session gets a brief and returns a filled copy of it. This module reads
that copy and puts its parts on the board.

The board is found as ADR 0010 says: `HANDOFF_BOARD_PATH`, `board` in `.agents/handoff.local.json`,
`board` in `.agents/handoff.json`, then `.agents/handoff/` in the repository. A board that is named
and absent is an error. The module never falls back to another board.

Every write goes through the CLI of that board (`<board>/handoff`), so the leases, the secret scan
and the schema checks stay the work of the CLI. The module reads the docs itself, with a small
parser, because the CLI has no machine output for them. The one exception to the CLI is the report:
the CLI has no command to commit one path of the board, so `file_report` runs `git` for that. The
record and the picks of a retro go the same way. The module commits and pushes only when the board
is a repository of its own, and it never pushes the target repository.

Every call of the CLI passes through `Board._cli`. It sets `HANDOFF_GROUP`, `HANDOFF_SESSION_ID`
and `HANDOFF_NONINTERACTIVE`, and it has a time limit. It never passes `--force-secret`.

The module runs the CLI and `git`, and it writes the open calls, the report, the record and the picks
into board docs.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from procs import private_file, run_group

RESULT_STATUSES = ("done", "partial", "blocked")
SECTIONS_NEEDED = ("Context", "Where", "Verify")
# A list line that says there is nothing to decide is not an open call.
NOTHING = ("none", "n/a", "nil")

_FENCE = re.compile(r"^ {0,3}(```|~~~)")
_KEY = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):[ \t]*(.*)$")
_LEASE = re.compile(r"🔒\s+(.*?)\s+until\b")
# The CLI says this when a session that does not hold a live lease tries to release it.
NOT_HOLDER = "only its holder can release it"
# What the CLI says when a write needs a lease that this session no longer holds (`cmd_checkpoint`).
LEASE_LOST = ("does not hold the lease", "is not claimed")
# What the CLI prints, and still exits 0, when a write is kept on this machine only. A release and a
# checkpoint print these two lines (`release_commit_push` in the payload CLI).
UNLANDED = ("the push did not land", "could not be committed to the board")
_BEGIN = "<!-- handoff:result:begin -->"
_END = "<!-- handoff:result:end -->"


class BoardError(Exception):
    """The board cannot be found, or a call of its CLI failed."""


class Uncommitted(BoardError):
    """The doc `id` is written on the board, and its commit failed."""

    def __init__(self, id: str, why: str):
        super().__init__(why)
        self.id = id


@dataclass(frozen=True)
class Doc:
    id: str
    path: Path
    title: str
    kind: str  # coordination, standalone or orchestrator
    status: str
    review: str
    restricted: bool
    depends_on: tuple[str, ...]
    plan: str | None
    children: tuple[str, ...]
    # The text of each `## ` section, with the comments cut out and the ends trimmed.
    sections: dict[str, str]


def verify_boxes(doc: Doc) -> list[tuple[str, str]]:
    """Each box of `## Verify` as `(name, how)`. A box is a list line `- NAME — HOW`."""
    boxes = []
    for row in doc.sections.get("Verify", "").splitlines():
        row = row.strip()
        if not row.startswith("- ") or " — " not in row:
            continue
        name, how = (part.strip() for part in row[2:].split(" — ", 1))
        if name:
            boxes.append((name, how))
    return boxes


@dataclass(frozen=True)
class BriefResult:
    status: str  # done, partial or blocked
    evidence: str
    open_calls: tuple[str, ...]


@dataclass(frozen=True)
class Pick:
    """One fix that a retro picked, as a handoff to file."""

    id: str
    title: str
    context: str
    where: tuple[tuple[str, str], ...]  # path, what
    verify: tuple[tuple[str, str], ...]  # box name, how
    keys: tuple[str, ...]
    cls: str
    build: bool  # False: the handoff waits for the owner


# --- text -------------------------------------------------------------------------------------


def _line(text: object) -> str:
    """One line: each line break and other control character becomes a space, and runs collapse."""
    flat = "".join(
        " " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c for c in str(text)
    )
    return " ".join(flat.split())


def _one(text: object) -> str:
    """One line for the board: `_line`, and a comment mark made visible so that it opens nothing."""
    return _line(text).replace("<!--", "&lt;!--")


_HEADING_ANY = re.compile(r"^ {0,3}#{1,6}(?=\s|$)")
_HEADING_TOP = re.compile(r"^ {0,3}#{1,2}(?=\s|$)")
_RULE = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")


def _block(text: object, own_headings: bool = False) -> str:
    """Several lines for the board, with each line that the board would read as structure escaped.

    A line break stays. Any other control character becomes a space. A line that is a heading, a
    setext underline or `---`, a code fence, or that holds a comment mark gets a visible escape (a
    backslash in front, or `&lt;` for the comment), so that the text cannot make a section, a
    frontmatter or a comment. With `own_headings`, a heading of the third level or deeper and a
    code fence stay, because the runner writes them itself.
    """
    rows = str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = []
    for row in rows:
        row = "".join(
            " " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c for c in row
        ).rstrip()
        head = _HEADING_TOP if own_headings else _HEADING_ANY
        if (
            head.match(row)
            or _RULE.match(row)
            or (not own_headings and _FENCE.match(row))
        ):
            row = "\\" + row
        out.append(row.replace("<!--", "&lt;!--"))
    return "\n".join(out).strip("\n")


def _arg(text: str) -> str:
    """A positional text that the CLI would read as a flag gets a dash in front of it."""
    return "— " + text if text.startswith("--") else text


def _safe(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-") or "run"


def _tail(text: str, lines: int = 3, limit: int = 400) -> str:
    rows = [row.strip() for row in text.splitlines() if row.strip()]
    return "; ".join(rows[-lines:])[-limit:]


# --- reading docs -------------------------------------------------------------------------------


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _frontmatter(lines: list[str]) -> dict[str, list[str]]:
    """Each key of the frontmatter, with one value for each time it appears.

    A value goes on to the indented lines under its key, and a block list becomes `[a, b]`, as the
    CLI reads them.
    """
    if not lines or lines[0].strip() != "---":
        return {}
    entries: list[tuple[str, str, list[str]]] = []
    for line in lines[1:]:
        if line.rstrip() == "---":
            break
        found = _KEY.match(line)
        if found:
            entries.append((found.group(1), found.group(2).strip(), []))
        elif entries and (line[:1] in (" ", "\t") or line.startswith("- ")):
            entries[-1][2].append(line.strip())
    out: dict[str, list[str]] = {}
    for key, inline, more in entries:
        items = [m[2:].strip() for m in more if m.startswith("- ")]
        rest = [m for m in more if m and not m.startswith("- ")]
        if items:
            value = "[" + ", ".join(items) + "]"
        else:
            value = " ".join(part for part in (inline, *rest) if part)
        out.setdefault(key, []).append(_unquote(value))
    return out


def _items(value: str) -> tuple[str, ...]:
    value = value.strip()
    if value.startswith("["):
        value = value[1:]
    if value.endswith("]"):
        value = value[:-1]
    parts = (_unquote(part.strip()) for part in value.split(","))
    return tuple(part for part in parts if part)


def _comment_end(lines: list[str], i: int) -> tuple[int, int] | None:
    """Where the comment that starts on line i ends: the line and the column after `-->`.

    A comment never runs past a heading of any level, so one with no end before a heading is None.
    """
    first = lines[i]
    at = first.find("-->", first.find("<!--") + 4)
    if at >= 0:
        return i, at + 3
    for j in range(i + 1, len(lines)):
        if _HEADING_ANY.match(lines[j]):
            return None
        at = lines[j].find("-->")
        if at >= 0:
            return j, at + 3
    return None


def _scan(lines: list[str], strict: bool = False) -> list[tuple[str, str | None]]:
    """For each line, the line with its comments cut out, and the heading it is, if any.

    A fenced block is text: a heading inside it is no heading, and a comment mark inside it is no
    comment. Only `## ` and `### ` lines are headings.

    By default a comment starts at `<!--` anywhere in a line, as the CLI reads a doc, and one that
    never closes ends at the next `## ` heading. With `strict`, for text that a session wrote, only
    a line that starts with `<!--` (after spaces) opens a comment, a comment with no end is text,
    and no comment runs past a heading of any level.
    """
    out: list[tuple[str, str | None]] = []
    fence: str | None = None
    in_comment = False
    i = 0
    while i < len(lines):
        text = lines[i]
        if in_comment:
            if text.startswith("## "):
                in_comment = False
            elif "-->" in text:
                text = text.split("-->", 1)[1]
                in_comment = False
            else:
                out.append(("", None))
                i += 1
                continue
        mark = _FENCE.match(text)
        if fence is not None:
            if mark and mark.group(1)[0] == fence:
                fence = None
            out.append((text, None))
            i += 1
            continue
        if mark:
            fence = mark.group(1)[0]
            out.append((text, None))
            i += 1
            continue
        if strict:
            end = _comment_end(lines, i) if text.lstrip().startswith("<!--") else None
            if end is not None:
                out.extend(("", None) for _ in range(i, end[0]))
                i = end[0]
                text = lines[i][end[1] :]
        else:
            while "<!--" in text:
                before, rest = text.split("<!--", 1)
                if "-->" in rest:
                    text = before + rest.split("-->", 1)[1]
                else:
                    text = before
                    in_comment = True
                    break
        trimmed = text.rstrip()
        is_head = trimmed.startswith("## ") or trimmed.startswith("### ")
        out.append((text, trimmed if is_head else None))
        i += 1
    return out


def _split(scanned: list[tuple[str, str | None]], level: str) -> dict[str, str]:
    """The text of each section at `level` (`## ` or `### `), keyed by its heading."""
    out: dict[str, list[str]] = {}
    name: str | None = None
    body: list[str] = []

    def close() -> None:
        if name is not None:
            out.setdefault(name, []).append("\n".join(body))

    for clean, head in scanned:
        if head is not None and head.startswith("## "):
            close()
            name = head[3:].strip() if level == "## " else None
            body = []
        elif head is not None and level == "### ":
            close()
            name = head[4:].strip()
            body = []
        elif name is not None:
            body.append(clean)
    close()
    return {key: "\n".join(parts).strip() for key, parts in out.items()}


def _parse(path: Path) -> Doc:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as err:
        raise BoardError(f"cannot read {path}: {err}") from err
    lines = text.split("\n")
    fm = _frontmatter(lines)

    def first(key: str) -> str:
        return fm.get(key, [""])[0].strip()

    def calm(value: str) -> str:
        return re.sub(r"(^|\s)#.*$", "", value).strip().strip("\"'").strip().lower()

    return Doc(
        id=first("id") or path.stem,
        path=path,
        title=first("title"),
        kind=first("type") or "coordination",
        status=first("status"),
        review=first("review"),
        # Any value that is not `normal` counts, as it does for the CLI. A repeated key counts too.
        restricted=any(
            calm(v) not in ("", "normal") for v in fm.get("sensitivity", [])
        ),
        depends_on=_items(first("depends_on")),
        plan=first("plan") or None,
        children=_items(first("children")),
        sections=_split(_scan(lines), "## "),
    )


def read_result(brief: Path) -> BriefResult | None:
    """The result that a session wrote into its copy of the brief, or None.

    None means: no file, a `result_status` that is not done, partial or blocked, no Result block,
    or empty evidence. The text of the file never raises. A list line of `none` is no open call.
    """
    try:
        text = Path(brief).read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return None
    lines = text.split("\n")
    status = _frontmatter(lines).get("result_status", [""])[0].strip()
    if status not in RESULT_STATUSES:
        return None
    start = next((i for i, row in enumerate(lines) if _BEGIN in row), None)
    if start is None:
        return None
    stop = next(
        (i for i in range(start + 1, len(lines)) if _END in lines[i]), len(lines)
    )
    parts = _split(_scan(lines[start + 1 : stop], strict=True), "### ")
    evidence = parts.get("Evidence", "").strip()
    if not evidence:
        return None
    calls: list[str] = []
    going = False  # the last line belongs to an item, so an indented line continues it
    for row in parts.get("Open questions and follow-ups", "").split("\n"):
        text = row.strip()
        if not text:
            going = False
        elif going and row[:1] in (" ", "\t"):
            # an indented line goes on with the call above it, so its RISK part is kept
            more = text[2:] if text[:2] in ("- ", "* ") else text
            calls[-1] = _line(f"{calls[-1]} {more}")
        elif text[:2] in ("- ", "* "):
            calls.append(_line(text[2:]))
            going = True
        else:
            going = False
    calls = [c for c in calls if c and c.lower().strip(" .") not in NOTHING]
    return BriefResult(status, evidence, tuple(calls))


# --- finding the board --------------------------------------------------------------------------


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _locate(repo: Path) -> tuple[Path, str]:
    """The board folder and the group, as ADR 0010 orders the sources."""
    local = _read_json(repo / ".agents" / "handoff.local.json")
    shared = _read_json(repo / ".agents" / "handoff.json")
    group = _text(local.get("group")) or _text(shared.get("group"))
    named: list[tuple[str, str]] = []
    if os.environ.get("HANDOFF_BOARD_PATH"):
        named.append(("HANDOFF_BOARD_PATH", os.environ["HANDOFF_BOARD_PATH"]))
    for label, cfg in (
        (".agents/handoff.local.json", local),
        (".agents/handoff.json", shared),
    ):
        value = _text(cfg.get("board")) or _text(cfg.get("boardPath"))
        if value:
            named.append((label, value))
    if named:
        label, value = named[0]
        path = Path(os.path.normpath(os.path.join(repo, value)))
        if not path.is_dir():
            raise BoardError(
                f"{label} points at {path}, which does not exist. "
                "The runner does not fall back to another board."
            )
        return path, group
    inside = repo / ".agents" / "handoff"
    if (inside / "scripts" / "config.sh").is_file() or (inside / "config.sh").is_file():
        return inside, group
    raise BoardError(
        f"no board found for {repo}. Looked for HANDOFF_BOARD_PATH, "
        "`board` in .agents/handoff.local.json, `board` in .agents/handoff.json, "
        "and .agents/handoff/ in the repository. Nothing above the repository is searched."
    )


# --- the board ----------------------------------------------------------------------------------


class Board:
    """The handoff board of one repository, for one run."""

    # The most seconds that one call of the CLI or of git may take.
    TIMEOUT = 120.0

    def __init__(self, repo: Path, run: str):
        self.repo = Path(os.path.abspath(repo))
        self.run = run
        self.board, self.group = _locate(self.repo)
        self._command = self.board / "handoff"
        if not (self._command.is_file() and os.access(self._command, os.X_OK)):
            raise BoardError(
                f"the board {self.board} has no `handoff` command. Run the setup-handoff skill."
            )
        # The board shows the first 8 characters of a session id, so they come first and differ.
        self.session_id = f"{secrets.token_hex(4)}-afk-{_safe(run)}"
        self._unlanded = False
        self._env = dict(os.environ)
        self._env.update(
            HANDOFF_BOARD_PATH=str(self.board),
            HANDOFF_SESSION_ID=self.session_id,
            HANDOFF_NONINTERACTIVE="1",
        )
        if self.group:
            self._env["HANDOFF_GROUP"] = self.group

    # --- calls ---

    def _exec(
        self, argv: list[str], cwd: Path, name: str
    ) -> subprocess.CompletedProcess:
        """Run argv in its own process group. On a time limit the whole group is killed."""
        try:
            return run_group(
                argv,
                timeout=self.TIMEOUT,
                cwd=cwd,
                env=self._env,
                stdin=subprocess.DEVNULL,
            )
        except OSError as err:
            raise BoardError(f"{name} could not start: {err}") from err
        except subprocess.TimeoutExpired as exc:
            raise BoardError(
                f"{name} timed out after {self.TIMEOUT:g} seconds"
            ) from exc

    def _cli(self, *args: str) -> str:
        """Run the board CLI from the repository. A failure raises with the end of its stderr."""
        name = f"handoff {args[0]}"
        done = self._exec([str(self._command), *args], self.repo, name)
        if done.returncode != 0:
            why = _tail(done.stderr) or _tail(done.stdout) or f"exit {done.returncode}"
            raise BoardError(f"{name} failed: {why}")
        if any(mark in done.stdout + done.stderr for mark in UNLANDED):
            self._unlanded = True
        return done.stdout

    def take_unlanded(self) -> bool:
        """True when a write since the last call was kept on this machine only. It clears the flag."""
        found, self._unlanded = self._unlanded, False
        return found

    def _git(self, *args: str) -> subprocess.CompletedProcess:
        return self._exec(["git", *args], self.board, f"git {args[0]}")

    def _path(self, id: str) -> Path:
        out = [
            row for row in self._cli("show", id, "--path").splitlines() if row.strip()
        ]
        if not out:
            raise BoardError(f"handoff show {id} printed no path")
        return Path(out[-1].strip())

    def _exists(self, id: str) -> bool:
        try:
            self._path(id)
        except BoardError as err:
            if "no such handoff" in str(err):
                return False
            if "is on this board, in the" in str(err):  # another section holds the id
                return True
            raise
        return True

    def _leases(self) -> dict[str, str]:
        """The holder of each live lease, by doc id, from the table of `handoff list`."""
        held: dict[str, str] = {}
        for row in self._cli("list").splitlines():
            if "🔒" not in row:
                continue
            first = row.split(None, 1)
            who = _LEASE.search(row)
            if first:
                held[first[0]] = who.group(1) if who else "another session"
        return held

    # --- reading ---

    @property
    def section(self) -> Path:
        """The folder of the group, or the board folder on a board that has no folder per group."""
        layout = _read_json(self.board / "handoff.json").get("groupLayout")
        return (
            self.board / self.group
            if self.group and layout == "subfolder"
            else self.board
        )

    def restricted(self) -> list[str]:
        """The ids of the restricted docs of the section and of its archive."""
        found = {
            doc.id
            for folder in (self.section, self.section / "archive")
            for doc in map(_parse, folder.glob("*-handoff.md"))
            if doc.restricted
        }
        return sorted(found)

    def free_id(self, stem: str) -> str:
        """The stem when no doc has it, else the stem with `-2`, `-3` and so on."""
        id, n = stem, 1
        while self._exists(id):
            n += 1
            id = f"{stem}-{n}"
        return id

    def scan(self, texts: dict[str, str]) -> list[str]:
        """The names of the texts that the secret scan of the board matches.

        An older CLI also exits 1, and so does one that finds no section. It prints no line for a
        file then, so an exit of 1 with no such line raises. It is never read as clean.
        """
        if not texts:
            return []
        folder = Path(tempfile.mkdtemp(prefix="afk-scan-"))
        files = {folder / f"{n}.txt": name for n, name in enumerate(texts)}
        try:
            for path, name in files.items():
                with private_file(path) as fh:
                    fh.write(texts[name].encode("utf-8"))
            done = self._exec(
                [str(self._command), "scan", *map(str, files)],
                self.repo,
                "handoff scan",
            )
        finally:
            for path in files:
                path.unlink(missing_ok=True)
            folder.rmdir()
        if done.returncode == 0:
            return []
        rows = done.stdout.splitlines()
        found = [
            name
            for path, name in files.items()
            if any(row.startswith(f"{path}: ") for row in rows)
        ]
        if done.returncode != 1 or not found:
            raise BoardError(
                f"handoff scan failed: exit {done.returncode}, and it named no file"
            )
        return found

    def doc(self, id: str) -> Doc:
        return _parse(self._path(id))

    def select(
        self, ids: list[str], limit: int
    ) -> tuple[list[Doc], list[tuple[str, str]]]:
        """The work in `depends_on` order, and each refusal with a plain reason.

        A bundle id stands for its children. A child that is done is left out without a word.
        A refusal comes in the order of the ids given. A dependency that is outside the selection
        does not refuse a handoff here, because the runner decides what that means. A doc that
        cannot be read is a refusal too, and its reason is the end of the CLI's message.
        """
        entries: list[tuple[str, Doc | None, str | None]] = []  # name, doc, refusal
        seen: set[str] = set()

        def add(name: str, nested: bool) -> None:
            try:
                doc = self.doc(name)
            except BoardError as err:
                if name not in seen:
                    seen.add(name)
                    reason = str(err).split(" failed: ", 1)[-1]
                    entries.append((name, None, re.sub(r"^handoff: ", "", reason)))
                return
            if doc.id in seen:
                return
            seen.add(doc.id)
            if doc.kind == "orchestrator":
                for child in doc.children:
                    add(child, True)
            elif nested and doc.status == "done":
                return
            else:
                entries.append((doc.id, doc, None))

        for name in ids:
            add(name, False)

        leases = self._leases() if any(doc for _, doc, _ in entries) else {}
        for i, (name, doc, why) in enumerate(entries):
            if doc is not None:
                entries[i] = (name, doc, _refusal(doc, leases))
        accepted = {
            name: doc for name, doc, why in entries if doc is not None and not why
        }

        graph = {name: self._edges(doc, accepted) for name, doc in accepted.items()}
        cyclic = {name for name in graph if _in_cycle(graph, name)}
        for i, (name, doc, why) in enumerate(entries):
            if name in cyclic:
                entries[i] = (name, doc, "in a cycle of depends_on")
        order = _in_order([n for n in accepted if n not in cyclic], graph)
        work = [accepted[n] for n in order[: max(limit, 0)]]
        over = {n for n in order[max(limit, 0) :]}
        refused = [
            (name, f"over the limit of {limit}" if name in over else why or "")
            for name, doc, why in entries
            if why or name in over
        ]
        return work, refused

    def _edges(self, doc: Doc, accepted: dict[str, Doc]) -> set[str]:
        edges = set()
        for dep in doc.depends_on:
            if "/" in dep:
                group, _, dep = dep.partition("/")
                if group != self.group:
                    continue
            if dep in accepted:
                edges.add(dep)
        return edges

    # --- writing ---

    def export(self, id: str, branch: str, out: Path) -> Path:
        """Claim the handoff and write its brief into `out`. Return the brief."""
        out = Path(os.path.abspath(out))
        text = self._cli(
            "export", id, "--to", "afk", "--branch", branch, "--out", str(out)
        )
        for row in text.splitlines():
            if row.startswith("Wrote ") and row.endswith(".brief.md"):
                brief = Path(row[len("Wrote ") :])
                if brief.is_file():
                    return brief
        raise BoardError(f"handoff export of {id} printed no brief path")

    def holds(self, id: str) -> bool:
        """True when the lease of the handoff is this run's, from the table of `handoff list`."""
        who = self._leases().get(id)
        return who is not None and f"({self.session_id[:8]})" in who

    def touch(self, id: str) -> None:
        self._cli("touch", id)

    def import_result(self, brief: Path) -> None:
        self._cli("import", "--result", str(Path(os.path.abspath(brief))))

    def set_state(self, id: str, text: str, open_calls: list[str]) -> None:
        """Write the open calls into `## Open calls`, then publish with `handoff checkpoint`.

        The lease must be this run's. Text that is in the section already stays, and a call that is
        in it already is not added again. An older doc gets the section. When the checkpoint fails,
        the doc goes back to the bytes it had, because the next release publishes the whole doc.
        No line of the text can make a heading, a fence or a comment (see `_block`).
        """
        calls = [call for call in (_one(c) for c in open_calls) if call]
        words = _block(text)
        path = self._path(id)
        original = path.read_bytes()
        try:
            if calls:
                _add_open_calls(path, calls)
            self._cli("checkpoint", id, *([_arg(words)] if words else []))
        except BaseException:
            # A refused checkpoint must leave nothing behind: the next release publishes the whole doc.
            path.write_bytes(original)
            raise

    def hand_back(self, id: str, note: str) -> None:
        """Release the lease and put the handoff up for review, with one line of note."""
        words = _one(note)
        self._cli("release", id, "--for-review", *([_arg(words)] if words else []))

    def file_report(self, run: str, title: str, body: str) -> str:
        """File the report as a standalone doc `afk-YYYY-MM-DD`, or `-2`, `-3` for a later run.

        The doc is committed alone and pushed. When the board is not a repository of its own, the
        file is left written and nothing is committed. A push that fails is a warning, because the
        next write to the board carries the commit. Any other failure raises. Return the doc id.

        The body is pushed without a secret scan, because the CLI has no scan for the body of a
        standalone doc. The caller must pass no unscanned worker text in the title or the body.
        Headings of the third level and deeper, and code fences, stay in the body.
        """
        stem = self.free_id(f"afk-{time.strftime('%Y-%m-%d')}")
        text = _block(body, own_headings=True)
        return self._file_reference(
            stem, _one(title) or stem, run, f"## Summary\n\n{text}", "report"
        )

    def file_record(self, id: str, run: str, body: str) -> str:
        """File the record of a retro as a standalone doc. Return the doc id.

        The body goes in as it is, with its own `## ` headings, because the next retro reads them.
        The caller must scan it first (see `file_report`).
        """
        title = "Retro — " + id.removeprefix("retro-")
        return self._file_reference(id, title, run, body, "retro record")

    def _file_reference(
        self, id: str, title: str, run: str, body: str, what: str
    ) -> str:
        flags = ("--standalone", "--role", "reference")
        note = f"afk run {run}"
        return self._file(id, title, note, flags, what, lambda p: _put_body(p, body))

    def file_pick(self, pick: Pick, record: str, run: str) -> str:
        """File one pick of a retro as an open handoff that nobody holds. Return the doc id."""
        sections = _pick_sections(pick, record, run)
        return self._file(
            pick.id,
            _one(pick.title) or pick.id,
            f"afk pick, {record}",
            self._audience(),
            "retro pick",
            lambda path: _put_sections(path, sections),
        )

    def _audience(self) -> tuple[str, ...]:
        """A board that several repositories share wants to know which one acts next."""
        if self.repo in self.board.parents:
            return ()
        agents = self.repo / ".agents"
        name = _text(_read_json(agents / "handoff.local.json").get("repo"))
        name = name or _text(_read_json(agents / "handoff.json").get("repo"))
        return ("--audience", name or self.repo.name)

    def _file(
        self,
        id: str,
        title: str,
        note: str,
        flags: tuple[str, ...],
        what: str,
        write: Callable[[Path], None],
    ) -> str:
        """Create a doc, write its body and commit it alone. Return the doc id."""
        self._cli("new", id, *flags, "--title", _arg(title), "--note", _line(note))
        path = self._path(id)
        write(path)
        full = _parse(path).id
        try:
            self._commit(path, full, what)
        except BoardError as err:
            raise Uncommitted(full, str(err)) from err
        return full

    def _commit(self, path: Path, id: str, what: str) -> None:
        top = self._git("rev-parse", "--show-toplevel")
        if top.returncode != 0 or os.path.realpath(
            top.stdout.strip()
        ) != os.path.realpath(self.board):
            # not a repository of its own: the target repository is never committed here
            print(
                f"run-afk: warning: the {what} {id} is written in {path} and not committed, "
                "because the board is not a git repository of its own",
                file=sys.stderr,
            )
            return
        for step in (
            ("add", "--", str(path)),
            (
                "commit",
                "--quiet",
                "-m",
                f"chore(other): file afk {what} {id}",
                "--",
                str(path),
            ),
        ):
            done = self._git(*step)
            if done.returncode != 0:
                why = (
                    _tail(done.stderr)
                    or _tail(done.stdout)
                    or f"exit {done.returncode}"
                )
                raise BoardError(f"git {step[0]} of the {what} failed: {why}")
        remote = self._git("remote").stdout.split()
        if not remote:
            return
        pushed = self._git("push", "--quiet", remote[0], "HEAD")
        if pushed.returncode != 0:
            print(
                f"run-afk: warning: the {what} {id} is committed on the board but the push failed "
                f"({_tail(pushed.stderr) or 'no reason given'}); the next board write carries it",
                file=sys.stderr,
            )


# --- select, helpers ----------------------------------------------------------------------------


def _refusal(doc: Doc, leases: dict[str, str]) -> str | None:
    """The first reason that a session may not build this handoff, or None."""
    if doc.status != "open":
        return f"status is {doc.status or 'not set'}, not open"
    if doc.id in leases:
        return f"leased by {leases[doc.id]}"
    if doc.restricted:
        return "restricted"
    if doc.review not in ("", "done"):
        return (
            "waits for review" if doc.review == "pending" else f"review is {doc.review}"
        )
    if doc.kind != "coordination":
        return "a standalone doc, not work"
    empty = [name for name in SECTIONS_NEEDED if not doc.sections.get(name)]
    if empty:
        return "empty section: " + ", ".join(empty)
    return None


def _in_cycle(graph: dict[str, set[str]], start: str) -> bool:
    seen: set[str] = set()
    stack = list(graph.get(start, ()))
    while stack:
        node = stack.pop()
        if node == start:
            return True
        if node not in seen:
            seen.add(node)
            stack.extend(graph.get(node, ()))
    return False


def _in_order(names: list[str], graph: dict[str, set[str]]) -> list[str]:
    """The names, each after what it depends on. The given order breaks every tie."""
    left = list(names)
    done: list[str] = []
    while left:
        ready = next(
            (
                n
                for n in left
                if all(d in done or d not in left for d in graph.get(n, ()))
            ),
            left[0],
        )
        left.remove(ready)
        done.append(ready)
    return done


def _add_open_calls(path: Path, calls: list[str]) -> None:
    """Add `- CALL` lines to the end of `## Open calls`, and make the section if it is missing."""
    try:
        lines = path.read_text(encoding="utf-8").split("\n")
    except OSError as err:
        raise BoardError(f"cannot read {path}: {err}") from err
    heads = [(i, head) for i, (_, head) in enumerate(_scan(lines)) if head]
    twos = [(i, head) for i, head in heads if head.startswith("## ")]
    start = next((i for i, head in twos if head == "## Open calls"), None)
    if start is None:
        before = next(
            (i for i, head in twos if head in ("## Suggested skills", "## Activity")),
            None,
        )
        add = ["## Open calls", "", *(f"- {c}" for c in calls), ""]
        if before is None:
            while lines and not lines[-1].strip():
                lines.pop()
            lines += ["", *add]
        else:
            lines[before:before] = add
    else:
        end = next((i for i, _ in twos if i > start), len(lines))
        body = lines[start + 1 : end]
        have = {row.strip() for row in body}
        fresh = [f"- {c}" for c in calls if f"- {c}" not in have]
        if not fresh:
            return
        while body and not body[-1].strip():
            body.pop()
        if not body or body[0].strip():
            body.insert(0, "")
        body += fresh
        lines[start + 1 : end] = body + ([""] if end < len(lines) else [])
    path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")


def _put_body(path: Path, body: str) -> None:
    """Replace the template sections of a new standalone doc with the body."""
    lines = path.read_text(encoding="utf-8").split("\n")
    at = next((i for i, row in enumerate(lines) if row.rstrip() == "## Summary"), None)
    keep = lines if at is None else lines[:at]
    while keep and not keep[-1].strip():
        keep.pop()
    text = "\n".join([*keep, "", body.rstrip("\n"), ""])
    path.write_text(text, encoding="utf-8")


def _pick_sections(pick: Pick, record: str, run: str) -> dict[str, str]:
    decisions = [
        f"Picked by AFK run {run} from {record}. No person picked it.",
        "The owner's yes to --retro covers the build. The merge stays with the owner.",
    ]
    if not pick.build:
        decisions.append(
            "Not built in the run: it needs a frozen path or a decision of the owner."
        )
    return {
        "Context": f"{_block(pick.context)}\n\nEvidence: {', '.join(pick.keys)}",
        "Where": _pairs(pick.where),
        "Verify": _pairs(pick.verify),
        "Decisions": "\n".join(f"- {row}" for row in decisions),
    }


def pick_text(pick: Pick, record: str, run: str) -> str:
    """All text of a pick as `file_pick` writes it, for the secret scan before the first write."""
    texts = _pick_sections(pick, record, run).values()
    return "\n".join([pick.id, _one(pick.title), _one(pick.cls), *texts])


def _pairs(rows: tuple[tuple[str, str], ...]) -> str:
    return "\n".join(f"- {_one(name)} — {_one(text)}" for name, text in rows)


def _put_sections(path: Path, texts: dict[str, str]) -> None:
    """Replace the template text of each named section of a new handoff."""
    lines = path.read_text(encoding="utf-8").split("\n")
    out: list[str] = []
    skip = False
    for line, (_, head) in zip(lines, _scan(lines)):
        if head and head.startswith("## "):
            text = texts.get(head[3:])
            skip = text is not None
            out += [line, "", text, ""] if text is not None else [line]
        elif not skip:
            out.append(line)
    path.write_text("\n".join(out).rstrip("\n") + "\n", encoding="utf-8")
