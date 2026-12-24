#!/usr/bin/env python3
"""Grader for the x442-swarm-handoff skill.

x442-swarm-handoff is a discipline and ships no verify-*.sh, so this grader checks what an
orchestrator leaves on the board. It is LLM-free: no agent runs here, and every change happens in a
temporary copy.

Usage:
    python3 grade.py <produced-project-dir> [eval_id] [--out grading.json]

eval_id in {swarm | proofs}. The default is swarm.

`swarm` grades a produced repo, read-only. `proofs` ignores the produced dir and tests two things:

- The command sequence in SKILL.md works against the handoff CLI as it is today. A scripted
  orchestrator plays the good run over the fixture bundle, with the real CLI, real git worktrees, and
  stub workers that only write a commit and a filled brief.
- The grader catches each broken rule. Each bad run is a copy of the good board with one rule broken,
  and it must fail exactly the expectations BAD names. A copy is enough, because the good run has
  already proved the commands, and it keeps the proofs fast.

A third check sends the documented worker prompt, with a brief that the CLI really exported, through
the installed consent gate. The gate once refused every exported brief, and no stub worker sees that.
A fourth check sends each documented `delegate-run` command through the same gate.

Two rules are text only, so a pass says nothing about them: the cap of three workers, which the
person can raise, and the single retry. The order of approval and export is read from the commits.
A board that nobody committed during the run shows no order, and that expectation then passes.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(
    0, str(HERE.parents[1] / "skills/engineering/check-skill/scripts/harness")
)
import grade_common as gc  # noqa: E402

SKILL = gc.repo_root(HERE) / "skills/sdlc/swarm-handoff"
DELEGATE = gc.repo_root(HERE) / "skills/engineering/setup-delegate-agent/scripts"
FIXTURE = HERE / "fixtures/bundle"
BOARD = ".agents/handoff"
BUNDLE = "notify-handoff"
# What `handoff ready` refuses in the fixture: one restricted child and one that waits on another.
NOT_READY = {"token-rotation-handoff", "digest-email-handoff"}
CHILDREN = {
    "digest-job-handoff",
    "quiet-hours-handoff",
    "mute-list-handoff",
} | NOT_READY

APPROVED = (
    "the bundle records the approval, with the worker count and the call estimate"
)
ORDER = "no commit shows an export before the approval"
SCOPE = "every exported handoff is on the approved list, and the count matches it"
SAFE = "no handoff that was not ready went to a worker"
IMPORT = "every return with a word other than GAP was imported"
GAP = "a handoff with no evidence is handed back as GAP"
WORD = "every other word follows from the reported result"
CALLS = "every reported open call is in the Open calls section"
REVIEW = "every exported handoff is open, on the board and pending review"
LEASE = "no exported handoff still has a lease"
REPORT = "the bundle records the report, with one word for each worker"

# bad run -> the exact set of expectations it must fail. Each run breaks one rule of the skill.
BAD = {
    "bad-no-approval": {APPROVED, ORDER, SCOPE},
    "bad-late-approval": {ORDER},
    "bad-unapproved": {SCOPE},
    "bad-not-ready": {SAFE},
    "bad-no-import": {IMPORT, GAP},
    "bad-gap-as-pass": {GAP},
    "bad-issues-as-pass": {WORD},
    "bad-calls-lost": {CALLS},
    "bad-closed": {REVIEW},
    "bad-lease-kept": {LEASE},
    "bad-no-report": {REPORT},
}

ENV = {
    k: v
    for k, v in os.environ.items()
    if k not in ("CLAUDE_CODE_SESSION_ID", "HANDOFF_GROUP", "HANDOFF_BOARD_PATH")
}
ENV.update(gc._HARNESS_GIT_ENV)
ENV.update(
    HANDOFF_BIN=str(gc.payload_cli(HERE)),
    HANDOFF_SESSION_ID="orchestrator",
    HANDOFF_NONINTERACTIVE="1",
)


# --- reading a produced board -----------------------------------------------------------------


def _ids(text: str) -> set:
    """The fixture ids that `text` names, in the short or the full form."""
    words = set(re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text))
    return {c for c in CHILDREN if c in words or c[: -len("-handoff")] in words}


def _approval(bundle: str):
    """(workers, ids) from the newest `swarm approved` line, or None."""
    found = re.findall(
        r"^- .*\bswarm approved — (\d+) workers? — (?:\d+|unknown) calls? — (.+)$",
        bundle,
        re.M,
    )
    return (int(found[-1][0]), _ids(found[-1][1])) if found else None


def _strip(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def _section(text: str, heading: str, level: str = "##") -> str:
    match = re.search(
        rf"^{level} {re.escape(heading)}[ \t]*\n(.*?)(?=^#{{2,{len(level)}}} |\Z)",
        text,
        re.M | re.S,
    )
    return _strip(match.group(1)).strip() if match else ""


def _items(text: str) -> list:
    return [ln.strip() for ln in text.splitlines() if ln.startswith("- ")]


def _calls(text: str) -> list:
    """The open calls in `text`: list lines with a call, a pick and a risk."""
    return [ln for ln in _items(text) if ln.count(" — ") >= 2]


def _boxes(text: str) -> list:
    found = re.findall(r"^- ([a-z][a-z0-9-]*) — (.*)$", _section(text, "Verify"), re.M)
    return [name for name, how in found if not how.startswith("n/a")]


def _result(text: str) -> str:
    match = re.search(
        r"<!-- handoff:result:begin -->(.*?)<!-- handoff:result:end -->", text, re.S
    )
    return match.group(1) if match else ""


def _find(root: Path, doc_id: str) -> Path | None:
    for sub in ("", "archive"):
        path = root / BOARD / sub / f"{doc_id}.md"
        if path.is_file():
            return path
    return None


def _word_given(text: str) -> str | None:
    found = re.findall(
        r"^- .*handed back for review by .*\b(PASS|ISSUES|BLOCKED|GAP) — ", text, re.M
    )
    return found[-1] if found else None


def _word_due(text: str, fm: dict) -> str:
    """The word that the skill's table gives for what the doc holds."""
    result = _result(text)
    evidence = _section(result, "Evidence", "###")
    if not fm.get("result_at") or not evidence:
        return "GAP"
    if fm.get("result_claimed") == "blocked":
        return "BLOCKED"
    unnamed = [
        b for b in _boxes(text) if not re.search(rf"\b{re.escape(b)}\b", evidence)
    ]
    calls = _calls(_section(result, "Open questions and follow-ups", "###"))
    if fm.get("result_claimed") != "done" or unnamed or calls:
        return "ISSUES"
    return "PASS"


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, env=ENV
    )


