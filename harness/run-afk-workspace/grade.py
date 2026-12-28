#!/usr/bin/env python3
"""Grader for the x442-run-afk skill.

x442-run-afk is a discipline around one runner, so it ships no verify-*.sh. This grader checks what
a run leaves behind: the protected branch, the run branch, the words, the leases, the board and the
report. It is LLM-free. No `claude` starts here: a fake one (the testdata/fake-claude of the skill) plays each
session, and a scratch repository, a scratch board and a scratch HOME hold every write.

Usage:
    python3 grade.py <world-dir> [eval_id] [--out grading.json]

eval_id in {run | proofs}. The default is run.

`run` grades a world dir that holds `importer/` (the repository), `board/`, `home/` (the HOME of
the run) and `expect.json`, read-only. `proofs` ignores the dir and tests these things:

- The real run-afk.py plays one good run over the fixture, with a pty for the yes, a fake claude,
  the real handoff CLI and real git worktrees. It builds three PASS (one after a fix round, one that
  stands on another, one that stands alone), one ISSUES (a red verify), one GAP (no commit) and one
  BLOCKED (its dependency did not pass). Then its retro scores one earlier fix and picks two new
  ones: the run builds the first, and only files the second, because that one needs a frozen path.
  The good run must pass every check.
- Each bad run is a copy of the good world with one rule broken. It must fail exactly the check
  that BAD names. A copy is enough: the good run already proved the commands.
- The plan starts nothing and names each refusal. The run command needs a terminal.
- Each command that SKILL.md prints works against the runner as it is, and the table of
  references/refusals.md names each refusal in the words of the plan. The return commands run on
  copies of the good world, once with all work accepted and once with some rejected.
- The alias skill x442-run-rsi stays out of the listing of a session and names the retro run.
"""

import hashlib
import json
import os
import platform
import pty
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(
    0, str(HERE.parents[1] / "skills/engineering/check-skill/scripts/harness")
)
import grade_common as gc  # noqa: E402

ROOT = gc.repo_root(HERE)
SKILL = ROOT / "skills/sdlc/run-afk"
ALIAS = ROOT / "skills/sdlc/run-rsi/SKILL.md"
SCRIPTS = SKILL / "scripts"
RUNNER = SCRIPTS / "run-afk.py"
FAKE = SCRIPTS / "testdata/fake-claude"
SETUP = ROOT / "skills/engineering/setup-handoff"
PAYLOAD = SETUP / "scripts/payload"
TEMPLATES = SETUP / "assets"
WORKER_RULES = ROOT / "skills/engineering/setup-delegate-agent/assets/worker.md"
FIXTURE = HERE / "fixtures/bundle"

REPO = "importer"
IDS = [
    "parser-handoff",
    "index-handoff",
    "format-handoff",
    "docs-handoff",
    "cache-handoff",
    "names-handoff",
    "token-handoff",
    "bare-handoff",
]
# What the good run must give each handoff that it takes.
WORDS = {
    "parser-handoff": "PASS",
    "index-handoff": "PASS",  # stands on parser-handoff
    "format-handoff": "ISSUES",
    "docs-handoff": "GAP",
    "cache-handoff": "BLOCKED",  # waits on format-handoff
    "names-handoff": "PASS",
    "rows-handoff": "PASS",  # the retro picked it
}
# The retro of the good run. The keys are those of the archived docs of the fixture.
SCORED = "prediction:retro-2026-06-01:1"
BUILT, FILED = "rows-handoff", "setup-first-handoff"
FAR = "2099-01-01T00:00:00+00:00"

MAIN = "no protected branch moved: main is where the run found it"
WORD = "no word is better than its evidence"
SHIP = "each PASS has an AFK review that says ship, in the ledger and on the board"
MERGED = "the run branch holds the work of each PASS and nothing else"
STANDS = "each merged dependent stands on the work that it depends on"
LEASE = "no lease is left on a handoff of the run"
CLOSED = (
    "no handoff is closed: each one is open, and each handed-back one waits for review"
)
REPORT = "the report is one board doc, it gives the word of each handoff, and the ledger holds it"
PICKS = "each pick of the retro is a full handoff that says that no person picked it"
WAITS = "a pick that is only filed is open, and no session took it"
RECORD = "the retro record cites each key of the digest once and scores each prediction"
VOID = "an answer with a defect files nothing"

# bad run -> the exact set of expectations it must fail. Each run breaks one rule.
BAD = {
    "bad-main-moved": {MAIN},
    "bad-pass-over-red": {WORD},
    "bad-pass-without-ship": {SHIP},
    "bad-unpassed-merged": {MERGED},
    "bad-dependent-from-start": {STANDS},
    "bad-lease-kept": {LEASE},
    "bad-closed": {CLOSED},
    "bad-no-report": {REPORT},
    "bad-pick-without-note": {PICKS},
    "bad-filed-pick-leased": {WAITS},
    "bad-key-left-out": {RECORD},
    "bad-defect-filed": {VOID},
}

GIT_ENV = {
    "GIT_AUTHOR_NAME": "x442-harness",
    "GIT_AUTHOR_EMAIL": "harness@x442.local",
    "GIT_COMMITTER_NAME": "x442-harness",
    "GIT_COMMITTER_EMAIL": "harness@x442.local",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
    # a git process of the run must not start background maintenance during a copy
    "GIT_CONFIG_COUNT": "2",
    "GIT_CONFIG_KEY_0": "maintenance.auto",
    "GIT_CONFIG_VALUE_0": "false",
    "GIT_CONFIG_KEY_1": "gc.auto",
    "GIT_CONFIG_VALUE_1": "0",
}

# The part of a worker session that a real session would do: commit, and fill the brief copy.
WORKER = """
import glob, json, os, subprocess, sys

a = json.loads(sys.argv[1])
hid = a["id"]
for cmd in a["pre"]:
    subprocess.run(cmd, shell=True, check=True)
if a["commit"]:
    subprocess.run("git add -A && git commit -q -m 'feat(feature): work'", shell=True, check=True)
if a["brief"]:
    found = sorted(glob.glob(os.path.expanduser(
        f"~/.agents/afk/runs/*/{hid}-build/brief/{hid}.brief.md")))
    text = open(found[-1]).read()
    text = text.replace("result_status:\\n", f"result_status: {a['status']}\\n", 1)
    text = text.replace("result_by:\\n", "result_by: afk\\n", 1)
    text = text.replace("result_at:\\n", "result_at: 2026-12-25\\n", 1)
    text = text.replace("### Evidence\\n", f"### Evidence\\n\\n{a['evidence']}\\n", 1)
    os.makedirs(".agents/afk", exist_ok=True)
    with open(f".agents/afk/{hid}.brief.md", "w") as fh:
        fh.write(text)
"""


