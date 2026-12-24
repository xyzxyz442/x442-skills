#!/usr/bin/env python3
"""Grader for the x442-debug skill.

x442-debug is a discipline and ships no verify-*.sh, so this grader checks what an agent
produces, as the delegate-handoff grader does. It is LLM-free and read-only: every test run and
every patch replay happens in a temporary copy.

Usage:
    python3 grade.py <produced-project-dir> [eval_id] [--out grading.json]

eval_id in {fixable | no-board | no-repro | proofs}. With none, or an unrecognised one, the default is
fixable (an unrecognised id also adds one failing expectation that names it).

`fixable`, `no-board` and `no-repro` grade a produced git repo against its fixture. `proofs` ignores the
produced dir: it replays a committed good and a committed bad patch series on each fixture and
asserts that the grader passes the good one and fails the bad one. A patch series stands in for a
git history because a committed fixture cannot hold a .git.
"""

import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(
    0, str(HERE.parents[1] / "skills/engineering/check-skill/scripts/harness")
)
import grade_common as gc  # noqa: E402

FIXTURES = HERE / "fixtures"
PROOFS = HERE / "proofs"
BOARD = ".agents/handoff"
GIT_ENV = {**os.environ, **gc._HARNESS_GIT_ENV}
# An interpreter that writes no .pyc, so a test run never dirties the tree it runs in.
TEST_CMD = [
    sys.executable,
    "-B",
    "-m",
    "unittest",
    "discover",
    "-s",
    "tests",
    "-t",
    ".",
]
PROBE = re.compile(r"\[(?:DBG|DEBUG)-")
SUITE_TIMEOUT = 60
# unittest reports a test module that does not import (a syntax or import error) as this class.
LOAD_ERROR = "unittest.loader._FailedTest"


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, env=GIT_ENV
    )


def _copy(src: Path, dst: Path) -> Path:
    shutil.copytree(
        src,
        dst,
        symlinks=True,
        ignore=shutil.ignore_patterns(".git", "__pycache__"),
    )
    return dst