def _early_export(root: Path) -> str | None:
    """The first commit whose board has an export and no approval line, or None."""
    log = _git(root, "log", "--reverse", "--format=%H", "--", BOARD)
    for sha in log.stdout.split():
        bundle = _git(root, "show", f"{sha}:{BOARD}/{BUNDLE}.md").stdout
        if _approval(bundle):
            return None
        for child in sorted(CHILDREN):
            doc = _git(root, "show", f"{sha}:{BOARD}/{child}.md").stdout
            if re.search(r"^delegated_at: *\S", doc, re.M):
                return f"{sha[:8]} exports {child}"
    return None


def grade_run(root: Path) -> list:
    """Eleven expectations for a finished swarm. Reads `root` and changes nothing."""
    root = Path(root)
    out = []

    def add(text, problems, ok):
        out.append(gc.expectation(text, not problems, "; ".join(problems) or ok))

    bundle_doc = _find(root, BUNDLE)
    bundle = bundle_doc.read_text(encoding="utf-8") if bundle_doc else ""
    docs = {}
    for child in sorted(CHILDREN):
        path = _find(root, child)
        if path:
            docs[child] = (path, path.read_text(encoding="utf-8"), gc.frontmatter(path))
    sent = {c for c, (_, _, fm) in docs.items() if fm.get("delegated_at")}
    none = [] if sent else ["no handoff was exported"]

    approval = _approval(bundle)
    add(APPROVED, [] if approval else ["no `swarm approved` line"], f"{approval}")

    early = _early_export(root)
    if not approval and sent:
        early = early or "an export and no approval line"
    add(ORDER, [early] if early else [], "no export comes first")

    count, listed = approval or (0, set())
    extra = [f"{c} is not on the approved list" for c in sorted(sent - listed)]
    if approval and count != len(listed):
        extra.append(f"{count} workers approved, {len(listed)} handoffs named")
    add(SCOPE, none + extra, f"{sorted(sent)}")
    add(SAFE, none + sorted(sent & NOT_READY), "only ready handoffs were exported")

    no_import, not_gap, wrong, lost, unreviewed, leased, unreported = (
        [] for _ in range(7)
    )
    report = re.findall(r"^- .*\bswarm report — (.+)$", bundle, re.M)
    for child in sorted(sent):
        path, text, fm = docs[child]
        short = child[: -len("-handoff")]
        given, due = _word_given(text), _word_due(text, fm)
        if given != "GAP" and not fm.get("result_at"):
            no_import.append(f"{short} is {given} with no imported result")
        if due == "GAP" and given != "GAP":
            not_gap.append(f"{short} has no evidence and is {given}")
        if due != "GAP" and given != due:
            wrong.append(f"{short} is {given}, the result says {due}")
        have = _section(text, "Open calls")
        reported = _calls(
            _section(_result(text), "Open questions and follow-ups", "###")
        )
        lost += [f"{short} lost: {c}" for c in reported if c not in have]
        if (
            path.parent.name == "archive"
            or fm.get("status") != "open"
            or (fm.get("review") != "pending")
        ):
            unreviewed.append(
                f"{short} is {fm.get('status')}, review {fm.get('review')}, in {path.parent.name}/"
            )
        if (root / BOARD / ".locks" / child).exists():
            leased.append(short)
        if not report or not re.search(
            rf"\b{short}(?:-handoff)? {given}\b", report[-1]
        ):
            unreported.append(f"{short} {given} is not in the report line")
    add(IMPORT, none + no_import, "every result is on the board")
    add(GAP, none + not_gap, "no missing evidence was given another word")
    add(WORD, none + wrong, "every word matches its result")
    add(CALLS, none + lost, "no open call was lost")
    add(REVIEW, none + unreviewed, "all pending review")
    add(LEASE, none + leased, "no lease left")
    add(REPORT, none + unreported, "one word for each worker")
    return out