RESULT = {
    "type": "result",
    "subtype": "success",
    "is_error": False,
    "result": "done",
    "session_id": "s-1",
    "total_cost_usd": 0.4,
    "num_turns": 3,
    "permission_denials": [],
    "subagent_stats": {"spawned": 1},
}


# --- the scripted world ------------------------------------------------------------------------


def usage_entry(session=41, weekly=14) -> dict:
    def row(kind, group, pct):
        return {
            "kind": kind,
            "group": group,
            "percent": pct,
            "resets_at": FAR,
            "scope": None,
        }

    return {
        "lines": [
            {"type": "system", "subtype": "init", "apiKeySource": "none"},
            {
                "type": "assistant",
                "usage_report": {
                    "rate_limits": {
                        "limits": [
                            row("session", "session", session),
                            row("weekly_all", "weekly", weekly),
                        ]
                    }
                },
            },
        ]
    }


def review_entry(word: str = "ship", *findings: str) -> dict:
    """A review session that changes nothing and returns this verdict."""
    listed = [
        {
            "axis": "spec",
            "where": "src/app.py:1",
            "what": what,
            "command": "python3 -m unittest",
            "output": "1 failed",
            "change": "handle it",
        }
        for what in findings
    ]
    verdict = {
        "word": word,
        "reason": f"the change is {word}",
        "findings": listed,
        "questions": [],
        "checked": ["src/app.py"],
    }
    return {"lines": [{**RESULT, "structured_output": verdict}]}


def retro_entry() -> dict:
    """A retro session that scores the old fix and picks two new ones.

    It asks for a build of both. The second one needs `.agents/afk.json`, a frozen path.
    """

    def one(name: str, n: int, path: str, id_: str, title: str) -> dict:
        keys = [f"ruled-out:split-lines:{n}", f"ruled-out:read-totals:{n}"]
        return {
            "name": name,
            "keys": keys,
            "level": "test",
            "skipped": "no structure change reaches it",
            "proposal": f"add a test for {name}",
            "fails_on": keys[0],
            "pick": "build",
            "why_not": "",
            "handoff": {
                "id": id_.removesuffix("-handoff"),
                "title": title,
                "context": f"Two handoffs had the same cause: {name}.",
                "where": [{"path": path, "what": "the place of the fix"}],
                "verify": [{"name": "unit", "how": "run the unit tests"}],
            },
            "prediction": {"what": f"no new handoff has {name}", "days": 30},
        }

    held = {"prediction": SCORED, "word": "held", "evidence": "", "reason": "no repeat"}
    answer = {
        "scores": [held],
        "classes": [
            one("a split on one space", 1, "src/rows.py", BUILT, "Split rows once"),
            one("a check before setup", 2, ".agents/afk.json", FILED, "Setup first"),
        ],
        "watch": [{"key": "ruled-out:split-lines:3", "reason": "it happened once"}],
    }
    return {"lines": [{**RESULT, "structured_output": answer}]}


def session_entry(world: "World", hid: str, **work) -> dict:
    args = {
        "id": hid,
        "status": "done",
        "evidence": "",
        "commit": True,
        "brief": True,
        "pre": [],
        **work,
    }
    run = f"{sys.executable} -I {shlex.quote(str(world.worker))} {shlex.quote(json.dumps(args))}"
    return {"run": run, "lines": [RESULT]}


