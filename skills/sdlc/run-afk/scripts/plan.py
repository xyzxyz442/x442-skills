"""plan — the checks before a run, and the plan that they make.

`make_plan` checks everything that can be checked now (claude, the usage, the power, `verify`, the
worker rules, the lock, the guard) and chooses the handoffs. With `--retro` it also makes the digest
once, in a temporary folder. It leaves no file behind. `print_plan` shows the result, and the owner types `yes` for it. `dependency_block` says why a dependency stops a
handoff.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Collection

import afkconfig
import board
import chain
import guard
import report
import retro
import usage
from common import Env, Refused, afk_home, child_env, say
from lock import Lock
from procs import git, git_has, names

MIN_CLAUDE = (2, 1, 259)
WORKER_RULES = os.path.join(".agents", "delegate", "worker.md")
CONTRACT = "The AFK contract"
LID = "Leave the lid open: a closed lid can still put the Mac to sleep."


# --- the plan -----------------------------------------------------------------------------------


@dataclass
class Plan:
    repo: Path
    cfg: afkconfig.Config
    bd: board.Board
    claude: str | None = None
    version: str = "unknown"
    patterns: tuple[str, ...] = ()
    default_branch: str | None = None
    reading: usage.Usage | None = None
    # by role: build, review and fix, and retro in a run that ends with one
    medians: dict[str, dict[str, float]] = field(default_factory=dict)
    verify_minutes: float | None = None
    start: str | None = None
    work: list[board.Doc] = field(default_factory=list)
    refused: list[tuple[str, str]] = field(default_factory=list)
    blocked: dict[str, str] = field(default_factory=dict)
    # A handoff that stands on earlier ones of the same run, with their ids.
    waits: dict[str, str] = field(default_factory=dict)
    estimate: dict[str, int | None] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    # The folder of the retro skill when the run ends with a retro, how many fixes it may pick, and
    # how many evidence items and open predictions it has now.
    retro: Path | None = None
    slots: int = 0
    evidence: tuple[int, int] | None = None


def tasks_in(text: str) -> int:
    return len(re.findall(r"(?m)^#{2,4}\s+Task\s+\d+", text))


def dependency_block(
    bd: board.Board, doc: board.Doc, merged: Collection[str] = ()
) -> str | None:
    """Why a dependency stops the handoff, or None.

    A dependency is met when the board says done, or when this run merged it into its run branch.
    Work of an earlier run that waits for review is not met: the owner has not seen it.
    """
    for dep in doc.depends_on:
        try:
            found = bd.doc(dep)
        except board.BoardError:
            return f"waits on {dep}, which cannot be read on the board"
        if found.status != "done" and found.id not in merged:
            return f"waits on {dep}, which is not done and not merged in this run"
    return None


def run_branch(cfg: afkconfig.Config, run: str) -> str:
    return cfg.run_branch.replace("{run}", run)


def claude_version(claude: str) -> tuple[str, str | None]:
    try:
        done = subprocess.run(
            [claude, "--version"],
            capture_output=True,
            text=True,
            timeout=30,
            stdin=subprocess.DEVNULL,
            env=child_env({}),
        )
    except (OSError, subprocess.SubprocessError) as err:
        return "unknown", f"claude --version failed ({type(err).__name__})"
    found = re.search(r"(\d+)\.(\d+)\.(\d+)", done.stdout)
    if done.returncode != 0 or not found:
        return "unknown", "claude --version printed no version"
    version = tuple(int(n) for n in found.groups())
    text = ".".join(found.groups())
    if version < MIN_CLAUDE:
        need = ".".join(str(n) for n in MIN_CLAUDE)
        return text, f"Claude Code {text} is older than {need}"
    return text, None


def make_plan(
    repo: Path,
    cfg: afkconfig.Config,
    env: Env,
    ids: list[str],
    lock: Lock,
    with_retro: bool = False,
) -> Plan:
    """Check everything that can be checked now and choose the handoffs. Nothing is written."""
    try:
        bd = board.Board(repo, "plan")
    except board.BoardError as err:
        raise Refused(str(err))
    plan = Plan(repo, cfg, bd)
    bad = plan.problems.append

    plan.claude = shutil.which("claude")
    if plan.claude is None:
        bad("claude is not on PATH")
    else:
        plan.version, why = claude_version(plan.claude)
        if why:
            bad(why)
        try:
            plan.reading = usage.read(plan.claude)
        except usage.UsageError as err:
            bad(f"the usage cannot be read, so no session may start: {err}")
        if plan.reading and plan.reading.rows is None and cfg.usd_per_run is None:
            bad("this account has no plan limits, so limits.usdPerRun must be set")
    if env.system() == "Darwin":
        try:
            power = subprocess.run(
                ["pmset", "-g", "batt"], capture_output=True, text=True, timeout=30
            ).stdout
        except (OSError, subprocess.SubprocessError):
            power = ""
        if "AC Power" not in power:
            bad("the Mac is not on AC power, or the power source cannot be read")
    if not cfg.verify:
        bad(
            "verify is not set: put `verify` in .agents/afk.json (the repository decides it)"
        )
    try:
        rules = (repo / WORKER_RULES).read_text(encoding="utf-8")
    except OSError:
        rules = ""
    if CONTRACT not in rules:
        bad(
            f"{WORKER_RULES} has no section {CONTRACT!r}: run the setup-delegate-agent skill"
        )
    held = lock.holder()
    if held:
        bad(
            f"another run holds the lock (process {held['pid']}, run {held.get('run')})"
        )
    try:
        plan.patterns = guard.protected_patterns(repo, cfg)
        plan.default_branch = guard.remote_default(repo)
        guard.snapshot(repo, plan.patterns)
    except guard.GuardError as err:
        bad(f"the guard cannot read the repository: {err}")
    if not git_has(repo, "rev-parse", "--verify", "--quiet", "HEAD"):
        bad("the repository has no commit")
    else:
        plan.start = git(repo, "rev-parse", "HEAD").strip()
        why = chain.refusal(repo, run_branch(cfg, afkconfig.SAMPLE_RUN), plan.patterns)
        if why:
            bad(f"the run branch cannot be made: {why}")
    runs = afk_home() / "runs"
    roles = ("build", "review", "fix", *(["retro"] if with_retro else []))
    plan.medians = {r: report.medians(runs, r) for r in roles}
    plan.verify_minutes = report.verify_minutes(runs, str(repo))

    try:
        work, refused = bd.select(ids, cfg.handoffs)
    except board.BoardError as err:
        raise Refused(f"the board cannot be read: {err}")
    plan.refused = list(refused)
    for doc in work:
        plan.estimate[doc.id] = None
        branch = names(repo, doc.id)[0]
        pattern = next(
            (p for p in plan.patterns if afkconfig.matches(branch, (p,))), None
        )
        if pattern:
            plan.refused.append(
                (
                    doc.id,
                    f"the work branch {branch} matches the protected pattern {pattern}",
                )
            )
            continue
        if doc.plan:
            path = repo / doc.plan
            try:
                n = tasks_in(path.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                plan.refused.append(
                    (doc.id, f"the plan file {doc.plan} cannot be read")
                )
                continue
            if n:
                estimate = n * 3 + 1
                if estimate > cfg.agents_per_session:
                    plan.refused.append(
                        (
                            doc.id,
                            f"the plan has {n} tasks, so about {estimate} sub-agents, "
                            f"and agentsPerSession is {cfg.agents_per_session}",
                        )
                    )
                    continue
                plan.estimate[doc.id] = estimate
        # an earlier handoff of the run can meet a dependency, unless it is blocked itself
        earlier = [d.id for d in plan.work if d.id not in plan.blocked]
        plan.work.append(doc)
        why = dependency_block(bd, doc, earlier)
        if why:
            plan.blocked[doc.id] = why
        elif dependency_block(bd, doc):
            needs = {bd.doc(dep).id for dep in doc.depends_on}
            plan.waits[doc.id] = ", ".join(i for i in earlier if i in needs)
    if with_retro:
        check_retro(plan)
    return plan


def check_retro(plan: Plan) -> None:
    """What a retro needs, checked now, because it starts hours after the owner's yes."""
    bad = plan.problems.append
    plan.slots = plan.cfg.handoffs - len(plan.work)
    if plan.slots < 1:
        bad(
            "--retro needs a free handoff slot, and limits.handoffs is "
            f"{plan.cfg.handoffs}"
        )
    try:
        plan.bd.scan({"clean": "a clean text"})
    except board.BoardError:
        bad(
            "the board CLI has no scan command: update the board with the setup-handoff "
            "skill"
        )
    plan.retro = retro.find_skill(Path(__file__).resolve().parents[1])
    if plan.retro is None:
        bad("--retro needs the skill x442-retro next to this one")
        return
    folder = Path(tempfile.mkdtemp(prefix="afk-retro-"))
    try:
        ids = [*plan.bd.restricted(), *(doc.id for doc in plan.work)]
        got = retro.Retro(plan.retro, folder).digest(plan.bd.section, plan.repo, ids)
        plan.evidence = (len(got["items"]), len(got["predictions"]))
    except (retro.RetroError, board.BoardError) as err:
        bad(f"the retro evidence cannot be read: {err}")
    finally:
        (folder / "digest.json").unlink(missing_ok=True)
        folder.rmdir()