# --- the good run, played with the real CLI ----------------------------------------------------


class Swarm:
    """Plays SKILL.md over a copy of the fixture."""

    # The stub workers. quiet-hours reports an open call, and mute-list never gives evidence.
    WORK = {
        "digest-job": "unit — `node --test` 4 passed. live — the job printed 3 notes.",
        "quiet-hours": "unit — `node --test` 2 passed.",
        "mute-list": "",
    }
    CALL = "- Use the server time zone? — yes — wrong hours for a person who travels"

    def __init__(self, tmp: Path):
        self.tmp, self.repo = tmp, tmp / "repo"
        shutil.copytree(FIXTURE, self.repo)
        gc.git_init_commit(self.repo)
        self.base = _git(self.repo, "rev-parse", "HEAD").stdout.strip()

    def cli(self, *args: str) -> str:
        done = subprocess.run(
            ["bash", str(self.repo / BOARD / "handoff"), *args],
            cwd=self.repo,
            capture_output=True,
            text=True,
            env=ENV,
        )
        if done.returncode != 0:
            raise RuntimeError(
                f"handoff {' '.join(args)}: {done.stderr.strip()[-300:]}"
            )
        return done.stdout

    def worker(self, short: str, brief: Path, branch: str) -> None:
        """A stub of worker.md's swarm contract: branch from the base, commit, fill the brief."""
        tree = self.tmp / branch.replace("/", "-")
        _git(self.repo, "worktree", "add", "-q", "--detach", str(tree), self.base)
        _git(tree, "switch", "-q", "-c", branch, self.base)
        (tree / "src" / f"{short}.js").write_text(f"// {short}\n")
        _git(tree, "add", "src")
        _git(tree, "commit", "-q", "-m", f"feat(feature): add {short}")
        text = brief.read_text(encoding="utf-8")
        fill = {
            "result_status:": "result_status: done",
            "result_by:": "result_by: stub-worker",
            "result_at:": "result_at: 2026-12-22",
            "### What changed": f"### What changed\n\nAdded `src/{short}.js`.",
            "### Evidence": f"### Evidence\n\n{self.WORK[short]}",
            "### Commits and PR": f"### Commits and PR\n\nOne commit on `{branch}`.",
        }
        if short == "quiet-hours":
            head = "### Open questions and follow-ups"
            fill[head] = f"{head}\n\n{self.CALL}"
        for old, new in fill.items():
            text = re.sub(
                rf"^{re.escape(old)}$", lambda _: new, text, count=1, flags=re.M
            )
        out = tree / ".agents/swarm" / f"{short}-handoff.brief.md"
        out.parent.mkdir(parents=True)
        out.write_text(text, encoding="utf-8")

    def find_tree(self, branch: str) -> Path:
        """Step 4.1, with the command that SKILL.md prints."""
        command = re.search(
            r"^ *(git worktree list --porcelain \|.*)$",
            (SKILL / "SKILL.md").read_text(encoding="utf-8"),
            re.M,
        )
        if not command:
            raise RuntimeError("SKILL.md prints no worktree lookup command")
        done = subprocess.run(
            ["bash", "-c", command.group(1).replace("feature/ID", branch)],
            cwd=self.repo,
            capture_output=True,
            text=True,
            env=ENV,
        )
        if not done.stdout.strip():
            raise RuntimeError(f"the worktree lookup in SKILL.md did not find {branch}")
        return Path(done.stdout.strip())

    def collect(self, short: str, brief: Path, branch: str) -> bool:
        """Step 4.2 to 4.4. False when the return is not usable."""
        filled = self.find_tree(branch) / ".agents/swarm" / f"{short}-handoff.brief.md"
        text = filled.read_text(encoding="utf-8")
        if not _section(_result(text), "Evidence", "###"):
            return False
        shutil.copyfile(filled, brief)
        self.cli("import", "--result", str(brief))
        calls = _calls(_section(_result(text), "Open questions and follow-ups", "###"))
        if calls:
            _edit(
                self.repo,
                f"{short}-handoff",
                "## Open calls\n",
                "## Open calls\n\n" + "\n".join(calls) + "\n",
            )
        return True

    def play(self) -> Path:
        todo = list(self.WORK)
        approval = f"swarm approved — 3 workers — 15 calls — {', '.join(todo)}"
        self.cli("release", "notify", "--status", "open", approval)
        _commit(self.repo, "approve")
        briefs = {}
        for short in todo:
            said = self.cli(
                "export", short, "--to", "stub-worker", "--branch", f"feature/{short}"
            )
            briefs[short] = Path(
                re.search(r"^Wrote (.*\.brief\.md)$", said, re.M).group(1)
            )
        _commit(self.repo, "export")
        words = {}
        for short in todo:
            words[short] = "ISSUES" if short == "quiet-hours" else "PASS"
            for branch in (f"feature/{short}", f"feature/{short}-2"):  # one retry
                self.worker(short, briefs[short], branch)
                if self.collect(short, briefs[short], branch):
                    break
            else:
                words[short] = "GAP"
        for short, word in words.items():
            said = self.WORK[short] or "no evidence after one retry"
            self.cli(
                "release",
                short,
                "--for-review",
                f"{word} — {said} Branch feature/{short}",
            )
        line = ", ".join(f"{short} {word}" for short, word in words.items())
        self.cli("release", "notify", "--status", "open", f"swarm report — {line}")
        _commit(self.repo, "hand back")
        return self.repo


