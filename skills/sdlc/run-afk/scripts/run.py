"""run — one run: the loop over the handoffs, and the end of each handoff.

`Run.execute` handles each handoff in turn: it waits for the limits, exports the handoff, makes a
worktree, runs `setup`, starts one build session, runs `verify`, gives the word, imports the
result, writes the state and hands the handoff back. The report is written at the end, whatever
happened. `prompt_for` builds the prompt of a build session.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

import afkconfig
import board
import guard
import report
import session
import sessionsettings
import usage
from common import Env, GitFailed, Moved, RunStop, child_env, say
from lock import Lock
from plan import CONTRACT, WORKER_RULES, Plan, dependency_block
from procs import (
    SHELL_TIMEOUT,
    Interrupts,
    changes,
    current_branch,
    git,
    git_has,
    names,
    private_file,
    shell,
    unsaved,
)

# The longest wait step, so that the stop file is seen within this many seconds.
WAIT_STEP = 30
# After this many waits with no lower session reading, the run stops.
MAX_WAITS = 3
GAPS_IN_A_ROW = 2


# --- the prompt ---------------------------------------------------------------------------------


def prompt_for(
    run: str,
    repo: Path,
    doc: board.Doc,
    brief: Path,
    branch: str,
    base: str,
    agents: int,
) -> str:
    plan = (
        f"3. {repo / doc.plan} — the plan for that assignment."
        if doc.plan
        else "3. This handoff has no plan. Write a short one first, commit it, then build it."
    )
    return f"""AFK run {run}. Nobody is at the keyboard, so nobody can answer a question.

Read these files first, in this order:
1. {repo / WORKER_RULES} — your rules. The section "{CONTRACT}" applies to you.
2. {brief} — your assignment.
{plan}

Branch: {branch}. Your worktree stands on it already. Do not create, switch or merge a branch.
Base commit: {base}
Result file: .agents/afk/{doc.id}.brief.md in your worktree. Do not commit it.
Do not push and do not open a pull request, also when the brief asks for one. The owner does that
after the review, so it is not an open call and not a missing step.

Follow the installed skills, as an attended session does. The x442 skills come first.
- x442-run-handoff — the slices and the boxes in "## Verify".
- x442-swarm-handoff — its worker rules and its result words.
- x442-run-delegate-agent — the agents that the repository permits.
- x442-debug — first, when the handoff reports a defect.
- x442-check-skill — at each commit that changes a skill or a governance doc.
- superpowers:writing-plans — only when the handoff has no plan.
- superpowers:subagent-driven-development — to build the plan, test first.
Without the superpowers plugin, use superpowers:executing-plans. Without that, build one task at a
time, test first.

Do not run a skill that waits for a person: superpowers:brainstorming, grilling, and
superpowers:finishing-a-development-branch. Write an open call in place of a question.
The yes to the plan of this run covers sub-agents. You may start up to {agents}. A hook denies each
call above that number.

