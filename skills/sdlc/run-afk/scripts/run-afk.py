#!/usr/bin/env python3
"""run-afk — build approved handoffs while the owner is away, one fresh claude session each.

    run-afk.py [--repo PATH] plan [ID...] [--retro] [--handoffs N]   show the plan, start nothing
    run-afk.py [--repo PATH] run [ID...] [--retro] [--handoffs N]    plan, ask for `yes`, then run
    run-afk.py [--repo PATH] usage        show the plan limits now
    run-afk.py [--repo PATH] stop         end the run of this repository after the current session
    run-afk.py [--repo PATH] report RUN   write the report of a run again from its ledger

--retro ends the run with a retro, and builds the fixes that it picks. A run needs an ID or --retro.
--handoffs N lowers `limits.handoffs` for this command. It never raises it.
--repo PATH comes before the command. Its default is the repository of the current folder. Exit
codes: 0 the run finished, 1 it stopped early, 2 a usage error or a refused preflight.

The runner works from the main checkout and is the only writer to the board (`board.py`). For each
handoff it decides, exports, makes a worktree, runs `setup`, starts a build session, runs `verify`
itself, and starts a cold review session. A red `verify` or a `fix` verdict gets a fix round. Then it
gives the word, imports the result, writes the state, merges a PASS into the run branch and hands
the handoff back. The report is written in a `finally`, so a stop, an interrupt or a crash still
gets one. It merges into no other branch (`chain.py`).

A run touches `~/.agents/afk/`: `locks/` (one folder for each repository), `runs/RUN/` (mode 700:
the ledger, the report, and a folder with the log and the settings of each session). The runner
never pushes the target repository and never deletes a worktree or a branch.
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import shutil
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import afkconfig  # noqa: E402
import board  # noqa: E402
import report  # noqa: E402
import usage  # noqa: E402
from common import Env, GitFailed, Refused, afk_home, say  # noqa: E402
from lock import Lock  # noqa: E402
from plan import Plan, make_plan, print_plan  # noqa: E402
from procs import git, private_file  # noqa: E402
from run import Run  # noqa: E402

# --- the commands -------------------------------------------------------------------------------


def find_repo(args) -> Path:
    start = Path(args.repo or os.getcwd())
    try:
        top = git(start, "rev-parse", "--show-toplevel").strip()
    except GitFailed:
        raise Refused(f"{start} is not inside a git repository")
    return Path(os.path.realpath(top))


def prepare(args, env: Env) -> tuple[Plan, Lock]:
    if not args.ids and not args.retro:
        raise Refused("name a handoff, or use --retro")
    repo = find_repo(args)
    try:
        cfg = afkconfig.load(repo, Path.home())
    except afkconfig.ConfigError as err:
        raise Refused(str(err))
    if args.handoffs is not None:
        if not 1 <= args.handoffs <= cfg.handoffs:
            raise Refused(
                f"--handoffs must be from 1 to limits.handoffs, which is {cfg.handoffs}"
            )
        cfg = dataclasses.replace(cfg, handoffs=args.handoffs)
    lock = Lock(afk_home() / "locks", repo)
    return make_plan(repo, cfg, env, list(args.ids), lock, args.retro), lock


def cmd_plan(args, env: Env) -> int:
    plan, _ = prepare(args, env)
    print_plan(plan, env)
    return 2 if plan.problems or not (plan.work or plan.retro) else 0


def new_run(env: Env) -> tuple[str, Path]:
    runs = afk_home() / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    for folder in (afk_home(), runs):
        os.chmod(folder, 0o700)
    stamp, n = time.strftime("%Y%m%d-%H%M%S", time.localtime(env.clock())), 1
    while True:
        run = stamp if n == 1 else f"{stamp}-{n}"
        try:
            os.mkdir(runs / run, 0o700)
            return run, runs / run
        except FileExistsError:
            n += 1


def cmd_run(args, env: Env) -> int:
    ask = env.ask
    if ask is None and not sys.stdin.isatty():
        print("run-afk needs a person at a terminal", file=sys.stderr)
        return 2
    plan, lock = prepare(args, env)
    print_plan(plan, env)
    if plan.problems:
        return 2
    if not plan.work and plan.retro is None:
        raise Refused("no handoff is ready to build")
    try:
        answer = (ask or input)("\nType yes to start this run: ")
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer.strip() != "yes":
        raise Refused("not started: the answer was not yes")
    run_id, run_dir = new_run(env)
    lock.acquire(run_id)
    try:
        return Run(plan, env, run_id, run_dir, lock).execute()
    except board.BoardError as err:
        raise Refused(str(err))
    finally:
        lock.release()


def cmd_usage(args, env: Env) -> int:
    claude = shutil.which("claude")
    if claude is None:
        raise Refused("claude is not on PATH")
    try:
        reading = usage.read(claude)
    except usage.UsageError as err:
        raise Refused(f"the usage cannot be read: {err}")
    if reading.rows is None:
        say("No plan limits on this account (an API key).")
        return 0
    for row in reading.rows:
        scope = f" ({report.line(row.model)})" if row.model else ""
        reset = row.resets_at.isoformat() if row.resets_at else "no reset time"
        say(f"{report.line(row.kind)}{scope}: {row.percent:g} %, resets {reset}")
    return 0


def cmd_stop(args, env: Env) -> int:
    repo = find_repo(args)
    lock = Lock(afk_home() / "locks", repo)
    held = lock.holder()
    if not held or not isinstance(held.get("run"), str):
        say(f"No run holds the lock for {repo}, so there is nothing to stop.")
        return 0
    lock.request_stop(held["run"])
    say(f"Stop requested for run {held['run']}: it ends after the current session.")
    return 0


def cmd_report(args, env: Env) -> int:
    run_dir = afk_home() / "runs" / args.run
    ledger = report.Ledger(run_dir / "ledger.jsonl")
    events = ledger.events()
    if not events:
        raise Refused(f"no ledger for run {args.run} under {run_dir.parent}")
    body = report.render(events)
    path = run_dir / "report.md"
    with private_file(path) as fh:
        fh.write(body.encode("utf-8"))
    say(body)
    if any(e.get("kind") == "report" for e in events):
        return 0
    start = next((e for e in events if e.get("kind") == "start"), {})
    where = args.repo or start.get("repo_path")
    if not where:
        raise Refused("this run has no filed report: pass --repo PATH to file it")
    try:
        args.repo = where
        doc = board.Board(find_repo(args), args.run).file_report(
            args.run, f"AFK run {args.run}", body
        )
    except (board.BoardError, GitFailed) as err:
        print(
            f"run-afk: the report could not be filed ({err}); it is in {path}",
            file=sys.stderr,
        )
        return 1
    ledger.add({"kind": "report", "doc": doc})
    say(f"run-afk: the report is the board doc {doc}")
    return 0


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="run-afk.py", description=__doc__.split("\n")[0])
    top.add_argument("--repo", help="the repository (default: the folder you are in)")
    sub = top.add_subparsers(dest="command", required=True)
    for name, text in (
        ("plan", "show the plan, start nothing"),
        ("run", "plan, ask, run"),
    ):
        p = sub.add_parser(name, help=text)
        p.add_argument("ids", nargs="*", metavar="ID", help="a handoff or a bundle")
        p.add_argument(
            "--retro",
            action="store_true",
            help="end the run with a retro, and build what it picks",
        )
        p.add_argument(
            "--handoffs",
            type=int,
            metavar="N",
            help="build at most N handoffs, not more than limits.handoffs",
        )
    sub.add_parser("usage", help="show the plan limits now")
    sub.add_parser("stop", help="end the run after the current session")
    p = sub.add_parser("report", help="write the report of a run again")
    p.add_argument("run", metavar="RUN")
    return top


COMMANDS = {
    "plan": cmd_plan,
    "run": cmd_run,
    "usage": cmd_usage,
    "stop": cmd_stop,
    "report": cmd_report,
}


def main(argv: list[str] | None = None, env: Env | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        return COMMANDS[args.command](args, env or Env())
    except Refused as why:
        print(f"run-afk: {why}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