def _percent(value) -> str:
    return "unknown" if value is None else f"{value:g} %"


def print_plan(plan: Plan, env: Env) -> None:
    cfg, one = plan.cfg, report.line
    build, judge, learn = (cfg.models[r] for r in ("build", "review", "retro"))
    say(f"AFK plan for {plan.repo}")
    say("")
    say(f"Handoffs, in order ({len(plan.work)} of at most {cfg.handoffs}):")
    for n, doc in enumerate(plan.work, 1):
        branch, tree = names(plan.repo, doc.id)
        agents = plan.estimate.get(doc.id)
        say(f"  {n}. {one(doc.id)} — {one(doc.title) or 'no title'}")
        say(f"     branch {branch}, worktree {tree}")
        say(f"     plan {doc.plan or 'none; the build session writes one first'}")
        say(
            "     sub-agents "
            + (
                f"about {agents}"
                if agents
                else f"unknown; ceiling {cfg.agents_per_session}"
            )
        )
        if doc.id in plan.blocked:
            say(f"     BLOCKED, no session: {one(plan.blocked[doc.id])}")
        if doc.id in plan.waits:
            say(f"     starts only when {one(plan.waits[doc.id])} passes")
        if not board.verify_boxes(doc):
            say(
                '     WARNING: ## Verify holds no box as "- NAME — HOW", '
                "so no evidence is checked"
            )
    if not plan.work:
        # `select` refuses nothing and returns nothing only for a bundle that is finished or empty
        why = "" if plan.refused else ": every handoff that you named is done"
        say("  none" if plan.slots and not plan.refused else f"  none{why}")
    if plan.refused:
        say("Refused:")
        for id_, why in plan.refused:
            say(f"  {one(id_)} — {one(why)}")
    say("")
    if plan.retro:
        items, open_ = plan.evidence or ("unknown", "unknown")
        say(
            f"Retro: yes, when the queue is empty. {items} evidence items, {open_} open "
            f"predictions, repository name {one(plan.repo.name)}"
        )
        say(
            f"     It may pick up to {plan.slots} fixes. Your yes also covers building them. "
            "The merge stays with you"
        )
    each = 2 + 2 * cfg.fix_rounds
    most = len(plan.work) * each + (1 + plan.slots * each if plan.retro else 0)
    say(
        f"Sessions: at most {most}. Each handoff gets a build and a review, and "
        f"{cfg.fix_rounds} fix round(s) of a fix and a review"
    )
    say(
        f"Models: build and fix {build.name}, effort {build.effort}; "
        f"review {judge.name}, effort {judge.effort}"
        + (f"; retro {learn.name}, effort {learn.effort}" if plan.retro else "")
    )
    if cfg.review_plugins_off:
        where = "a review and in the retro" if plan.retro else "a review"
        say(f"Plugins off in {where}: {', '.join(cfg.review_plugins_off)}")
    say(
        f"Run branch: {run_branch(cfg, 'RUN')}, from {(plan.start or 'unknown')[:12]}. "
        "Only the runner merges, and only work that passes"
    )
    say(f"setup:  {one(cfg.setup) if cfg.setup else 'none'}")
    say(f"verify: {one(cfg.verify) if cfg.verify else 'NOT SET'}")
    say("These commands run on this machine, in each worktree, with the git guard on.")
    known = plan.verify_minutes
    say(
        f"verify runs at most {1 + cfg.fix_rounds} times for each handoff, median time "
        + ("unknown" if known is None else f"{known:.0f} minutes")
    )
    say(
        f"Ceilings: ${cfg.usd_per_session:g} and {cfg.minutes_per_session} minutes for a session, "
        f"{cfg.agents_per_session} sub-agents, {cfg.hours:g} hours for the run"
    )
    cap = "none" if cfg.usd_per_run is None else f"${cfg.usd_per_run:g}"
    say(f"          run cap {cap}, hard stop at {cfg.hard_stop} %")
    say(
        f"Limits: session stop at {cfg.session_stop} % ({cfg.session_on_reach}), week stop at "
        f"{cfg.weekly_stop} %, at most {cfg.weekly_max_run} points of week for this run"
    )
    if plan.patterns:
        say(f"Protected branches: {', '.join(one(p) for p in plan.patterns)}")
        if plan.default_branch is None:
            say(
                "The default branch of the remote is unknown. It is protected only when a "
                "pattern in the list matches it. "
                "Run `git remote set-head origin --auto` to record it."
            )
    if plan.reading is None:
        say("Use now: unknown")
    elif plan.reading.rows is None:
        say("Use now: no plan limits on this account")
    else:
        used = (build.name, judge.name, *([learn.name] if plan.retro else []))
        for name in dict.fromkeys(used):
            say(
                f"Use now: session {_percent(usage.session(plan.reading, name))}, "
                f"week {_percent(usage.week(plan.reading, name))} ({name})"
            )
    for role, m in plan.medians.items():
        say(
            f"Past {role} sessions (median of the last 10): "
            + (
                f"session {_num(m, 'session', '{:g} points')}, "
                f"week {_num(m, 'weekly', '{:g} points')}, "
                f"${_num(m, 'usd', '{:.2f}')}, {_num(m, 'minutes', '{:.0f} minutes')}"
                if m
                else "session unknown, week unknown, cost unknown, time unknown"
            )
        )
    say(f"Claude Code {plan.version}")
    say(LID)
    if plan.problems:
        say("")
        say("The preflight REFUSES this run:")
        for why in plan.problems:
            say(f"  - {one(why)}")


def _num(medians: dict[str, float], key: str, fmt: str) -> str:
    return fmt.format(medians[key]) if key in medians else "unknown"
