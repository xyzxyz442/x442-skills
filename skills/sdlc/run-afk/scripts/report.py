"""report — the ledger, the words and the report text of a run-afk run.

The ledger is a file of JSON lines in the folder of the run. The runner writes one event for each
step, and it flushes each line, so a crash keeps what was done. `render` builds the report from
the events and from nothing else, so `run-afk.py report RUN` can write it again for a run that
crashed. No LLM runs here.

A report goes to the board, and the board does not scan the body of a standalone doc. So the
events that `render` reads hold no worker text that the board has not scanned: a fixed phrase, a
name that the runner made, or a line that the board accepted. A longer detail stays in the ledger,
which is a private file of the owner.

Events (`kind`):
  start    run, repo, repo_path, at, handoffs [{id, title}], refused [[id, reason]], run_branch,
           start_commit, retro (true when the run ends with one)
  begin    id, title, branch, worktree
  session  id, role (build, review, fix or retro), model, end, usd, turns, agents, minutes, before, after,
           denials
  verify   id, exit, minutes
  merge    id, work (the commit that `verify` and the review saw), commit (the new tip)
  outcome  id, title, word, reason, note, branch, worktree, commits, verify_rc, end, denials,
           touched, missing_boxes, open_calls, verdict, findings (a count), withheld,
           base, merged, lease (released, kept or none)
  retro    end, reason (why it filed nothing, or null), worktree, denied (a count), defects (the report
           shows their number only), record, unjudged (a count), scores [{id, word}],
           picks [{id, title, class, build}]
  note     text
  end      at, stopped (the reason of an early end, or null)
  report   doc
`before` and `after` are `{"session": percent, "weekly": percent}`, and a value can be null.
"""

from __future__ import annotations

import json
import os
import statistics
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from board import BriefResult

PASS, ISSUES, BLOCKED, GAP = "PASS", "ISSUES", "BLOCKED", "GAP"

# The sessions that the medians read: the last ones that ran to their own end.
HISTORY = 10
FINISHED = ("ok", "error")
SHOWN = 3  # the most paths or names that a one-line reason lists

_END = {
    None: "no session ran",
    "error": "the session ended on an error",
    "timeout": "the session passed its time limit",
    "hard-stop": "the usage reached the hard stop",
    "stopped": "the run was interrupted",
    "setup-failed": "setup failed",
    "export-failed": "the board refused the export",
    "worktree-gone": "the worktree is gone",
    "runner-error": "the runner stopped on an error",
    "limit": "the run ended before the next session of this handoff",
    "branch-moved": "a protected branch moved, so nothing was checked",
}


@dataclass(frozen=True)
class Outcome:
    id: str
    title: str
    branch: str | None
    end: str | None
    commits: int
    verify_rc: int | None
    result: BriefResult | None
    missing_boxes: tuple[str, ...]
    # Each edited judge, each frozen path, and each file that `verify` could have used unsaved.
    touched: tuple[str, ...]
    blocked_by: str | None
    denials: tuple[str, ...]
    # The word of the last review: ship, fix, rework or reject. None when there is no usable one.
    verdict: str | None = None
    review_gap: str | None = None
    # Why the run branch cannot take the work.
    unmergeable: str | None = None


def _list(items: tuple[str, ...]) -> str:
    shown = ", ".join(items[:SHOWN])
    return shown + (f" and {len(items) - SHOWN} more" if len(items) > SHOWN else "")


def word(o: Outcome) -> tuple[str, str]:
    """The word of a handoff and one reason. The first row of the table that matches wins."""
    r = o.result
    if o.blocked_by:
        return BLOCKED, o.blocked_by
    if r is not None and r.status == "blocked":
        return BLOCKED, "the worker reports blocked"
    if o.end != "ok":
        return GAP, _END.get(o.end, f"the session ended: {o.end}")
    if o.commits <= 0:
        return GAP, "no commit on the work branch"
    if r is None:
        return GAP, "no usable result in the brief copy"
    if o.verify_rc != 0:
        why = (
            "verify did not run"
            if o.verify_rc is None
            else f"verify exited {o.verify_rc}"
        )
        return ISSUES, why
    if o.verdict in ("rework", "reject"):
        return BLOCKED, f"the AFK review says {o.verdict}"
    if o.verdict == "fix":
        return ISSUES, "the AFK review still says fix"
    if o.verdict != "ship":
        return GAP, o.review_gap or "the review gave no usable verdict"
    if r.open_calls:
        n = len(r.open_calls)
        return ISSUES, f"{n} open call{'s' if n > 1 else ''}"
    if r.status == "partial":
        return ISSUES, "the worker reports partial"
    if o.missing_boxes:
        return ISSUES, f"the evidence does not name: {_list(o.missing_boxes)}"
    if o.touched:
        return ISSUES, f"judge, frozen path or unsaved file: {_list(o.touched)}"
    if o.unmergeable:
        return ISSUES, o.unmergeable
    return PASS, "verify is green and the AFK review says ship"