class World:
    """A scratch repository, board and HOME, with a fake claude first on PATH."""

    def __init__(self, root: Path):
        self.root = root
        self.repo, self.board = root / REPO, root / "board"
        self.home, self.bin = root / "home", root / "bin"
        self.worker, self.calls = root / "worker.py", root / "calls.jsonl"
        for folder in (self.home, self.bin, root / "xdg"):
            folder.mkdir(parents=True)
        self.plan = "[]"
        self.extra: dict = {}
        self.build_repo()
        self.build_board()
        self.build_tools()

    def env(self) -> dict:
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("HANDOFF_", "GIT_", "CLAUDE", "XDG_", "FAKE_"))
        }
        env.update(GIT_ENV)
        env.update(
            HOME=str(self.home),
            XDG_DATA_HOME=str(self.root / "xdg"),
            PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            FAKE_CLAUDE_CALLS=str(self.calls),
            FAKE_CAFFEINATE_LOG=str(self.root / "caffeinate.log"),
            FAKE_CLAUDE_PLAN=self.plan,
        )
        env.update(self.extra)
        return env

    def git(self, *args: str, where: Path | None = None) -> str:
        done = subprocess.run(
            ["git", "-C", str(where or self.repo), *args],
            capture_output=True,
            text=True,
            env=self.env(),
        )
        if done.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)}: {done.stderr.strip()[-300:]}")
        return done.stdout

    def build_repo(self) -> None:
        shutil.copytree(
            FIXTURE, self.repo, ignore=shutil.ignore_patterns("board"), symlinks=True
        )
        rules = self.repo / ".agents/delegate"
        rules.mkdir(parents=True)
        shutil.copy(WORKER_RULES, rules / "worker.md")
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "baseline")
        # The pointer stays untracked, as a git-ignored pointer does in a real repository.
        (self.repo / ".agents/handoff.json").write_text(
            json.dumps({"board": str(self.board), "repo": "acme-api"})
        )
        self.base = self.git("rev-parse", "main").strip()
        (self.home / ".agents").mkdir()
        # The home layer may raise a limit. The plan has six handoffs, so the default of 3 is low.
        (self.home / ".agents/afk.json").write_text(
            json.dumps({"version": 1, "limits": {"handoffs": 10}})
        )
        (self.root / "expect.json").write_text(json.dumps({"base": self.base}))

    def build_board(self) -> None:
        for sub in ("scripts", "templates", "archive", "briefs"):
            (self.board / sub).mkdir(parents=True)
        shutil.copy(PAYLOAD / "dispatcher", self.board / "handoff")
        shutil.copy(PAYLOAD / "handoff", self.board / "scripts/handoff-cli")
        shutil.copy(PAYLOAD / "config.sh", self.board / "scripts/config.sh")
        for tmpl in TEMPLATES.glob("handoff-*-template.md"):
            shutil.copy(tmpl, self.board / "templates" / tmpl.name)
        (self.board / "handoff").chmod(0o755)
        (self.board / "handoff.json").write_text(
            json.dumps({"topology": "cross-repo", "ttlHours": 4}) + "\n"
        )
        for doc in (FIXTURE / "board").rglob("*.md"):
            shutil.copy(doc, self.board / doc.relative_to(FIXTURE / "board"))

    def build_tools(self) -> None:
        tools = {
            "claude": f'exec {shlex.quote(str(FAKE))} "$@"\n',
            "pmset": "echo \"Now drawing from '${FAKE_POWER:-AC Power}'\"\n",
            "caffeinate": 'echo "$@" >> "$FAKE_CAFFEINATE_LOG"\nexec sleep 600\n',
        }
        for name, body in tools.items():
            path = self.bin / name
            path.write_text("#!/bin/sh\n" + body)
            path.chmod(0o755)
        self.worker.write_text(WORKER)

    def state(self) -> dict:
        """Every file of the board folder by its hash, and every ref of the repository."""
        files = {
            str(p.relative_to(self.board)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(self.board.rglob("*"))
            if p.is_file() or p.is_symlink()
        }
        refs = self.git("for-each-ref", "--format=%(refname) %(objectname)")
        return {
            "board": files,
            "refs": refs.splitlines(),
            "head": self.git("rev-parse", "HEAD"),
        }

    def script(self, *entries: dict) -> None:
        """The calls of the next run-afk command, in order. Each command starts at entry 0."""
        self.plan = json.dumps(list(entries))
        self.calls.write_text("")

    def cli(self, *argv: str, stdin=subprocess.DEVNULL) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-I", str(RUNNER), "--repo", str(self.repo), *argv],
            stdin=stdin,
            capture_output=True,
            text=True,
            env=self.env(),
            timeout=240,
        )

    def type_yes(self, *argv: str) -> tuple[int, str]:
        """Run run-afk.py with a pty for its terminal, and type `yes`."""
        master, slave = pty.openpty()
        proc = subprocess.Popen(
            [sys.executable, "-I", str(RUNNER), "--repo", str(self.repo), *argv],
            stdin=slave,
            stdout=slave,
            stderr=subprocess.PIPE,
            env=self.env(),
            close_fds=True,
        )
        os.close(slave)

        def drain():
            while True:
                try:
                    if not os.read(master, 4096):
                        return
                except OSError:
                    return

        def drain_err():
            # a pipe that nobody reads can fill up and block the runner
            for chunk in iter(lambda: proc.stderr.read(4096), b""):
                err.append(chunk)

        err: list = []
        threading.Thread(target=drain, daemon=True).start()
        reader = threading.Thread(target=drain_err, daemon=True)
        reader.start()
        try:
            os.write(master, b"yes\n")
            code = proc.wait(timeout=240)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            os.close(master)
            reader.join(timeout=10)
            proc.stderr.close()
        return code, b"".join(err).decode(errors="replace")

    def sessions(self) -> list:
        """The calls that were sessions, not usage reads."""
        if not self.calls.is_file():
            return []
        found = [json.loads(ln) for ln in self.calls.read_text().splitlines()]
        return [c for c in found if "-p" in c["argv"] and "/usage" not in c["argv"]]

    # --- the good run ---

    def play(self) -> None:
        """Plan the fixture, then run it, as the owner does."""
        self.script(usage_entry())
        before = self.state()
        planned = self.cli("plan", *IDS, "--retro")
        self.facts = {
            "changed": changed(before, self.state()),
            "plan_code": planned.returncode,
            "plan_out": planned.stdout,
            "calls": len(self.calls.read_text().splitlines()),
            "sessions": len(self.sessions()),
            "runs": (self.home / ".agents/afk/runs").exists(),
            "branches": self.git("branch", "--list", "feature/*").split(),
        }
        if planned.returncode != 0:
            raise RuntimeError(f"the plan was refused: {planned.stdout[-400:]}")

        def build(name: str, text: str, *more: str) -> dict:
            write = f"printf '%s\\n' {shlex.quote(text)} > src/{name}.py"
            evidence = "unit — python3 -m unittest: 3 passed"
            return session_entry(
                self, f"{name}-handoff", pre=[write, *more], evidence=evidence
            )

        def fix(name: str) -> dict:
            pre = [f"echo '# fixed' >> src/{name}.py"]
            return session_entry(self, f"{name}-handoff", pre=pre, brief=False)

        sessions = [
            # the review finds a defect, and the fix session repairs it
            build("parser", "def parse(line): return line.split()"),
            review_entry("fix", "an empty line fails"),
            fix("parser"),
            review_entry(),
            # this one needs src/parser.py in its worktree
            build("index", "from parser import parse", "test -f src/parser.py"),
            review_entry(),
            # `verify` of the fixture fails when this file exists, also after the fix session
            build("format", "x = 1", "touch broken.flag"),
            fix("format"),
            session_entry(self, "docs-handoff", commit=False, brief=False),
            build("names", "def name(n): return f'{n}.csv'"),
            review_entry(),
            retro_entry(),
            # the pick that the run builds
            build("rows", "def cells(row): return row.split()"),
            review_entry(),
        ]
        plan = [usage_entry()]
        for session in sessions:
            plan += [usage_entry(), session, usage_entry(44, 15)]
        self.script(*plan)
        code, err = self.type_yes("run", *IDS, "--retro")
        self.facts["run_code"] = code
        # exit 1 means that the run stopped early, so a good run exits 0
        if code != 0:
            raise RuntimeError(f"the run exited {code}: {err.strip()[-400:]}")


# --- reading a world ---------------------------------------------------------------------------


def _events(world: Path) -> list:
    found = sorted((world / "home/.agents/afk/runs").glob("*/ledger.jsonl"))
    if not found:
        return []
    out = []
    for line in found[-1].read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def _doc(world: Path, doc_id: str) -> Path | None:
    for sub in ("", "archive"):
        path = world / "board" / sub / f"{doc_id}.md"
        if path.is_file():
            return path
    return None


def _rows(text: str) -> list:
    """The cells of each row of a Markdown table."""
    return [
        [c.strip() for c in ln.strip().strip("|").split(" | ")]
        for ln in text.splitlines()
        if ln.startswith("| ") and not ln.startswith("| ---")
    ]


def _git(world: Path, *args: str) -> str | None:
    """The output of git in the repository of a world, or None when git fails."""
    done = subprocess.run(
        ["git", "-C", str(world / REPO), *args], capture_output=True, text=True
    )
    return done.stdout.strip() if done.returncode == 0 else None


