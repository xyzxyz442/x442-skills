#!/usr/bin/env python3
"""Merge the handoff hooks into a tool's settings JSON, without clobbering other keys.

Idempotent: every handoff hook command contains ``handoff/scripts/hooks.sh`` (or, on a board
wired before the layout restructure, ``handoff/hooks.sh``). On each run every handoff-managed
group — matching either spelling — is refreshed in the slot it already holds, and any we no
longer wire is removed, so a re-run, a change of primary tool, or a migration from the flat
layout converges instead of duplicating. Holding the slot rather than re-appending is what keeps
us from fighting setup-graph-hooks over the order of a shared .gemini/settings.json.

The board path is an ARGUMENT, not an environment variable. It used to arrive as
``HANDOFF_HDPATH``, which put an installer-internal value in the public ``HANDOFF_`` namespace
and read like a board override that operators could set -- it never was one. ``--board`` says
what it is. The env name is still honoured for one deprecation window so an older
setup-handoff.sh driving a newer merge-hooks.py keeps working; it warns once when it answers.

Env (set by setup-handoff.sh):
  HANDOFF_TOOL     claude | gemini | copilot | antigravity
  HANDOFF_PRIMARY  "1" for the hard-enforcement primary, else "0"
  HANDOFF_HDPATH   DEPRECATED spelling of --board. Removal tracked in the deprecation registry.

Usage:
  merge-hooks.py <settings.json> [--board PATH]   # wire hooks for HANDOFF_TOOL
  merge-hooks.py <settings.json> --add-dir        # add the handoff dir to additionalDirectories (claude)
  merge-hooks.py <settings.json> --check          # 0 current, 2 drifted, 3 not wired; writes nothing
  merge-hooks.py --selftest                       # unit-check the managed-group predicate; writes nothing

No eval, no network — reads/writes one JSON file. Claude's schema is wired precisely;
Gemini/Copilot use their documented event names on a best-effort basis (the AGENTS.md
routing block is the behavioral guarantee for non-primary tools).
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path

# Recognizing OUR hook group must be board-name-agnostic (a shared cross-repo board can be named
# handoff-auth, handoff-legacy, or a custom --handoff-dir) yet specific enough that replace_managed
# never deletes an UNRELATED group. So a current command is ours iff it invokes `/scripts/hooks.sh`
# AND carries handoff's own `--kind ` flag — both are present whether the path is quoted (claude:
# `…/scripts/hooks.sh" --kind`) or bare (gemini/copilot: `…/scripts/hooks.sh --kind`). Requiring BOTH
# is the guard: another tool merely living under some `scripts/hooks.sh` (without our `--kind …
# --tool …` protocol) is not touched. Neither the old name-specific "handoff/scripts/hooks.sh" (misses
# a differently-named board) nor a bare "/scripts/hooks.sh" (too broad) is safe alone.
CURRENT_PATH = "/scripts/hooks.sh"
KIND_FLAG = "--kind "
# Pre-restructure flat boards baked "<board>/hooks.sh" (no scripts/) and were always named "handoff".
LEGACY_MARKERS = ("handoff/hooks.sh",)


def is_managed(command: str) -> bool:
    """True iff `command` is one of OUR handoff hook invocations (any board name), never another tool's."""
    if CURRENT_PATH in command and KIND_FLAG in command:
        return True
    return any(m in command for m in LEGACY_MARKERS)


def load(path: Path) -> dict:
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            raise SystemExit(
                f"merge-hooks: {path} is not valid JSON; refusing to overwrite"
            )
        if not isinstance(data, dict):
            raise SystemExit(
                f"merge-hooks: {path} is not a JSON object; refusing to overwrite"
            )
        return data
    return {}


