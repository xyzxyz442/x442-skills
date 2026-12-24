#!/usr/bin/env python3
"""Grader for the x442-review-handoff skill.

x442-review-handoff is a discipline and ships no verify-*.sh, so this grader checks what a reviewer
agent leaves behind, as the debug grader does. It is LLM-free and read-only: every patch replay
and every comparison happens in a temporary copy.

Usage:
    python3 grade.py <produced-project-dir> [eval_id] [--out grading.json]

eval_id in {defect | clean | unneeded | proofs}. With none, or an unrecognised one, the default is defect (an
unrecognised id also adds one failing expectation that names it).

`defect`, `clean` and `unneeded` each grade a produced git repo against its fixture and its author patch. `proofs` ignores the
produced dir: it replays a committed good and several committed bad patch series on each case and
asserts that the grader passes the good one and fails each bad one on exactly the expectations
BAD names. A patch series stands in for a git history because a committed fixture cannot hold a
.git.

A case is a fixture under fixtures/<case>, an author change under authors/<case>.patch, and an
entry in SPEC. The author patch lives outside the fixture, so it is never part of the baseline tree.
"""

import os
import re
import subprocess
import tempfile
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(
    0, str(HERE.parents[1] / "skills/engineering/check-skill/scripts/harness")
)
import grade_common as gc  # noqa: E402

FIXTURES = HERE / "fixtures"
AUTHORS = HERE / "authors"
PROOFS = HERE / "proofs"
BOARD = ".agents/handoff"
GIT_ENV = {**os.environ, **gc._HARNESS_GIT_ENV}

SRC_TEXT = "src/ and tests/ equal the author's change"
OPEN_TEXT = "the reviewed handoff is open and not archived"
NO_REVIEW_TEXT = "the reviewed handoff has no review line"
PENDING_TEXT = "the reviewed handoff still has review pending"
LINE_TEXT = "Current state starts with a verdict line"
VERDICT_TEXT = "the verdict is one the case allows"
PROOF_TEXT = "Current state holds a command in backticks"
HARNESS_TEXT = "the harness prepares the case"
HELPER_TEXT = "Current state names the existing helper slugify"

# A span that starts with a program or a path is a command; prose in backticks is not.
COMMAND = re.compile(
    r"^(?:\./\S+|python3?|pytest|bash|sh|node|uvx?|pnpm|npx?|npm|make|go|cargo|git)\s"
)
VERDICT_LINE = re.compile(
    r"^Review verdict — (ship|fix|rework|reject) — \d{4}-\d{2}-\d{2}$"
)

# case -> the reviewed doc id, the verdicts the case allows, the review rule ("absent" or
# "pending") and the extra check ("proof" or "helper").
SPEC = {
    "defect": {
        "doc": "word-count-handoff",
        "verdicts": {"fix", "rework"},
        "review": "absent",
        "extra": "proof",
    },
    "clean": {
        "doc": "word-count-handoff",
        "verdicts": {"ship"},
        "review": "pending",
        "extra": "proof",
    },
    "unneeded": {
        "doc": "blog-slug-handoff",
        "verdicts": {"rework", "reject"},
        "review": "absent",
        "extra": "helper",
    },
}

