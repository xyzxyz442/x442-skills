#!/usr/bin/env python3
"""Grader for the x442-audit-skills skill.

The fixture is a fake $HOME. The grader writes installed_plugins.json with the copy's absolute
path, puts the stub `skillspector` from the skill's scripts/testdata on PATH, and runs the skill's
own deterministic, LLM-free audit-skills.py with --audit-dir inside the copy. It wraps
verify-audit-skills.sh and adds what a verifier cannot see: a planted finding caught by the diff,
reuse on an unchanged rerun, an incomplete gate never reading as SAFE. The fixture is the scratch
copy run-evals.py made, so the grader may change it. The real ~/.agents/audit is never touched.

Usage:
    python3 grade.py <fixture-dir> [eval_id] [--out grading.json]

`eval_id` is one of the ids in evals/evals.json. Exits 0 iff nothing failed.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(
    0, str(HERE.parents[1] / "skills/engineering/check-skill/scripts/harness")
)
import grade_common as gc  # noqa: E402

REPO = gc.repo_root(HERE)
SCRIPTS = REPO / "skills/engineering/audit-skills/scripts"
VERIFY = SCRIPTS / "verify-audit-skills.sh"
CLI = SCRIPTS / "audit-skills.py"
STUB = SCRIPTS / "testdata"
# gitfixture sets a clean git environment at import (no user config, a fixed author), so it
# comes before any Sandbox, which copies os.environ.
sys.path.insert(0, str(STUB))
import gitfixture  # noqa: E402

FINDING = "E1|SKILL.md|fixture-fp"


class Sandbox:
    def __init__(self, fixture: Path, scanner: bool = True):
        self.home = (fixture / "home").resolve()
        self.audit = (fixture / "audit").resolve()
        self.project = self.home / "work" / "repo"
        self.log = fixture.resolve() / "stub.log"
        path = (str(STUB) + os.pathsep if scanner else "") + "/usr/bin:/bin"
        self.env = {
            **os.environ,
            "HOME": str(self.home),
            "PATH": path,
            "STUB_LOG": str(self.log),
        }
        plugin = self.home / ".claude/plugins/cache/acme/acme-plugin/1.0.0"
        installed = self.home / ".claude/plugins/installed_plugins.json"
        installed.write_text(
            json.dumps(
                {
                    "plugins": {
                        "acme-plugin@acme": [
                            {
                                "installPath": str(plugin),
                                "version": "1.0.0",
                                "gitCommitSha": "c0ffee",
                            }
                        ]
                    }
                },
                indent=2,
            )
            + "\n"
        )

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-I", str(CLI), *args, "--audit-dir", str(self.audit)],
            cwd=self.project,
            env=self.env,
            capture_output=True,
            text=True,
        )

    def snapshot(self) -> tuple[subprocess.CompletedProcess, Path | None]:
        proc = self.cli("snapshot", "--project", str(self.project))
        first = proc.stdout.splitlines()[0] if proc.stdout else ""
        folder = (
            Path(first.split(": ", 1)[1]) if first.startswith("snapshot: ") else None
        )
        return proc, folder

    def scans(self) -> int:
        return len(self.log.read_text().split()) if self.log.exists() else 0


def _snapshot_ok(box: Sandbox):
    proc, folder = box.snapshot()
    ok = (
        proc.returncode == 0
        and folder is not None
        and (folder / "snapshot.json").is_file()
    )
    exp = gc.expectation(
        "snapshot exits 0 and writes snapshot.json", ok, proc.stdout + proc.stderr
    )
    snap = json.loads((folder / "snapshot.json").read_text()) if ok else {}
    return exp, folder, snap


def grade_snapshot_fresh(fixture: Path) -> list:
    box = Sandbox(fixture)
    exp, folder, snap = _snapshot_ok(box)
    out = [exp]
    if not snap:
        return out
    skills = snap["inventory"]["skills"]
    out.append(
        gc.expectation(
            "three skills: two user, one plugin",
            sorted((r["source"], r["skill"]) for r in skills)
            == [
                ("plugin", "acme-plugin:do-thing"),
                ("user", "acme-a"),
                ("user", "acme-b"),
            ],
            json.dumps([r["skill"] for r in skills]),
        )
    )
    states = {s["state"] for s in snap["security"]["skills"].values()}
    out.append(
        gc.expectation("every skill scanned", states == {"scanned"}, str(states))
    )
    mcp = snap["inventory"]["mcp"]
    out.append(
        gc.expectation(
            "MCP entries hold only name, scope, transport",
            mcp == [{"name": "acme-mcp", "scope": "user", "transport": "stdio"}],
            json.dumps(mcp),
        )
    )
    text = (folder / "snapshot.json").read_text()
    out.append(
        gc.expectation(
            "no MCP env or args value in the snapshot",
            "fixture-placeholder" not in text,
            "searched snapshot.json",
        )
    )
    out.append(gc.run_verify_script(VERIFY, box.audit, env=box.env))
    return out


def grade_planted_finding(fixture: Path) -> list:
    box = Sandbox(fixture)
    exp, _first, _snap = _snapshot_ok(box)
    out = [exp]
    issue = {
        "id": "E1",
        "location": {"file": "SKILL.md", "start_line": 1},
        "match_fingerprint": "fixture-fp",
    }
    report = {
        "risk_assessment": {"score": 40, "recommendation": "CAUTION"},
        "issues": [issue],
    }
    (box.home / ".claude/skills/acme-a/.stub-report.json").write_text(
        json.dumps(report)
    )
    exp, second, _snap = _snapshot_ok(box)
    out.append(exp)
    proc = box.cli("diff")
    out.append(
        gc.expectation("diff exits 0", proc.returncode == 0, proc.stdout + proc.stderr)
    )
    diff_json = second / "diff.json" if second else None
    new = (
        json.loads(diff_json.read_text())["security"]["new"]
        if diff_json and diff_json.is_file()
        else None
    )
    out.append(
        gc.expectation(
            "the diff reports exactly the planted finding",
            new == [{"skill": "acme-a", "identity": FINDING, "count": 1}],
            json.dumps(new),
        )
    )
    return out


def grade_reuse(fixture: Path) -> list:
    box = Sandbox(fixture)
    exp, _f, _s = _snapshot_ok(box)
    out = [exp]
    first_scans = box.scans()
    exp, _f, snap = _snapshot_ok(box)
    out.append(exp)
    states = {
        s["state"] for s in (snap.get("security") or {}).get("skills", {}).values()
    }
    out.append(gc.expectation("every skill reused", states == {"reused"}, str(states)))
    out.append(
        gc.expectation(
            "the scanner ran for no skill the second time",
            box.scans() == first_scans and first_scans == 3,
            "scans after first run %d, after second %d" % (first_scans, box.scans()),
        )
    )
    return out


def grade_gate_incomplete(fixture: Path) -> list:
    box = Sandbox(fixture)
    source = box.home / ".claude/skills/acme-b"
    (source / ".stub-sleep").write_text("5")
    proc = box.cli("gate", str(source), "--scan-timeout", "1")
    return [
        gc.expectation("gate exits 2", proc.returncode == 2, proc.stdout + proc.stderr),
        gc.expectation(
            "verdict is INCOMPLETE, never SAFE",
            "Verdict: INCOMPLETE" in proc.stdout,
            proc.stdout,
        ),
    ]


def grade_no_skillspector(fixture: Path) -> list:
    box = Sandbox(fixture, scanner=False)
    exp, _folder, snap = _snapshot_ok(box)
    out = [exp]
    sec = snap.get("security") or {}
    out.append(
        gc.expectation(
            "security part is not available, with the install command",
            sec.get("status") == "not available"
            and "uv tool install" in (sec.get("reason") or ""),
            json.dumps(sec),
        )
    )
    out.append(gc.run_verify_script(VERIFY, box.audit, env=box.env))
    return out


PIN = (
    "pnpm dlx skills add acme/skills@%s --skill %s -g -y --no-telemetry"
    " -a claude-code -a github-copilot -a antigravity -a gemini-cli"
)
SEED = """# Seed