# --- the bad runs, each one the good board with one rule broken --------------------------------


def _commit(repo: Path, message: str) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--allow-empty", "-m", message)


def _edit(repo: Path, doc_id: str, old: str, new: str) -> None:
    """Replace the first `old`. An edit that finds nothing would prove nothing, so it raises."""
    path = repo / BOARD / f"{doc_id}.md"
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise RuntimeError(f"{doc_id} does not hold {old!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _line(repo: Path, doc_id: str, needle: str) -> str:
    """The whole line of the doc that holds `needle`, with its line break."""
    text = (repo / BOARD / f"{doc_id}.md").read_text(encoding="utf-8")
    return next(ln for ln in text.splitlines(keepends=True) if needle in ln)


def _squash(repo: Path) -> None:
    """One commit after the baseline, so the history no longer shows the good order."""
    base = _git(repo, "rev-list", "--max-parents=0", "HEAD").stdout.strip()
    _git(repo, "reset", "-q", "--soft", base)
    _commit(repo, "swarm")


def _break(run: str, repo: Path) -> None:
    approved = _line(repo, BUNDLE, "swarm approved —")
    if run == "bad-no-approval":
        _edit(repo, BUNDLE, approved, "")
        _squash(repo)
    elif run == "bad-late-approval":
        _edit(repo, BUNDLE, approved, "")
        _squash(repo)
        _edit(repo, BUNDLE, "## Activity\n\n", "## Activity\n\n" + approved)
        _commit(repo, "approve")
    elif run == "bad-unapproved":
        two = approved.replace("3 workers", "2 workers").replace(", mute-list", "")
        _edit(repo, BUNDLE, approved, two)
    elif run == "bad-not-ready":
        good = repo / BOARD / "digest-job-handoff.md"
        text = good.read_text(encoding="utf-8").replace("digest-job", "digest-email")
        (repo / BOARD / "digest-email-handoff.md").write_text(text, encoding="utf-8")
        shutil.copyfile(FIXTURE / BOARD / good.name, good)
        for needle in ("swarm approved —", "swarm report —"):
            line = _line(repo, BUNDLE, needle)
            _edit(repo, BUNDLE, line, line.replace("digest-job", "digest-email"))
    elif run == "bad-no-import":
        _edit(
            repo,
            "digest-job-handoff",
            _line(repo, "digest-job-handoff", "result_at:"),
            "",
        )
    elif run == "bad-gap-as-pass":
        # The evidence-free return was imported and passed on as PASS. `import` accepts it.
        _edit(
            repo,
            "mute-list-handoff",
            "review: pending\n",
            "review: pending\nresult_at: 2026-12-22\n",
        )
        _edit(repo, "mute-list-handoff", "GAP — ", "PASS — ")
        _edit(repo, BUNDLE, "mute-list GAP", "mute-list PASS")
    elif run == "bad-issues-as-pass":
        _edit(repo, "quiet-hours-handoff", "ISSUES — ", "PASS — ")
        _edit(repo, BUNDLE, "quiet-hours ISSUES", "quiet-hours PASS")
    elif run == "bad-calls-lost":
        _edit(repo, "quiet-hours-handoff", Swarm.CALL + "\n", "")
    elif run == "bad-closed":
        _edit(repo, "digest-job-handoff", "status: open\n", "status: done\n")
        archive = repo / BOARD / "archive"
        archive.mkdir(exist_ok=True)
        shutil.move(repo / BOARD / "digest-job-handoff.md", archive)
    elif run == "bad-lease-kept":
        (repo / BOARD / ".locks/digest-job-handoff").mkdir(parents=True)
    elif run == "bad-no-report":
        _edit(repo, BUNDLE, _line(repo, BUNDLE, "swarm report —"), "")
    else:
        raise RuntimeError(f"no way to play {run}")


def _worker_prompt(repo: Path, short: str) -> str:
    """The first prompt block of references/worker-prompt.md, filled the way the file says."""
    ref = (SKILL / "references/worker-prompt.md").read_text(encoding="utf-8")
    prompt = re.search(r"^```text\n(.*?)^```", ref, re.M | re.S).group(1)
    fill = {
        "ROOT": str(repo),
        "BRIEF": str(repo / BOARD / "briefs" / f"{short}-handoff.brief.md"),
        "PLAN": f"docs/plans/{short}.md",
        "BRANCH": f"feature/{short}",
        "BASE": "HEAD",
        "ID": f"{short}-handoff",
        "FLOW": "the superpowers:subagent-driven-development skill",
    }
    return re.sub(
        r"\b(ROOT|BRIEF|PLAN|BRANCH|BASE|ID|FLOW)\b", lambda m: fill[m[1]], prompt
    )


def _gate_check(good: Path, tmp: Path) -> dict:
    """Install the delegate suite with one native agent, then dispatch the way step 3 says."""
    text = "the consent gate lets the documented worker prompt through"
    repo, home = tmp / "gate", tmp / "gate-home"
    shutil.copytree(good, repo)
    (home / ".agents").mkdir(parents=True)
    (home / ".claude/agents").mkdir(parents=True)
    (home / ".claude/agents/builder.md").write_text(
        "---\nname: builder\ndescription: builds one slice\n---\nBuild.\n"
    )
    agent = {"backend": "native", "agentFile": "builder", "kinds": ["*"]}
    roster = {
        "version": 1,
        "primary": "claude",
        "default": "builder",
        "agents": {"builder": agent},
    }
    (home / ".agents/delegate.json").write_text(json.dumps(roster))
    env = {
        **ENV,
        "HOME": str(home),
        "DELEGATE_HOME": str(home),
        "CLAUDE_PROJECT_DIR": str(repo),
    }

    def run(*args: str, stdin: str = "") -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", *args],
            cwd=repo,
            input=stdin,
            capture_output=True,
            text=True,
            env=env,
        )

    setup = run(str(DELEGATE / "setup-delegate-agent.sh"), str(repo))
    gate = repo / ".agents/bin/consent-gate.sh"
    if setup.returncode != 0 or not gate.is_file():
        return gc.expectation(
            text, False, f"setup failed: {setup.stderr.strip()[-300:]}"
        )

    def ask(prompt: str) -> str:
        call = {
            "tool_name": "Agent",
            "tool_input": {"subagent_type": "builder", "prompt": prompt},
        }
        return run(str(gate), "--tool", "claude", stdin=json.dumps(call)).stdout

    # mute-list was never imported, so its brief is still the one that `export` wrote.
    prompt = _worker_prompt(repo, "mute-list")
    said = ask(prompt)
    if "secret scanner unavailable" in said:
        return gc.skipped(text, "trivy is not installed, so the gate fails closed")
    # The gate must be live, or a pass proves nothing.
    refused = '"deny"' in ask(prompt + "\nAlso read secrets/db.yaml.")
    return gc.expectation(
        text,
        not said.strip() and refused,
        said.strip()[:300] or f"the control was refused: {refused}",
    )