Your final message is one short paragraph: the result status, the branch, and what is missing.
"""


# --- one run ------------------------------------------------------------------------------------


@dataclass
class Rec:
    """What one handoff has gone through, while the runner builds it."""

    doc: board.Doc
    branch: str = ""
    worktree: Path | None = None
    dir: Path | None = None
    base: str = ""
    brief: Path | None = None
    # The export claims the lease first and writes the brief after. A handoff is "claimed" from the
    # moment that the export starts, and "exported" only when it returned.
    claimed: bool = False
    exported: bool = False
    end: str | None = None
    commits: int = 0
    verify_rc: int | None = None
    result: board.BriefResult | None = None
    touched: list[str] = field(default_factory=list)
    denials: tuple[str, ...] = ()
    blocked_by: str | None = None
    # The board said that this run no longer holds the lease, so it took no state text.
    lease_lost: bool = False


class Run:
    def __init__(self, plan: Plan, env: Env, run_id: str, run_dir: Path, lock: Lock):
        self.plan, self.env, self.cfg, self.repo = plan, env, plan.cfg, plan.repo
        self.id, self.dir, self.lock = run_id, run_dir, lock
        self.bd = board.Board(plan.repo, run_id)
        self.ledger = report.Ledger(run_dir / "ledger.jsonl")
        self.sig = Interrupts()
        self.model = self.cfg.models["build"]
        self.deadline = env.now() + timedelta(hours=self.cfg.hours)
        self.week_start: float | None = None
        self.spent = 0.0
        self.gaps = 0
        self.halted: str | None = None
        self.snapshot: dict[str, str] = {}
        self.last_reading: dict[str, float | None] = {}
        self.keep_awake: subprocess.Popen | None = None
        self.unlanded: set[str] = set()

    # --- records ---

    def log(self, kind: str, **fields) -> None:
        self.ledger.add({"kind": kind, "at": self.env.stamp(), **fields})

    def note(self, text: str, detail: str | None = None) -> None:
        print(f"run-afk: {text}" + (f" ({detail})" if detail else ""), file=sys.stderr)
        self.log("note", text=text, detail=detail)

    def check_landing(self, id_: str) -> None:
        """Say once for a handoff that a board write was kept on this machine only.

        The CLI prints a warning and exits 0 when its push does not land. The note has fixed words,
        so nothing of the CLI output reaches the report. The write itself is done, so a failure here
        changes no outcome.
        """
        with contextlib.suppress(Exception):
            if self.bd.take_unlanded() and id_ not in self.unlanded:
                self.unlanded.add(id_)
                self.note(
                    f"a board write for {id_} did not reach the remote; push the board by hand"
                )

    def halt(self, reason: str) -> None:
        if self.halted is None:
            self.halted = reason

    # --- the loop ---

    def execute(self) -> int:
        try:
            self.sig.install()
            self.caffeinate()
            self.log(
                "start",
                run=self.id,
                repo=self.repo.name,
                repo_path=str(self.repo),
                handoffs=[{"id": d.id, "title": d.title} for d in self.plan.work],
                refused=[list(r) for r in self.plan.refused],
            )
            self.snapshot = guard.snapshot(self.repo, self.plan.patterns)
            for doc in self.plan.work:
                if self.sig.pending:
                    self.halt("interrupted")
                if self.lock.stop_requested(self.id):
                    self.halt("stop requested: the run ends after the last session")
                if self.halted:
                    break
                self.handle(doc)
        except BaseException as err:  # noqa: BLE001
            with self.sig.shield():
                self.stopped_by(err)
        return self.finish()

    def stopped_by(self, err: BaseException) -> None:
        """Say why the loop ended, for each way that it can end."""
        if isinstance(err, RunStop):
            self.halt(str(err))
        elif isinstance(err, KeyboardInterrupt):
            self.halt("interrupted")
        elif isinstance(err, guard.GuardError):
            self.halt("the git guard failed, so no session may run")
            self.note("the git guard failed", str(err))
        else:
            self.note(
                f"the runner stopped on an error ({type(err).__name__})", str(err)
            )
            self.halt(f"the runner stopped on an error ({type(err).__name__})")

    def caffeinate(self) -> None:
        if self.env.system() != "Darwin":
            return
        try:
            self.keep_awake = subprocess.Popen(
                ["caffeinate", "-i", "-w", str(os.getpid())],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            self.keep_awake = None
            self.note("caffeinate is missing, so the Mac may sleep during the run")

    def finish(self) -> int:
        """Write the report, file it, let go of the lock. A second interrupt loses nothing."""
        path = self.dir / "report.md"
        try:
            with self.sig.shield():
                if self.sig.pending:
                    self.halt("interrupted")
                self.log("end", stopped=self.halted)
                body = report.render(self.ledger.events())
                with private_file(path) as fh:
                    fh.write(body.encode("utf-8"))
            doc = self.bd.file_report(self.id, f"AFK run {self.id}", body)
            self.log("report", doc=doc)
            say(f"run-afk: the report is the board doc {doc}; a copy is in {path}")
            code = 0
        except BaseException as err:  # noqa: BLE001
            print(
                f"run-afk: the report could not be filed on the board "
                f"({type(err).__name__}); it is in {path}",
                file=sys.stderr,
            )
            code = 1
        finally:
            # Each step has its own guard: an interrupt in one must not skip the next.
            with self.sig.shield():
                for step in (self.stop_awake, self.sig.restore, self.lock.release):
                    with contextlib.suppress(BaseException):
                        step()
        return 1 if self.halted else code

    def stop_awake(self) -> None:
        if self.keep_awake:
            self.keep_awake.terminate()
            self.keep_awake.wait(timeout=5)

    # --- limits ---

    def reading(self) -> usage.Usage:
        try:
            return usage.read(self.plan.claude)
        except usage.UsageError as err:
            raise RunStop(f"the usage cannot be read, so no session starts: {err}")

    def summary(self, u: usage.Usage | None) -> dict[str, float | None]:
        if u is None:
            return {"session": None, "weekly": None}
        return {
            "session": usage.session(u, self.model.name),
            "weekly": usage.week(u, self.model.name),
        }

    def await_go(self) -> None:
        """Read the usage and decide. Wait for a reset in short steps. Raise RunStop to end."""
        waits, seen = 0, None
        while True:
            if self.env.now() >= self.deadline:
                raise RunStop(f"the time limit of {self.cfg.hours:g} hours is reached")
            u = self.reading()
            self.last_reading = self.summary(u)
            if self.week_start is None:
                self.week_start = usage.week(u, self.model.name)
            try:
                decision = usage.decide(
                    u,
                    self.cfg,
                    model=self.model.name,
                    week_start=self.week_start,
                    expected=report.medians(self.dir.parent, "build"),
                    spent_usd=self.spent,
                    now=self.env.now(),
                    deadline=self.deadline,
                )
            except usage.UsageError as err:
                raise RunStop(str(err))
            if decision.action == "go":
                return
            if decision.action == "stop":
                raise RunStop(decision.reason)
            level = self.last_reading["session"]
            if seen is not None and level is not None and level < seen:
                waits = 0
            seen = level
            if waits >= MAX_WAITS:
                raise RunStop(
                    f"waited {MAX_WAITS} times and the session reading did not fall: "
                    f"{decision.reason}"
                )
            waits += 1
            self.note(f"waiting for the reset at {decision.until}: {decision.reason}")
            self.wait_until(decision.until)

    def wait_until(self, until: datetime) -> None:
        while self.env.now() < until:
            if self.lock.stop_requested(self.id):
                raise RunStop("stop requested during a wait")
            if self.sig.pending:
                raise KeyboardInterrupt
            if self.env.now() >= self.deadline:
                raise RunStop(f"the time limit of {self.cfg.hours:g} hours is reached")
            left = (until - self.env.now()).total_seconds()
            self.env.sleep(max(min(left, WAIT_STEP), 0.01))

    def tick(self, id_: str) -> Callable[[], str | None]:
        def tick() -> str | None:
            self.keep_lease(id_)
            try:
                u = usage.read(self.plan.claude)
            except usage.UsageError as err:
                self.note("the usage could not be read during a session", str(err))
                return None
            self.log("usage", **self.summary(u))
            if usage.over_hard_stop(u, self.cfg, self.model.name):
                self.note(
                    f"a limit is at or over the hard stop of {self.cfg.hard_stop} %"
                )
                return "hard-stop"
            return None

        return tick

    def guard_check(self) -> None:
        after = guard.snapshot(self.repo, self.plan.patterns)
        gone = guard.moved(self.snapshot, after)
        if gone:
            self.halt(f"BRANCH moved during the run: {', '.join(gone)}")
            raise Moved

    # --- one handoff ---

    def handle(self, doc: board.Doc) -> None:
        rec = Rec(doc)
        rec.blocked_by = dependency_block(self.bd, doc)
        if rec.blocked_by:
            self.conclude(rec)
            return
        self.await_go()
        rec.branch, rec.worktree = names(self.repo, doc.id)
        rec.dir = self.dir / f"{doc.id}-build"
        rec.dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        rec.base = git(self.repo, "rev-parse", "HEAD").strip()
        self.log(
            "begin",
            id=doc.id,
            title=doc.title,
            branch=rec.branch,
            worktree=str(rec.worktree),
        )
        failure: BaseException | None = None
        try:
            self.build(rec)
        except BaseException as err:  # noqa: BLE001
            failure = err
        # From the first handler to the end of `conclude`, a signal waits: the lease goes back.
        with self.sig.shield():
            if failure is not None:
                self.failed(rec, failure)
            self.conclude(rec)
        if failure is not None and not isinstance(
            failure, (Exception, KeyboardInterrupt)
        ):
            raise failure

    def failed(self, rec: Rec, err: BaseException) -> None:
        if isinstance(err, KeyboardInterrupt):
            self.halt("interrupted")
            rec.end = "stopped"
        elif isinstance(err, Moved):
            rec.end = "branch-moved"
        elif isinstance(err, guard.GuardError):
            self.halt("the git guard failed, so no session may run")
            self.note("the git guard failed", str(err))
            rec.end = "runner-error"
        else:
            self.halt(f"the runner stopped on an error ({type(err).__name__})")
            self.note(
                f"the runner failed on {rec.doc.id}", f"{type(err).__name__}: {err}"
            )
            rec.end = "runner-error"

    def build(self, rec: Rec) -> None:
        cfg, doc = self.cfg, rec.doc
        assert rec.dir is not None and rec.worktree is not None
        rec.claimed = (
            True  # the export claims first and writes after: a failure keeps the lease
        )
        try:
            rec.brief = self.bd.export(doc.id, rec.branch, rec.dir / "brief")
        except board.BoardError as err:
            self.note(f"the board refused the export of {doc.id}", str(err))
            rec.end = "export-failed"
            return
        rec.exported = True
        git(self.repo, "worktree", "add", "-b", rec.branch, str(rec.worktree), rec.base)
        added = guard.install(rec.dir / "hooks", self.repo, rec.branch)
        env = child_env(added)
        self.guard_check()

        if cfg.setup:
            code = self.run_shell("setup", cfg.setup, rec, env)
            self.guard_check()
            if code != 0:
                rec.end = "setup-failed"
                self.note(f"setup of {doc.id} exited {code}")
                return

        res = self.start(
            rec,
            "build",
            added,
            prompt_for(
                self.id,
                self.repo,
                doc,
                rec.brief,
                rec.branch,
                rec.base,
                cfg.agents_per_session,
            ),
        )
        if res.end != "ok":
            with contextlib.suppress(GitFailed, ValueError):
                self.count_commits(rec)
            return
        self.inspect(rec, env)

    def start(
        self,
        rec: Rec,
        role: str,
        added: dict[str, str],
        prompt: str,
        *,
        schema: dict | None = None,
        agents: int | None = None,
        read_only: bool = False,
    ) -> session.Result:
        """Run one session in `rec.dir`, log it, and check the protected branches after it.

        `added` is the environment that `guard.install` returned for this session.
        """
        cfg = self.cfg
        assert rec.dir is not None and rec.worktree is not None
        spec = session.Spec(
            role=role,
            prompt=prompt,
            cwd=rec.worktree,
            model=self.model,
            env=added,
            settings=rec.dir / "settings.json",
            usd=cfg.usd_per_session,
            minutes=cfg.minutes_per_session,
            log=rec.dir / "session.jsonl",
            schema=schema,
        )
        sessionsettings.write_settings(
            spec.settings, cfg, agents=agents, read_only=read_only
        )
        before, began = dict(self.last_reading), self.env.clock()
        try:
            res = session.run(
                spec,
                self.plan.claude,
                self.tick(rec.doc.id),
                self.env.tick_seconds,
                poll=self.env.poll,
                grace=self.env.grace,
            )
        except KeyboardInterrupt:
            res = session.Result("stopped", None, None, None, (), None, "")
            self.halt("interrupted")
        self.spent += res.usd if res.usd is not None else cfg.usd_per_session
        try:
            after = self.summary(usage.read(self.plan.claude))
        except usage.UsageError as err:
            after = self.summary(None)
            self.note("the usage could not be read after a session", str(err))
        self.log(
            "session",
            id=rec.doc.id,
            role=role,
            end=res.end,
            usd=res.usd,
            turns=res.turns,
            agents=res.agents,
            minutes=round((self.env.clock() - began) / 60, 2),
            before=before,
            after=after,
            denials=list(res.denials),
        )
        rec.end = res.end
        rec.denials += res.denials
        if res.end == "hard-stop":
            self.halt("hard stop: a limit reached the hard stop during a session")
        self.guard_check()
        return res

    def count_commits(self, rec: Rec) -> None:
        """The commits of the work branch since the base. Read from the repository, so a worktree
        that is gone does not hide them."""
        if git_has(
            self.repo, "show-ref", "--verify", "--quiet", f"refs/heads/{rec.branch}"
        ):
            out = git(self.repo, "rev-list", "--count", f"{rec.base}..{rec.branch}")
            rec.commits = int(out)

    def inspect(self, rec: Rec, env: dict[str, str]) -> None:
        """Read what the session left, run `verify`, and note each judge and frozen path."""
        cfg, doc = self.cfg, rec.doc
        tree = rec.worktree
        assert tree is not None and rec.dir is not None
        if not tree.is_dir():
            rec.end = "worktree-gone"
            return
        rec.touched += [
            f"the session changed the guard hook {name}"
            for name in guard.altered(rec.dir / "hooks")
        ]
        have = current_branch(tree)
        if have != rec.branch:
            rec.touched.append(f"the worktree is on {have}, not on the work branch")
        self.count_commits(rec)
        if git_has(
            self.repo, "show-ref", "--verify", "--quiet", f"refs/heads/{rec.branch}"
        ):
            for status, path in changes(tree, rec.base, rec.branch):
                judge = status != "A" and afkconfig.matches(path, cfg.judges)
                if judge or afkconfig.matches(path, cfg.frozen):
                    rec.touched.append(path)
        rec.result = board.read_result(brief_copy(tree, doc.id) or tree / "none")
        if rec.commits == 0 or rec.result is None or rec.result.status == "blocked":
            return
        rec.touched += [f"uncommitted: {p}" for p in unsaved(tree, doc.id)]
        rec.verify_rc = self.run_shell("verify", cfg.verify or "false", rec, env)
        self.guard_check()

    def keep_lease(self, id_: str) -> None:
        try:
            self.bd.touch(id_)
        except board.BoardError as err:
            self.note(f"the lease of {id_} could not be kept alive", str(err))

    def run_shell(self, name: str, command: str, rec: Rec, env: dict[str, str]) -> int:
        assert rec.worktree is not None and rec.dir is not None
        code = shell(
            command,
            rec.worktree,
            env,
            rec.dir / f"{name}.log",
            self.cfg.minutes_per_session,
            tick=lambda: self.keep_lease(rec.doc.id),
            tick_seconds=self.env.tick_seconds,
            poll=self.env.poll,
            grace=self.env.grace,
            clock=self.env.clock,
        )
        if code == SHELL_TIMEOUT:
            self.note(f"{name} of {rec.doc.id} passed its time limit")
        return code

    # --- the end of one handoff ---

    def conclude(self, rec: Rec) -> None:
        """Give the word, write the board, hand the lease back and log the outcome.

        Nothing in here may skip the hand back: a crash in the closing steps becomes a GAP.
        """
        doc = rec.doc
        failed = "the runner failed while it closed this handoff"
        word, why = report.GAP, failed
        withheld, shown_calls, boxes = False, [], ()
        outcome = None
        try:
            boxes = self.missing_boxes(rec)
            outcome = report.Outcome(
                id=doc.id,
                title=doc.title,
                branch=rec.branch or None,
                end=rec.end,
                commits=rec.commits,
                verify_rc=rec.verify_rc,
                result=rec.result,
                missing_boxes=boxes,
                touched=tuple(rec.touched),
                blocked_by=rec.blocked_by,
                denials=rec.denials,
            )
            word, why = report.word(outcome)
            if rec.exported:
                ok = True
                if word != report.GAP and rec.result is not None:
                    ok = self.import_result(rec)
                if ok:
                    ok = self.write_state(rec, outcome, word, why)
                if ok:
                    shown_calls = self.read_calls(doc.id)
                else:
                    withheld = True
                    cause = (
                        "the lease was lost, so the board took no text"
                        if rec.lease_lost
                        else "the board refused the worker's text"
                    )
                    if word in (report.PASS, report.ISSUES):
                        word = report.ISSUES
                        why = f"{cause}; read it in the worktree {self.folder(rec)}"
                    else:
                        why += f"; {cause}"
                    self.write_state(rec, outcome, word, why, neutral=True)
        except Exception as err:  # noqa: BLE001
            self.note(
                f"the runner failed while it closed {doc.id}",
                f"{type(err).__name__}: {err}",
            )
            word, why, withheld, shown_calls = report.GAP, failed, True, []
        note = why if word != report.PASS else f"{why}; no AFK review yet"
        lease = self.hand_back(rec, word, note) if rec.claimed else "none"
        self.log(
            "outcome",
            id=doc.id,
            title=doc.title,
            word=word,
            reason=why,
            note=note,
            branch=rec.branch or None,
            worktree=str(rec.worktree) if rec.worktree else None,
            commits=rec.commits,
            verify_rc=rec.verify_rc,
            end=rec.end,
            denials=[] if withheld else list(rec.denials),
            touched=[] if withheld else list(rec.touched),
            missing_boxes=[] if withheld else list(boxes),
            open_calls=shown_calls,
            withheld=withheld,
            lease=lease,
        )
        if word == report.GAP:
            self.gaps += 1
        elif word != report.BLOCKED or rec.claimed:
            self.gaps = 0
        if word == report.GAP and self.gaps >= GAPS_IN_A_ROW:
            self.halt(f"{GAPS_IN_A_ROW} GAP results in a row")

    @staticmethod
    def folder(rec: Rec) -> str:
        """The worktree by its folder name. A path can name a person, and the board is shared."""
        return rec.worktree.name if rec.worktree else "none"

    def missing_boxes(self, rec: Rec) -> tuple[str, ...]:
        """Each box of `## Verify` that the evidence does not name, from the doc on the board."""
        if rec.result is None:
            return ()
        evidence, missing = rec.result.evidence.lower(), []
        for name, how in board.verify_boxes(rec.doc):
            if how.lower().startswith("n/a"):
                continue
            # a whole word: `unit` is not in `community` or in `unit-tests`
            if not re.search(
                rf"(?<![\w-]){re.escape(name.lower())}(?![\w-])", evidence
            ):
                missing.append(name)
        return tuple(missing)

    def import_result(self, rec: Rec) -> bool:
        assert rec.worktree is not None and rec.brief is not None
        copy = brief_copy(rec.worktree, rec.doc.id)
        if copy is None:
            return False
        try:
            shutil.copyfile(copy, rec.brief)
            self.bd.import_result(rec.brief)
        except Exception as err:  # noqa: BLE001
            self.note(f"the board refused the result of {rec.doc.id}", str(err))
            return False
        return True

    def state_text(self, rec: Rec, o: report.Outcome, word: str, why: str) -> str:
        rows = [
            f"AFK run {self.id} — {word} — {why}.",
            f"Branch {rec.branch}, worktree {self.folder(rec)}.",
            f"Commits {rec.commits}; verify "
            + ("did not run" if rec.verify_rc is None else f"exited {rec.verify_rc}")
            + ".",
        ]
        if o.touched:
            rows.append(
                "Judges, frozen paths and unsaved files: " + ", ".join(o.touched) + "."
            )
        if o.denials:
            rows.append("Denied calls: " + ", ".join(o.denials) + ".")
        if word == report.PASS:
            rows.append("No AFK review yet.")
        return "\n".join(rows)

    def write_state(
        self, rec: Rec, o: report.Outcome, word: str, why: str, neutral: bool = False
    ) -> bool:
        calls = [] if neutral or rec.result is None else list(rec.result.open_calls)
        text = (
            f"AFK run {self.id} — {word} — {why}. The branch is {rec.branch}."
            if neutral
            else self.state_text(rec, o, word, why)
        )
        try:
            self.bd.set_state(rec.doc.id, text, calls)
        except Exception as err:  # noqa: BLE001
            self.note(f"the board refused the state of {rec.doc.id}", str(err))
            if any(mark in str(err) for mark in board.LEASE_LOST):
                rec.lease_lost = True
            return False
        self.check_landing(rec.doc.id)
        return True

    def read_calls(self, id_: str) -> list[str]:
        try:
            body = self.bd.doc(id_).sections.get("Open calls", "")
        except Exception as err:  # noqa: BLE001
            self.note(f"the open calls of {id_} could not be read back", str(err))
            return []
        return [
            row.strip()[2:] for row in body.splitlines() if row.strip().startswith("- ")
        ]

    def hand_back(self, rec: Rec, word: str, note: str) -> str:
        """Release the lease for review. Return `released`, `kept` or `none` (it was not ours)."""
        if not rec.exported:
            # The export may have failed before its claim or after it.
            try:
                if not self.bd.holds(rec.doc.id):
                    return "none"
            except Exception as err:  # noqa: BLE001
                self.note(f"the lease of {rec.doc.id} could not be looked up", str(err))
        wording = f"{word} — {note}; branch {rec.branch}"
        for text in (wording, f"{word} — see the AFK report; branch {rec.branch}"):
            try:
                self.bd.hand_back(rec.doc.id, text)
                self.check_landing(rec.doc.id)
                return "released"
            except Exception as err:  # noqa: BLE001
                self.note(f"the hand back of {rec.doc.id} failed", str(err))
                if board.NOT_HOLDER in str(err):
                    return (
                        "none"  # the lease is another session's: nothing here to keep
                    )
        return "kept"


def brief_copy(worktree: Path, id_: str) -> Path | None:
    """The brief copy that a session left, or None. A link that leaves the worktree is no copy."""
    path = worktree / ".agents" / "afk" / f"{id_}.brief.md"
    real, root = os.path.realpath(path), os.path.realpath(worktree)
    inside = real == os.path.join(root, ".agents", "afk", f"{id_}.brief.md")
    return path if inside and os.path.isfile(real) else None