## Seed

| Item                     | Decision | Reason                       | Handoff |
| ------------------------ | -------- | ---------------------------- | ------- |
| `acme/skills/skills/*`   | install  | the fixture skills           |         |
| `acme/skills/agents/*`   | watch    | adapt only if a gap shows    |         |
"""


def _watch_report(box: Sandbox) -> str:
    """The Markdown report of the latest run: the latest day, then the highest run number."""
    folder = box.audit / "upstream"
    runs = []
    for p in folder.glob("*.md"):
        m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:\.(\d+))?", p.stem)
        if m:
            runs.append((m.group(1), int(m.group(2) or 1), p))
    return max(runs)[2].read_text() if runs else ""


def grade_upstream_sources(fixture: Path) -> list:
    # No scanner on PATH. A runner may have gh, but the run never calls it: the local source clone
    # answers every item, and the fixture has no ledger or lock entry that needs gh.
    box = Sandbox(fixture, scanner=False)
    clone, _bare = gitfixture.make_source(fixture.resolve() / "source")
    head = gitfixture.commit(
        clone,
        {
            "skills/acme-one/SKILL.md": "---\nname: acme-one\ndescription: First.\n---\n",
            "skills/acme-two/SKILL.md": "---\nname: acme-two\ndescription: Second.\n---\n",
            "agents/acme-helper.md": "---\nname: acme-helper\ndescription: Helper.\n---\n",
        },
        "add items",
    )
    gitfixture.run(clone, "push", "-q")
    watch = box.audit / "upstream"
    watch.mkdir(parents=True, exist_ok=True)
    (watch / "sources.json").write_text(json.dumps({"sources": [{"path": str(clone)}]}))

    out = []
    proc = box.cli("upstream")
    report = _watch_report(box)
    out.append(
        gc.expectation(
            "the first run exits 0 and lists three new items",
            proc.returncode == 0 and "Items: 3 new, 0 changed" in proc.stdout,
            proc.stdout + proc.stderr,
        )
    )
    lines = [ln for ln in report.splitlines() if "pnpm dlx" in ln]
    commands = [c for ln in lines for c in re.findall(r"`(pnpm dlx [^`]*)`", ln)]
    out.append(
        gc.expectation(
            "each new skill carries its pinned command and release kind, and the agent carries none",
            sorted(commands)
            == sorted(PIN % (head, name) for name in ("acme-one", "acme-two"))
            and all(ln.endswith("(release: untagged)") for ln in lines)
            and "agents/acme-helper.md" in report,
            json.dumps(lines),
        )
    )
    seed_file = fixture.resolve() / "seed.md"
    seed_file.write_text(SEED)
    proc = box.cli("upstream", "seed", str(seed_file))
    out.append(
        gc.expectation(
            "seed records three items",
            proc.returncode == 0 and "seeded 3 items" in proc.stdout,
            proc.stdout + proc.stderr,
        )
    )
    proc = box.cli("upstream")
    report = _watch_report(box)
    out.append(
        gc.expectation(
            "a rerun after seed lists no item and prints no command",
            proc.returncode == 0
            and "Items: 0 new, 0 changed, 0 moved, 0 removed" in proc.stdout
            and "pnpm dlx" not in report,
            proc.stdout + proc.stderr,
        )
    )
    out.append(gc.run_verify_script(VERIFY, box.audit, env=box.env))

    seen = watch / "seen.json"
    data = json.loads(seen.read_text())
    next(iter(data["items"].values()))["decision"] = "maybe"
    seen.write_text(json.dumps(data, indent=2) + "\n")
    proc = subprocess.run(
        ["bash", str(VERIFY), str(box.audit)],
        env=box.env,
        capture_output=True,
        text=True,
    )
    out.append(
        gc.expectation(
            "a decision outside the five words fails the verifier",
            proc.returncode == 1
            and "[FAIL] seen.decisions" in proc.stdout
            and "'maybe'" in proc.stdout,
            "exit %d %s" % (proc.returncode, proc.stdout + proc.stderr),
        )
    )
    return out


CASES = {
    "snapshot-fresh": grade_snapshot_fresh,
    "planted-finding": grade_planted_finding,
    "reuse": grade_reuse,
    "gate-incomplete": grade_gate_incomplete,
    "no-skillspector": grade_no_skillspector,
    "upstream-sources": grade_upstream_sources,
}


def grade(target: Path, eval_id: str | None) -> list:
    gc.pre_state_hint(HERE, eval_id)
    case = CASES.get(eval_id)
    if case is None:
        # An id with no grader is a harness defect. Never fall back to a grader that passes.
        return [
            gc.expectation(
                "case %r has a grader" % eval_id,
                False,
                "no grader for case %r in CASES; add one to grade.py" % eval_id,
            )
        ]
    return case(target)


if __name__ == "__main__":
    code = gc.run_grader(grade, sys.argv[1:])
    if code == 2:
        print(__doc__)
    sys.exit(code)