def dump(path: Path, data: dict) -> None:
    """Write only when the DATA changed, comparing parsed JSON rather than bytes.

    The installer re-runs on every repair, and it used to rewrite each tool config
    unconditionally. In a repo that formats JSON (prettier collapses short arrays; we emit them
    expanded) that meant every single run dirtied the working tree with a diff carrying no
    semantic change -- which buries a real wiring change in noise and makes "re-run the installer"
    an unpleasant remedy. Comparing the parsed data instead of the text keeps the repo's own
    formatting and makes the install genuinely idempotent rather than idempotent-by-coincidence.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if json.loads(path.read_text(encoding="utf-8")) == data:
            return
    except (OSError, ValueError):
        pass  # missing, unreadable, or not JSON -- fall through and write
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


# The repo root for a Claude-format command. Claude Code sets CLAUDE_PROJECT_DIR; VS Code chat and
# Copilot CLI read .claude/settings.json as well and do not (ADR 0024), so fall back to the git root,
# then $PWD. Byte-identical to the resolver setup-graph-hooks' render.py uses.
CLAUDE_ROOT = 'R="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null || echo "$PWD")}"; '


# Where a developer may clone a shared board when they do not want it in the default place (ADR 0044).
IN_REPO_BOARD = ".agents/handoff"


def is_shared(hdpath: str) -> bool:
    """A single-repo board must sit inside its repo, so only a shared one is wired from outside."""
    return hdpath.startswith(("../", "/"))


def command(hdpath: str, tool: str, kind: str) -> str:
    # Identity is NOT baked in here any more. It used to ride as a HANDOFF_REPO=... prefix, which
    # made normal operating configuration invisible to anyone reading the board and stale the
    # moment a repo was renamed. It now lives in the consuming repo's .agents/handoff.json
    # and hooks.sh discovers it. What the command still carries is an ANCHOR -- where the repo is,
    # never what it is configured to do -- so resolution stays deterministic instead of depending
    # on the tool's working directory.
    # The `[ -f … ] ||` guard is for a teammate who has not cloned the shared board: without it
    # every hook dies with "No such file" on every edit. The path stays right before --kind in the
    # bash call, because verify-setup-handoff.sh's HOOK_CMD_RE matches on exactly that.
    # A shared board may also be cloned inside the repo (ADR 0044), so that one fixed path is tried
    # second. The wired path stays first on the line: verify-setup-handoff.sh reads the board from it.
    if tool == "claude":
        hooks = f'"$R/{hdpath}/scripts/hooks.sh"'
        in_repo = f'"$R/{IN_REPO_BOARD}/scripts/hooks.sh"'
        root, tail = CLAUDE_ROOT, f'--kind {kind} --tool claude --project-dir "$R"'
    else:
        hooks = f"{hdpath}/scripts/hooks.sh"
        in_repo = f"{IN_REPO_BOARD}/scripts/hooks.sh"
        root, tail = "", f"--kind {kind} --tool {tool}"
        if tool == "antigravity":
            # agy runs a hook with cwd <repo>/.agents (the folder holding hooks.json).
            root = "cd .. || exit 0; "
    missing = missing_board(hdpath, tool, kind)
    if is_shared(hdpath):
        # A linked worktree can sit anywhere (Claude Code nests it in .claude/worktrees/), so both
        # paths can name nothing there. Try them once more from the main checkout, at the same
        # subfolder. Only a common dir named .git has a checkout beside it: a submodule's does not.
        git = 'git -C "$R"' if tool == "claude" else "git"
        main = (
            f'M="$({git} rev-parse --path-format=absolute --git-common-dir 2>/dev/null)"; '
            f'case "$M" in */.git) M="${{M%.git}}$({git} rev-parse --show-prefix)"; '
            f'for B in "$M{hdpath}" "$M{IN_REPO_BOARD}"; do [ -f "$B/scripts/hooks.sh" ] && '
            f'exec bash "$B/scripts/hooks.sh" {tail}; done;; esac'
        )
        missing = (
            f"{{ [ -f {in_repo} ] && exec bash {in_repo} {tail}; {main}; {missing}; }}"
        )
    return f"{root}[ -f {hooks} ] || {missing}; bash {hooks} {tail}"


def missing_board(hdpath: str, tool: str, kind: str) -> str:
    """What a hook does when the board is not there: nothing, except one banner at session start.

    The banner says to CLONE, never to set up: an agent that runs setup-handoff or makes the folder
    by hand creates a board with no remote, whose leases nobody else sees. A hook cannot prompt, so
    for a shared board the banner tells the agent to ask the person where to clone it (ADR 0044).
    The text sits inside a single-quoted shell string: it must not contain an apostrophe.
    """
    if kind != "sessionstart":
        return "exit 0"
    text = (
        f"Handoff board not found at {hdpath}. The handoff protocol in AGENTS.md (list, claim, "
        "release) does not work in this session, and edits are not lease-checked. To fix it, "
        f"clone the team board repository into {hdpath}. Do not run setup-handoff and do not "
        "create the folder by hand: a new local board has no remote, so nobody else sees its leases."
    )
    if is_shared(hdpath):
        text = (
            f"Handoff board not found at {hdpath} or {IN_REPO_BOARD}. The handoff protocol in "
            "AGENTS.md (list, claim, release) does not work in this session, and edits are not "
            "lease-checked. Edits are not blocked. Before other work, ask the user where to clone "
            "the team board. Use your question tool (AskUserQuestion, ask_user) if you have one, "
            f"and offer these choices: (1) {hdpath}, the default, shared by the repos beside this "
            f"one; (2) {IN_REPO_BOARD}, inside this repo and ignored by it; (3) not now, continue "
            "without the board. Do not clone before the user answers. If nobody can answer, take "
            "choice 3. The clone URL is boardRemote in .agents/handoff.json; if it is absent, ask "
            f"the user for it. For choice 1, clone into {hdpath}. For choice 2, do these steps in "
            f"order: run git check-ignore on {IN_REPO_BOARD}/ and on .agents/handoff.local.json, "
            "and add each one that is not ignored to .gitignore; clone into "
            f"{IN_REPO_BOARD}; set board to {IN_REPO_BOARD} in .agents/handoff.local.json and "
            f"keep its other keys. Then use {IN_REPO_BOARD}/handoff wherever AGENTS.md says "
            f"{hdpath}/handoff. Do not run setup-handoff and do not create the folder by hand: a "
            "new local board has no remote, so nobody else sees its leases."
        )
    event = "sessionStart" if tool == "copilot" else "SessionStart"
    if tool == "antigravity":
        banner = json.dumps(
            {"injectSteps": [{"systemMessage": {"systemMessage": text}}]}
        )
    else:
        out = {
            "hookSpecificOutput": {"hookEventName": event, "additionalContext": text}
        }
        if tool == "copilot":  # the hooks reference documents the top-level field only
            out = {"additionalContext": text, **out}
        banner = json.dumps(out)
    return f"{{ printf '%s\\n' '{banner}'; exit 0; }}"


LEGACY_PREFIX = re.compile(r'^((?:HANDOFF_[A-Z_]+=(?:"[^"]*"|\'[^\']*\'|\S*)\s+)+)')


def parse_legacy_prefix(cmd: str) -> dict:
    """Pull the HANDOFF_*= assignments off the front of a managed hook command."""
    m = LEGACY_PREFIX.match(cmd)
    if not m:
        return {}
    out = {}
    for tok in shlex.split(m.group(1)):
        if "=" in tok:
            key, _, val = tok.partition("=")
            out[key] = val
    return out


def migrate_prefix(commands: list) -> tuple:
    """Return (repo_config, refusals). Refuses any command whose identity would change.

    A repo silently switching sections would file handoffs where nobody reads them, so a prefix
    that cannot be proven equivalent is LEFT IN PLACE rather than dropped.
    """
    found, refusals = {}, []
    for cmd in commands:
        env = parse_legacy_prefix(cmd)
        if not env:
            continue
        for key in ("HANDOFF_REPO", "HANDOFF_GROUP", "HANDOFF_HDPATH"):
            if key in env and found.setdefault(key, env[key]) != env[key]:
                refusals.append(
                    "%s differs across wired tools (%r vs %r) — leaving prefixes in place"
                    % (key, found[key], env[key])
                )
    if refusals:
        return {}, refusals
    cfg = {}
    if "HANDOFF_REPO" in found:
        cfg["repo"] = found["HANDOFF_REPO"]
    if found.get("HANDOFF_GROUP"):
        cfg["group"] = found["HANDOFF_GROUP"]
    if found.get("HANDOFF_HDPATH"):
        cfg["board"] = found["HANDOFF_HDPATH"]
    return cfg, []


def write_repo_config(repo_root: str, cfg: dict) -> None:
    """Write the consuming repo's own identity into .agents/handoff.json.

    One filename at every layer: this is the repo layer of the same cascade the board and the
    workspace manifest sit in. The predecessor, .agents/handoff.config.json, is still READ (see
    config.sh) and is carried forward here before being renamed aside, so an existing repo keeps
    its identity across the rename instead of silently filing unscoped.
    """
    path = os.path.join(repo_root, ".agents", "handoff.json")
    legacy = os.path.join(repo_root, ".agents", "handoff.config.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    existing = {}
    for src in (legacy, path):
        if os.path.isfile(src):
            try:
                with open(src) as fh:
                    loaded = json.load(fh)
                if isinstance(loaded, dict):
                    existing.update(loaded)
            except (ValueError, OSError):
                pass  # a hand-broken file must not stop the install; the writer below re-states it
    existing.update(cfg)
    with open(path, "w") as fh:
        json.dump(existing, fh, indent=2, sort_keys=True)
        fh.write("\n")
    # Renamed, never deleted — its contents are already merged above, and a `.superseded` suffix
    # is obvious and reversible where a delete is neither.
    if os.path.isfile(legacy):
        try:
            os.replace(legacy, legacy + ".superseded")
            print(
                "  repo config moved to .agents/handoff.json "
                "(.agents/handoff.config.json.superseded is safe to delete)"
            )
        except OSError:
            pass


def env_repo_config() -> dict:
    """Build repo identity from setup-handoff.sh's live invocation env.

    migrate_prefix only recovers identity that already exists as a legacy prefix somewhere in
    the file -- a FRESH cross-repo install has no such prefix to recover, so without this it
    would end up with no identity anywhere (exactly the unscoped-filing failure the refusal
    guard exists to prevent). setup-handoff.sh always exports HANDOFF_REPO for a cross-repo
    install (empty for single-repo, which is why this intentionally contributes nothing there),
    plus HANDOFF_GROUP alongside it; the board path arrives as --board (see board_arg).
    """
    repo = os.environ.get("HANDOFF_REPO", "")
    if not repo:
        return {}
    cfg = {"repo": repo}
    grp = os.environ.get("HANDOFF_GROUP", "")
    if grp:
        cfg["group"] = grp
    board = os.environ.get("_HANDOFF_BOARD_ARG", "") or os.environ.get(
        "HANDOFF_HDPATH", ""
    )
    if board:
        cfg["board"] = board
    # Where a teammate clones the board from (ADR 0044). Empty means unknown: keep what is recorded.
    remote = os.environ.get("_HANDOFF_BOARD_REMOTE", "")
    if remote:
        cfg["boardRemote"] = remote
    return cfg


def collect_managed_commands(data: dict, tool: str = "") -> list:
    """Every command string from a handoff-managed hook group, across all wired events.

    Antigravity keeps ours under the named entry "handoff", where a flat event holds bare
    handlers rather than groups; every other tool keeps them under "hooks".
    """
    hooks = data.get(ANTIGRAVITY_ENTRY if tool == "antigravity" else "hooks")
    out = []
    if not isinstance(hooks, dict):
        return out
    for groups in hooks.values():
        if not isinstance(groups, list):
            continue
        for g in groups:
            if not isinstance(g, dict):
                continue
            for h in g.get("hooks", [g] if "command" in g else []) or []:
                cmd = h.get("command", "") if isinstance(h, dict) else ""
                if isinstance(cmd, str) and is_managed(cmd):
                    out.append(cmd)
    return out


def hook_is_managed(h) -> bool:
    return isinstance(h, dict) and is_managed(h.get("command", ""))


def group_is_managed(g) -> bool:
    hooks = g.get("hooks", []) if isinstance(g, dict) else []
    return any(hook_is_managed(h) for h in hooks)


def refresh_group(group: dict, ours) -> list:
    """What takes the slot of `group`, which holds a hook of ours: our new group, or None for none.

    A person can add a hook to a group of ours. That hook is theirs, so it stays, under the matcher
    they put it under: beside ours while the matcher is the same, in a group of its own when not.
    """
    old = group.get("hooks") or []
    theirs = [h for h in old if not hook_is_managed(h)]
    if not theirs:
        return [ours] if ours else []
    if not ours or ours.get("matcher") != group.get("matcher"):
        return ([ours] if ours else []) + [{**group, "hooks": theirs}]
    at = next(i for i, h in enumerate(old) if hook_is_managed(h))
    return [{**group, "hooks": theirs[:at] + ours["hooks"] + theirs[at:]}]


def replace_managed(groups: list, ours: list) -> list:
    """Swap our current groups into the slots our old ones occupy; leave every other group put.

    Stripping and re-appending is what this used to do, and it is fine while we are the only
    writer. We are not: setup-graph-hooks wires the same .gemini/settings.json, and its merge
    appends too, so each install walked its own groups past the other's and dirtied the file
    with a diff that changed nothing. Holding the slot makes an install a fixed point no matter
    who else has written since. See hook-config-merge-clobber-handoff.
    """
    out, queue = [], list(ours)
    for g in groups or []:
        if not group_is_managed(g):
            out.append(g)
        else:
            out.extend(refresh_group(g, queue.pop(0) if queue else None))
    out.extend(
        queue
    )  # more groups than last time (a switch to primary) -> the rest go at the end
    return out


# Which events each tool wires, and whether a matcher/deny applies.
# (event_name, kind, matcher_or_None). Primary adds the PreToolUse deny + Stop nag.
# The soft list also carries pretool-shell, the approve advice (ADR 0031): it only ever asks, so
# every wired claude and copilot config gets it. Gemini documents no "ask" decision (its code has
# an undocumented one), so it gets none.
EDIT_MATCHER = "Edit|Write|MultiEdit"
# Copilot tests a camelCase event's matcher against the whole runtime tool name, case-sensitively,
# so the Claude names never fire there. Its file tools are edit and create, apply_patch for the models
# that patch, and str_replace_editor (the runtime names the hooks reference maps to Edit and Write).
COPILOT_EDIT_MATCHER = "edit|create|apply_patch|str_replace_editor"
# Gemini tests a matcher as an unanchored, case-sensitive regex against its own tool names, and its
# file tools are write_file and replace, so the Claude names never fire there either.
GEMINI_EDIT_MATCHER = "write_file|replace"
# Antigravity tests a matcher as a regex on the tool name. Its CLI edits with write_file and
# edit_file; its IDE agent with write_to_file, replace_file_content and multi_replace_file_content
# (agy 1.4.7, probe 2026-12-08). The binary also carries create_file; an extra name only
# over-matches, and a missed one leaves the gate open. It has an "ask" decision, so it gets the
# approve advice.
ANTIGRAVITY_EDIT_MATCHER = (
    "write_file|edit_file|create_file|write_to_file|replace_file_content"
    "|multi_replace_file_content"
)

SCHEMAS = {
    "claude": {
        "soft": [
            ("SessionStart", "sessionstart", None),
            ("PostToolUse", "posttool-edit", EDIT_MATCHER),
            ("PreToolUse", "pretool-shell", "Bash"),
        ],
        "hard": [("PreToolUse", "pretool-edit", EDIT_MATCHER), ("Stop", "stop", None)],
    },
    # Gemini CLI: BeforeTool / AfterTool / SessionStart / AfterAgent (documented names).
    "gemini": {
        "soft": [
            ("SessionStart", "sessionstart", None),
            ("AfterTool", "posttool-edit", GEMINI_EDIT_MATCHER),
        ],
        "hard": [
            ("BeforeTool", "pretool-edit", GEMINI_EDIT_MATCHER),
            ("AfterAgent", "stop", None),
        ],
    },
    # GitHub Copilot: sessionStart / preToolUse / postToolUse / agentStop.
    "copilot": {
        "soft": [
            ("sessionStart", "sessionstart", None),
            ("postToolUse", "posttool-edit", COPILOT_EDIT_MATCHER),
            ("preToolUse", "pretool-shell", "bash"),
        ],
        "hard": [
            ("preToolUse", "pretool-edit", COPILOT_EDIT_MATCHER),
            ("agentStop", "stop", None),
        ],
    },
    # Antigravity: named entry "handoff" in .agents/hooks.json; SessionStart and Stop are flat.
    "antigravity": {
        "soft": [
            ("SessionStart", "sessionstart", None),
            ("PostToolUse", "posttool-edit", ANTIGRAVITY_EDIT_MATCHER),
            ("PreToolUse", "pretool-shell", "run_command"),
        ],
        "hard": [
            ("PreToolUse", "pretool-edit", ANTIGRAVITY_EDIT_MATCHER),
            ("Stop", "stop", None),
        ],
    },
}

# Antigravity's file holds NAMED hooks, and this one is ours. Its flat events take bare handlers.
ANTIGRAVITY_ENTRY = "handoff"
ANTIGRAVITY_FLAT = ("SessionStart", "Stop")


def group(hdpath: str, tool: str, kind: str, matcher: str | None) -> dict:
    g: dict = {"hooks": [{"type": "command", "command": command(hdpath, tool, kind)}]}
    if matcher:
        g["matcher"] = matcher
    return g


def events_for(tool: str, primary: bool) -> list:
    """The (event, kind, matcher) triples this tool gets — soft always, hard only for the primary."""
    schema = SCHEMAS.get(tool)
    if not schema:
        raise SystemExit(f"merge-hooks: unknown tool {tool}")
    events = list(schema["soft"])
    if primary:
        events += schema["hard"]
    return events


def check(path: Path, hdpath: str, tool: str, primary: bool) -> int:
    """Compare the hook commands actually wired against the ones this skill would write now.

    A config is rewritten on every install, so it only goes stale when nobody re-runs the
    installer -- and nothing noticed, because the payload stamp covers the payload FILES, not
    the wiring written around them. That is how this repo ended up running hook commands with no
    `--project-dir` while the stamp read current. Same failure as the AGENTS.md routing block,
    same fix: compare content, not presence.

      0 current   2 drifted   3 not wired
    """
    actual = sorted(collect_managed_commands(load(path), tool))
    if not actual:
        return 3
    wanted = sorted(
        command(hdpath, tool, kind) for _ev, kind, _m in events_for(tool, primary)
    )
    return 0 if actual == wanted else 2


def wire_antigravity(path: Path, hdpath: str, primary: bool) -> None:
    """Write the named "handoff" entry whole; every other top-level key is carried as data."""
    data = load(path)
    entry: dict = {}
    for ev, kind, matcher in events_for("antigravity", primary):
        if ev in ANTIGRAVITY_FLAT:
            item = {"type": "command", "command": command(hdpath, "antigravity", kind)}
        else:
            item = group(hdpath, "antigravity", kind, matcher)
        entry.setdefault(ev, []).append(item)
    # agy skips a named hook whose enabled is false. That switch is the user's, so a re-run keeps it.
    old = data.get(ANTIGRAVITY_ENTRY)
    if isinstance(old, dict) and "enabled" in old:
        entry["enabled"] = old["enabled"]
    data[ANTIGRAVITY_ENTRY] = entry
    dump(path, data)


def wire(path: Path, hdpath: str, tool: str, primary: bool) -> None:
    if tool == "antigravity":
        wire_antigravity(path, hdpath, primary)
        return
    data = load(path)
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        hooks = {}
    wanted: dict = {}
    for ev, kind, matcher in events_for(tool, primary):
        wanted.setdefault(ev, []).append(group(hdpath, tool, kind, matcher))
    # Every event the file already has: our groups are refreshed IN PLACE and everyone else's are
    # left exactly where they are. An event we no longer wire (dropping to advisory, or handing
    # over primary) keeps `wanted` empty for it, so our old deny/stop entries are simply removed.
    for ev in list(hooks.keys()):
        hooks[ev] = replace_managed(hooks[ev], wanted.get(ev, []))
        if not hooks[ev]:
            del hooks[ev]
    for ev, groups in wanted.items():
        if ev not in hooks:
            hooks[ev] = list(groups)
    data["hooks"] = hooks
    dump(path, data)


def add_dir(path: Path, hdpath: str) -> None:
    """Cross-repo: grant read/exec access to the shared handoff dir (Claude)."""
    data = load(path)
    dirs = data.get("permissions", {}).get("additionalDirectories")
    perms = data.setdefault("permissions", {})
    dirs = perms.setdefault("additionalDirectories", [])
    if hdpath not in dirs:
        dirs.append(hdpath)
    dump(path, data)


def _selftest() -> int:
    """python3 merge-hooks.py --selftest

    `replace_managed` decides what an installer is allowed to delete from a settings file the user
    and other skills also write. That predicate is a pure function over strings and it had no
    unit coverage; the sibling installer that answers the same question by replacing the whole
    "hooks" subtree destroys both — see hook-config-merge-clobber-handoff. These assertions pin
    the two halves that matter: ours is always recognized (whatever the board is named), and
    nobody else's ever is.
    """
    ours_claude = command("../.agents/handoff", "claude", "pretool-edit")
    ours_gemini = command(".agents/handoff", "gemini", "sessionstart")
    ours_named = command("../workspace/handoff-auth", "copilot", "stop")
    for cmd in (ours_claude, ours_gemini, ours_named):
        assert is_managed(cmd), f"must recognize our own hook: {cmd!r}"
    assert is_managed(
        "bash handoff/hooks.sh --tool claude"
    ), "legacy flat board must be recognized"

    # Nobody else's. A hook that merely lives under some scripts/hooks.sh, or merely says
    # "handoff", is NOT ours — deleting it would make this installer a source of data loss.
    for foreign in (
        'bash "$CLAUDE_PROJECT_DIR/.graph-hooks/hook.sh" --tool claude --kind pretool-shell',
        "bash tools/scripts/hooks.sh --stage pre-commit",
        "bash .agents/bin/consent-gate.sh --tool claude",
        "echo handoff",
        "",
    ):
        assert not is_managed(
            foreign
        ), f"must NOT claim another tool's hook: {foreign!r}"

    # replace_managed touches only the groups carrying our commands, and preserves order + identity
    # of everything else — including a user's own group sitting in the same event.
    # replace_managed with nothing of ours to put back is the delete path -- how dropping to
    # advisory, or handing over primary, removes our old deny/stop groups.
    mine = {
        "matcher": EDIT_MATCHER,
        "hooks": [{"type": "command", "command": ours_claude}],
    }
    theirs = {
        "matcher": "Bash",
        "hooks": [{"type": "command", "command": "bash .claude/mine.sh"}],
    }
    graph = {
        "hooks": [
            {
                "type": "command",
                "command": 'bash "$CLAUDE_PROJECT_DIR/.graph-hooks/hook.sh" --tool claude --kind endturn',
            }
        ]
    }
    assert replace_managed([theirs, mine, graph], []) == [
        theirs,
        graph,
    ], "drops ours, keeps theirs"
    assert replace_managed([theirs, graph], []) == [
        theirs,
        graph,
    ], "nothing of ours, nothing removed"
    assert replace_managed([mine], []) == [], "ours alone leaves an empty event"
    assert replace_managed([theirs, mine, graph], [mine]) == [
        theirs,
        mine,
        graph,
    ], "ours keeps its slot, and so does everyone else's"
    assert replace_managed([theirs], [mine]) == [
        theirs,
        mine,
    ], "a first install appends"
    assert (
        replace_managed([], []) == [] and replace_managed(None, []) == []
    ), "empty input is not an error"
    # Malformed entries are skipped, never crashed on: this runs against files humans hand-edit.
    assert replace_managed(["not-a-dict", {"no": "hooks"}], []) == [
        "not-a-dict",
        {"no": "hooks"},
    ]

    assert sorted(
        collect_managed_commands(
            {"hooks": {"PreToolUse": [mine, theirs], "SessionStart": [graph]}}
        )
    ) == [ours_claude]
    assert (
        collect_managed_commands({}) == []
        and collect_managed_commands({"hooks": []}) == []
    )

    # A re-run must be a fixed point: wiring on top of an already-wired event replaces our group
    # rather than appending a second copy. (wire() strips before it appends; assert the pieces.)
    for tool in SCHEMAS:
        soft = events_for(tool, False)
        both = events_for(tool, True)
        assert len(both) > len(
            soft
        ), f"{tool}: the primary must wire more than a bystander"
        assert (
            soft == both[: len(soft)]
        ), f"{tool}: primary must ADD to the soft set, not reshape it"
        for ev, kind, matcher in both:
            g = group(".agents/handoff", tool, kind, matcher)
            assert (
                replace_managed([g], []) == []
            ), f"{tool}/{kind}: we must recognize what we just wrote"
            assert ("matcher" in g) == bool(matcher), f"{tool}/{kind}: matcher presence"

    # A re-run must ALSO be a fixed point when another installer has written the same file since.
    # setup-graph-hooks wires .gemini/settings.json too. If each of us strips its own groups and
    # re-appends them, the two walk past each other forever and every install dirties the tree
    # with a diff that changes nothing -- see hook-config-merge-clobber-handoff.
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        cfg = Path(tmp) / "settings.json"
        wire(cfg, ".agents/handoff", "gemini", True)
        data = json.loads(cfg.read_text())
        # Appended AFTER ours -- the real ordering, since setup-graph-hooks installs second in
        # the documented chain and lands after us. Re-appending would jump us past the newcomer.
        data["hooks"]["SessionStart"].append(
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": 'bash "$R/.graph-hooks/hook.sh" --tool gemini --kind sessionstart',
                    }
                ]
            }
        )
        cfg.write_text(json.dumps(data, indent=2) + "\n")
        before = cfg.read_text()
        wire(cfg, ".agents/handoff", "gemini", True)
        assert (
            cfg.read_text() == before
        ), "a re-run must not reorder groups another installer placed around ours"

    assert parse_legacy_prefix(
        "HANDOFF_REPO=acme-api bash x/scripts/hooks.sh --kind stop"
    ) == {"HANDOFF_REPO": "acme-api"}
    assert parse_legacy_prefix("bash x/scripts/hooks.sh --kind stop") == {}

    # The claude command must not depend on CLAUDE_PROJECT_DIR: VS Code chat and Copilot CLI read
    # .claude/settings.json too and never set it (ADR 0024). Unset, the old form resolved to
    # "/.agents/..." and the edit gate silently stopped working. Run it the way they do -- from a
    # subdirectory, variable unset -- and it must still find the repo root.
    import subprocess
    import tempfile

    new_claude = command(".agents/handoff", "claude", "pretool-edit")
    assert "${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel" in new_claude
    assert is_managed(new_claude), "the fallback form must still be ours"
    old_claude = (
        'bash "$CLAUDE_PROJECT_DIR/.agents/handoff/scripts/hooks.sh" '
        '--kind pretool-edit --tool claude --project-dir "$CLAUDE_PROJECT_DIR"'
    )
    assert is_managed(old_claude), "the old form must stay ours so a re-run replaces it"
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp).resolve()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        hooks = repo / ".agents/handoff/scripts/hooks.sh"
        hooks.parent.mkdir(parents=True)
        hooks.write_text('echo "$@"\n', encoding="utf-8")
        (repo / "sub").mkdir()
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        r = subprocess.run(
            ["bash", "-c", new_claude],
            cwd=repo / "sub",
            env=env,
            capture_output=True,
            text=True,
        )
        assert r.returncode == 0, r.stderr
        assert f"--project-dir {repo}" in r.stdout, r.stdout

    # A teammate who has not cloned the shared board has no hooks.sh at all. Without a guard every
    # hook dies with exit 127 on every edit. With one, the edit and stop hooks do nothing, and
    # session start says once, as hook JSON, to clone the board -- never to run setup. The repo
    # sits one level below the temp dir so "../.agents/handoff" resolves to a folder that is empty.
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp).resolve() / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        (repo / ".agents").mkdir()
        for tool in ("claude", "gemini", "copilot", "antigravity"):
            for kind in ("sessionstart", "pretool-edit", "posttool-edit", "stop"):
                label = f"{tool}/{kind}"
                cmd = command("../.agents/handoff", tool, kind)
                assert re.search(
                    r'/scripts/hooks\.sh"? --kind ', cmd
                ), f"{label}: the path must stay right before --kind: {cmd}"
                # Antigravity runs a hook with cwd <repo>/.agents (the folder of hooks.json).
                r = subprocess.run(
                    ["sh" if tool == "antigravity" else "bash", "-c", cmd],
                    cwd=repo / ".agents" if tool == "antigravity" else repo,
                    env=env,
                    capture_output=True,
                    text=True,
                )
                assert r.returncode == 0, f"{label}: exit {r.returncode}: {r.stderr}"
                assert r.stderr == "", f"{label}: stderr must be empty: {r.stderr}"
                if kind != "sessionstart":
                    assert r.stdout == "", f"{label}: must print nothing: {r.stdout}"
                    continue
                if tool == "antigravity":
                    text = json.loads(r.stdout)["injectSteps"][0]["systemMessage"][
                        "systemMessage"
                    ]
                    for needle in ("../.agents/handoff", "clone", "setup-handoff"):
                        assert needle in text, f"{label}: banner lacks {needle}"
                    continue
                out = json.loads(r.stdout)["hookSpecificOutput"]
                event = "sessionStart" if tool == "copilot" else "SessionStart"
                assert out["hookEventName"] == event, f"{label}: {out['hookEventName']}"
                for needle in ("../.agents/handoff", "clone", "setup-handoff"):
                    assert (
                        needle in out["additionalContext"]
                    ), f"{label}: banner lacks {needle}"
                if tool == "copilot":
                    top = json.loads(r.stdout)["additionalContext"]
                    assert top == out["additionalContext"], f"{label}: top-level field"

        # ADR 0044: the banner offers both places, and a board cloned inside the repo answers every
        # hook with the payload and arguments the default one would get.
        text = missing_board("../.agents/handoff", "claude", "sessionstart")
        for needle in (
            "ask the user",
            "(1)",
            "(2)",
            "(3)",
            "boardRemote",
            "check-ignore",
        ):
            assert needle in text, f"banner lacks {needle}"
        for own in (".agents/handoff", ".claude/handoff"):
            assert "ask the user" not in missing_board(
                own, "claude", "sessionstart"
            ), f"{own}: a board that belongs in the repo has one place only"
            assert "&& exec" not in command(own, "claude", "stop"), own
        shared = repo.parent / ".agents/handoff/scripts/hooks.sh"
        for board, said in ((repo / IN_REPO_BOARD, "in-repo"), (None, "default")):
            hooks = board / "scripts/hooks.sh" if board else shared
            hooks.parent.mkdir(parents=True)
            hooks.write_text(f'echo "{said} $* $(cat)"; exit 7\n', encoding="utf-8")
            for tool in SCHEMAS:
                r = subprocess.run(
                    ["bash", "-c", command("../.agents/handoff", tool, "stop")],
                    cwd=repo / ".agents" if tool == "antigravity" else repo,
                    env=env,
                    input="PAYLOAD",
                    capture_output=True,
                    text=True,
                )
                assert r.returncode == 7, f"{tool}/{said}: exit {r.returncode}"
                assert r.stdout.startswith(
                    f"{said} --kind stop --tool {tool}"
                ), r.stdout
                assert r.stdout.count("PAYLOAD") == 1, f"{tool}: ran once: {r.stdout}"

    # A linked worktree can sit anywhere, so the wired path may name nothing from there. Every hook
    # then tries the same places from the main checkout: Claude Code puts its worktrees at
    # <repo>/.claude/worktrees/<topic>, and a missed board there means edits with no lease check.
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp).resolve() / "ws"
        repo, sub = ws / "repo", ws / "repo/engine"
        nested = repo / ".claude/worktrees/topic"
        sub.mkdir(parents=True)
        (sub / "f").write_text("x", encoding="utf-8")
        env = {
            k: v
            for k, v in os.environ.items()
            if k != "CLAUDE_PROJECT_DIR" and not k.startswith("GIT_")
        }

        def git(*args: str) -> None:
            ident = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
            subprocess.run(
                ["git", "-C", str(repo), *ident, *args],
                check=True,
                env=env,
                capture_output=True,
            )

        def run_hook(root: Path, tool: str, kind: str, hdpath: str):
            (root / ".agents").mkdir(exist_ok=True)
            return subprocess.run(
                [
                    "sh" if tool == "antigravity" else "bash",
                    "-c",
                    command(hdpath, tool, kind),
                ],
                cwd=root / ".agents" if tool == "antigravity" else root,
                env={**env, "CLAUDE_PROJECT_DIR": str(root)},
                input="PAYLOAD",
                capture_output=True,
                text=True,
            )

        def board(at: Path, said: str) -> None:
            (at / "scripts").mkdir(parents=True)
            (at / "scripts/hooks.sh").write_text(
                f'echo "{said} $* $(cat)"; exit 7\n', encoding="utf-8"
            )

        git("init", "-q")
        git("add", "-A")
        git("commit", "-q", "--no-verify", "-m", "x")
        git("worktree", "add", "-q", "-b", "topic", str(nested))

        # No board anywhere: the edit hooks stay silent and session start still prints the banner.
        for tool in SCHEMAS:
            r = run_hook(nested, tool, "stop", "../.agents/handoff")
            assert (r.returncode, r.stdout, r.stderr) == (0, "", ""), f"{tool}: {r}"
            r = run_hook(nested, tool, "sessionstart", "../.agents/handoff")
            assert "Handoff board not found" in r.stdout, f"{tool}: {r}"

        # A hook wired in a subfolder counts its "../" from that subfolder, so the main checkout is
        # tried at the same subfolder. One level too high would reach a board of other repos.
        board(ws.parent / ".agents/handoff", "decoy")
        r = run_hook(nested / "engine", "claude", "stop", "../../.agents/handoff")
        assert (r.returncode, r.stdout) == (0, ""), f"subfolder reached a decoy: {r}"

        # An in-repo clone (ADR 0044) is ignored by git, so no worktree has a copy of it.
        board(repo / IN_REPO_BOARD, "in-repo")
        for tool in SCHEMAS:
            r = run_hook(nested, tool, "stop", "../.agents/handoff")
            assert r.stdout.startswith(f"in-repo --kind stop --tool {tool}"), r

        board(ws / ".agents/handoff", "shared")
        for tool in SCHEMAS:
            for kind in {k for _e, k, _m in events_for(tool, True)}:
                r = run_hook(nested, tool, kind, "../.agents/handoff")
                assert r.returncode == 7, f"{tool}/{kind}: {r}"
                want = f"shared --kind {kind} --tool {tool}"
                if tool == "claude":  # the config that is read stays the worktree's own
                    want += f" --project-dir {nested}"
                assert r.stdout == f"{want} PAYLOAD\n", f"{tool}/{kind}: {r}"
        r = run_hook(nested / "engine", "claude", "stop", "../../.agents/handoff")
        assert r.stdout.startswith("shared "), f"subfolder: {r}"

    # The approve advice (ADR 0031) is soft: every wired claude and copilot config gets it, primary
    # or not. Gemini documents no "ask" decision, so it never does.
    shell_claude = ("PreToolUse", "pretool-shell", "Bash")
    assert shell_claude in events_for(
        "claude", False
    ), "advisory claude lacks the shell advice"
    assert shell_claude in events_for(
        "claude", True
    ), "primary claude lacks the shell advice"
    assert ("preToolUse", "pretool-shell", "bash") in events_for(
        "copilot", False
    ), "copilot lacks the shell advice"
    assert not any(
        k == "pretool-shell" for _e, k, _m in events_for("gemini", True)
    ), "gemini must never get the shell advice"

    # Copilot's camelCase tool events match the whole runtime tool name, case-sensitively. Its file
    # tools are edit, create, apply_patch (models that patch) and str_replace_editor. The Claude
    # names (Edit|Write|MultiEdit) never fire there.
    cop = {(e, k): m for e, k, m in events_for("copilot", True)}
    assert (
        cop[("preToolUse", "pretool-edit")]
        == "edit|create|apply_patch|str_replace_editor"
    ), cop
    assert (
        cop[("postToolUse", "posttool-edit")]
        == "edit|create|apply_patch|str_replace_editor"
    ), cop
    assert ("PreToolUse", "pretool-edit", EDIT_MATCHER) in events_for("claude", True)

    # Gemini tests a tool matcher as an unanchored, case-sensitive regex against its own tool names.
    # Its file tools are write_file and replace, so the Claude names never fire there either.
    gem = {(e, k): m for e, k, m in events_for("gemini", True)}
    assert gem[("BeforeTool", "pretool-edit")] == "write_file|replace", gem
    assert gem[("AfterTool", "posttool-edit")] == "write_file|replace", gem

    # Primary claude now holds two managed PreToolUse groups. Both survive, and a re-run is a
    # fixed point -- including the first re-run on a config that still has only the edit gate.
    import tempfile

    def pre_matchers(p: Path) -> list:
        return sorted(
            g.get("matcher", "")
            for g in load(p)["hooks"]["PreToolUse"]
            if group_is_managed(g)
        )

    with tempfile.TemporaryDirectory() as td:
        cfg = Path(td) / "settings.json"
        wire(cfg, ".agents/handoff", "claude", True)
        assert pre_matchers(cfg) == ["Bash", EDIT_MATCHER], pre_matchers(cfg)
        first = cfg.read_bytes()
        wire(cfg, ".agents/handoff", "claude", True)
        assert pre_matchers(cfg) == ["Bash", EDIT_MATCHER], pre_matchers(cfg)
        assert cfg.read_bytes() == first, "a re-run must change nothing"

        old = Path(td) / "old.json"
        old.write_text(
            json.dumps(
                {
                    "hooks": {
                        "PreToolUse": [
                            group(
                                ".agents/handoff",
                                "claude",
                                "pretool-edit",
                                EDIT_MATCHER,
                            )
                        ]
                    }
                }
            )
        )
        wire(old, ".agents/handoff", "claude", True)
        assert pre_matchers(old) == ["Bash", EDIT_MATCHER], pre_matchers(old)

        # A copilot config wired before the fix carries the Claude names; a re-run rewrites them.
        cop_old = Path(td) / "copilot.json"
        cop_old.write_text(
            json.dumps(
                {
                    "version": 1,
                    "hooks": {
                        "preToolUse": [
                            group(
                                ".agents/handoff",
                                "copilot",
                                "pretool-edit",
                                EDIT_MATCHER,
                            )
                        ],
                        "postToolUse": [
                            group(
                                ".agents/handoff",
                                "copilot",
                                "posttool-edit",
                                EDIT_MATCHER,
                            )
                        ],
                    },
                }
            )
        )
        wire(cop_old, ".agents/handoff", "copilot", True)
        hk = load(cop_old)["hooks"]
        got = sorted(
            g.get("matcher", "") for g in hk["preToolUse"] if group_is_managed(g)
        )
        assert got == ["bash", "edit|create|apply_patch|str_replace_editor"], got
        got = [g.get("matcher", "") for g in hk["postToolUse"] if group_is_managed(g)]
        assert got == ["edit|create|apply_patch|str_replace_editor"], got

        # A gemini config wired before the fix carries the Claude names; a re-run rewrites them.
        gem_old = Path(td) / "gemini.json"
        gem_old.write_text(
            json.dumps(
                {
                    "hooks": {
                        "BeforeTool": [
                            group(
                                ".agents/handoff",
                                "gemini",
                                "pretool-edit",
                                EDIT_MATCHER,
                            )
                        ],
                        "AfterTool": [
                            group(
                                ".agents/handoff",
                                "gemini",
                                "posttool-edit",
                                EDIT_MATCHER,
                            )
                        ],
                    }
                }
            )
        )
        wire(gem_old, ".agents/handoff", "gemini", True)
        hk = load(gem_old)["hooks"]
        for ev in ("BeforeTool", "AfterTool"):
            got = [g.get("matcher", "") for g in hk[ev] if group_is_managed(g)]
            assert got == ["write_file|replace"], (ev, got)

    # A user's hook INSIDE a group of ours. A group with the same matcher is a normal place to add
    # one. We own our hook in it, not the group. See hook-merge-shared-group-handoff.
    def neighbours(p: Path) -> list:
        return sorted(
            (ev, g.get("matcher", ""), h["command"])
            for ev, groups in load(p)["hooks"].items()
            for g in groups
            for h in g["hooks"]
            if h["command"].startswith("mine-")
        )

    with tempfile.TemporaryDirectory() as td:
        for tool in ("claude", "gemini", "copilot"):
            cfg = Path(td) / f"{tool}.json"
            wire(cfg, ".agents/handoff", tool, True)
            data = load(cfg)
            for ev, groups in data["hooks"].items():
                for i, g in enumerate(groups):
                    hook = {"type": "command", "command": f"mine-{ev}-{i}"}
                    g["hooks"].insert(i % 2, hook)  # before ours, and after it
            dump(cfg, data)
            want, before = neighbours(cfg), cfg.read_bytes()
            assert len(want) == len(events_for(tool, True)), want
            wire(cfg, ".agents/handoff", tool, True)
            assert neighbours(cfg) == want, f"{tool}: a re-run must keep a neighbour"
            assert cfg.read_bytes() == before, f"{tool}: a re-run must change nothing"

            # The board moved, so every command of ours changed.
            wire(cfg, "../.agents/handoff", tool, True)
            assert neighbours(cfg) == want, f"{tool}: a new command, same neighbours"
            assert check(cfg, "../.agents/handoff", tool, True) == 0, tool
            wire(cfg, ".agents/handoff", tool, True)
            assert load(cfg) == data, f"{tool}: refreshed in place, order kept"

            # Another tool became the primary, and then this one again.
            wire(cfg, ".agents/handoff", tool, False)
            assert neighbours(cfg) == want, f"{tool}: a handover keeps a neighbour"
            assert check(cfg, ".agents/handoff", tool, False) == 0, tool
            wire(cfg, ".agents/handoff", tool, True)
            assert neighbours(cfg) == want, f"{tool}: and so does the way back"
            assert check(cfg, ".agents/handoff", tool, True) == 0, tool
            before = cfg.read_bytes()
            wire(cfg, ".agents/handoff", tool, True)
            assert cfg.read_bytes() == before, f"{tool}: then a re-run is a fixed point"

    # A matcher of ours that changed must not change when the neighbour runs: the two part ways.
    old = {"matcher": "Old", "hooks": mine["hooks"] + theirs["hooks"]}
    split = [mine, {"matcher": "Old", "hooks": theirs["hooks"]}]
    assert replace_managed([old], [mine]) == split, "a neighbour keeps its own matcher"
    assert replace_managed(split, [mine]) == split, "and a re-run keeps the order"

    # Antigravity (agy 1.4.7, probe 2026-12-08): .agents/hooks.json is an object of NAMED hooks.
    # This skill owns "handoff"; setup-graph-hooks owns "graph-hooks"; every other key is the
    # user's. PreToolUse/PostToolUse are grouped by a regex on the tool name; SessionStart and
    # Stop are flat handler lists. The edit tools are the CLI's write_file/edit_file and the IDE's
    # write_to_file/replace_file_content/multi_replace_file_content.
    ag_edit = (
        "write_file|edit_file|create_file|write_to_file|replace_file_content"
        "|multi_replace_file_content"
    )
    assert ANTIGRAVITY_EDIT_MATCHER == ag_edit
    assert events_for("antigravity", True) == [
        ("SessionStart", "sessionstart", None),
        ("PostToolUse", "posttool-edit", ag_edit),
        ("PreToolUse", "pretool-shell", "run_command"),
        ("PreToolUse", "pretool-edit", ag_edit),
        ("Stop", "stop", None),
    ]
    c = command(".agents/handoff", "antigravity", "stop")
    assert c.startswith("cd .. || exit 0; "), c
    assert c.endswith(
        "bash .agents/handoff/scripts/hooks.sh --kind stop --tool antigravity"
    ), c
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "hooks.json"
        graph = {"Stop": []}
        f.write_text(json.dumps({"graph-hooks": graph, "mine": {}}))
        wire(f, ".agents/handoff", "antigravity", True)
        data = json.loads(f.read_text())
        assert data["graph-hooks"] == graph and data["mine"] == {}, data
        h = data["handoff"]
        assert "hooks" not in data, "never the Claude shape"
        assert all(
            "type" in x and "hooks" not in x for x in h["SessionStart"] + h["Stop"]
        ), h
        assert all(
            "matcher" in g and g["hooks"] for g in h["PreToolUse"] + h["PostToolUse"]
        ), h
        assert check(f, ".agents/handoff", "antigravity", True) == 0
        before = json.loads(f.read_text())
        wire(f, ".agents/handoff", "antigravity", True)
        assert json.loads(f.read_text()) == before, "a re-run is a fixed point"
        wire(f, ".agents/handoff", "antigravity", False)
        h = json.loads(f.read_text())["handoff"]
        assert "Stop" not in h, "a bystander gets no stop nag"
        assert "pretool-edit" not in json.dumps(h), "a bystander gets no edit gate"
        assert "pretool-shell" in json.dumps(h), "but keeps the approve advice"
        assert check(f, ".agents/handoff", "antigravity", False) == 0
        d = json.loads(f.read_text())
        d["handoff"]["SessionStart"][0]["command"] += " --hand-edit"
        f.write_text(json.dumps(d))
        assert check(f, ".agents/handoff", "antigravity", False) == 2
        assert (
            check(Path(tmp) / "none.json", ".agents/handoff", "antigravity", False) == 3
        )
        # agy skips a named hook set to enabled false. That switch is the user's: a re-run keeps it.
        d = json.loads(f.read_text())
        d["handoff"]["enabled"] = False
        f.write_text(json.dumps(d))
        wire(f, ".agents/handoff", "antigravity", True)
        assert (
            json.loads(f.read_text())["handoff"].get("enabled") is False
        ), "enabled kept"
        # A file that parses but is not an object is refused like invalid JSON, never crashed on.
        lst = Path(tmp) / "list.json"
        lst.write_text("[]")
        try:
            wire(lst, ".agents/handoff", "antigravity", True)
            refused = ""
        except SystemExit as e:
            refused = str(e)
        assert "refusing to overwrite" in refused and lst.read_text() == "[]", refused

    print("merge-hooks selftest OK")
    return 0


_DEPRECATION_WARNED = False


def board_arg(argv: list[str]) -> str:
    """The board path this run wires, from --board, else the deprecated env name, else default.

    Warned ONCE per process, on stderr, naming the replacement -- a warning that does not name
    what to use instead generates a support question rather than a fix. It is a single line and
    it never fails the run: an installer that dies on a name it still accepts has removed the
    name, not deprecated it.

    The resolved value is re-exported as _HANDOFF_BOARD_ARG so env_repo_config() records the same
    board this run actually wired. Two readers of one fact is how they drift apart.
    """
    global _DEPRECATION_WARNED
    if "--board" in argv:
        idx = argv.index("--board")
        if idx + 1 >= len(argv):
            raise SystemExit("merge-hooks: --board requires a value")
        board = argv[idx + 1]
    else:
        board = os.environ.get("HANDOFF_HDPATH", "")
        if board and not _DEPRECATION_WARNED:
            _DEPRECATION_WARNED = True
            print(
                "merge-hooks: HANDOFF_HDPATH is deprecated -- pass --board instead. "
                "It still works; see the deprecation registry for when it stops.",
                file=sys.stderr,
            )
        board = board or ".agents/handoff"
    os.environ["_HANDOFF_BOARD_ARG"] = board
    return board


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    path = Path(argv[0])
    hdpath = board_arg(argv)
    if "--add-dir" in argv:
        add_dir(path, hdpath)
        return 0
    if "--check" in argv:
        return check(
            path,
            hdpath,
            os.environ.get("HANDOFF_TOOL", "claude"),
            os.environ.get("HANDOFF_PRIMARY", "0") == "1",
        )
    repo_root = None
    if "--repo-root" in argv:
        idx = argv.index("--repo-root")
        if idx + 1 >= len(argv):
            raise SystemExit("merge-hooks: --repo-root requires a value")
        repo_root = argv[idx + 1]
    # Extraction MUST happen before wire() (below) rewrites the managed hook groups -- it
    # drops the old HANDOFF_*=-prefixed commands entirely, and would take the prefixes with them.
    #
    # The refusal is ALL-OR-NOTHING for THIS file: migrate_prefix only ever sees the commands
    # collected from `path` (one file per invocation, one invocation per tool), so a conflict
    # here cannot suppress migration of a sibling tool's config, and a sibling's agreeing values
    # can never dilute a real conflict in this file into a false "no conflict". On a refusal we
    # return before wire() runs at all: no command rewrite, no prefix stripped, no --project-dir
    # anchor added, no config write. Half-migrating (anchor added, prefix gone, identity nowhere)
    # is the one outcome a re-run cannot recover from -- leaving the file exactly as it was,
    # still running its old working prefix, is what makes a later fix (or re-run once the
    # conflict is resolved by hand) safe.
    if repo_root is not None:
        commands = collect_managed_commands(
            load(path), os.environ.get("HANDOFF_TOOL", "claude")
        )
        migrated, refusals = migrate_prefix(commands)
        if refusals:
            for r in refusals:
                print(f"merge-hooks: refusing to migrate {path}: {r}", file=sys.stderr)
            print(
                f"merge-hooks: leaving {path} untouched -- resolve the conflict by hand, then re-run",
                file=sys.stderr,
            )
            return 1
        # Live env (this run's actual installer knowledge) wins over migrated history for the
        # same key, but a migrated key the live env has no value for must survive the merge --
        # e.g. a legacy HANDOFF_GROUP recovered from history when this run carries none.
        live = env_repo_config()
        cfg = {**migrated, **live}
        if cfg:
            write_repo_config(repo_root, cfg)
    tool = os.environ.get("HANDOFF_TOOL", "claude")
    primary = os.environ.get("HANDOFF_PRIMARY", "0") == "1"
    wire(path, hdpath, tool, primary)
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        raise SystemExit(_selftest())
    raise SystemExit(main(sys.argv[1:]))