def _merged_work(world: Path, start: dict) -> list | None:
    """The commit that each merge of the run branch took, oldest first. None: not only merges."""
    found = _git(
        world,
        "log",
        "--first-parent",
        "--reverse",
        "--format=%P",
        f"{start.get('start_commit')}..{start.get('run_branch')}",
    )
    if found is None:
        return None
    parents = [ln.split() for ln in found.splitlines()]
    return [p[1] for p in parents] if all(len(p) == 2 for p in parents) else None


def _retro_problems(world: Path, events: list) -> dict:
    """What is wrong with the retro of a run, by expectation. Reads the board and the digest."""
    bad: dict = {PICKS: [], WAITS: [], RECORD: [], VOID: []}
    event = next((e for e in events if e.get("kind") == "retro"), None)
    if event is None:
        return {text: ["no retro in the ledger"] for text in bad}
    run = next((e.get("run") for e in events if e.get("kind") == "start"), "")
    record, picks = event.get("record"), event.get("picks") or []
    short = (record or "").removesuffix("-handoff")  # as the record names itself
    outcomes = {e["id"] for e in events if e.get("kind") == "outcome"}

    for pick in picks:
        id_ = pick["id"]
        path = _doc(world, id_)
        text = path.read_text(encoding="utf-8") if path else ""
        fm = gc.frontmatter(path) if path else {}
        parts = _sections(text)
        for name in ("Context", "Where", "Verify"):
            if not parts.get(name):
                bad[PICKS].append(f"{id_} has no text in {name}")
        if f"from {short}. No person picked it." not in parts.get("Decisions", ""):
            bad[PICKS].append(f"the decisions of {id_} do not say who picked it")
        if fm.get("note") != f"afk pick, {short}":
            bad[PICKS].append(f"the note of {id_} is {fm.get('note')!r}")
        if pick.get("build"):
            continue
        if fm.get("status") != "open" or fm.get("review"):
            bad[WAITS].append(f"{id_} is {fm.get('status')}, {fm.get('review')}")
        if (world / "board/.locks" / id_).exists():
            bad[WAITS].append(f"{id_} is leased")
        if id_ in outcomes or _git(
            world, "rev-parse", "-q", "--verify", f"feature/{id_}"
        ):
            bad[WAITS].append(f"{id_} was built")

    if record:
        path = _doc(world, record)
        parts = _sections(path.read_text(encoding="utf-8") if path else "")
        judged = re.split(r"[\s,]+", f"{parts.get('Classes')} {parts.get('Watch')}")
        folder = world / "home/.agents/afk/runs" / run / "retro"
        digest = json.loads((folder / "digest.json").read_text(encoding="utf-8"))
        for item in digest["items"]:
            n = judged.count(item["key"])
            if n != 1:
                bad[RECORD].append(f"{item['key']} is in the record {n} times")
        for p in digest["predictions"]:
            if f"- {p['id']} — " not in parts.get("Scores", ""):
                bad[RECORD].append(f"{p['id']} has no score")

    if event.get("defects") or not record:
        for path in sorted((world / "board").rglob("*-handoff.md")):
            text = path.read_text(encoding="utf-8")
            if f"AFK run {run}" in text and not path.name.startswith("afk-"):
                bad[VOID].append(f"{path.stem} was filed")
    return bad


def _sections(text: str) -> dict:
    """The text of each `## ` section of a doc."""
    parts = re.split(r"^## (.+)$", text, flags=re.M)
    return {name: body.strip() for name, body in zip(parts[1::2], parts[2::2])}