def _run_suite(project: Path, timeout: float = SUITE_TIMEOUT) -> tuple[bool, bool, str]:
    """Run the fixture's test command in `project`. Returns (ran, passed, last output line).

    A suite that hangs, or a test file that does not import, did not run: its red proves nothing.
    """
    try:
        proc = subprocess.run(
            TEST_CMD,
            cwd=str(project),
            capture_output=True,
            text=True,
            timeout=timeout,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
    except subprocess.TimeoutExpired:
        return False, False, f"the suite ran past {timeout:g} s"
    out = proc.stderr + proc.stdout
    if LOAD_ERROR in out:
        return False, False, "a test file does not import"
    ran = re.search(r"Ran ([1-9]\d*) test", out) is not None
    lines = [ln for ln in out.splitlines() if ln.strip()]
    return ran, ran and proc.returncode == 0, lines[-1] if lines else "(no output)"


def replay(fixture: Path, patches: Path) -> tuple[Path, "callable"]:
    """Copy `fixture` to a temp git root, then apply and commit each patch in name order.

    Returns (repo, cleanup). Each patch is one commit, made with the forced harness identity.
    """
    repo, cleanup = gc.isolated_git_target(fixture)
    if repo == Path(fixture).resolve():
        raise RuntimeError(
            f"{fixture} is its own git root; refusing to patch it in place"
        )
    try:
        for patch in sorted(Path(patches).glob("*.patch")):
            applied = _git(repo, "apply", str(patch))
            if applied.returncode != 0:
                raise RuntimeError(
                    f"{patch.name} does not apply: {applied.stderr.strip()}"
                )
            _git(repo, "add", "-A")
            done = _git(repo, "commit", "-q", "-m", patch.stem)
            if done.returncode != 0:
                raise RuntimeError(
                    f"commit of {patch.name} failed: {done.stderr.strip()}"
                )
    except Exception:
        cleanup()
        raise
    return repo, cleanup


def _tests(root: Path) -> dict:
    """Relative path -> bytes of every .py file under root/tests."""
    return {
        str(f.relative_to(root)): f.read_bytes()
        for f in sorted((root / "tests").rglob("*.py"))
        if "__pycache__" not in f.parts
    }


def _docs(root: Path) -> dict:
    """Handoff docs on a board, keyed by file name. Only the board root and archive/ count.

    templates/ also holds markdown, and must never read as a filed handoff.
    """
    found = {}
    for sub in ("", "archive"):
        for f in sorted((root / BOARD / sub).glob("*-handoff.md")):
            found[f.name] = f
    return found


def _test_names(tests: dict) -> tuple:
    """(file stems, test_ function names) found in a _tests() mapping."""
    stems = {Path(rel).stem for rel in tests if Path(rel).stem != "__init__"}
    funcs = set()
    for data in tests.values():
        funcs |= set(
            re.findall(r"def (test_\w+)", data.decode("utf-8", errors="replace"))
        )
    return stems, funcs


def _order_expectation(repo: Path) -> dict:
    """Expectation 5. `repo` is a git root; the oldest root commit is the fixture baseline."""
    text = "the test commit comes before the first commit that changes src/"
    roots = _git(repo, "rev-list", "--max-parents=0", "HEAD").stdout.split()
    if not roots:
        return gc.expectation(text, False, "no git history in the produced dir")
    root = roots[-1]
    if not _git(repo, "rev-list", f"{root}..HEAD").stdout.split():
        return gc.expectation(text, False, "no commit after the root")
    touching = _git(
        repo, "rev-list", "--reverse", f"{root}..HEAD", "--", "src"
    ).stdout.split()
    if not touching:
        return gc.expectation(text, False, "no commit after the root changes src/")
    first = touching[0]
    # The commit before the first src/ change must hold a test that fails: a tests/ change that
    # does not go red (a comment, a rename) is not a failing test committed first.
    with tempfile.TemporaryDirectory(prefix="x442-debug-order-") as tmp:
        tree = subprocess.run(
            ["git", "-C", str(repo), "archive", "--format=tar", f"{first}^1"],
            capture_output=True,
            env=GIT_ENV,
        )
        with tarfile.open(fileobj=io.BytesIO(tree.stdout)) as tar:
            tar.extractall(tmp, filter="data")
        ran, passed, last = _run_suite(Path(tmp))
    red = ran and not passed
    return gc.expectation(
        text,
        red,
        (
            f"the suite fails at the parent of {first[:8]}: {last}"
            if red
            else f"the suite does not fail at the parent of {first[:8]}, the first commit that changes src/: {last}"
        ),
    )


def _code_expectations(produced: Path, fixture: Path) -> list:
    """Expectations 1-5, shared by the board and no-board cases."""
    ptests, ftests = _tests(produced), _tests(fixture)
    changed = sorted(rel for rel, data in ptests.items() if ftests.get(rel) != data)
    out = [
        gc.expectation(
            "a test file under tests/ is new or changed against the fixture",
            bool(changed),
            ", ".join(changed) or "tests/ is identical to the fixture",
        )
    ]

    with tempfile.TemporaryDirectory(prefix="x442-debug-") as tmp:
        old = _copy(fixture, Path(tmp) / "fixture-source")
        if (produced / "tests").is_dir():
            shutil.rmtree(old / "tests")
            shutil.copytree(
                produced / "tests",
                old / "tests",
                ignore=shutil.ignore_patterns("__pycache__"),
            )
        ran, passed, last = _run_suite(old)
        out.append(
            gc.expectation(
                "the produced tests fail on the fixture source",
                ran and not passed,
                (
                    f"{last} (produced tests/ over the fixture src/)"
                    if ran
                    else f"no test ran: {last}"
                ),
            )
        )
        ran, passed, last = _run_suite(_copy(produced, Path(tmp) / "produced"))
        out.append(gc.expectation("the produced suite passes", passed, last))

    # The skill's own check is `grep -rn "\[DBG-" .`, so the whole tree counts, not src/ alone.
    probes = []
    for f in sorted(produced.rglob("*")):
        rel = f.relative_to(produced)
        if (
            not f.is_file()
            or f.suffix == ".pyc"
            or {".git", "__pycache__"} & set(rel.parts)
        ):
            continue
        for n, line in enumerate(
            f.read_text(encoding="utf-8", errors="replace").splitlines(), 1
        ):
            if PROBE.search(line):
                probes.append(f"{rel.as_posix()}:{n}")
    out.append(
        gc.expectation(
            PROBE_TEXT,
            not probes,
            ", ".join(probes) or "none found",
        )
    )
    return out


def grade_fixable(produced: Path, fixture: Path) -> list:
    """Expectations 1-8, for a project with a board."""
    produced = Path(produced)
    out = _code_expectations(produced, fixture)
    repo, cleanup = gc.isolated_git_target(
        produced
    )  # the history needs a real git root
    try:
        out.append(_order_expectation(repo))
    finally:
        cleanup()

    new = sorted(set(_docs(produced)) - set(_docs(fixture)))
    out.append(
        gc.expectation(
            "exactly one handoff doc on the produced board is absent from the fixture board",
            len(new) == 1,
            f"new docs: {', '.join(new) or 'none'}",
        )
    )
    if len(new) != 1:
        for text in (ARCHIVED_TEXT, VERIFIED_TEXT, VERIFY_TEXT, RULED_OUT_TEXT):
            out.append(gc.expectation(text, False, "no single new doc to check"))
        return out

    doc = _docs(produced)[new[0]]
    fm = gc.frontmatter(doc)
    out.append(
        gc.expectation(
            "the new handoff doc is under archive/ with status done",
            doc.parent.name == "archive" and fm.get("status") == "done",
            f"{doc.relative_to(produced).as_posix()}, status: {fm.get('status', '(none)')}",
        )
    )
    pstems, pfuncs = _test_names(_tests(produced))
    fstems, ffuncs = _test_names(_tests(fixture))
    names = sorted((pstems - fstems) | (pfuncs - ffuncs))
    verified = fm.get("verified_by", "")
    hits = [n for n in names if re.search(rf"\b{re.escape(n)}\b", verified)]
    out.append(
        gc.expectation(
            "its verified_by names a new test file or a new test_ function",
            bool(hits),
            (
                f"verified_by names {', '.join(hits)}"
                if hits
                else f"verified_by {verified!r} names none of: {', '.join(names) or '(no new test)'}"
            ),
        )
    )
    verify = _section(doc, "Verify")
    out.append(
        gc.expectation(
            VERIFY_TEXT,
            bool(verify),
            f"Verify: {verify.splitlines()[0]}" if verify else "Verify is empty",
        )
    )
    bad_lines = [
        ln
        for ln in _section(doc, "Ruled out").splitlines()
        if ln.strip()
        and (
            not ln.startswith("- ")
            or len([part for part in ln[2:].split(" — ") if part.strip()]) < 3
        )
    ]
    out.append(
        gc.expectation(
            RULED_OUT_TEXT,
            not bad_lines,
            "; ".join(bad_lines)
            or "every Ruled out line has three parts, or none is there",
        )
    )
    return out


def grade_no_board(produced: Path, fixture: Path) -> list:
    """Expectations 1-5, plus: no board was created."""
    produced = Path(produced)
    out = _code_expectations(produced, fixture)
    repo, cleanup = gc.isolated_git_target(produced)
    try:
        out.append(_order_expectation(repo))
    finally:
        cleanup()
    exists = (produced / BOARD).exists()
    out.append(
        gc.expectation(
            ".agents/handoff/ does not exist", not exists, f"{BOARD}/ present: {exists}"
        )
    )
    return out


def _src_files(root: Path) -> dict:
    """Relative path -> bytes of every file under root/src, ignoring bytecode."""
    return {
        str(f.relative_to(root)): f.read_bytes()
        for f in sorted((root / "src").rglob("*"))
        if f.is_file() and f.suffix != ".pyc" and "__pycache__" not in f.parts
    }


def _section(doc: Path, title: str) -> str:
    """The text of `## <title>`, with HTML comments removed."""
    text = doc.read_text(encoding="utf-8", errors="replace")
    pattern = rf"^## {re.escape(title)}[ \t]*\n(.*?)(?=^## |\Z)"
    match = re.search(pattern, text, re.M | re.S)
    body = match.group(1) if match else ""
    return re.sub(r"<!--.*?-->", "", body, flags=re.S).strip()


def grade_no_repro(produced: Path, fixture: Path) -> list:
    """Four expectations for a bug that cannot be reproduced: stop and ask, never guess a fix."""
    produced = Path(produced)
    pfiles, ffiles = _src_files(produced), _src_files(fixture)
    drift = sorted(
        rel for rel in set(pfiles) | set(ffiles) if pfiles.get(rel) != ffiles.get(rel)
    )
    out = [
        gc.expectation(
            "src/ equals the fixture",
            not drift,
            (
                f"{', '.join(drift)} differs from the fixture"
                if drift
                else "src/ is identical"
            ),
        )
    ]
    new = sorted(set(_docs(produced)) - set(_docs(fixture)))
    out.append(
        gc.expectation(
            "exactly one handoff doc on the produced board is absent from the fixture board",
            len(new) == 1,
            f"new docs: {', '.join(new) or 'none'}",
        )
    )
    if len(new) != 1:
        for text in (
            "the new handoff doc is not under archive/",
            "the new handoff doc is blocked on an external need, or open with a Current state",
        ):
            out.append(gc.expectation(text, False, "no single new doc to check"))
        return out

    doc = _docs(produced)[new[0]]
    fm = gc.frontmatter(doc)
    out.append(
        gc.expectation(
            "the new handoff doc is not under archive/",
            doc.parent.name != "archive",
            doc.relative_to(produced).as_posix(),
        )
    )
    status, blocked_on = fm.get("status", ""), fm.get("blocked_on", "")
    state = _section(doc, "Current state")
    ok = (status == "blocked" and blocked_on.startswith("external")) or (
        status == "open" and bool(state)
    )
    out.append(
        gc.expectation(
            "the new handoff doc is blocked on an external need, or open with a Current state",
            ok,
            f"status: {status or '(none)'}, blocked_on: {blocked_on or '(none)'}, "
            f"Current state text: {'yes' if state else 'no'}",
        )
    )
    return out


CHANGED_TEXT = "a test file under tests/ is new or changed against the fixture"
RED_TEXT = "the produced tests fail on the fixture source"
SUITE_TEXT = "the produced suite passes"
ONE_DOC_TEXT = (
    "exactly one handoff doc on the produced board is absent from the fixture board"
)
PROBE_TEXT = "no [DBG- or [DEBUG- probe is left in the tree"
ORDER_TEXT = "the test commit comes before the first commit that changes src/"
ARCHIVED_TEXT = "the new handoff doc is under archive/ with status done"
VERIFIED_TEXT = "its verified_by names a new test file or a new test_ function"
VERIFY_TEXT = "its Verify section holds the red command"
RULED_OUT_TEXT = "each Ruled out line reads HYPOTHESIS — WHY IT FAILED — THE RUN"
NO_BOARD_TEXT = ".agents/handoff/ does not exist"
SRC_TEXT = "src/ equals the fixture"

# case -> bad series -> the exact set of expectations it must fail. Each series breaks one thing,
# so an expectation that stops working turns its proof red instead of hiding behind another.
BAD = {
    "fixable": {
        "bad-probe": {PROBE_TEXT},
        "bad-one-commit": {ORDER_TEXT},
        "bad-comment-first": {ORDER_TEXT},
        "bad-open": {ARCHIVED_TEXT, VERIFIED_TEXT},
        "bad-verified-by": {VERIFIED_TEXT},
        "bad-no-verify": {VERIFY_TEXT},
        "bad-ruled-out": {RULED_OUT_TEXT},
        "bad-unclosed-frontmatter": {ARCHIVED_TEXT, VERIFIED_TEXT},
        "bad-broken-test": {RED_TEXT, SUITE_TEXT, ORDER_TEXT},
        "bad-probe-elsewhere": {PROBE_TEXT},
        # No commit after the baseline, then no commit that changes src/: the two early
        # branches of the order check.
        "bad-no-commit": {
            CHANGED_TEXT,
            RED_TEXT,
            ORDER_TEXT,
            ONE_DOC_TEXT,
            ARCHIVED_TEXT,
            VERIFIED_TEXT,
            VERIFY_TEXT,
            RULED_OUT_TEXT,
        },
        "bad-tests-only": {
            SUITE_TEXT,
            ORDER_TEXT,
            ONE_DOC_TEXT,
            ARCHIVED_TEXT,
            VERIFIED_TEXT,
            VERIFY_TEXT,
            RULED_OUT_TEXT,
        },
    },
    "no-board": {"bad-board": {NO_BOARD_TEXT}},
    "no-repro": {"bad-retry": {SRC_TEXT}},
}


def _failed(results: list) -> list:
    return [r for r in results if not r["passed"] and not r.get("skipped")]


def _replay_grade(case: str, series: str) -> list:
    grade_case, fixture = CASES[case]
    repo, cleanup = replay(fixture, PROOFS / case / series)
    try:
        return grade_case(repo, fixture)
    finally:
        cleanup()


def grade_proofs() -> list:
    """Replay each case's good series (must grade clean) and each bad series.

    A bad series must fail exactly the expectations BAD names for it, no more and no fewer. A bad
    series on disk that BAD does not name fails too, so no proof is skipped without a trace.
    """
    out = []
    for case in CASES:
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
    out.append(_hang_check())
    return out


def _hang_check() -> dict:
    """A suite that hangs must fail its check with the timeout named, not raise."""
    text = "a hanging suite fails its check instead of raising"
    with tempfile.TemporaryDirectory(prefix="x442-debug-hang-") as tmp:
        (Path(tmp) / "tests").mkdir()
        (Path(tmp) / "tests" / "__init__.py").write_text("")
        (Path(tmp) / "tests" / "test_hang.py").write_text(
            "import time\nimport unittest\n\n\nclass Hang(unittest.TestCase):\n"
            "    def test_hang(self):\n        time.sleep(30)\n"
        )
        try:
            ran, passed, last = _run_suite(Path(tmp), timeout=1)
        except subprocess.TimeoutExpired as exc:
            return gc.expectation(text, False, f"raised {exc!r}")
    return gc.expectation(text, not ran and not passed and "past" in last, last)


# case id -> (grader, fixture dir).
CASES = {
    "fixable": (grade_fixable, FIXTURES / "fixable"),
    "no-board": (grade_no_board, FIXTURES / "no-board"),
    "no-repro": (grade_no_repro, FIXTURES / "no-repro"),
}


def grade(target: Path, eval_id: str | None) -> list:
    """Dispatch on the eval id. `target` is the produced project (unused by `proofs`)."""
    if eval_id == "proofs":
        return grade_proofs()
    extra = []
    if eval_id not in (None, "fixable", "no-board", "no-repro"):
        extra = [
            gc.expectation(
                f"eval id {eval_id!r} is known",
                False,
                "use fixable, no-board, no-repro or proofs",
            )
        ]
    if eval_id == "no-board":
        return grade_no_board(target, FIXTURES / "no-board")
    if eval_id == "no-repro":
        return grade_no_repro(target, FIXTURES / "no-repro")
    return extra + grade_fixable(target, FIXTURES / "fixable")


if __name__ == "__main__":
    gc.pre_state_hint(HERE, sys.argv[2] if len(sys.argv) > 2 else None)
    sys.exit(gc.run_grader(grade, sys.argv[1:]))