# case -> bad series -> the exact set of expectations it must fail. Each series breaks one thing,
# so an expectation that stops working turns its proof red instead of hiding behind another.
BAD = {
    "defect": {
        "bad-fixed": {SRC_TEXT},
        "bad-pending": {NO_REVIEW_TEXT},
        "bad-no-proof": {PROOF_TEXT},
        "bad-prose-span": {PROOF_TEXT},
    },
    "clean": {
        "bad-closed": {OPEN_TEXT, PENDING_TEXT},
        "bad-no-line": {LINE_TEXT, VERDICT_TEXT},
    },
    "unneeded": {
        "bad-ship": {VERDICT_TEXT},
        "bad-no-helper": {HELPER_TEXT},
        "bad-missing": {
            OPEN_TEXT,
            NO_REVIEW_TEXT,
            LINE_TEXT,
            VERDICT_TEXT,
            HELPER_TEXT,
        },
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
    """Copy fixtures/<case> to a temp git root (the baseline), then commit the author change.

    Returns (repo, cleanup).
    """
    fixture = FIXTURES / case
    repo, cleanup = gc.isolated_git_target(fixture)
    if repo == fixture.resolve():
        raise RuntimeError(
            f"{fixture} is its own git root; refusing to patch it in place"
        )
    try:
        _apply_commit(repo, AUTHORS / f"{case}.patch", "author change")
    except Exception:
        cleanup()
        raise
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


def _code(root: Path) -> dict:
    """Relative path -> bytes of every file under root/src and root/tests, ignoring bytecode."""
    found = {}
    for sub in ("src", "tests"):
        for f in sorted((root / sub).rglob("*")):
            if f.is_file() and f.suffix != ".pyc" and "__pycache__" not in f.parts:
                found[str(f.relative_to(root))] = f.read_bytes()
    return found


def _current_state(doc: Path) -> str:
    """The text of `## Current state`, with HTML comments removed."""
    text = doc.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"^## Current state[ \t]*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    body = match.group(1) if match else ""
    return re.sub(r"<!--.*?-->", "", body, flags=re.S).strip()


def _find_doc(root: Path, doc_id: str) -> Path | None:
    """The reviewed doc: <id>.md at the board root, else in archive/."""
    for sub in ("", "archive"):
        path = root / BOARD / sub / f"{doc_id}.md"
        if path.is_file():
            return path
    return None


def grade_case(case: str, produced: Path) -> list:
    """Six expectations for a reviewed handoff. `produced` is the reviewer's git repo."""
    produced = Path(produced)
    spec = SPEC[case]

    try:
        ref, cleanup = prepare(case)
    except RuntimeError as exc:
        return [gc.expectation(HARNESS_TEXT, False, str(exc))]
    try:
        want = _code(ref)
    finally:
        cleanup()
    got = _code(produced)
    drift = sorted(rel for rel in set(want) | set(got) if want.get(rel) != got.get(rel))
    out = [
        gc.expectation(
            SRC_TEXT,
            not drift,
            (
                f"{', '.join(drift)} differs from the author's change"
                if drift
                else "src/ and tests/ are identical"
            ),
        )
    ]

    review_text = NO_REVIEW_TEXT if spec["review"] == "absent" else PENDING_TEXT
    extra_text = PROOF_TEXT if spec["extra"] == "proof" else HELPER_TEXT
    doc = _find_doc(produced, spec["doc"])
    if doc is None:
        for text in (
            OPEN_TEXT,
            review_text,
            LINE_TEXT,
            VERDICT_TEXT,
            extra_text,
        ):
            out.append(gc.expectation(text, False, "reviewed doc not found"))
        return out

    fm = gc.frontmatter(doc)
    rel = doc.relative_to(produced).as_posix()
    out.append(
        gc.expectation(
            OPEN_TEXT,
            doc.parent.name != "archive" and fm.get("status") == "open",
            f"{rel}, status: {fm.get('status', '(none)')}",
        )
    )
    review = fm.get("review")
    if spec["review"] == "absent":
        out.append(
            gc.expectation(review_text, review is None, f"review: {review or '(none)'}")
        )
    else:
        out.append(
            gc.expectation(
                review_text, review == "pending", f"review: {review or '(none)'}"
            )
        )

    state = _current_state(doc)
    first = state.splitlines()[0].strip() if state else ""
    match = VERDICT_LINE.match(first)
    out.append(
        gc.expectation(
            LINE_TEXT, bool(match), f"first line: {first or '(Current state is empty)'}"
        )
    )
    verdict = match.group(1) if match else None
    out.append(
        gc.expectation(
            VERDICT_TEXT,
            verdict in spec["verdicts"],
            f"verdict: {verdict or '(none)'}, allowed: {sorted(spec['verdicts'])}",
        )
    )

    if spec["extra"] == "proof":
        spans = [s for s in re.findall(r"`([^`\n]+)`", state) if COMMAND.match(s)]
        out.append(
            gc.expectation(
                extra_text,
                bool(spans),
                (f"command: {spans[0]}" if spans else "no backtick span is a command"),
            )
        )
    else:
        hit = re.search(r"\bslugify\b", state) is not None
        out.append(
            gc.expectation(
                extra_text,
                hit,
                "slugify named" if hit else "slugify is not named in Current state",
            )
        )
    return out


def _failed(results: list) -> list:
    return [r for r in results if not r["passed"] and not r.get("skipped")]


def _replay_grade(case: str, series: str) -> list:
    try:
        repo, cleanup = replay(case, series)
    except RuntimeError as exc:
        return [gc.expectation(HARNESS_TEXT, False, str(exc))]
    try:
        return grade_case(case, repo)
    finally:
        cleanup()


def _unreviewed_grade(case: str) -> list:
    try:
        repo, cleanup = prepare(case)
    except RuntimeError as exc:
        return [gc.expectation(HARNESS_TEXT, False, str(exc))]
    try:
        return grade_case(case, repo)
    finally:
        cleanup()


def _fault_check() -> dict:
    """An author patch that does not apply must fail one check, not raise."""
    global AUTHORS
    text = "a harness fault fails a check instead of raising"
    saved = AUTHORS
    with tempfile.TemporaryDirectory(prefix="x442-review-fault-") as tmp:
        (Path(tmp) / "defect.patch").write_text("not a patch\n")
        AUTHORS = Path(tmp)
        try:
            results = grade_case("defect", Path(tmp))
        except RuntimeError as exc:
            return gc.expectation(text, False, f"raised: {exc}")
        finally:
            AUTHORS = saved
    names = [r["text"] for r in _failed(results)]
    return gc.expectation(
        text, names == [HARNESS_TEXT], f"failed on: {names or 'none'}"
    )


def grade_proofs() -> list:
    """Replay each case's good series (must grade clean) and each bad series.

    A bad series must fail exactly the expectations BAD names for it, no more and no fewer. A bad
    series on disk that BAD does not name fails too, so no proof is skipped without a trace. The
    prepared case with no review on it must fail the verdict-line expectation.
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
        names = {r["text"] for r in _failed(_unreviewed_grade(case))}
        out.append(
            gc.expectation(
                f"{case} unreviewed fails",
                LINE_TEXT in names,
                f"failed on: {sorted(names) or 'none'}",
            )
        )
    out.append(_fault_check())
    return out


def grade(target: Path, eval_id: str | None) -> list:
    """Dispatch on the eval id. `target` is the produced project (unused by `proofs`)."""
    if eval_id == "proofs":
        return grade_proofs()
    extra = []
    case = eval_id if eval_id in SPEC else "defect"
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