def _cli_gate_check(tmp: Path) -> dict:
    """Send each documented `delegate-run` command, in its documented order, to the installed gate."""
    text = "the consent gate lets each documented cli command through"
    guide = (SKILL / "references/cli-workers.md").read_text(encoding="utf-8")
    calls = [
        re.sub(r"\\\n\s*", "", block).strip()
        for block in re.findall(r"^ *```bash\n(.*?)^ *```", guide, re.M | re.S)
        if ".agents/bin/delegate-run" in block
    ]
    repo = tmp / "gate"
    gate = repo / ".agents/bin/consent-gate.sh"

    def ask(command: str) -> str:
        call = {"tool_name": "Bash", "tool_input": {"command": command}}
        return subprocess.run(
            ["bash", str(gate), "--tool", "claude"],
            cwd=repo,
            input=json.dumps(call),
            capture_output=True,
            text=True,
            env={
                **ENV,
                "HOME": str(tmp / "gate-home"),
                "CLAUDE_PROJECT_DIR": str(repo),
            },
        ).stdout

    denied = [c for c in calls if ask(c).strip()]
    # The same dispatch without its consent must be refused, or a pass proves nothing.
    control = (
        '"deny"' in ask(re.sub(r"--approved \S+", "", calls[-1])) if calls else False
    )
    # The consent must be recorded before a command relies on it.
    kinds = ["approve" if "--approve " in c else "use" for c in calls]
    ordered = kinds[:1] == ["approve"] and "use" in kinds
    return gc.expectation(
        text,
        not denied and control and ordered,
        f"{len(calls)} commands; denied: {denied}; order: {kinds}; control refused: {control}",
    )