# --- the ledger ---------------------------------------------------------------------------------


class Ledger:
    """JSON lines in one file, mode 600. Each `add` is flushed to the disk before it returns."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def add(self, event: dict) -> None:
        line = json.dumps(event, ensure_ascii=False, default=str) + "\n"
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            size = os.fstat(fh.fileno()).st_size
            if size and os.pread(fh.fileno(), 1, size - 1) != b"\n":
                fh.write(
                    "\n"
                )  # a crash cut the last line: start this event on a new one
            fh.write(line)
            fh.flush()
            os.fsync(fh.fileno())

    def events(self) -> list[dict]:
        """Every event. A line that is cut off, as a crash leaves the last one, is skipped."""
        try:
            text = self.path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
        found = []
        for line in text.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict):
                found.append(event)
        return found


def _rise(event: dict) -> dict[str, float]:
    """What one session cost, for each measure that the ledger holds both ends of."""
    got: dict[str, float] = {}
    before, after = event.get("before") or {}, event.get("after") or {}
    for key in ("session", "weekly"):
        a, b = before.get(key), after.get(key)
        # A fall means that a window reset in the session, so the rise is not known.
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and b >= a:
            got[key] = float(b - a)
    for key in ("usd", "minutes"):
        value = event.get(key)
        if type(value) in (int, float):
            got[key] = float(value)
    return got


def medians(runs: Path, role: str) -> dict[str, float]:
    """The median cost of the last 10 finished sessions of a role, for each measure.

    A finished session ran to its own end (`ok` or `error`). One that a stop, a limit or a time
    limit cut short is left out, because its numbers are only a lower bound. A measure with no
    sample is not in the result, so the caller prints `unknown` and never guesses.
    """
    sessions: list[dict] = []
    try:
        folders = sorted(p for p in Path(runs).iterdir() if p.is_dir())
    except OSError:
        return {}
    for folder in folders:
        for event in Ledger(folder / "ledger.jsonl").events():
            if (
                event.get("kind") == "session"
                and event.get("role") == role
                and event.get("end") in FINISHED
            ):
                sessions.append(event)
    samples: dict[str, list[float]] = {}
    for event in sessions[-HISTORY:]:
        for key, value in _rise(event).items():
            samples.setdefault(key, []).append(value)
    return {key: statistics.median(values) for key, values in samples.items()}


def verify_minutes(runs: Path, repo: str) -> float | None:
    """The median time of the last 10 `verify` runs of this repository, or None when unknown."""
    found: list[float] = []
    try:
        folders = sorted(p for p in Path(runs).iterdir() if p.is_dir())
    except OSError:
        return None
    for folder in folders:
        events = Ledger(folder / "ledger.jsonl").events()
        if any(e.get("kind") == "start" and e.get("repo_path") == repo for e in events):
            found += [
                float(e["minutes"])
                for e in events
                if e.get("kind") == "verify" and type(e.get("minutes")) in (int, float)
            ]
    return statistics.median(found[-HISTORY:]) if found else None


# --- the text -----------------------------------------------------------------------------------


def line(text: object) -> str:
    """One line: each control character and line break becomes a space, and runs collapse."""
    flat = "".join(
        " " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c for c in str(text)
    )
    return " ".join(flat.split())


def cell(text: object) -> str:
    """One cell of a table. A pipe and a backslash become entities, so no cell can split a row."""
    return line(text).replace("\\", "&#92;").replace("|", "&#124;")


def _row(*cells: object) -> str:
    return "| " + " | ".join(cell(c) for c in cells) + " |"


def _table(head: tuple[str, ...], rows: list[tuple]) -> list[str]:
    out = [_row(*head), "| " + " | ".join("---" for _ in head) + " |"]
    out += [_row(*r) for r in rows]
    return out


def _percent(value) -> str:
    return "unknown" if not isinstance(value, (int, float)) else f"{value:g}"


def _limits(sessions: list[dict]) -> str:
    """The use at the start and at the end of the run.

    The week counts the rows of the model of a session, and two models can have rows of their own.
    So each model gets its own numbers, from its first session to its last.
    """
    if not sessions:
        return "Limits: no session ran, so no use was measured"

    def span(events: list[dict], key: str) -> str:
        first, last = events[0].get("before") or {}, events[-1].get("after") or {}
        return f"{_percent(first.get(key))} -> {_percent(last.get(key))} %"

    models = list(dict.fromkeys(s.get("model") for s in sessions))
    weeks = [
        f"week {span([s for s in sessions if s.get('model') == m], 'weekly')}"
        + (f" ({line(m)})" if len(models) > 1 else "")
        for m in models
    ]
    return "Limits: " + ", ".join([f"session {span(sessions, 'session')}", *weeks])


def _run_branch(start: dict, merged: int) -> str:
    origin = line(start.get("start_commit") or "unknown")[:12]
    if not merged:
        return f"Run branch: none, no handoff passed. The start commit is {origin}"
    return f"Run branch: {line(start['run_branch'])} ({merged} merged), started from {origin}"


def render(events: list[dict]) -> str:
    """The report of a run, as Markdown for the board. It uses the events and nothing else."""
    starts = [e for e in events if e.get("kind") == "start"]
    if not starts:
        return (
            "AFK run: the ledger holds no start event, so there is nothing to report.\n"
        )
    start = starts[0]

    def of(kind: str) -> list[dict]:
        return [e for e in events if e.get("kind") == kind]

    begun = {e.get("id"): e for e in of("begin")}
    outcomes = {e.get("id"): e for e in of("outcome")}
    merged = {e.get("id") for e in of("merge")}
    sessions = of("session")
    end = next(iter(of("end")), None)
    stopped = (
        end.get("stopped")
        if end
        else "the ledger has no end event; the run may have crashed"
    )

    out: list[str] = []
    if stopped:
        out += [f"**Stopped early — {line(stopped)}**", ""]
    retro = next(iter(of("retro")), None)
    picks = (retro or {}).get("picks") or []
    handoffs = [*(start.get("handoffs") or []), *(p for p in picks if p.get("build"))]
    titles = {h.get("id"): h.get("title", "") for h in handoffs if isinstance(h, dict)}
    state = f"stopped: {line(stopped)}" if stopped else "finished: queue empty"
    out.append(
        f"AFK run {line(start.get('run', '?'))} — {_count(len(handoffs), 'handoff')}, "
        f"{_count(len(sessions), 'session')}, {state}"
    )
    out.append(
        f"Started {line(start.get('at', 'unknown'))}, ended {line(end.get('at', 'unknown')) if end else 'unknown'}"
    )
    out.append(_limits(sessions))
    if start.get("run_branch"):
        out.append(_run_branch(start, len(merged)))
    out.append("")

    rows = []
    for h in handoffs:
        id_ = h.get("id") if isinstance(h, dict) else None
        o = outcomes.get(id_)
        label = f"{id_} — {titles.get(id_) or 'no title'}"
        if o is not None:
            note = o.get("note") or o.get("reason") or ""
            if o.get("lease") == "kept":
                note += "; THE LEASE IS STILL HELD, release it by hand"
            rows.append((o.get("word", "GAP"), label, o.get("branch") or "-", note))
        elif id_ in begun:
            b = begun[id_]
            rows.append(
                (
                    GAP,
                    label,
                    b.get("branch") or "-",
                    "no outcome in the ledger; "
                    + ("its work is in the run branch; " if id_ in merged else "")
                    + "the lease may still be held",
                )
            )
        else:
            rows.append(
                ("NOT STARTED", label, "-", "the run ended before this handoff")
            )
    if rows:
        out += _table(("Word", "Handoff", "Branch", "Note"), rows) + [""]

    if retro is not None:
        out += ["### Retro", "", *_retro(retro, outcomes), ""]
    elif start.get("retro"):
        out += ["### Retro", "", "The run ended before the retro.", ""]

    calls = [
        (id_, c) for id_, o in outcomes.items() for c in (o.get("open_calls") or [])
    ]
    if calls:
        out += (
            ["### Open calls", ""]
            + [f"- {line(i)} — {line(c)}" for i, c in calls]
            + [""]
        )

    out += ["### Denied", ""]
    denied = [
        (i, ", ".join(line(d) for d in (o.get("denials") or [])))
        for i, o in outcomes.items()
        if o.get("denials")
    ]
    refused = [f"- {line(i)} — {d}" for i, d in denied]
    if retro is not None and retro.get("denied"):
        # their text is not scanned, so the ledger keeps it
        refused.append(f"- retro — {_count(retro['denied'], 'call')}, see the ledger")
    out += refused or ["No call was denied."]
    out.append("")

    built = [(i, o) for i, o in outcomes.items() if o.get("commits") and o.get("base")]
    if built:
        out += ["### Branches", ""]
        out += [
            f"- {line(i)} — {line(o.get('branch'))} — {line(o['base'])[:12]} — "
            + ("merged" if i in merged else "not merged")
            for i, o in built
        ]
        out.append("")

    touched = [(i, p) for i, o in outcomes.items() for p in (o.get("touched") or [])]
    if touched:
        out += ["### Judges, frozen paths and unsaved files", ""]
        out += [f"- {line(i)} — {line(p)}" for i, p in touched] + [""]

    if sessions:
        out += ["### Sessions", ""]
        out += _table(
            (
                "Handoff",
                "Role",
                "End",
                "USD",
                "Turns",
                "Sub-agents",
                "Minutes",
                "Session %",
                "Week %",
            ),
            [
                (
                    s.get("id"),
                    s.get("role"),
                    s.get("end"),
                    _num(s.get("usd"), "{:.2f}"),
                    _num(s.get("turns"), "{:d}"),
                    _num(s.get("agents"), "{:d}"),
                    _num(s.get("minutes"), "{:.1f}"),
                    f"{_percent((s.get('before') or {}).get('session'))} -> {_percent((s.get('after') or {}).get('session'))}",
                    f"{_percent((s.get('before') or {}).get('weekly'))} -> {_percent((s.get('after') or {}).get('weekly'))}",
                )
                for s in sessions
            ],
        )
        out.append("")

    left = start.get("refused") or []
    if left:
        out += ["### Left out", ""]
        out += [f"- {line(r[0])} — {line(r[1])}" for r in left if len(r) == 2] + [""]

    # the folder name only: a path can name a person, and the report goes onto a shared board
    trees = [
        (i, os.path.basename(str(b["worktree"]).rstrip("/")))
        for i, b in begun.items()
        if b.get("worktree")
    ]
    if retro is not None and retro.get("worktree"):
        trees.append(("retro", retro["worktree"]))
    if trees:
        out += (
            ["### Worktrees", ""]
            + [f"- {line(i)} — {line(w)}" for i, w in trees]
            + [""]
        )

    notes = of("note")
    if notes:
        out += (
            ["### Notes", ""] + [f"- {line(n.get('text', ''))}" for n in notes] + [""]
        )
    return "\n".join(out).rstrip("\n") + "\n"


def _retro(event: dict, outcomes: dict) -> list[str]:
    """What the retro filed: the record, each score and each pick. Or why it filed nothing."""
    if not event.get("record"):
        why = line(event.get("reason") or "the runner stopped")
        return [f"No record and no pick: {why}."]
    left = event.get("unjudged") or 0
    out = [f"Record: {line(event['record'])}"]
    if left:
        out.append(
            f"{_count(left, 'item')} {'was' if left == 1 else 'were'} not judged"
        )
    out += [
        f"- {line(s.get('id'))} — {line(s.get('word'))}"
        for s in event.get("scores") or []
    ]
    for p in event.get("picks") or []:
        done = outcomes.get(p.get("id"))
        if not p.get("build"):
            state = "filed only"
        elif done is None:
            state = "filed, and the run ended before its build"
        else:
            state = f"built, {line(done.get('word'))}"
        out.append(f"- {line(p.get('id'))} — {line(p.get('title'))} — {state}")
    return out if out[1:] else [*out, "No score and no pick."]


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" + ("" if n == 1 else "s")


def _num(value, fmt: str) -> str:
    if type(value) not in (int, float):
        return "unknown"
    return fmt.format(int(value) if fmt.endswith("d}") else value)
