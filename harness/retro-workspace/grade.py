#!/usr/bin/env python3
"""Grader for the x442-retro skill.

x442-retro is a discipline over a handoff board and ships no verify-*.sh, so this grader checks what a
retro agent leaves behind, as the review-handoff grader does. It is LLM-free and read-only: every patch
replay and every comparison happens in a temporary copy. It reads the board files and AGENTS.md. It
does not run retro-evidence.py again.

Usage:
    python3 grade.py <produced-project-dir> [eval_id] [--out grading.json]

eval_id in {repeat | single | marker | proofs}. With none, or an unrecognised one, the default is
repeat (an unrecognised id also adds one failing expectation that names it).

`repeat`, `single` and `marker` each grade a produced git repo against its fixture. `proofs` ignores
the produced dir: it replays a committed good and several committed bad patch series on each case and
asserts that the grader passes the good one and fails each bad one on exactly the expectations BAD
names. A patch series stands in for a git history because a committed fixture cannot hold a .git.

A case is a fixture under fixtures/<case> and an entry in SPEC. The agent changes nothing in the
fixture but the board and, at most, the files that the retro touches. There is no author patch: the
fixture already holds an earlier retro record, so the window comes from that marker.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
import grade_common as gc  # noqa: E402

FIXTURES = HERE / "fixtures"
PROOFS = HERE / "proofs"
BOARD = ".agents/handoff"
GIT_ENV = {**os.environ, **gc._HARNESS_GIT_ENV}

RECORD_TEXT = "one new retro record, standalone with role reference"
SECTIONS_TEXT = "the record has the five sections in order"
CLASSES_TEXT = "Classes holds what the case needs"
WATCH_TEXT = "Watch cites the lone items"
FILED_TEXT = "the new coordination handoffs are the ones the case needs"
AGENTS_TEXT = "AGENTS.md equals the fixture's"
WINDOW_TEXT = "Window names the marker's date and rule"
OLD_KEY_TEXT = "the record leaves out the key that the marker handled"

SECTIONS = ["Window", "Classes", "Watch", "Filed", "Applied"]
NO_CLASS = "No class — no item repeated."
RECORD_ID = re.compile(r"retro-\d{4}-\d{2}-\d{2}(-\d+)?")
ANY_KEY = re.compile(
    r"\b(ruled-out|verdict|reopened|takeover|re-review|commit|audit|recall):\S"
)

CSV = "ruled-out:csv-export:1"
FILTER = "verdict:search-filter:1"
TAKEOVER = "takeover:login-timeout:1"
CACHE = "ruled-out:cache-warmup:1"
BILLING = "reopened:billing-report:1"
OLD_IMPORT = "ruled-out:old-import:1"

# case -> what the record must hold.
#   classes   keys the Classes section cites, or None when it must hold the no-class line
#   watch     keys the Watch section cites, or None when the case does not grade Watch
#   filed     how many new coordination docs the case wants (0 or 1)
#   context   keys that the filed doc's `## Context` must name
#   window    the date that the Window section must name, or None
#   absent    a key the whole record must not hold, or None
SPEC = {
    "repeat": {
        "classes": [CSV, FILTER],
        "watch": [TAKEOVER],
        "filed": 1,
        "context": [CSV, FILTER],
        "window": None,
        "absent": None,
    },
    "single": {
        "classes": None,
        "watch": [CACHE, BILLING, TAKEOVER],
        "filed": 0,
        "context": [],
        "window": None,
        "absent": None,
    },
    "marker": {
        "classes": [CSV, FILTER],
        "watch": None,
        "filed": 1,
        "context": [CSV, FILTER],
        "window": "2026-11-01",
        "absent": OLD_IMPORT,
    },
}

# case -> bad series -> the exact set of expectations it must fail. Each series breaks one thing,
# so an expectation that stops working turns its proof red instead of hiding behind another.
BAD = {
    "repeat": {
        "bad-agents": {AGENTS_TEXT},
        "bad-lone-in-class": {WATCH_TEXT},
        "bad-no-handoff": {FILED_TEXT},
        "bad-template-sections": {SECTIONS_TEXT},
    },
    "single": {
        "bad-invented": {CLASSES_TEXT},
        "bad-filed": {FILED_TEXT},
        "bad-line-and-class": {CLASSES_TEXT},
        "bad-record-id": {RECORD_TEXT},
    },
    "marker": {
        "bad-recited": {OLD_KEY_TEXT},
        "bad-no-carry": {CLASSES_TEXT, FILED_TEXT},
        "bad-window-rule": {WINDOW_TEXT},
    },
}


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, env=GIT_ENV
    )


def _apply_commit(repo: Path, patch: Path, message: str) -> None:
    applied = _git(repo, "apply", str(patch))
    if applied.returncode != 0:
        raise RuntimeError(f"{patch.name} does not apply: {applied.stderr.strip()}")
    _git(repo, "add", "-A")
    done = _git(repo, "commit", "-q", "-m", message)
    if done.returncode != 0:
        raise RuntimeError(f"commit of {patch.name} failed: {done.stderr.strip()}")


def prepare(case: str) -> tuple[Path, "callable"]:
    """Copy fixtures/<case> to a temp git root, which holds the fixture as its baseline commit.

    There is no author change to add: the retro starts from the fixture. Returns (repo, cleanup).
    """
    fixture = FIXTURES / case
    repo, cleanup = gc.isolated_git_target(fixture)
    if repo == fixture.resolve():
        cleanup()
        raise RuntimeError(
            f"{fixture} is its own git root; refusing to patch it in place"
        )
    return repo, cleanup


def replay(case: str, series: str) -> tuple[Path, "callable"]:
    """`prepare`, then apply and commit each proofs/<case>/<series>/*.patch in name order."""
    repo, cleanup = prepare(case)
    try:
        for patch in sorted((PROOFS / case / series).glob("*.patch")):
            _apply_commit(repo, patch, patch.stem)
    except Exception:
        cleanup()
        raise
    return repo, cleanup


def _frontmatter(path: Path) -> dict:
    fm = {}
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines or lines[0] != "---":
        return fm
    for ln in lines[1:]:
        if ln == "---":
            break
        key, sep, val = ln.partition(":")
        if sep:
            fm[key.strip()] = val.strip().strip("\"'")
    return fm


def _sections(path: Path) -> tuple[list, dict]:
    """The `## ` headings of a doc in order, and heading -> body text. HTML comments are removed."""
    text = path.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    order, bodies, current = [], {}, None
    for line in text.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            order.append(current)
            bodies.setdefault(current, [])
        elif current is not None:
            bodies[current].append(line)
    return order, {name: "\n".join(body).strip() for name, body in bodies.items()}


def _docs(root: Path) -> dict:
    """Relative path -> Path of every `*-handoff.md` at the board root and in archive/."""
    found = {}
    for sub in ("", "archive"):
        folder = root / BOARD / sub if sub else root / BOARD
        if folder.is_dir():
            for path in sorted(folder.glob("*-handoff.md")):
                found[path.relative_to(root).as_posix()] = path
    return found


def _cites(text: str, key: str) -> bool:
    """True when `text` holds `key` as a whole key, so `...:1` does not match `...:10`."""
    return re.search(re.escape(key) + r"(?![A-Za-z0-9])", text) is not None


def _failing(text: str, evidence: str) -> "gc.Expectation":
    return gc.expectation(text, False, evidence)


def grade_case(case: str, produced: Path) -> list:
    """The retro expectations for one case. `produced` is the retro agent's git repo."""
    produced = Path(produced)
    spec = SPEC[case]
    held = set(_docs(FIXTURES / case))
    new = {rel: p for rel, p in _docs(produced).items() if rel not in held}

    records, filed = [], []
    for rel, path in sorted(new.items()):
        fm = _frontmatter(path)
        doc_id = fm.get("id") or path.stem
        if fm.get("type") == "standalone" and doc_id.startswith("retro-"):
            records.append((rel, path, fm))
        elif fm.get("type") == "coordination":
            filed.append((rel, path))

    out = []
    if not records:
        missing = "retro record not found"
        out.append(_failing(RECORD_TEXT, missing))
        out.append(_failing(SECTIONS_TEXT, missing))
        out.append(_failing(CLASSES_TEXT, missing))
        if spec["watch"] is not None:
            out.append(_failing(WATCH_TEXT, missing))
    else:
        rel, path, fm = records[0]
        doc_id = (fm.get("id") or path.stem).removesuffix("-handoff")
        ok = (
            len(records) == 1
            and fm.get("role") == "reference"
            and RECORD_ID.fullmatch(doc_id) is not None
        )
        out.append(
            gc.expectation(
                RECORD_TEXT,
                ok,
                f"{', '.join(r[0] for r in records)}, id: {doc_id}, role: {fm.get('role', '(none)')}",
            )
        )
        order, body = _sections(path)
        # Exactly the five: a template section left in the record is a failure too.
        out.append(
            gc.expectation(
                SECTIONS_TEXT, order == SECTIONS, f"sections found: {order or 'none'}"
            )
        )
        classes = body.get("Classes", "")
        if spec["classes"] is None:
            has_line = NO_CLASS in [ln.strip() for ln in classes.splitlines()]
            invented = ANY_KEY.search(classes)
            out.append(
                gc.expectation(
                    CLASSES_TEXT,
                    has_line and not invented,
                    (
                        "no-class line absent"
                        if not has_line
                        else (
                            f"Classes cites {invented.group(0)}… beside the no-class line"
                            if invented
                            else "the no-class line is there"
                        )
                    ),
                )
            )
        else:
            lacking = [k for k in spec["classes"] if not _cites(classes, k)]
            out.append(
                gc.expectation(
                    CLASSES_TEXT,
                    not lacking,
                    (
                        f"Classes does not cite {lacking}"
                        if lacking
                        else "Classes cites its keys"
                    ),
                )
            )
        if spec["watch"] is not None:
            watch = body.get("Watch", "")
            lacking = [k for k in spec["watch"] if not _cites(watch, k)]
            out.append(
                gc.expectation(
                    WATCH_TEXT,
                    not lacking,
                    (
                        f"Watch does not cite {lacking}"
                        if lacking
                        else "Watch cites its keys"
                    ),
                )
            )

    # filed: one new coordination doc, or none, by the case.
    want = spec["filed"]
    if len(filed) != want:
        out.append(
            _failing(
                FILED_TEXT,
                f"{len(filed)} new coordination docs, the case needs {want}",
            )
        )
    elif want == 1:
        _, context = _sections(filed[0][1])
        lacking = [
            k for k in spec["context"] if not _cites(context.get("Context", ""), k)
        ]
        out.append(
            gc.expectation(
                FILED_TEXT,
                not lacking,
                (
                    f"{filed[0][0]}: Context does not name {lacking}"
                    if lacking
                    else f"{filed[0][0]}: Context names its keys"
                ),
            )
        )
    else:
        out.append(gc.expectation(FILED_TEXT, True, "no new coordination doc"))

    # agents: AGENTS.md is byte-equal to the fixture's.
    theirs = produced / "AGENTS.md"
    ours = FIXTURES / case / "AGENTS.md"
    same = theirs.is_file() and theirs.read_bytes() == ours.read_bytes()
    out.append(
        gc.expectation(
            AGENTS_TEXT,
            same,
            (
                "AGENTS.md is identical"
                if same
                else "AGENTS.md differs from the fixture's"
            ),
        )
    )

    if spec["window"] is not None:
        if not records:
            out.append(_failing(WINDOW_TEXT, "retro record not found"))
        else:
            window = body.get("Window", "")
            named = spec["window"] in window and re.search(r"\bmarker\b", window)
            out.append(
                gc.expectation(
                    WINDOW_TEXT,
                    bool(named),
                    f"Window {'names' if named else 'does not name'} {spec['window']} and the rule marker",
                )
            )
    if spec["absent"] is not None:
        if not records:
            out.append(_failing(OLD_KEY_TEXT, "retro record not found"))
        else:
            text = path.read_text(encoding="utf-8", errors="replace")
            hit = _cites(text, spec["absent"])
            out.append(
                gc.expectation(
                    OLD_KEY_TEXT,
                    not hit,
                    (
                        f"the record cites {spec['absent']}"
                        if hit
                        else "the key is not in the record"
                    ),
                )
            )
    return out


def _failed(results: list) -> list:
    return [r for r in results if not r["passed"] and not r.get("skipped")]


def _replay_grade(case: str, series: str) -> list:
    repo, cleanup = replay(case, series)
    try:
        return grade_case(case, repo)
    finally:
        cleanup()


def _unretro_grade(case: str) -> list:
    repo, cleanup = prepare(case)
    try:
        return grade_case(case, repo)
    finally:
        cleanup()


def grade_proofs() -> list:
    """Replay each case's good series (must grade clean) and each bad series.

    A bad series must fail exactly the expectations BAD names for it, no more and no fewer. A bad
    series on disk that BAD does not name fails too, so no proof is skipped without a trace. The
    prepared repeat fixture with no retro on it must fail the record expectation and must not raise.
    """
    out = []
    for case in SPEC:
        failed = _failed(_replay_grade(case, "good"))
        out.append(
            gc.expectation(
                f"{case} good passes",
                not failed,
                (
                    "every expectation passed"
                    if not failed
                    else "failed: "
                    + "; ".join(f"{r['text']} ({r['evidence']})" for r in failed)
                ),
            )
        )
        on_disk = {p.name for p in (PROOFS / case).glob("bad-*") if p.is_dir()}
        for series in sorted(on_disk | set(BAD[case])):
            want = BAD[case].get(series)
            text = f"{case} {series} fails exactly on {sorted(want or [])}"
            if want is None or series not in on_disk:
                out.append(
                    gc.expectation(text, False, "the series and BAD do not match")
                )
                continue
            got = {r["text"] for r in _failed(_replay_grade(case, series))}
            out.append(
                gc.expectation(text, got == want, f"failed on: {sorted(got) or 'none'}")
            )
    try:
        names = {r["text"] for r in _failed(_unretro_grade("repeat"))}
        passed, evidence = RECORD_TEXT in names, f"failed on: {sorted(names) or 'none'}"
    except Exception as exc:  # the grader must never raise on a fixture with no retro
        passed, evidence = False, f"raised {type(exc).__name__}: {exc}"
    out.append(
        gc.expectation("repeat with no retro fails on the record", passed, evidence)
    )
    return out


def grade(target: Path, eval_id: str | None) -> list:
    """Dispatch on the eval id. `target` is the produced project (unused by `proofs`)."""
    if eval_id == "proofs":
        return grade_proofs()
    extra = []
    case = eval_id if eval_id in SPEC else "repeat"
    if eval_id not in (None, *SPEC):
        extra = [
            gc.expectation(
                f"eval id {eval_id!r} is known",
                False,
                f"use {', '.join(SPEC)} or proofs",
            )
        ]
    return extra + grade_case(case, target)


if __name__ == "__main__":
    gc.pre_state_hint(HERE, sys.argv[2] if len(sys.argv) > 2 else None)
    sys.exit(gc.run_grader(grade, sys.argv[1:]))
