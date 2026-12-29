"""run — one run: the loop over the handoffs, and the end of each handoff.

`Run.execute` handles each handoff in turn: it waits for the limits, exports the handoff, makes a
worktree, runs `setup`, starts one build session and runs `verify`. A review session then judges the
change, and a red `verify` or a `fix` verdict gets a fix session. After that the runner gives the
word, imports the result, writes the state, merges a PASS into the run branch and hands the handoff
back. With `--retro`, a retro session follows the last handoff: the runner checks its answer, files
the record and the picks, and builds the picks as it builds any handoff. The report is written at the
end, whatever happened. `prompt_for` builds the prompt of a build session.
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
import chain
import guard
import report
import retro
import review
import session
import sessionsettings
import usage
from common import Env, GitFailed, Moved, RunStop, child_env, say
from lock import Lock
from plan import CONTRACT, WORKER_RULES, Plan, dependency_block, run_branch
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
# `/usage` can leave out the limits for a minute. A read before a session is tried this many times.
READ_TRIES = 5
READ_WAIT = 60
GAPS_IN_A_ROW = 2
NO_ANSWER = "the retro gave no usable answer"
# A review of a big diff starts one sub-agent for each of its two axes.
REVIEW_AGENTS = 2
# The most bytes from the end of verify.log that a fix session gets.
LOG_TAIL = 20_000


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

{review.OPEN_CALLS}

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
    # The folder of the last session that could commit: its settings, hooks and logs.
    dir: Path | None = None
    base: str = ""
    # The commit that the last `verify` ran on. Only this commit can be merged.
    checked: str | None = None
    merged: bool = False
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
    # The commit where the last session that could commit began.
    since: str = ""
    # The guard hooks that a session changed, and each judge that a fix session changed. It stays
    # after a later session.
    altered: list[str] = field(default_factory=list)
    denials: tuple[str, ...] = ()
    # Each usable verdict, the oldest first. `verdict` is the one that counts for the word: a new
    # commit or a void review clears it.
    verdicts: list[review.Verdict] = field(default_factory=list)
    verdict: review.Verdict | None = None
    review_gap: str | None = None
    blocked_by: str | None = None
    # The board said that this run no longer holds the lease, so it took no state text.
    lease_lost: bool = False


class NoRetro(Exception):
    """The retro files nothing. The message has fixed words, because it goes into the report."""


class Run:
    def __init__(self, plan: Plan, env: Env, run_id: str, run_dir: Path, lock: Lock):
        self.plan, self.env, self.cfg, self.repo = plan, env, plan.cfg, plan.repo
        self.id, self.dir, self.lock = run_id, run_dir, lock
        self.bd = board.Board(plan.repo, run_id)
        self.ledger = report.Ledger(run_dir / "ledger.jsonl")
        self.sig = Interrupts()
        self.deadline = env.now() + timedelta(hours=self.cfg.hours)
        # by model: two models can have weekly rows of their own
        self.week_start: dict[str, float | None] = {}
        self.spent = 0.0
        self.gaps = 0
        self.halted: str | None = None
        self.snapshot: dict[str, str] = {}
        self.last_reading: dict[str, float | None] = {}
        self.keep_awake: subprocess.Popen | None = None
        self.unlanded: set[str] = set()
        # The start is read once: the owner can commit in the checkout while the run goes on.
        start = git(self.repo, "rev-parse", "HEAD").strip()
        self.chain = chain.Chain(self.repo, run_branch(self.cfg, run_id), start)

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
                run_branch=self.chain.branch,
                start_commit=self.chain.start,
                retro=self.plan.retro is not None,
            )
            self.snapshot = guard.snapshot(self.repo, self.plan.patterns)
            self.handle_all(self.plan.work)
            self.handle_all(self.retro_step())
        except BaseException as err:  # noqa: BLE001
            with self.sig.shield():
                self.stopped_by(err)
        return self.finish()

    def may_go(self) -> bool:
        """False when nothing new may start: a signal, a stop request or an earlier halt."""
        if self.sig.pending:
            self.halt("interrupted")
        if self.lock.stop_requested(self.id):
            self.halt("stop requested: the run ends after the last session")
        return self.halted is None

    def handle_all(self, docs: list[board.Doc]) -> None:
        for doc in docs:
            if not self.may_go():
                break
            self.handle(doc)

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

    def model_of(self, role: str) -> afkconfig.Model:
        """A fix is a build of what the review found, so it has the model of a build."""
        return self.cfg.models["build" if role == "fix" else role]

    def reading(self, id_: str | None) -> usage.Usage:
        tries = 1
        while True:
            try:
                return usage.read(self.plan.claude)
            except usage.UsageError as err:
                if tries == READ_TRIES:
                    raise RunStop(
                        f"the usage cannot be read, so no session starts: {err}"
                    )
                self.note("the usage could not be read before a session", str(err))
            tries += 1
            self.wait_until(self.env.now() + timedelta(seconds=READ_WAIT), id_)

    def summary(self, u: usage.Usage | None, model: str) -> dict[str, float | None]:
        if u is None:
            return {"session": None, "weekly": None}
        return {"session": usage.session(u, model), "weekly": usage.week(u, model)}

    def await_go(self, role: str, id_: str | None = None) -> None:
        """Read the usage and decide. Wait for a reset in short steps. Raise RunStop to end.

        `id_` is the handoff that the run holds already: its lease stays alive in a wait.
        """
        if id_ and self.lock.stop_requested(self.id):
            raise RunStop("stop requested: the run ends after the last session")
        model = self.model_of(role).name
        waits, seen = 0, None
        while True:
            if self.env.now() >= self.deadline:
                raise RunStop(f"the time limit of {self.cfg.hours:g} hours is reached")
            u = self.reading(id_)
            self.last_reading = self.summary(u, model)
            if not self.week_start:
                roles = ("build", "review", *(["retro"] if self.plan.retro else []))
                names_used = {self.model_of(r).name for r in roles}
                self.week_start = {name: usage.week(u, name) for name in names_used}
            try:
                decision = usage.decide(
                    u,
                    self.cfg,
                    model=model,
                    week_start=self.week_start[model],
                    expected=report.medians(self.dir.parent, role),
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
            self.wait_until(decision.until, id_)

    def wait_until(self, until: datetime, id_: str | None = None) -> None:
        next_touch = self.env.clock()
        while self.env.now() < until:
            if id_ and self.env.clock() >= next_touch:
                next_touch = self.env.clock() + self.env.tick_seconds
                self.keep_lease(id_)
            if self.lock.stop_requested(self.id):
                raise RunStop("stop requested during a wait")
            if self.sig.pending:
                raise KeyboardInterrupt
            if self.env.now() >= self.deadline:
                raise RunStop(f"the time limit of {self.cfg.hours:g} hours is reached")
            left = (until - self.env.now()).total_seconds()
            self.env.sleep(max(min(left, WAIT_STEP), 0.01))

    def tick(self, lease: str | None, model: str) -> Callable[[], str | None]:
        def tick() -> str | None:
            if lease:
                self.keep_lease(lease)
            try:
                u = usage.read(self.plan.claude)
            except usage.UsageError as err:
                self.note("the usage could not be read during a session", str(err))
                return None
            self.log("usage", **self.summary(u, model))
            if usage.over_hard_stop(u, self.cfg, model):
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

    # --- the retro ---

    def retro_step(self) -> list[board.Doc]:
        """Run the retro, file its record and its picks, and return the picks to build.

        An answer that cannot be used files nothing and stops the run. The next retro reads the
        same evidence again.
        """
        slots = self.cfg.handoffs - len(self.plan.work)
        if self.plan.retro is None or slots < 1 or not self.may_go():
            return []
        self.await_go("retro")
        event: dict = dict(end=None, reason=None, worktree=None, denied=0, defects=[])
        event.update(record=None, unjudged=0, scores=[], picks=[])
        try:
            return self.retro_picks(self.plan.retro, slots, event)
        except NoRetro as why:
            event["reason"] = str(why)
        except retro.RetroError as err:
            event["reason"] = "a script of the retro skill failed"
            self.note("the retro failed", str(err))
        except Moved:
            event["reason"] = "a protected branch moved"
        finally:
            self.log("retro", **event)
        self.halt(NO_ANSWER)
        return []

    def retro_picks(self, skill: Path, slots: int, event: dict) -> list[board.Doc]:
        one = retro.Retro(skill, self.dir / "retro")
        tree = self.repo.parent / f"{self.repo.name}-afk-retro-{self.id}"
        git(self.repo, "worktree", "add", "--detach", str(tree), self.chain.tip)
        event["worktree"] = tree.name
        # from the main checkout, because a commit key holds the folder name of the repository
        digest = one.digest(
            self.bd.section,
            self.repo,
            [*self.bd.restricted(), *(d.id for d in self.plan.work)],
        )
        answer = self.ask_retro(one, tree, slots, event)
        event["defects"] = one.check(answer, slots)
        if event["defects"]:
            n = len(event["defects"])
            raise NoRetro(f"the answer has {n} defect{'s' if n > 1 else ''}")
        # From here a signal waits, so that a record never stands alone on the board by accident.
        with self.sig.shield():
            return self.file_retro(one, digest, answer, event)

    def ask_retro(self, one: retro.Retro, tree: Path, slots: int, event: dict) -> dict:
        """One session that may change nothing. A change makes its answer void."""
        added = guard.install(one.folder / "hooks", self.repo, None)
        before, main = tree_state(tree), tree_state(self.repo)
        res = self.launch(
            "retro",
            "retro",
            tree,
            one.folder,
            added,
            one.prompt(slots, self.cfg.frozen),
            lease=None,
            schema=one.schema(),
            agents=min(REVIEW_AGENTS, self.cfg.agents_per_session),
            read_only=True,
        )
        event["end"], event["denied"] = res.end, len(res.denials)
        if tree_state(self.repo) != main:
            # the owner or another session can do this too, so it does not void the answer
            self.note(
                "the main checkout changed during the retro session. A retro may change nothing, "
                "so look at `git status` there"
            )
        self.guard_check()
        if res.end != "ok":
            raise NoRetro(f"the retro session did not end well: {res.end}")
        if guard.altered(one.folder / "hooks"):
            raise NoRetro("the retro changed a guard hook")
        if not tree.is_dir() or tree_state(tree) != before:
            raise NoRetro("the retro changed the worktree")
        if not isinstance(res.data, dict):
            raise NoRetro("the retro session returned no answer")
        return res.data

    def file_retro(
        self, one: retro.Retro, digest: dict, answer: dict, event: dict
    ) -> list[board.Doc]:
        """Scan every text, then file the record, then each pick. Return the picks to build."""
        try:
            day = self.env.now().astimezone().strftime("%Y-%m-%d")
            id_ = self.bd.free_id(f"retro-{day}")

            def free(stem: str) -> str:
                got = self.bd.free_id(stem)
                return self.bd.free_id(f"{got}-2") if got == id_ else got

            picks = one.picks(answer, self.cfg.frozen, free)
            body = one.record(id_, self.id)
            texts = {p.id: board.pick_text(p, id_, self.id) for p in picks}
            found = self.bd.scan({"the record": body, **texts})
            if found:
                n = len(found)
                raise NoRetro(
                    f"the secret scan of the board matched {n} text{'s' if n > 1 else ''}"
                )
            event["record"] = self.bd.file_record(id_, self.id, body)
        except board.Uncommitted as err:
            event["record"] = err.id
            self.uncommitted(err)
        except board.BoardError as err:
            self.note("the board refused the record of the retro", str(err))
            raise NoRetro("the board refused the record") from err
        judged = {k for c in answer["classes"] for k in c["keys"]}
        judged |= {w["key"] for w in answer["watch"]}
        event["unjudged"] = sum(i["key"] not in judged for i in digest["items"])
        event["scores"] = [
            {"id": s["prediction"], "word": s["word"]} for s in answer["scores"]
        ]
        for pick in picks:
            self.file_pick(pick, id_, event)
        return self.picks_to_build(event)

    def file_pick(self, pick: board.Pick, record: str, event: dict) -> None:
        build = pick.build
        try:
            doc = self.bd.file_pick(pick, record, self.id)
        except board.Uncommitted as err:
            # a board that takes no commit cannot take the lease of a build
            doc, build = err.id, False
            self.uncommitted(err)
        except board.BoardError as err:
            self.note(f"the board refused the pick {pick.id}", str(err))
            return
        event["picks"].append(
            {"id": doc, "title": pick.title, "class": pick.cls, "build": build}
        )

    def uncommitted(self, err: board.Uncommitted) -> None:
        self.note(
            f"{err.id} is on the board and has no commit. Commit it there by hand",
            str(err),
        )

    def picks_to_build(self, event: dict) -> list[board.Doc]:
        """The filed picks as the board reads them back. One that it refuses is not built."""
        ids = [p["id"] for p in event["picks"] if p["build"]]
        if not ids:
            return []
        try:
            work, refused = self.bd.select(ids, len(ids))
        except board.BoardError as err:
            self.note("the picks could not be read back", str(err))
            work, refused = [], [(id_, "") for id_ in ids]
        for id_, why in refused:
            self.note(f"the pick {id_} is filed and cannot be built", why)
        ready = {doc.id for doc in work}
        for p in event["picks"]:
            p["build"] = p["id"] in ready
        return work

    # --- one handoff ---

    def handle(self, doc: board.Doc) -> None:
        rec = Rec(doc)
        rec.blocked_by = dependency_block(self.bd, doc, self.chain.merged)
        if rec.blocked_by:
            self.conclude(rec)
            return
        self.await_go("build")
        rec.branch, rec.worktree = names(self.repo, doc.id)
        rec.dir = self.dir / f"{doc.id}-build"
        rec.dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        rec.base = self.chain.tip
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
        elif isinstance(err, RunStop):
            self.halt(str(err))
            rec.end = "limit"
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
            rec.dir,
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
        self.settle(rec, res, env)
        self.improve(rec)

    def settle(self, rec: Rec, res: session.Result, env: dict[str, str]) -> None:
        """Look at what a session that may commit left behind."""
        if res.end == "ok":
            self.inspect(rec, env)
            return
        rec.verify_rc = None
        with contextlib.suppress(GitFailed, ValueError):
            self.count_commits(rec)

    def improve(self, rec: Rec) -> None:
        """Review the change. A red `verify` or a `fix` verdict gets a fix session and a new look."""
        for n in range(1, self.cfg.fix_rounds + 2):
            if rec.end != "ok" or rec.commits == 0 or rec.result is None:
                return
            if rec.result.status == "blocked":
                return
            if rec.verify_rc == 0:
                self.review(rec, n)
                if rec.verdict is None or rec.verdict.word != review.FIX:
                    return
            if n <= self.cfg.fix_rounds and not self.fix(rec, n):
                return

    def paths(self, rec: Rec) -> dict:
        """What the prompts of a review and of a fix session share."""
        assert rec.worktree is not None and rec.brief is not None
        return dict(
            run=self.id,
            repo=self.repo,
            id_=rec.doc.id,
            brief=rec.brief,
            result=rec.worktree / ".agents" / "afk" / f"{rec.doc.id}.brief.md",
            branch=rec.branch,
            base=rec.base,
        )

    def folder_for(self, rec: Rec, name: str) -> Path:
        folder = self.dir / f"{rec.doc.id}-{name}"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        return folder

    def review(self, rec: Rec, n: int) -> None:
        """One cold session that may change nothing. A change makes its verdict void."""
        self.await_go("review", rec.doc.id)
        folder = self.folder_for(rec, f"review-{n}")
        added = guard.install(folder / "hooks", self.repo, None)
        before = self.state_of(rec)
        res = self.start(
            rec,
            "review",
            folder,
            added,
            review.review_prompt(**self.paths(rec)),
            schema=review.SCHEMA,
            agents=min(REVIEW_AGENTS, self.cfg.agents_per_session),
            read_only=True,
        )
        rec.verdict = rec.review_gap = None
        if res.end != "ok":
            return
        if guard.altered(folder / "hooks"):
            rec.review_gap = self.void("the review changed a guard hook", res)
            return
        after = self.state_of(rec)
        if after != before:
            rec.review_gap = self.void("the review changed the worktree", res)
            files = [f for f in after[2].splitlines() if f not in before[2]]
            self.note(
                f"the review of {rec.doc.id} changed the worktree",
                ", ".join(files) or None,
            )
            return
        rec.verdict = review.read(res.data)
        if rec.verdict is not None:
            rec.verdicts.append(rec.verdict)

    @staticmethod
    def void(why: str, res) -> str:
        """The gap of a review that does not count, with its answer if it gave one.

        Only the word and a count: the board has not scanned the text of a finding.
        """
        said = review.read(res.data)
        if said is None:
            return why
        count = len(said.findings)
        return f"{why}, so its answer does not count ({said.word}, findings {count})"

    def state_of(self, rec: Rec) -> tuple:
        """What a review must leave as it was: the commit, the branch, the files and the result."""
        tree = rec.worktree
        assert tree is not None
        copy = brief_copy(tree, rec.doc.id)
        return (*tree_state(tree), copy.read_bytes() if copy else None)

    def files_of(self, rec: Rec) -> str:
        """The tree of the work branch. An empty commit does not change it."""
        return git(self.repo, "rev-parse", f"refs/heads/{rec.branch}^{{tree}}")

    def fix(self, rec: Rec, n: int) -> bool:
        """One session that repairs what the review or `verify` found, on the same branch.

        Return False when it left the same files. The verdict on them stands then: a second review
        could only disagree with the first one, and that is no repair.
        """
        self.await_go("fix", rec.doc.id)
        assert rec.dir is not None
        if rec.verdict is not None:
            found = review.findings_text(rec.verdict)
        else:
            tail = (rec.dir / "verify.log").read_bytes()[-LOG_TAIL:]
            found = (
                f"verify exited {rec.verify_rc}. The command is: {self.cfg.verify}\n"
                f"The end of its output:\n\n{tail.decode('utf-8', 'replace')}\n"
            )
        rec.dir = self.folder_for(rec, f"fix-{n}")
        findings = rec.dir / "findings.md"
        with private_file(findings) as fh:
            fh.write(found.encode("utf-8"))
        added = guard.install(rec.dir / "hooks", self.repo, rec.branch)
        prompt = review.fix_prompt(
            **self.paths(rec), findings=findings, agents=self.cfg.agents_per_session
        )
        verdict, rec.verdict = rec.verdict, None
        files = self.files_of(rec)
        rec.since = git(self.repo, "rev-parse", f"refs/heads/{rec.branch}").strip()
        res = self.start(rec, "fix", rec.dir, added, prompt)
        self.settle(rec, res, child_env(added))
        if rec.end != "ok" or self.files_of(rec) != files:
            return True
        rec.verdict = verdict
        rec.review_gap = "the fix session changed nothing, so no review ran"
        return False

    def start(
        self,
        rec: Rec,
        role: str,
        folder: Path,
        added: dict[str, str],
        prompt: str,
        *,
        schema: dict | None = None,
        agents: int | None = None,
        read_only: bool = False,
    ) -> session.Result:
        """Run one session of a handoff, and check the protected branches after it."""
        assert rec.worktree is not None
        res = self.launch(
            role,
            rec.doc.id,
            rec.worktree,
            folder,
            added,
            prompt,
            lease=rec.doc.id,
            schema=schema,
            agents=agents,
            read_only=read_only,
        )
        rec.end = res.end
        rec.denials += res.denials
        self.guard_check()
        return res

    def launch(
        self,
        role: str,
        label: str,
        cwd: Path,
        folder: Path,
        added: dict[str, str],
        prompt: str,
        *,
        lease: str | None,
        schema: dict | None = None,
        agents: int | None = None,
        read_only: bool = False,
    ) -> session.Result:
        """Run one session and log it under `label`. The caller runs `guard_check` after it.

        `folder` holds its settings, its log and its sub-agent count, so each session has its own.
        `added` is the environment that `guard.install` returned for this session. `lease` is the
        handoff whose lease stays alive, if the session has one.
        """
        cfg, model = self.cfg, self.model_of(role)
        spec = session.Spec(
            role=role,
            prompt=prompt,
            cwd=cwd,
            model=model,
            env=added,
            settings=folder / "settings.json",
            usd=cfg.usd_per_session,
            minutes=cfg.minutes_per_session,
            log=folder / "session.jsonl",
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
                self.tick(lease, model.name),
                self.env.tick_seconds,
                poll=self.env.poll,
                grace=self.env.grace,
            )
        except KeyboardInterrupt:
            res = session.Result("stopped", None, None, None, (), None, "")
            self.halt("interrupted")
        self.spent += res.usd if res.usd is not None else cfg.usd_per_session
        try:
            after = self.summary(usage.read(self.plan.claude), model.name)
        except usage.UsageError as err:
            after = self.summary(None, model.name)
            self.note("the usage could not be read after a session", str(err))
        self.log(
            "session",
            id=label,
            role=role,
            model=model.name,
            end=res.end,
            usd=res.usd,
            turns=res.turns,
            agents=res.agents,
            minutes=round((self.env.clock() - began) / 60, 2),
            before=before,
            after=after,
            denials=list(res.denials),
        )
        if res.end == "hard-stop":
            self.halt("hard stop: a limit reached the hard stop during a session")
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
        """Read what the session left, run `verify`, and note each judge and frozen path.

        It starts anew each time, and the changes always count from the base of the branch.
        """
        cfg, doc = self.cfg, rec.doc
        tree = rec.worktree
        assert tree is not None and rec.dir is not None
        rec.verify_rc = rec.checked = None
        if not tree.is_dir():
            rec.end = "worktree-gone"
            return
        rec.altered += [
            f"the session changed the guard hook {name}"
            for name in guard.altered(rec.dir / "hooks")
        ]
        if rec.since and git_has(self.repo, "rev-parse", "--verify", rec.branch):
            # a judge that the build added is no edit from the base, but a fix may not loosen it
            rec.altered += [
                path
                for status, path in changes(tree, rec.since, rec.branch)
                if status != "A" and afkconfig.matches(path, cfg.judges)
            ]
        rec.touched = list(rec.altered)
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
        rec.touched = list(dict.fromkeys(rec.touched))
        rec.result = board.read_result(brief_copy(tree, doc.id) or tree / "none")
        if rec.commits == 0 or rec.result is None or rec.result.status == "blocked":
            return
        rec.touched += [f"uncommitted: {p}" for p in unsaved(tree, doc.id)]
        rec.checked = git(tree, "rev-parse", "HEAD").strip()
        began = self.env.clock()
        rec.verify_rc = self.run_shell("verify", cfg.verify or "false", rec, env)
        minutes = round((self.env.clock() - began) / 60, 2)
        self.log("verify", id=doc.id, exit=rec.verify_rc, minutes=minutes)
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

    def unmergeable(self, rec: Rec) -> str | None:
        """Why the run branch cannot take the work of a handoff that ended well, or None."""
        if rec.verdict is None or rec.verdict.word != review.SHIP or not rec.checked:
            return None  # another reason decides the word
        ref = f"refs/heads/{rec.branch}"
        if git(self.repo, "rev-parse", ref).strip() != rec.checked:
            return "the work branch changed after verify"
        why = self.chain.why_not(rec.checked)
        if why in (chain.MOVED, chain.IN_USE):
            self.halt(why)  # no later work could be merged either
        return why

    def merge(self, rec: Rec) -> str | None:
        """Merge the commit that `verify` checked. Return why it failed, and stop the run then."""
        assert rec.checked is not None
        try:
            new = self.chain.merge(rec.checked, rec.doc.id)
        except chain.ChainMoved as err:
            self.note(f"the merge of {rec.doc.id} failed", str(err))
            self.halt("the run branch could not take work that passed")
            return "the merge into the run branch failed"
        rec.merged = True
        # at once, so the report of a run that crashes after this names the merge
        self.log("merge", id=rec.doc.id, work=rec.checked, commit=new)
        return None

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
                verdict=rec.verdict.word if rec.verdict else None,
                review_gap=rec.review_gap,
                unmergeable=self.unmergeable(rec),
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
            # The merge comes last, when the board has taken every text, so a PASS cannot be lost.
            if word == report.PASS:
                failed_merge = self.merge(rec)
                if failed_merge:
                    word, why = report.ISSUES, failed_merge
                    self.write_state(rec, outcome, word, why)
                else:
                    why += "; merged into the run branch"
        except Exception as err:  # noqa: BLE001
            self.note(
                f"the runner failed while it closed {doc.id}",
                f"{type(err).__name__}: {err}",
            )
            word, why, withheld, shown_calls = report.GAP, failed, True, []
        lease = self.hand_back(rec, word, why) if rec.claimed else "none"
        self.log(
            "outcome",
            id=doc.id,
            title=doc.title,
            word=word,
            reason=why,
            note=why,
            branch=rec.branch or None,
            worktree=str(rec.worktree) if rec.worktree else None,
            commits=rec.commits,
            base=rec.base or None,
            merged=rec.merged,
            verify_rc=rec.verify_rc,
            end=rec.end,
            denials=[] if withheld else list(rec.denials),
            touched=[] if withheld else list(rec.touched),
            missing_boxes=[] if withheld else list(boxes),
            open_calls=shown_calls,
            verdict=rec.verdict.word if rec.verdict else None,
            findings=len(rec.verdict.findings) if rec.verdict else 0,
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
        # the newest verdict first, as an attended review writes them
        day = self.env.now().astimezone().strftime("%Y-%m-%d")
        rows += [review.state_text(v, day) for v in reversed(rec.verdicts)]
        return "\n".join(rows)

    def write_state(
        self, rec: Rec, o: report.Outcome, word: str, why: str, neutral: bool = False
    ) -> bool:
        calls = [] if neutral or rec.result is None else list(rec.result.open_calls)
        text = (
            f"AFK run {self.id} — {word} — {why}. The branch is {rec.branch}."
            + (f" The AFK review says {rec.verdict.word}." if rec.verdict else "")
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


def tree_state(tree: Path) -> tuple:
    """What a read-only session must leave as it was: the commit, the branch and the files."""
    return (
        git(tree, "rev-parse", "HEAD"),
        current_branch(tree),
        git(tree, "status", "--porcelain=v1", "--untracked-files=all"),
        git(tree, "diff", "HEAD"),
    )


def brief_copy(worktree: Path, id_: str) -> Path | None:
    """The brief copy that a session left, or None. A link that leaves the worktree is no copy."""
    path = worktree / ".agents" / "afk" / f"{id_}.brief.md"
    real, root = os.path.realpath(path), os.path.realpath(worktree)
    inside = real == os.path.join(root, ".agents", "afk", f"{id_}.brief.md")
    return path if inside and os.path.isfile(real) else None