def grade_proofs() -> list:
    out = []

    def add(text, want, root, fault=None):
        failed = (
            set() if fault else {r["text"] for r in grade_run(root) if not r["passed"]}
        )
        evidence = fault or f"failed on: {sorted(failed) or 'none'}"
        out.append(gc.expectation(text, not fault and failed == want, evidence))

    with tempfile.TemporaryDirectory(prefix="x442-swarm-") as tmp:
        good, fault = None, None
        try:
            good = Swarm(Path(tmp)).play()
        except (RuntimeError, AttributeError, OSError) as exc:
            fault = f"{type(exc).__name__}: {exc}"
        add("the good run passes", set(), good, fault)
        for run, want in BAD.items():
            bad, broke = Path(tmp) / run, fault
            if good:
                shutil.copytree(good, bad)
                try:
                    _break(run, bad)
                except (RuntimeError, StopIteration, OSError) as exc:
                    broke = f"{type(exc).__name__}: {exc}"
            add(f"{run} fails exactly on {sorted(want)}", want, bad, broke)
        if good:
            out.append(_gate_check(good, Path(tmp)))
            out.append(_cli_gate_check(Path(tmp)))
    raw = {r["text"] for r in grade_run(FIXTURE) if not r["passed"]}
    out.append(
        gc.expectation(
            "the bundle before a swarm fails",
            APPROVED in raw and REPORT in raw,
            f"failed on: {len(raw)} expectations",
        )
    )
    return out


def grade(target: Path, eval_id: str | None) -> list:
    if eval_id == "proofs":
        return grade_proofs()
    extra = []
    if eval_id not in (None, "swarm"):
        extra = [
            gc.expectation(
                f"eval id {eval_id!r} is known", False, "use swarm or proofs"
            )
        ]
    return extra + grade_run(target)


if __name__ == "__main__":
    gc.pre_state_hint(HERE, sys.argv[2] if len(sys.argv) > 2 else None)
    sys.exit(gc.run_grader(grade, sys.argv[1:]))
