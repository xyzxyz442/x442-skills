#!/usr/bin/env python3
"""Shared, skill-agnostic grading helpers for the x442-skills eval harness.

Every assertion returns a {"text", "passed", "evidence"} dict — the evidence string
explains the verdict so a reviewer never has to re-derive it. A skill's grade.py composes
these into a grading.json. See ../../docs/harness-structure.md.

Read-only and LLM-free: these helpers inspect files and run the skill's bundled
verify-*.sh (itself read-only). They never call an LLM or hit the network, so they are safe
to run in CI or by hand.

Self-test:  python3 grade_common.py --selftest
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

Expectation = dict  # {"text": str, "passed": bool, "evidence": str}


def expectation(text: str, passed: bool, evidence: str) -> Expectation:
    """Build the canonical {text, passed, evidence} triple."""
    return {"text": text, "passed": bool(passed), "evidence": str(evidence)}


def skipped(text: str, reason: str) -> Expectation:
    """An expectation that did NOT run — e.g. an optional tool is absent on this machine.

    A skip counts toward neither `passed` nor `failed`: `pass_rate` is computed over the
    *graded* checks (total minus skips) and `run_grader` never fails a run for a skip. But it is
    still recorded in the expectations list and tallied in `summary.skipped`, so a run that covers
    less than usual is never silent. Carries a fourth `"skipped": True` key; the plain three-key
    `expectation()` is unaffected.
    """
    return {"text": text, "passed": False, "evidence": str(reason), "skipped": True}


def file_exists(root: Path, rel: str) -> Expectation:
    """Pass if `root/rel` exists and is a non-empty file."""
    p = Path(root) / rel
    if not p.is_file():
        return expectation(f"{rel} exists and is non-empty", False, f"{rel} missing")
    size = p.stat().st_size
    return expectation(
        f"{rel} exists and is non-empty", size > 0, f"{rel} size: {size} bytes"
    )


def contains(
    root: Path, rel: str, needle: str, *, label: str | None = None
) -> Expectation:
    """Pass if file `root/rel` contains the literal substring `needle`."""
    text = label or f"{rel} contains {needle!r}"
    p = Path(root) / rel
    if not p.is_file():
        return expectation(text, False, f"{rel} missing")
    present = needle in p.read_text(encoding="utf-8", errors="replace")
    return expectation(text, present, f"{needle!r} present: {present}")


def not_contains(
    root: Path, rel: str, needle: str, *, label: str | None = None
) -> Expectation:
    """Pass if file `root/rel` does NOT contain the literal substring `needle`.

    The negation of contains(). Used to assert a tool did NOT receive the end-of-turn
    refresh hook (the single-refresh-owner invariant), where a missing file is a failure
    rather than a vacuous pass.
    """
    text = label or f"{rel} lacks {needle!r}"
    p = Path(root) / rel
    if not p.is_file():
        return expectation(text, False, f"{rel} missing")
    absent = needle not in p.read_text(encoding="utf-8", errors="replace")
    return expectation(text, absent, f"{needle!r} present: {not absent}")


def no_fabrication(root: Path, rel: str) -> Expectation:
    """Pass if `root/rel` does NOT exist — used to assert the skill invented nothing.

    e.g. on the setup-graph-hooks `no-agents-md` precondition case, AGENTS.md must not be
    fabricated.
    """
    p = Path(root) / rel
    absent = not p.exists()
    return expectation(f"{rel} not fabricated", absent, f"{rel} present: {not absent}")


def json_roundtrip(root: Path, rel: str) -> Expectation:
    """Pass if `root/rel` parses as JSON."""
    p = Path(root) / rel
    if not p.is_file():
        return expectation(f"{rel} is valid JSON", False, f"{rel} missing")
    try:
        json.loads(p.read_text(encoding="utf-8"))
        return expectation(f"{rel} is valid JSON", True, "parsed OK")
    except json.JSONDecodeError as exc:
        return expectation(f"{rel} is valid JSON", False, f"parse error: {exc}")


def git_diff_empty(target: Path) -> Expectation:
    """Idempotency: a re-run must leave nothing dirty under `target`.

    A non-repo target fails rather than passing vacuously — an empty `git status` from a
    directory that isn't a repo would otherwise read as "clean".
    """
    proc = subprocess.run(
        ["git", "-C", str(target), "status", "--porcelain"],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return expectation(
            "re-run produces an empty diff", False, "target is not a git repo"
        )
    dirty = proc.stdout.strip()
    return expectation(
        "re-run produces an empty diff", not dirty, dirty or "working tree clean"
    )


_SUMMARY_RE = re.compile(
    r"Summary:\s*(\d+)\s+passed,\s*(\d+)\s+warnings,\s*(\d+)\s+failed"
)


def run_verify_script(
    script: Path, target: Path, *, env: dict | None = None
) -> Expectation:
    """Run a skill's bundled verify-*.sh against `target` and grade it.

    Parses the script's `Summary: N passed, W warnings, F failed` line and its exit code.
    The script is read-only by contract; this only invokes it, never an LLM.
    Returns one expectation whose evidence carries the verbatim Summary line + exit code.

    A missing script fails rather than raising. A script that prints no Summary line also
    fails (`failed` stays None, so `failed == 0` is False) — a verifier that forgets its
    summary is treated as broken, not silently passed.

    `env` (when given) fully replaces the subprocess environment — used by the cross-repo
    grader to pin a throwaway `$HOME`, so a verifier that reads `~/.code-review-graph/` sees a
    sandboxed registry instead of the machine's real one.
    """
    script, target = Path(script), Path(target)
    name = script.name
    if not script.is_file():
        return expectation(f"{name} passes", False, f"{name} not found at {script}")
    proc = subprocess.run(
        ["bash", str(script), str(target)],
        capture_output=True,
        text=True,
        env=env,
    )
    match = _SUMMARY_RE.search(proc.stdout)
    summary = match.group(0) if match else "(no Summary line)"
    failed = int(match.group(3)) if match else None
    passed = proc.returncode == 0 and failed == 0
    evidence = f"{summary} (exit {proc.returncode})"
    return expectation(f"{name} passes", passed, evidence)


def verify_findings(script: Path, target: Path, *, env: dict | None = None) -> dict:
    """Run a verifier in `--json` mode and return its findings keyed by id.

    Exit codes can only ever say "something failed". Roughly half of what these verifiers check is
    ADVISORY by design — staleness, size, weak evidence, a board with no remote — and none of it
    changes the exit code, so a grader reading only the status is blind to exactly the checks most
    likely to rot. This is the channel that makes those gradeable.

    Returns {} when the script is missing or does not support `--json`, so a caller can degrade to
    exit-code grading rather than crash on an older verifier.
    """
    script, target = Path(script), Path(target)
    if not script.is_file():
        return {}
    proc = subprocess.run(
        ["bash", str(script), str(target), "--json"],
        capture_output=True,
        text=True,
        env=env,
    )
    try:
        doc = json.loads(proc.stdout)
    except (ValueError, TypeError):
        return {}
    out: dict = {}
    for f in doc.get("findings", []):
        out.setdefault(f["id"], []).append(f)
    return out


def finding(
    findings: dict, fid: str, level: str, *, label: str | None = None
) -> Expectation:
    """Assert that check `fid` reported `level`.

    Asserts on the ID, never on the message: ids are the stable contract and prose is reworded
    freely. `level` may be a single value or a "/"-separated set for a check with more than one
    acceptable outcome.
    """
    want = set(level.split("/"))
    hits = findings.get(fid, [])
    got = sorted({h["level"] for h in hits})
    text = label or f"{fid} is {level}"
    if not hits:
        if not findings:
            known = "no findings at all (verifier gave no JSON?)"
        else:
            # A check with several remediations reports under sub-ids (payload.version.behind,
            # .ahead, .unknown). Saying "did not run" when one of those fired is a lie that sends
            # the reader looking for a check that is working perfectly — name what DID come back.
            siblings = sorted(k for k in findings if k.startswith(fid + "."))
            known = (
                "not reported; "
                + ", ".join(
                    f"{k} came back {findings[k][0]['level']}" for k in siblings
                )
                if siblings
                else "check did not run"
            )
        return expectation(text, False, f"{fid}: {known}")
    passed = bool(want & set(got))
    msg = hits[0].get("message", "")
    return expectation(text, passed, f"{fid}: {'/'.join(got)} — {msg[:160]}")


def no_findings_at(
    findings: dict, level: str, *, ignore: "set[str] | None" = None
) -> Expectation:
    """Assert that nothing came back at `level` (e.g. no fails), listing anything that did."""
    ignore = ignore or set()
    hits = [
        f
        for lst in findings.values()
        for f in lst
        if f["level"] == level and f["id"] not in ignore
    ]
    ids = sorted({f["id"] for f in hits})
    return expectation(
        f"no {level} findings"
        + (f" (ignoring {', '.join(sorted(ignore))})" if ignore else ""),
        not hits,
        "none" if not hits else f"{len(hits)}: {', '.join(ids)}",
    )


def frontmatter(path: Path) -> dict:
    """The `key: value` lines between a leading `---` and the next `---`, as a dict.

    A doc whose closing `---` is missing has no frontmatter: reading on would take body lines,
    such as a `status:` in prose, for keys. A missing file has none either. One surrounding run
    of quote characters is stripped from each value.
    """
    if not path.is_file():
        return {}
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return {}
    fm = {}
    for ln in lines[1 : lines.index("---", 1)]:
        key, sep, val = ln.partition(":")
        if sep:
            fm[key.strip()] = val.strip().strip("\"'")
    return fm


def _rollup(expectations: list[Expectation]) -> dict:
    """Tally a list of expectations into the `summary` block.

    Skips (`e["skipped"]`) count toward neither passed nor failed: `pass_rate` and `failed` are
    computed over the *graded* checks (total minus skips). A list with no skips yields exactly the
    old summary (`skipped == 0`, `graded == total`), so existing grading.json and exit codes are
    unchanged. This is the single source of the summary math — both write_grading() and summarize()
    call it, so the two can never drift.
    """
    passed = sum(1 for e in expectations if e["passed"])
    skips = sum(1 for e in expectations if e.get("skipped"))
    total = len(expectations)
    graded = total - skips
    return {
        "pass_rate": (passed / graded) if graded else 0.0,
        "passed": passed,
        "failed": graded - passed,
        "skipped": skips,
        "total": total,
    }


def write_grading(
    out_path: Path, expectations: list[Expectation], timing: dict | None = None
) -> dict:
    """Roll a list of expectations into a grading.json and write it."""
    grading = {
        "expectations": expectations,
        "summary": _rollup(expectations),
        "timing": timing or {},
    }
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(grading, indent=2) + "\n", encoding="utf-8")
    return grading


def summarize(expectations: list[Expectation]) -> dict:
    """Build the same dict write_grading() writes, without touching disk.

    Lets grade.py print a grading to stdout when no --out is given.
    """
    return {
        "expectations": expectations,
        "summary": _rollup(expectations),
        "timing": {},
    }


def repo_root(start: Path) -> Path:
    """Walk up from `start` to the repo root — the first ancestor holding a skills/ dir."""
    return next(p for p in Path(start).resolve().parents if (p / "skills").is_dir())


def payload_cli(start: Path) -> Path:
    """The one `handoff` CLI the harness runs.

    Fixture boards no longer vendor a copy of it. A board ships a small dispatcher at
    <board>/handoff which execs a CLI found via $HANDOFF_BIN, a user-level install, or a vendored
    copy — so the harness points $HANDOFF_BIN at the skill's payload and every fixture runs the
    binary under test by construction. A committed per-fixture copy could only ever be a mirror
    that someone forgets to re-sync, and 13 of them were.

    Deliberately NOT used by graders whose fixture is a cold clone (a legacy board carrying its own
    CLI): there, which binary answers is the thing being graded.
    """
    return repo_root(start) / "skills/engineering/setup-handoff/scripts/payload/handoff"


# What no grader may inherit. HANDOFF_BOARD_PATH points the handoff CLI at a real board. A git config
# in the environment beats the one of a scratch repo: `run-afk` sets core.hooksPath this way, and an
# installer under test then writes into the guard folder of that run.
NOT_INHERITED = (
    "HANDOFF_",
    "GIT_CONFIG_COUNT",
    "GIT_CONFIG_KEY_",
    "GIT_CONFIG_VALUE_",
    "GIT_CONFIG_PARAMETERS",
)


def grader_env() -> dict[str, str]:
    """The environment for a grader process: the one of the caller, without NOT_INHERITED."""
    return {k: v for k, v in os.environ.items() if not k.startswith(NOT_INHERITED)}


_HARNESS_GIT_ENV = {
    "GIT_AUTHOR_NAME": "x442-harness",
    "GIT_AUTHOR_EMAIL": "harness@x442.local",
    "GIT_COMMITTER_NAME": "x442-harness",
    "GIT_COMMITTER_EMAIL": "harness@x442.local",
}


def _disable_git_maintenance() -> None:
    """Stop every git process a grader starts from running maintenance in the background.

    `git commit` starts a detached `git maintenance run`, which holds .git/objects/maintenance.lock
    for a moment. A grader that copies the repo then lists the file and fails when it is gone, so
    an eval stays ungraded at random. The settings go in the environment, where the scripts under
    test inherit them too, and after any settings that are already there.
    """
    count = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
    for key, value in (("maintenance.auto", "false"), ("gc.auto", "0")):
        os.environ[f"GIT_CONFIG_KEY_{count}"] = key
        os.environ[f"GIT_CONFIG_VALUE_{count}"] = value
        count += 1
    os.environ["GIT_CONFIG_COUNT"] = str(count)


# At import: every grader imports this module before it starts a process or copies os.environ.
_disable_git_maintenance()


def _git_toplevel(path: Path) -> Path | None:
    """The git working-tree root that contains `path`, or None if `path` is in no repo."""
    proc = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
    )
    return (
        Path(proc.stdout.strip()).resolve()
        if proc.returncode == 0 and proc.stdout.strip()
        else None
    )


def git_init_commit(path: Path, message: str = "harness baseline") -> None:
    """`git init` `path` (if needed) and commit its whole tree, honoring its .gitignore.

    Gives a fixture a clean, self-contained baseline so `git status --porcelain` reflects the
    fixture alone. Author/committer identity is forced via env so the machine's git config can
    neither block the commit (missing user.name) nor leak into it.
    """
    path = Path(path)
    if not (path / ".git").exists():
        subprocess.run(["git", "-C", str(path), "init", "-q"], check=True)
    env = {**os.environ, **_HARNESS_GIT_ENV}
    subprocess.run(["git", "-C", str(path), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(path), "commit", "-q", "--allow-empty", "-m", message],
        env=env,
        check=True,
    )


def isolated_git_target(target: Path) -> tuple[Path, "callable"]:
    """Return `(graded_target, cleanup)` — a target the bundled verify-*.sh can grade correctly.

    The skills' `verify-*.sh` (and `git_diff_empty`) resolve the *git toplevel*, not the passed
    directory, and the graph hooks resolve their `graph.db` from that same toplevel. A fixture
    that lives inside a larger repo — this harness inside x442-skills — therefore makes every one
    of those grade the OUTER repo instead of the fixture, which is the in-git-tree leak that made
    wired fixtures score below 1.00 when run in place.

    When `target` is already its own git root, grade it in place (cleanup is a no-op). Otherwise
    copy it to a fresh temp dir and `git init` there, so the toplevel *is* the fixture. `cleanup()`
    leaves the temp copy for the OS to reap, because shipped tooling never deletes a tree (ADR 0028).
    """
    target = Path(target).resolve()
    if _git_toplevel(target) == target:
        return target, (lambda: None)
    tmp = Path(tempfile.mkdtemp(prefix="x442-iso-"))
    # .resolve(): on macOS mkdtemp hands back /var/... (a symlink to /private/var/...), while
    # `git rev-parse --show-toplevel` reports the realpath. Return the resolved path so callers
    # comparing against the toplevel (and the hooks' own path hashing) stay consistent.
    dest = (tmp / target.name).resolve()
    shutil.copytree(target, dest, symlinks=True)
    git_init_commit(dest)
    return dest, (lambda: None)


def eval_kind(workspace_here: Path, eval_id: str | None) -> str | None:
    """The `kind` an eval declares in its workspace's evals/evals.json, or None.

    `kind` is one of "pre-state" (fails raw by design; needs the skill first), "post-state"
    (gradeable to 1.00 raw), or "precondition" (a refusal/skip case that passes raw). The label is
    data, kept only in evals.json — this reads it so a grader never has to duplicate the mapping.
    Missing file / eval / key all return None rather than raising.
    """
    if not eval_id:
        return None
    try:
        evals = json.loads(
            (Path(workspace_here) / "evals" / "evals.json").read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError):
        return None
    for e in evals.get("evals", []):
        if e.get("id") == eval_id:
            return e.get("kind")
    return None


def pre_state_hint(workspace_here: Path, eval_id: str | None) -> None:
    """Print a one-line stderr note when `eval_id` is a pre-state input.

    Pre-state fixtures are *inputs* an agent must run the skill against; graded raw they score ~0 by
    design. Emitting this hint keeps that expected 0.0 from reading as a broken grader. No-op for
    post-state / precondition / unlabeled evals.
    """
    if eval_kind(workspace_here, eval_id) == "pre-state":
        print(
            f"[grade] '{eval_id}' is a pre-state input — graded raw it is expected to fail; "
            f"an agent must run the skill first, then re-grade the produced dir.",
            file=sys.stderr,
        )


def run_grader(grade_fn, argv: list[str]) -> int:
    """Shared CLI for every workspace grade.py.

        python3 grade.py <produced-project-dir> [eval_id] [--out grading.json]

    `grade_fn(target, eval_id) -> list[Expectation]`. Prints grading.json to stdout and
    also writes it when --out is given. Exits 0 iff no expectation failed.
    """
    if not argv:
        return 2
    out = None
    if "--out" in argv:
        i = argv.index("--out")
        out = argv[i + 1]
        argv = argv[:i] + argv[i + 2 :]
    target = Path(argv[0]).resolve()
    eval_id = argv[1] if len(argv) > 1 else None

    expectations = grade_fn(target, eval_id)
    grading = write_grading(Path(out), expectations) if out else summarize(expectations)
    print(json.dumps(grading, indent=2))
    return 0 if grading["summary"]["failed"] == 0 else 1


def _selftest() -> int:
    import tempfile

    e = expectation("sample", True, "because")
    assert set(e) == {"text", "passed", "evidence"}, e
    assert e == json.loads(json.dumps(e)), "triple must JSON round-trip"
    assert _SUMMARY_RE.search("Summary: 8 passed, 1 warnings, 0 failed").group(3) == "0"

    # A skip is a fourth kind of expectation: recorded, JSON-safe, and counted toward neither
    # passed nor failed. pass_rate is computed over the graded checks (total minus skips).
    s = skipped("optional tool absent", "graphify not installed")
    assert s["skipped"] is True and s["passed"] is False, s
    assert s == json.loads(json.dumps(s)), "skip must JSON round-trip"
    roll = _rollup(
        [
            expectation("a", True, "ok"),
            skipped("b", "n/a"),
            expectation("c", False, "no"),
        ]
    )
    assert roll == {
        "pass_rate": 0.5,
        "passed": 1,
        "failed": 1,
        "skipped": 1,
        "total": 3,
    }, roll
    allskip = _rollup([skipped("x", "n/a")])
    assert allskip == {
        "pass_rate": 0.0,
        "passed": 0,
        "failed": 0,
        "skipped": 1,
        "total": 1,
    }, allskip
    # run_grader-style exit gate: a run of passes + skips (no fails) exits 0.
    assert (
        summarize([expectation("a", True, "ok"), skipped("b", "n/a")])["summary"][
            "failed"
        ]
        == 0
    )

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "AGENTS.md").write_text("# AGENTS\n@guidelines\n", encoding="utf-8")
        (root / "empty.md").write_text("", encoding="utf-8")
        (root / "cfg.json").write_text('{"a": 1}', encoding="utf-8")

        assert file_exists(root, "AGENTS.md")["passed"]
        assert not file_exists(root, "empty.md")["passed"], "empty file must fail"
        assert not file_exists(root, "nope.md")["passed"]
        assert contains(root, "AGENTS.md", "@guidelines")["passed"]
        assert not contains(root, "AGENTS.md", "absent")["passed"]
        assert not_contains(root, "AGENTS.md", "absent")["passed"]
        assert not not_contains(root, "AGENTS.md", "@guidelines")["passed"]
        assert not not_contains(root, "missing.md", "x")[
            "passed"
        ], "missing file must fail"
        assert no_fabrication(root, "invented.md")["passed"]
        assert not no_fabrication(root, "AGENTS.md")["passed"]
        assert json_roundtrip(root, "cfg.json")["passed"]
        assert not json_roundtrip(root, "AGENTS.md")["passed"]

        (root / "ok.md").write_text(
            "---\nstatus: 'done'\n---\nbody: x\n", encoding="utf-8"
        )
        (root / "open.md").write_text(
            "---\nstatus: open\nstatus: done\n", encoding="utf-8"
        )
        assert frontmatter(root / "ok.md") == {"status": "done"}
        assert (
            frontmatter(root / "open.md") == {}
        ), "an unclosed block is not frontmatter"
        assert frontmatter(root / "absent.md") == {}

        # A verifier that prints no Summary line must FAIL, not silently pass.
        bad = root / "verify-silent.sh"
        bad.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        exp = run_verify_script(bad, root)
        assert not exp["passed"], "no Summary line must fail"
        assert "(no Summary line)" in exp["evidence"], exp

        good = root / "verify-good.sh"
        good.write_text(
            "#!/usr/bin/env bash\necho 'Summary: 8 passed, 1 warnings, 0 failed'\nexit 0\n",
            encoding="utf-8",
        )
        exp = run_verify_script(good, root)
        assert exp["passed"], exp
        assert (
            exp["evidence"] == "Summary: 8 passed, 1 warnings, 0 failed (exit 0)"
        ), exp

        fail = root / "verify-fail.sh"
        fail.write_text(
            "#!/usr/bin/env bash\necho 'Summary: 2 passed, 0 warnings, 3 failed'\nexit 1\n",
            encoding="utf-8",
        )
        assert not run_verify_script(fail, root)["passed"]
        assert not run_verify_script(root / "absent.sh", root)[
            "passed"
        ], "missing script must fail"

        # A non-repo target must fail rather than passing on an empty `git status`.
        assert not git_diff_empty(root)["passed"]

        grading = write_grading(
            root / "grading.json",
            [
                expectation("a", True, "ok"),
                expectation("b", False, "nope"),
            ],
        )
        assert grading["summary"] == {
            "pass_rate": 0.5,
            "passed": 1,
            "failed": 1,
            "skipped": 0,
            "total": 2,
        }
        assert (root / "grading.json").is_file()
        assert (
            summarize([])["summary"]["pass_rate"] == 0.0
        ), "empty must not divide by zero"

        # Isolation: a fixture NESTED in an outer repo must be copied out so git_diff_empty and
        # verify-*.sh see the fixture, not the outer tree. Build outer-repo/nested and dirty the
        # outer tree; the isolated copy must still be clean and be its own git root.
        outer = root / "outer"
        nested = outer / "nested"
        nested.mkdir(parents=True)
        (nested / "keep.txt").write_text("fixture\n", encoding="utf-8")
        git_init_commit(outer)
        (outer / "dirty.txt").write_text(
            "outer tree is dirty\n", encoding="utf-8"
        )  # outer only
        assert not git_diff_empty(nested)[
            "passed"
        ], "nested target must see the dirty OUTER tree"
        graded, cleanup = isolated_git_target(nested)
        try:
            assert graded != nested, "a nested target must be relocated"
            assert (
                _git_toplevel(graded) == graded
            ), "isolated copy must be its own git root"
            assert (
                graded / "keep.txt"
            ).is_file(), "isolation must preserve fixture contents"
            assert git_diff_empty(graded)["passed"], "isolated copy must be clean"
        finally:
            cleanup()
        assert graded.is_dir(), "cleanup must leave the temp copy (ADR 0028)"

        # A commit must not leave a background process that adds and deletes files in .git.
        traced = root / "traced"
        traced.mkdir()
        trace = root / "git-trace.txt"
        os.environ["GIT_TRACE"] = str(trace)
        try:
            git_init_commit(traced)
        finally:
            del os.environ["GIT_TRACE"]
        log = trace.read_text(encoding="utf-8")
        assert "commit" in log, "the trace must record the commit"
        assert "maintenance run" not in log, "git started background maintenance"

        # A target that is ALREADY its own git root is graded in place (no relocation).
        standalone = root / "standalone"
        standalone.mkdir()
        (standalone / "f.txt").write_text("x\n", encoding="utf-8")
        git_init_commit(standalone)
        graded2, cleanup2 = isolated_git_target(standalone)
        try:
            assert (
                graded2 == standalone.resolve()
            ), "own-root target must not be relocated"
        finally:
            cleanup2()

        # eval_kind reads the `kind` label from a workspace's evals/evals.json; missing
        # file/eval/key all return None rather than raising.
        ws = root / "ws"
        (ws / "evals").mkdir(parents=True)
        (ws / "evals" / "evals.json").write_text(
            json.dumps(
                {
                    "evals": [
                        {"id": "fresh", "kind": "pre-state"},
                        {"id": "wired", "kind": "post-state"},
                        {"id": "nolabel"},
                    ]
                }
            ),
            encoding="utf-8",
        )
        assert eval_kind(ws, "fresh") == "pre-state"
        assert eval_kind(ws, "wired") == "post-state"
        assert eval_kind(ws, "nolabel") is None, "an unlabeled eval has no kind"
        assert eval_kind(ws, "absent") is None, "an unknown eval id has no kind"
        assert eval_kind(ws, None) is None
        assert (
            eval_kind(root / "no-such-ws", "fresh") is None
        ), "missing evals.json must not raise"
        pre_state_hint(ws, "fresh")  # smoke: prints to stderr, must not raise
        pre_state_hint(ws, "wired")  # smoke: no-op

    print("grade_common selftest OK")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        raise SystemExit(_selftest())
    print(__doc__)