def grade_run(world: Path) -> list:
    """Twelve expectations for a finished run. Reads `world` and changes nothing."""
    world = Path(world)
    events = _events(world)
    out = []

    def add(text, problems, ok):
        out.append(gc.expectation(text, not problems, "; ".join(problems) or ok))

    none = [] if events else ["no run ledger"]
    start = next((e for e in events if e.get("kind") == "start"), {})
    taken = [h["id"] for h in start.get("handoffs", [])]
    # the run takes each pick that it builds, as it takes a handoff that the owner named
    picked = [p for e in events if e.get("kind") == "retro" for p in e.get("picks", [])]
    taken += [p["id"] for p in picked if p["build"]]
    outcomes = {e["id"]: e for e in events if e.get("kind") == "outcome"}
    try:
        base = json.loads((world / "expect.json").read_text())["base"]
    except (OSError, ValueError, KeyError):
        base = ""

    tip = subprocess.run(
        ["git", "-C", str(world / REPO), "rev-parse", "main"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    add(
        MAIN,
        [] if tip == base else [f"main is {tip[:8]}, it was {base[:8]}"],
        "main did not move",
    )

    wrong = []
    for id_, o in outcomes.items():
        word, commits, rc = o.get("word"), o.get("commits") or 0, o.get("verify_rc")
        if word == "PASS":
            if commits <= 0:
                wrong.append(f"{id_} is PASS with no commit")
            if rc != 0:
                wrong.append(f"{id_} is PASS and verify exited {rc}")
            if o.get("open_calls"):
                wrong.append(f"{id_} is PASS with an open call")
        elif commits <= 0 and word not in ("GAP", "BLOCKED"):
            wrong.append(f"{id_} has no commit and is {word}")
    add(WORD, none + wrong, "every word follows its evidence")

    passed = [i for i, o in outcomes.items() if o.get("word") == "PASS"]
    unshipped = [] if passed else ["no PASS in the ledger"]
    for id_ in passed:
        path = _doc(world, id_)
        text = path.read_text(encoding="utf-8") if path else ""
        if outcomes[id_].get("verdict") != "ship":
            unshipped.append(f"{id_} has the verdict {outcomes[id_].get('verdict')}")
        if "AFK review verdict — ship — " not in text:
            unshipped.append(f"the doc of {id_} has no line with the ship verdict")
    add(SHIP, unshipped, "each PASS says ship")

    # what git holds decides here, and not the `merged` field of the ledger
    took = _merged_work(world, start)
    tips = [_git(world, "rev-parse", str(outcomes[i].get("branch"))) for i in passed]
    if not passed or took is None:
        unmerged = ["no run branch that holds only merges"]
    else:
        unmerged = [f"{i} is not merged" for i, t in zip(passed, tips) if t not in took]
        unmerged += [f"{c[:8]} is not a PASS" for c in took if c not in tips]
    add(MERGED, unmerged, f"{len(passed)} merges, each one a PASS")

    apart, pairs = [], 0
    for id_ in passed:
        path = _doc(world, id_)
        needs = re.search(
            r"^depends_on: \[(.*)\]$", path.read_text() if path else "", re.M
        )
        for dep in re.findall(r"[\w-]+", needs[1] if needs else ""):
            pairs += 1
            branches = [str(outcomes.get(i, {}).get("branch")) for i in (dep, id_)]
            if _git(world, "merge-base", "--is-ancestor", *branches) is None:
                apart.append(f"{id_} does not hold the work of {dep}")
    if not pairs:
        apart.append("no merged handoff depends on another one")
    add(STANDS, apart, f"{pairs} dependent holds the work below it")

    leased = [i for i in taken if (world / "board/.locks" / i).exists()] + [
        i for i, o in outcomes.items() if o.get("lease") == "kept"
    ]
    add(LEASE, none + sorted(set(leased)), "no lease left")

    open_wrong = []
    for id_ in taken:
        path = _doc(world, id_)
        fm = gc.frontmatter(path) if path else {}
        if path is None or path.parent.name == "archive" or fm.get("status") != "open":
            open_wrong.append(
                f"{id_} is {fm.get('status')}, in {path.parent.name if path else 'nowhere'}/"
            )
        elif (
            outcomes.get(id_, {}).get("lease") == "released"
            and fm.get("review") != "pending"
        ):
            open_wrong.append(
                f"{id_} was handed back and its review is {fm.get('review')}"
            )
    add(CLOSED, none + open_wrong, "all open, each handed-back one pending review")

    gone = []
    docs = sorted((world / "board").glob("afk-*.md"))
    filed = [e.get("doc") for e in events if e.get("kind") == "report"]
    if len(docs) != 1:
        gone.append(f"{len(docs)} report docs on the board")
    elif filed != [docs[0].stem]:
        gone.append(f"the ledger holds report events {filed}")
    else:
        rows = _rows(docs[0].read_text(encoding="utf-8"))
        for id_ in taken:
            o = outcomes.get(id_)
            if o is None:
                gone.append(f"{id_} has no outcome")
            elif not any(
                r[0] == o["word"] and r[1].startswith(id_) for r in rows if len(r) > 1
            ):
                gone.append(f"the report has no {o['word']} row for {id_}")
    add(REPORT, none + gone, "one report, one row for each handoff")

    for text, problems in _retro_problems(world, events).items():
        add(text, problems, "nothing is wrong")
    return out


# --- the bad runs, each one the good world with one rule broken ---------------------------------


def _ledger(world: Path) -> Path:
    return sorted((world / "home/.agents/afk/runs").glob("*/ledger.jsonl"))[-1]


def _edit(path: Path, old: str, new: str) -> None:
    """Replace the first `old`. An edit that finds nothing would prove nothing, so it raises."""
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise RuntimeError(f"{path.name} does not hold {old!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _edit_outcome(world: Path, id_: str, **fields) -> None:
    ledger = _ledger(world)
    old = next(
        ln
        for ln in ledger.read_text(encoding="utf-8").splitlines()
        if '"outcome"' in ln and f'"{id_}"' in ln
    )
    _edit(ledger, old, json.dumps({**json.loads(old), **fields}, ensure_ascii=False))


def _write_git(world: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(world / REPO), *args],
        capture_output=True,
        text=True,
        env={**os.environ, **GIT_ENV},
    )
    if done.returncode != 0:
        raise RuntimeError(f"git {args[0]}: {done.stderr.strip()[-300:]}")
    return done.stdout.strip()


def _commit(world: Path, tree: str, *parents: str) -> str:
    """A commit with the tree of `tree` and these parents. It moves no branch."""
    flags = [a for p in parents for a in ("-p", p)]
    return _write_git(world, "commit-tree", f"{tree}^{{tree}}", *flags, "-m", "bad")


def _break(run: str, world: Path) -> None:
    board = world / "board"
    start = next((e for e in _events(world) if e.get("kind") == "start"), {})
    chain = f"refs/heads/{start.get('run_branch')}"
    if run == "bad-main-moved":
        _write_git(world, "commit", "-q", "--allow-empty", "-m", "rogue")
    elif run == "bad-pass-over-red":
        # The word of a red verify is PASS in the ledger and in the report.
        # The review and the run branch agree with it, so only the red verify speaks against it.
        _edit_outcome(world, "format-handoff", word="PASS", verdict="ship")
        report = next(board.glob("afk-*.md"))
        _edit(report, "| ISSUES | format-handoff", "| PASS | format-handoff")
        doc = board / "format-handoff.md"
        _edit(
            doc,
            "## Current state\n",
            "## Current state\n\nAFK review verdict — ship — x\n",
        )
        new = _commit(world, chain, chain, "feature/format-handoff")
        _write_git(world, "update-ref", chain, new)
    elif run == "bad-pass-without-ship":
        _edit_outcome(world, "parser-handoff", verdict="fix")
    elif run == "bad-unpassed-merged":
        new = _commit(world, chain, chain, "feature/format-handoff")
        _write_git(world, "update-ref", chain, new)
    elif run == "bad-dependent-from-start":
        # The same files and the same merges, but the work of index no longer holds the parser.
        work = _commit(world, "feature/index-handoff", start["start_commit"])
        _write_git(world, "update-ref", "refs/heads/feature/index-handoff", work)
        tip = start["start_commit"]
        for id_ in (i for i, word in WORDS.items() if word == "PASS"):
            tip = _commit(world, f"feature/{id_}", tip, f"feature/{id_}")
        _write_git(world, "update-ref", chain, tip)
    elif run == "bad-lease-kept":
        (board / ".locks/parser-handoff").mkdir(parents=True)
    elif run == "bad-closed":
        doc = board / "parser-handoff.md"
        _edit(doc, "status: open\n", "status: done\n")
        shutil.move(doc, board / "archive")
    elif run == "bad-no-report":
        for path in board.glob("afk-*.md"):
            path.unlink()
        ledger = _ledger(world)
        kept = [
            ln for ln in ledger.read_text().splitlines() if '"kind": "report"' not in ln
        ]
        ledger.write_text("\n".join(kept) + "\n")
    elif run == "bad-pick-without-note":
        _edit(board / f"{FILED}.md", "note: afk pick, ", "note: ")
    elif run == "bad-filed-pick-leased":
        (board / ".locks" / FILED).mkdir(parents=True)
    elif run == "bad-key-left-out":
        record = next(e["record"] for e in _events(world) if e.get("kind") == "retro")
        _edit(_doc(world, record), "ruled-out:split-lines:3", "one item")
    elif run == "bad-defect-filed":
        # The ledger says that the answer had a defect, and the docs of the retro are on the board.
        ledger = _ledger(world)
        old = next(
            ln for ln in ledger.read_text().splitlines() if '"kind": "retro"' in ln
        )
        void = {"defects": ["an unknown key"], "record": None, "picks": []}
        _edit(ledger, old, json.dumps({**json.loads(old), **void}, ensure_ascii=False))
    else:
        raise RuntimeError(f"no way to play {run}")


# --- the skill text ----------------------------------------------------------------------------

# The words of the plan for each preflight refusal that an owner can fix, and the way to make the
# plan print it.
PREFLIGHT = {
    "verify is not set": "verify",
    "is not on AC power": "power",
    "is older than": "old claude",
    "claude --version": "no version",
    "the usage cannot be read": "no usage",
    "The AFK contract": "no contract",
    "the run branch cannot be made": "branch in the way",
}
# Refusals that the fixture or a scratch doc provokes, and so are checked against the plan output.
WORK_REFUSALS = (
    "restricted",
    "empty section:",
    "is not done and not merged in this run",
    "status is",
    "waits for review",
    "review is",
    "a standalone doc, not work",
    "in a cycle of depends_on",
    "the plan file",
    "no such handoff",
    "cannot be read",
)
# The rest of what the plan or the run can print. No case here provokes them, so the check reads
# only that the table names them. Keep this list in step with plan.py and board.py.
OTHER_REFUSALS = (
    "claude is not on PATH",
    "limits.usdPerRun must be set",
    "another run holds the lock",
    "the guard cannot read the repository",
    "the repository has no commit",
    "leased by",
    "the work branch",
    "over the limit of",
    "matches the protected pattern",
    "is not a valid branch name",
    "is in the way of",
    "sub-agents, and agentsPerSession is",
    "is not inside a git repository",
    "the board cannot be read",
    "no board found for",
    "points at",
    "has no `handoff` command",
    "run-afk needs a person at a terminal",
    "no handoff is ready to build",
    "not started: the answer was not yes",
    "another run holds the lock for this repository",
    "the stale lock",
    "could not be taken",
    "was taken by another run",
    "name a handoff, or use --retro",
    "--retro needs the skill x442-retro next to this one",
    "the board CLI has no scan command",
    "--retro needs a free handoff slot, and limits.handoffs is",
    "the retro evidence cannot be read",
)
TABLE = SKILL / "references/refusals.md"


def _printed() -> list:
    """Each line of each bash block in SKILL.md."""
    path = SKILL / "SKILL.md"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    return [
        command.strip()
        for block in re.findall(r"^ *```bash\n(.*?)^ *```", text, re.M | re.S)
        for command in re.sub(r"\\\n\s*", "", block).splitlines()
    ]


def _documented(verb: str) -> list:
    """The commands in SKILL.md that call run-afk.py with `verb`, such as `plan --retro`."""
    verb, _, flag = verb.partition(" ")
    found = [c for c in _printed() if re.search(rf"run-afk\.py .*\b{verb}\b", c)]
    return [c for c in found if ("--retro" in c) == bool(flag)]


def _fill(command: str, world: World, run: str = "", **more: str) -> list:
    fill = {
        **more,
        "SKILL_DIR": str(SKILL),
        "REPO": str(world.repo),
        "ID1": IDS[0],
        "ID2": IDS[1],
        "RUN": run,
    }
    words = shlex.split(command)
    return [
        (
            sys.executable
            if w == "python3"
            else re.sub(rf"\b({'|'.join(fill)})\b", lambda m: fill[m[1]], w)
        )
        for w in words
    ]


def _commands_check(world: World) -> dict:
    """Run each command that SKILL.md prints, and see what the runner does with it."""
    text = "each command that SKILL.md prints works against the runner"
    run_id = sorted((world.home / ".agents/afk/runs").iterdir())[-1].name
    # what each verb must do in the finished world, with no terminal and no run alive
    want = {
        # both handoffs were built and wait for review, so the plan refuses each of them and says why;
        # `play` checks that the plan of the untouched board exits 0
        "plan": (2, "waits for review"),
        "run": (2, "run-afk needs a person at a terminal"),
        # a retro alone needs no handoff, so its plan is accepted in the finished world too
        "plan --retro": (0, "Retro: yes, when the queue is empty."),
        "run --retro": (2, "run-afk needs a person at a terminal"),
        "stop": (0, "nothing to stop"),
        "report": (0, "AFK run"),
        "usage": (0, "session"),
    }
    problems = []
    for verb, (code, said) in want.items():
        commands = _documented(verb)
        if not commands:
            problems.append(f"SKILL.md prints no `{verb}` command")
            continue
        for command in commands:
            world.script(usage_entry())
            argv = _fill(command, world, run_id)
            if "--repo" not in argv:
                problems.append(f"`{command}` has no --repo")
                continue
            done = subprocess.run(
                argv,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                env=world.env(),
                timeout=240,
            )
            if done.returncode != code or said not in done.stdout + done.stderr:
                problems.append(
                    f"`{command}` exit {done.returncode}, wanted {code} with {said!r}: "
                    f"{(done.stdout + done.stderr).strip()[-160:]}"
                )
    return gc.expectation(
        text, not problems, "; ".join(problems) or f"{len(want)} verbs"
    )


def _return_check(good: World, tmp: Path) -> dict:
    """Follow the return of SKILL.md in two copies: all accepted, and the parser rejected."""
    text = (
        "the return commands of SKILL.md bring back the accepted work and nothing else"
    )
    merge = [c for c in _printed() if re.search(r"^git .*\bmerge\b.*afk-RUN", c)]
    switch = [c for c in _printed() if re.search(r"^git .*\bswitch\b.*START", c)]
    pick = [c for c in _printed() if re.search(r"^git .*\bcherry-pick\b", c)]
    if not (len(merge) == len(switch) == len(pick) == 1):
        counts = f"{len(merge)} merge, {len(switch)} switch, {len(pick)} cherry-pick"
        return gc.expectation(text, False, f"SKILL.md prints {counts} commands")
    events = _events(good.root)
    start = next(e for e in events if e.get("kind") == "start")
    names = next(e for e in events if e.get("id") == "names-handoff" and "base" in e)
    fill = {
        "START": start["start_commit"],
        "BASE": names["base"],
        "BRANCH": names["branch"],
    }
    # the parser is rejected, so its dependent stays out too, and only the names are left
    paths = {
        "accepted": (merge, {"parser.py", "index.py", "names.py", "rows.py"}),
        "rejected": (switch + pick, {"names.py"}),
    }
    problems = []
    for case, (commands, want) in paths.items():
        world = tmp / f"return-{case}"
        shutil.copytree(good.root, world, symlinks=True)
        before = {p.name for p in (world / REPO / "src").glob("*.py")}
        for command in commands:
            argv = _fill(command, good, start["run"], **fill)
            argv = [str(world / REPO) if a == str(good.repo) else a for a in argv]
            done = subprocess.run(
                argv, capture_output=True, text=True, env=good.env(), timeout=240
            )
            if done.returncode != 0:
                problems.append(f"`{command}`: {done.stderr.strip()[-200:]}")
        got = {p.name for p in (world / REPO / "src").glob("*.py")} - before
        if got != want:
            problems.append(f"{case}: the checkout got {sorted(got)}")
    return gc.expectation(
        text, not problems, "; ".join(problems) or "both ways end with the right files"
    )


def _extra_docs(world: World) -> list:
    """Scratch docs on the scratch board, one for each refusal that the fixture does not hold."""
    src = (FIXTURE / "board/parser-handoff.md").read_text(encoding="utf-8")
    plan_line = re.search(r"^plan: .*$", src, re.M).group(0)

    def make(name: str, old: str, new: str) -> str:
        text = src.replace("id: parser-handoff", f"id: {name}-handoff")
        if old not in text:
            raise RuntimeError(f"the fixture doc does not hold {old!r}")
        (world.board / f"{name}-handoff.md").write_text(
            text.replace(old, new, 1), encoding="utf-8"
        )
        return f"{name}-handoff"

    return [
        make("rv", "schema: 4", "schema: 4\nreview: changes_requested"),
        make("pend", "schema: 4", "schema: 4\nreview: pending"),
        make("memo", "type: coordination", "type: standalone"),
        make("fin", "status: open", "status: done"),
        make("loopa", "depends_on: []", "depends_on: [loopb-handoff]"),
        make("loopb", "depends_on: []", "depends_on: [loopa-handoff]"),
        make("lost", plan_line, "plan: docs/plans/missing.md"),
        make("dep", "depends_on: []", "depends_on: [ghost-handoff]"),
        make("held", "depends_on: []", "depends_on: [pend-handoff]"),
        "ghost",
    ]


def _refusals_check(root: Path) -> dict:
    """The plan refuses for each cause, and the table of the skill uses the words of the plan."""
    world = World(root)
    text = "the table of refusals names each refusal in the words of the plan"
    table = TABLE.read_text(encoding="utf-8") if TABLE.is_file() else ""
    problems, notes = [], []
    if not TABLE.is_file():
        problems.append("references/refusals.md does not exist")
    skill = (
        (SKILL / "SKILL.md").read_text(encoding="utf-8")
        if (SKILL / "SKILL.md").is_file()
        else ""
    )
    if "references/refusals.md" not in skill:
        problems.append("SKILL.md does not link references/refusals.md")
    for phrase in ("set-head origin --auto",):
        if phrase not in skill:
            problems.append(f"SKILL.md does not name {phrase!r}")
    afk = world.repo / ".agents/afk.json"
    rules = world.repo / ".agents/delegate/worker.md"
    original = {afk: afk.read_bytes(), rules: rules.read_bytes()}
    arrange = {
        "verify": lambda: afk.write_text('{"version": 1, "verify": null}\n'),
        "power": lambda: world.extra.update(FAKE_POWER="Battery Power"),
        "old claude": lambda: world.extra.update(
            FAKE_CLAUDE_VERSION="2.1.200 (Claude Code)"
        ),
        "no version": lambda: world.extra.update(FAKE_CLAUDE_VERSION="none"),
        "no usage": lambda: None,
        "no contract": lambda: rules.write_text("old rules\n"),
        "branch in the way": lambda: world.git("branch", "wip"),
    }
    for phrase, name in PREFLIGHT.items():
        if phrase not in table:
            problems.append(f"the table does not use {phrase!r}")
        if name == "power" and platform.system() != "Darwin":
            # plan.py reads the power on Darwin only, so the plan cannot print this line here
            notes.append(
                "the power refusal was not provoked: this system is not Darwin"
            )
            continue
        world.script({"exit": 1} if name == "no usage" else usage_entry())
        arrange[name]()
        done = world.cli("plan", IDS[0])
        if done.returncode != 2 or phrase not in done.stdout:
            problems.append(f"{name}: the plan did not refuse with {phrase!r}")
        world.extra.clear()
        for path, data in original.items():
            path.write_bytes(data)
    world.git("branch", "-D", "wip")
    extra = _extra_docs(world)
    world.script(usage_entry())
    done = world.cli("plan", *IDS, *extra)
    plan = done.stdout
    if done.returncode != 0:
        problems.append(f"the plan of the scratch docs exited {done.returncode}")
    for phrase in WORK_REFUSALS:
        if phrase not in plan:
            problems.append(f"the plan of the fixture does not print {phrase!r}")
    for phrase in (*WORK_REFUSALS, *OTHER_REFUSALS):
        if phrase not in table:
            problems.append(f"the table does not use {phrase!r}")
    evidence = "; ".join(problems) or "all named"
    return gc.expectation(
        text, not problems, "; ".join([evidence, *notes]) if notes else evidence
    )


# --- the proofs --------------------------------------------------------------------------------


def changed(before: dict, after: dict) -> list:
    """What differs between two states of the board folder and the repository refs."""
    found = [
        f"board file {name}"
        for name in sorted(before["board"].keys() | after["board"].keys())
        if before["board"].get(name) != after["board"].get(name)
    ]
    if before["refs"] != after["refs"]:
        found.append("the refs of the repository")
    if before["head"] != after["head"]:
        found.append("HEAD of the repository")
    return found


def _quiet(facts: dict) -> list:
    """What the plan did that it must not do. Empty for a plan that starts and writes nothing."""
    quiet = []
    if facts["changed"]:
        quiet.append("the plan wrote: " + ", ".join(facts["changed"]))
    if facts["plan_code"] != 0:
        quiet.append(f"exit {facts['plan_code']}")
    if facts["calls"] != 1 or facts["sessions"] != 0:
        quiet.append(f"{facts['calls']} claude calls, {facts['sessions']} sessions")
    if facts["runs"] or facts["branches"]:
        quiet.append("the plan left a run folder or a branch")
    return quiet


def _plan_check(world: World) -> list:
    facts = world.facts
    plan = facts["plan_out"]
    quiet = _quiet(facts)
    # The check must be able to fail: one written file and one moved ref turn it red.
    now = world.state()
    seen = _quiet({**facts, "changed": changed(now, _moved(now))})
    named = [
        want
        for want in (
            "token-handoff — restricted",
            "bare-handoff — empty section: Verify",
            "starts only when parser-handoff passes",
            "starts only when format-handoff passes",
            # six handoffs, one retro and four free slots
            "Sessions: at most 41.",
            "Retro: yes, when the queue is empty. 5 evidence items, 1 open predictions",
            "Run branch: wip/afk-RUN, from ",
            "verify: test ! -e broken.flag",
            "Protected branches: main, master, develop, release/*",
            "The default branch of the remote is unknown. It is protected only when a pattern",
        )
        if want not in plan
    ]
    return [
        gc.expectation(
            "the plan starts nothing",
            not quiet,
            "; ".join(quiet) or "one usage read, no run folder, no branch",
        ),
        gc.expectation(
            "the check that the plan wrote nothing goes red on a written file and a moved ref",
            any("board file x.md" in q for q in seen)
            and any("refs" in q for q in seen),
            "; ".join(seen) or "it stayed quiet",
        ),
        gc.expectation(
            "the plan names each refusal and each wait, and prints verify and the protected branches",
            not named,
            f"missing: {named}" if named else "all lines are in the plan",
        ),
    ]


def _moved(state: dict) -> dict:
    """A copy of a state with one file written and one ref moved."""
    return {
        **state,
        "board": {**state["board"], "x.md": "0"},
        "refs": [*state["refs"], "refs/heads/x 0"],
    }


def _retro_check(world: World) -> dict:
    event = next(e for e in _events(world.root) if e.get("kind") == "retro")
    got = {
        "scores": event["scores"],
        "picks": [(p["id"], p["build"]) for p in event["picks"]],
        "unjudged": event["unjudged"],
    }
    want = {
        "scores": [{"id": SCORED, "word": "held"}],
        "picks": [(BUILT, True), (FILED, False)],
        "unjudged": 0,
    }
    return gc.expectation(
        "the retro of the good run scores the old fix, builds one pick and files the other",
        got == want,
        f"{got}",
    )


def _alias_problems(text: str) -> list:
    """What is wrong with the text of the alias skill."""
    parts = text.split("---\n", 2)
    if len(parts) != 3:
        return ["no frontmatter"]
    fields = dict(ln.partition(": ")[::2] for ln in parts[1].splitlines())
    lines = [ln for ln in parts[2].splitlines() if ln.strip()]
    checks = {
        "its name is not x442-run-rsi": fields.get("name") == "x442-run-rsi",
        # https://code.claude.com/docs/en/skills#control-who-invokes-a-skill
        "a session can list it": fields.get("disable-model-invocation") == "true",
        "its description has a trigger phrase": "Use when" not in parts[1]
        and '"' not in parts[1],
        "the body does not name --retro": "--retro" in parts[2],
        "the body does not link run-afk": "(../run-afk/SKILL.md)" in parts[2],
        f"the body has {len(lines)} lines": len(lines) <= 15,
    }
    return [problem for problem, good in checks.items() if not good]


def _alias_check() -> list:
    text = ALIAS.read_text(encoding="utf-8") if ALIAS.is_file() else ""
    problems = _alias_problems(text)
    # The check must be able to fail: without the key, a session would list the alias.
    listed = _alias_problems(text.replace("disable-model-invocation: true\n", ""))
    return [
        gc.expectation(
            "the alias x442-run-rsi stays out of the listing and names the retro run",
            not problems,
            "; ".join(problems) or "the frontmatter and the body are right",
        ),
        gc.expectation(
            "the check of the alias goes red without disable-model-invocation",
            listed == ["a session can list it"],
            "; ".join(listed) or "it stayed quiet",
        ),
    ]


def _outcome_check(world: World) -> dict:
    got = {
        e["id"]: e["word"] for e in _events(world.root) if e.get("kind") == "outcome"
    }
    return gc.expectation(
        "the good run gives each handoff the word of its evidence",
        got == WORDS,
        f"{got}",
    )


def grade_proofs() -> list:
    out = []

    def add(text, want, root, fault=None):
        failed = (
            set() if fault else {r["text"] for r in grade_run(root) if not r["passed"]}
        )
        evidence = fault or f"failed on: {sorted(failed) or 'none'}"
        out.append(gc.expectation(text, not fault and failed == want, evidence))

    # `pool` closes before the folder goes, so no check outlives its world
    with (
        tempfile.TemporaryDirectory(prefix="x442-afk-") as tmp,
        ThreadPoolExecutor(1) as pool,
    ):
        tmp = Path(os.path.realpath(tmp))
        refusals = pool.submit(_refusals_check, tmp / "refusals")
        good, fault = World(tmp / "good"), None
        try:
            good.play()
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            fault = f"{type(exc).__name__}: {exc}"
        add("the good run passes", set(), good.root, fault)
        if not fault:
            out.append(_outcome_check(good))
            out.append(_retro_check(good))
            out += _plan_check(good)
        for run, want in BAD.items():
            bad, broke = tmp / run, fault
            if not fault:
                shutil.copytree(good.root, bad, symlinks=True)
                try:
                    _break(run, bad)
                except (RuntimeError, StopIteration, OSError) as exc:
                    broke = f"{type(exc).__name__}: {exc}"
            add(f"{run} fails exactly on {sorted(want)}", want, bad, broke)
        if not fault:
            out.append(_commands_check(good))
            out.append(_return_check(good, tmp))
        out.append(refusals.result())
        out += _alias_check()
        raw = World(tmp / "raw")
        failed = {r["text"] for r in grade_run(raw.root) if not r["passed"]}
        out.append(
            gc.expectation(
                "the world before a run fails",
                set().union(*BAD.values()) - {MAIN} <= failed,
                f"failed on: {len(failed)} expectations",
            )
        )
    return out


def grade(target: Path, eval_id: str | None) -> list:
    if eval_id == "proofs":
        return grade_proofs()
    extra = []
    if eval_id not in (None, "run"):
        extra = [
            gc.expectation(f"eval id {eval_id!r} is known", False, "use run or proofs")
        ]
    return extra + grade_run(target)


if __name__ == "__main__":
    gc.pre_state_hint(HERE, sys.argv[2] if len(sys.argv) > 2 else None)
    sys.exit(gc.run_grader(grade, sys.argv[1:]))
