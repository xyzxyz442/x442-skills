#!/usr/bin/env python3
"""Grader for the x442-setup-handoff skill.

Wraps the skill's bundled verify-setup-handoff.sh and adds the assertions a read-only
verifier cannot make: precondition refusal, from-scratch wiring, idempotency (re-run →
empty diff), legacy migration, and a full script-behavior suite that DRIVES the installed
`handoff` + `hooks.sh` to prove every protocol improvement. Read-only and LLM-free — it runs
bash scripts, never an LLM or the network. All mutation happens inside an isolated temp copy.

Usage:
    python3 grade.py <produced-project-dir> [eval_id] [--out grading.json]

eval_id ∈ {no-agents-md | fresh | claude-wired | advisory-wired | legacy-install |
script-behavior}. Exits 0 iff nothing failed.
"""

import atexit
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

REPO = gc.repo_root(HERE)
SKILL = REPO / "skills/engineering/setup-handoff"
SETUP = SKILL / "scripts/setup-handoff.sh"
VERIFY = SKILL / "scripts/verify-setup-handoff.sh"
DETECT = SKILL / "scripts/detect-handoff.sh"


def _cli_schema() -> int:
    """The document schema the shipped CLI writes. Read, never spelled: a spelled number breaks
    every schema-aware case on the next bump."""
    for line in (
        (SKILL / "scripts/payload/handoff").read_text(encoding="utf-8").splitlines()
    ):
        if line.startswith("SCHEMA_VERSION="):
            return int(line.split("=", 1)[1])
    raise RuntimeError("SCHEMA_VERSION not found in the payload CLI")


CLI_SCHEMA = _cli_schema()
# setup-graph-hooks' installer, used by the custom-board-name case as the NEGATIVE half: it writes
# `--kind` hook commands into the very config files check_tool reads, so it is the realistic thing
# a widened pattern would wrongly claim as handoff wiring. Driving the real installer rather than a
# hand-written copy of its command shape is deliberate -- an inline copy would go stale silently and
# the guard would pass while no longer guarding anything.
GRAPH_SETUP = REPO / "skills/engineering/setup-graph-hooks/scripts/setup-graph-hooks.sh"

HD = ".agents/handoff"
# The CLI's unresolvable-id error. Asserted both ways: it must still fire for an id that really
# does not exist, and must NOT fire for one that is only in another section of a grouped board.
NO_SUCH = "no such handoff"
CLAUDE_CFG = ".claude/settings.json"

# Fixture boards carry no CLI copy of their own. <board>/handoff is a small dispatcher that execs
# the CLI named by $HANDOFF_BIN (then a user-level install, then a vendored copy), so pointing it
# at the skill's payload here is what puts the binary under test in front of every fixture. Without
# it this workspace graded whatever `handoff` happened to be installed on the machine running it —
# a green run proved the MACHINE was current, not the payload. The other three handoff workspaces
# already pinned it; this one was missed. Set once, for every subprocess this grader spawns.
os.environ.setdefault("HANDOFF_BIN", str(gc.payload_cli(HERE)))

# Same reasoning as $HANDOFF_BIN above, applied to the ladder's OTHER machine-global rung. The
# installer writes the user-level CLI to $XDG_DATA_HOME/handoff (falling back to $HOME/.local/share)
# whenever a board vendors no copy of its own — which is exactly what the --no-vendor-cli case below
# asks for. Unsandboxed, GRADING A REPO INSTALLS A BINARY INTO THE REAL HOME of whoever ran it, and
# the suite never even reads it: $HANDOFF_BIN above wins the ladder for every case that does not
# explicitly unset it. Pure side effect, so there is nothing to lose by containing it.
#
# Assigned, not setdefault: a grader must be hermetic even on a machine that already exports
# XDG_DATA_HOME, and unlike HANDOFF_BIN there is no version of this an operator would want to steer.
# Cases needing their own value still win — _run layers env_extra over os.environ.
#
# The sandbox lives OUTSIDE the fixture on purpose. `git_diff_empty` asserts on `git status
# --porcelain`, which counts UNTRACKED files, and the fixtures are their own git repos — so a
# sandbox under the target would read as drift in the very idempotency check that follows the
# --no-vendor-cli install, turning this fix into a failing eval.
_XDG_SANDBOX = tempfile.mkdtemp(prefix="handoff-grade-xdg-")
atexit.register(shutil.rmtree, _XDG_SANDBOX, True)
os.environ["XDG_DATA_HOME"] = _XDG_SANDBOX

# Legacy shell key -> camelCase JSON key. Mirrors the installer's own migration map; kept here
# rather than imported because the grader must be able to disagree with the code under test.
_LEGACY_KEYS = {
    "TOPOLOGY": "topology",
    "REPO_NAME": "repoName",
    "HANDOFF_GROUPS": "groups",
    "HANDOFF_GROUP_LAYOUT": "groupLayout",
    "HANDOFF_TTL_HOURS": "ttlHours",
    "HANDOFF_ALLOW_VERIFY_CMD": "allowVerifyCmd",
}


def _read_shell_config(target):
    """Parse a legacy shell config into camelCase keys. Parsed, never sourced -- the grader must
    not execute a fixture's config any more than the shipped readers do."""
    path = Path(target) / HD / "config"
    out = {}
    if not path.is_file():
        return out
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        if key.strip() in _LEGACY_KEYS:
            out[_LEGACY_KEYS[key.strip()]] = val.strip().strip('"').strip("'")
    return out


def _board_json(board):
    """One board's JSON config, or {} when absent/unparseable.

    Every layer was consolidated onto `handoff.json`; `config.json` is the generation before it.
    Both are read, newest last, so a run against an older fixture still says something true.
    Callers must assert on the VALUES: a bare {} is indistinguishable from a correctly-configured
    board, which is exactly how the assertions below went on "passing" against an empty dict for a
    whole release after the rename.
    """
    cfg = {}
    for name in ("config.json", "handoff.json"):
        try:
            data = json.loads((Path(board) / name).read_text())
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            cfg.update(data)
    return cfg


def _repo_json(repo):
    """A member repository's own handoff config (the `group` it resolves to), pre-consolidation name
    accepted as a fallback."""
    for name in ("handoff.config.json", "handoff.json"):
        try:
            data = json.loads((Path(repo) / ".agents" / name).read_text())
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return {}


def _read_json_config(target):
    """The board config for a single-repo target at <target>/.agents/handoff."""
    return _board_json(Path(target) / HD)


def _run(args, cwd, env_extra=None):
    import os

    env = {**os.environ, **(env_extra or {})}
    # A None VALUE means UNSET, not "empty string". The CLI-resolution cases have to run with
    # $HANDOFF_BIN genuinely absent, and this module sets it for every other case — an empty
    # string would still be a set variable and the ladder would read it as a rung.
    env = {k: v for k, v in env.items() if v is not None}
    return subprocess.run(args, cwd=str(cwd), capture_output=True, text=True, env=env)


def _install(target, *extra):
    return _run(["bash", str(SETUP), str(target), "--tools", "claude", *extra], target)


def _handoff(target, *args, session="sess-AAA", allow_verify=False):
    ho = Path(target) / HD / "handoff"
    env = {"HANDOFF_SESSION_ID": session}
    if allow_verify:
        env["HANDOFF_ALLOW_VERIFY_CMD"] = "1"
    return _run(["bash", str(ho), *args], target, env)


def _resolved_cli(target) -> Path | None:
    """The CLI file <board>/handoff actually execs.

    The board root holds a dispatcher now, not the CLI, so a static assertion about CLI content
    has to follow the same ladder the dispatcher does ($HANDOFF_BIN, user-level install, vendored
    copy) rather than grepping the entry point. `--which` reports it; a pre-split board that does
    not know the flag falls back to the root file, which on such a board IS the CLI.
    """
    r = _run(["bash", str(Path(target) / HD / "handoff"), "--which"], target)
    for line in r.stdout.splitlines():
        if line.startswith("CLI"):
            cand = Path(line.split(None, 1)[1].strip())
            return cand if cand.is_file() else None
    root = Path(target) / HD / "handoff"
    return root if root.is_file() else None


def _hook(target, kind, payload, session="sess-AAA", env_extra=None):
    # hooks.sh lives under scripts/; fall back to the flat path for a pre-restructure board. Raise
    # rather than returning "" when neither exists: empty output means ALLOW, so a missing hooks.sh
    # would make every gate assertion pass vacuously.
    hk = Path(target) / HD / "scripts/hooks.sh"
    if not hk.is_file():
        hk = Path(target) / HD / "hooks.sh"
    if not hk.is_file():
        raise FileNotFoundError(f"hooks.sh not found under {Path(target) / HD}")
    env = {**os.environ, **(env_extra or {})}
    env = {k: v for k, v in env.items() if v is not None}
    p = subprocess.run(
        ["bash", str(hk), "--kind", kind, "--tool", "claude"],
        cwd=str(target),
        input=json.dumps({"session_id": session, **payload}),
        capture_output=True,
        text=True,
        env=env,
    )
    return p.stdout.strip()


def _lease(target, hid):
    f = Path(target) / HD / ".locks" / hid / "owner"
    return f.read_text() if f.is_file() else ""


def _force_expiry(target, hid, epoch="100"):
    f = Path(target) / HD / ".locks" / hid / "owner"
    lines = [ln for ln in f.read_text().splitlines() if not ln.startswith("expires=")]
    lines.append(f"expires={epoch}")
    f.write_text("\n".join(lines) + "\n")


def _fm_colon_offenders(path):
    """Frontmatter lines whose unquoted value carries a bare ':' — i.e. invalid YAML.

    The CLI writes every frontmatter value unquoted (`key: value`), so a ':' inside a value
    reopens the line as a nested mapping and every parser that reads the doc rejects it —
    markdown preview included. There is no yaml module here (the harness is dependency-free
    by design), so match the shape the CLI can actually emit instead of parsing.
    """
    text = path.read_text()
    if not text.startswith("---\n"):
        return []
    bad = []
    for line in text.split("\n---", 1)[0].splitlines()[1:]:
        if ":" not in line:
            continue
        val = line.split(":", 1)[1].strip()
        if val[:1] in ("'", '"', "[", "{"):  # quoted or a flow collection — parses fine
            continue
        if ":" in val:
            bad.append(f"{path.name}: {line}")
    return bad


def grade_schema_forward(target):
    """Read a NEWER document, refuse to WRITE it (ADR 0003).

    These are one decision, so they are asserted together. Warn-and-proceed covers reading and
    says nothing about writing, which means an older CLI could read a schema-99 doc, release it,
    and silently drop every field it did not understand — shipping only the read half is worse
    than shipping neither. The doc here is stamped by hand at a schema no CLI will ever reach,
    which is what a member repository sees the day a teammate's board upgrades first.
    """
    e = []
    doc = Path(target) / HD

    _handoff(target, "new", "future", "--title", "Written by a newer CLI")
    _handoff(target, "new", "ordinary", "--title", "An ordinary doc")
    fut = doc / "future-handoff.md"
    text = re.sub(
        r"^schema: [0-9]+$",
        "schema: 99",
        fut.read_text(encoding="utf-8"),
        count=1,
        flags=re.M,
    )
    # A key this CLI has never heard of, to prove nothing quietly eats it on the way through.
    fut.write_text(
        text.replace("status: open", "status: open\nquantum_flux: 7", 1),
        encoding="utf-8",
    )

    listing = _handoff(target, "list")
    out = listing.stdout + listing.stderr
    e.append(
        gc.expectation(
            "a newer doc is still LISTED, not hidden",
            "future-handoff" in out,
            f"listed: {'future-handoff' in out}",
        )
    )
    e.append(
        gc.expectation(
            "with one warning naming BOTH versions",
            "is schema 99" in out and f"understands {CLI_SCHEMA}" in out,
            f"warning: {'is schema 99' in out}",
        )
    )
    e.append(
        gc.expectation(
            "printed once, not once per doc — a wall of them teaches people to scroll",
            out.count("this CLI understands") == 1,
            f"occurrences: {out.count('this CLI understands')}",
        )
    )

    # Every mutating command. `export` is the one that used to slip through: it stamps the doc,
    # so a missing gate there is a silent write to a document this CLI cannot represent.
    for cmd, args in (
        ("claim", ("future", "try")),
        ("release", ("future", "--status", "open")),
        ("export", ("future", "--to", "Someone")),
    ):
        r = _handoff(target, cmd, *args)
        e.append(
            gc.expectation(
                f"{cmd} on a newer doc is REFUSED",
                r.returncode != 0 and "refusing to write it" in (r.stdout + r.stderr),
                f"exit {r.returncode}: {(r.stdout + r.stderr).strip()[-120:]}",
            )
        )

    e.append(
        gc.expectation(
            "the unknown field was never touched",
            "quantum_flux: 7" in fut.read_text(encoding="utf-8"),
            "quantum_flux survived",
        )
    )
    # The blast radius has to stop at the newer doc. One doc from the future must not take the
    # board down for everyone on it.
    r = _handoff(target, "claim", "ordinary", "fine")
    e.append(
        gc.expectation(
            "an ordinary doc on the same board is completely unaffected",
            r.returncode == 0 and (doc / ".locks/ordinary-handoff").exists(),
            f"exit {r.returncode}",
        )
    )

    findings = gc.verify_findings(VERIFY, target)
    e.append(
        gc.finding(
            findings,
            "doc.schema.ahead",
            "warn",
            label="verify reports the doc as ahead — a warn, since reading still works",
        )
    )
    return e


def grade_schema_board_ahead(target):
    """Refuse to CREATE on a board newer than this CLI — the gap require_writable cannot see.

    require_writable compares a doc that ALREADY EXISTS, so it covers claim/release/export and
    nothing else. `new` and plain `import` CREATE the doc and stamp it with this CLI's own
    SCHEMA_VERSION, which makes it writable by construction however far behind the CLI is. On a
    board a teammate already migrated, that files a downlevel document among current ones — and no
    later reader can tell it apart from one that genuinely predates the migration, so the next
    `migrate` "upgrades" a file that was written wrong today. The board's own stamp is the only
    thing that knows, which is why this gate reads it and the per-doc gate cannot.
    """
    e = []
    board = Path(target) / HD
    _handoff(target, "new", "ordinary", "--title", "Filed before the board moved")

    cfg = board / "handoff.json"
    d = json.loads(cfg.read_text(encoding="utf-8"))
    d["schema"] = 99
    cfg.write_text(json.dumps(d, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    r = _handoff(target, "list")
    e.append(
        gc.expectation(
            "reads still work on a board from the future",
            r.returncode == 0,
            f"exit {r.returncode}",
        )
    )

    r = _handoff(target, "new", "downlevel", "--title", "Would be stamped wrong")
    out = r.stdout + r.stderr
    e.append(
        gc.expectation(
            "new is REFUSED, naming both versions",
            r.returncode != 0
            and "is schema 99" in out
            and f"understands {CLI_SCHEMA}" in out,
            f"exit {r.returncode}: {out.strip()[-140:]}",
        )
    )
    e.append(
        gc.expectation(
            "and nothing was created",
            not (board / "downlevel-handoff.md").exists(),
            "downlevel-handoff.md absent",
        )
    )

    brief = Path(target) / "inbound-brief.md"
    brief.write_text("# Inbound\n\nA brief from outside the board.\n", encoding="utf-8")
    r = _handoff(target, "import", str(brief), "--id", "inbound", "--title", "Inbound")
    out = r.stdout + r.stderr
    e.append(
        gc.expectation(
            "import is REFUSED for the same reason — it creates a doc too",
            r.returncode != 0 and "is schema 99" in out,
            f"exit {r.returncode}: {out.strip()[-140:]}",
        )
    )
    e.append(
        gc.expectation(
            "and nothing was imported",
            not (board / "inbound-handoff.md").exists(),
            "inbound-handoff.md absent",
        )
    )

    # The blast radius stops at creation: a doc this CLI can represent is still fully writable.
    r = _handoff(target, "claim", "ordinary", "fine")
    e.append(
        gc.expectation(
            "an existing doc this CLI understands is still claimable",
            r.returncode == 0,
            f"exit {r.returncode}",
        )
    )
    return e


def grade_payload_downgrade(target):
    """Refuse to install OVER a newer board — the silent-downgrade bug.

    install_file byte-compares and copies; it has no notion of newer. On a shared board that means
    whoever runs the installer from the stalest checkout wins, and write_board_config then rewrites
    the stamp to match what was just installed — so the rollback leaves no trace at all, and the one
    reader that could have noticed (verify-setup-handoff.sh) blames the wrong side, telling the
    person who ran it that THEIR copy is stale.
    """
    e = []
    board = Path(target) / HD
    # Isolate the user-level CLI: this case manipulates payload stamps, and the real one is shared
    # by every board on the machine running the harness.
    env = {"XDG_DATA_HOME": str(Path(target) / ".harness-xdg")}

    cfg = board / "handoff.json"
    d = json.loads(cfg.read_text(encoding="utf-8"))
    d.setdefault("_generated", {})["payloadVersion"] = "setup-handoff 999"
    cfg.write_text(json.dumps(d, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    before = (board / "handoff").read_bytes()

    r = _run(["bash", str(SETUP), str(target), "--tools", "claude"], target, env)
    out = r.stdout + r.stderr
    e.append(
        gc.expectation(
            "installing over a newer board is REFUSED",
            r.returncode != 0 and "refusing to install" in out,
            f"exit {r.returncode}: {out.strip()[-140:]}",
        )
    )
    e.append(
        gc.expectation(
            "naming both versions, so the operator knows which side is stale",
            "v999" in out,
            f"out: {out.strip()[-140:]}",
        )
    )
    e.append(
        gc.expectation(
            "the board's CLI is byte-unchanged",
            (board / "handoff").read_bytes() == before,
            "dispatcher identical",
        )
    )
    stamp = (
        json.loads(cfg.read_text(encoding="utf-8"))
        .get("_generated", {})
        .get("payloadVersion")
    )
    e.append(
        gc.expectation(
            "and its stamp was NOT rewritten to hide the rollback",
            stamp == "setup-handoff 999",
            f"stamp: {stamp}",
        )
    )

    r = _run(
        ["bash", str(SETUP), str(target), "--tools", "claude", "--force-downgrade"],
        target,
        env,
    )
    e.append(
        gc.expectation(
            "--force-downgrade is the deliberate override",
            r.returncode == 0,
            f"exit {r.returncode}: {(r.stdout + r.stderr).strip()[-140:]}",
        )
    )
    stamp = (
        json.loads(cfg.read_text(encoding="utf-8"))
        .get("_generated", {})
        .get("payloadVersion")
    )
    e.append(
        gc.expectation(
            "and it does roll the stamp back",
            stamp != "setup-handoff 999",
            f"stamp: {stamp}",
        )
    )
    return e


def _live_user_cli_env():
    """An environment whose one working rung is the user-level install.

    The empty-$HANDOFF_BIN regression below needs a rung to fall THROUGH to, and the board it
    runs against vendors no copy -- so the only rung left is the user-level one. Until this was
    explicit, the rung that answered was the harness machine's own install, which meant the
    assertion passed only where an earlier --no-vendor-cli case had written one into the REAL
    home, and stopped passing at all once that leak was closed by sandboxing XDG_DATA_HOME. A
    test may not depend on contamination it does not create. So ship the rung with the case.

    Its own temp dir, not the module sandbox: that one has to stay EMPTY, because it is what
    every other case resolves $XDG_DATA_HOME to when it wants no user-level CLI to exist.
    """
    root = tempfile.mkdtemp(prefix="handoff-grade-user-cli-")
    atexit.register(shutil.rmtree, root, True)
    dest = Path(root) / "handoff" / "handoff"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(gc.payload_cli(HERE), dest)
    dest.chmod(0o755)
    return {"XDG_DATA_HOME": root}


def _dead_cli_env(target):
    """An environment in which NO rung of the CLI ladder resolves.

    $HANDOFF_BIN unset (this module sets it for every other case), $XDG_DATA_HOME pointed at an
    empty directory so the real user-level install on the machine running the harness cannot
    answer, and the fixture boards vendor no copy. All three rungs have to be closed at once or
    the case grades a machine that happens to have a CLI somewhere.
    """
    return {
        "HANDOFF_BIN": None,
        "XDG_DATA_HOME": str(Path(target) / ".harness-empty-xdg"),
    }


def grade_cli_unresolvable(target):
    """Fail OPEN when no CLI resolves, and never select a rung that cannot work.

    Two halves of one decision. The gate's every deny message ends in "claim it first:
    <board>/handoff claim …" — a command that does not exist on a board with no CLI. Denying
    anyway locks someone out of their own repo with an instruction they cannot follow, and the
    rational response is to delete the hook, so this one fails OPEN and says so loudly.

    That only holds if "no CLI resolves" is decided honestly. `-f` alone accepted a zero-byte
    file — an interrupted copy — and bash runs one happily: every command exited 0 having done
    nothing, so `claim` reported success while the lease stayed with its real holder, and the run
    discipline tells agents to trust that exit code. A rung that cannot work is now skipped, which
    is why the empty-$HANDOFF_BIN assertions below belong in the same case as the fail-open ones:
    a wrongly-selected rung is how the fail-open path stops being reached at all.
    """
    e = []
    board = Path(target) / HD
    dead = _dead_cli_env(target)
    Path(dead["XDG_DATA_HOME"]).mkdir(parents=True, exist_ok=True)

    # A doc held by SOMEONE ELSE. Without a live lease the gate allows the edit anyway and every
    # "allowed" assertion below would pass vacuously.
    _handoff(target, "new", "gated", "--title", "Held by another session")
    _handoff(target, "claim", "gated", "held by A", session="sess-AAA")
    doc = str(board / "gated-handoff.md")
    payload = {"tool_input": {"file_path": doc}}

    # The contrast. Same doc, same non-holder, working CLI -> DENY. This is what makes the
    # fail-open assertion mean something rather than merely observing an empty string.
    deny = _hook(target, "pretool-edit", payload, session="sess-ZZZ")
    e.append(
        gc.expectation(
            "with a CLI, the gate DENIES a non-holder editing a held doc",
            '"deny"' in deny,
            f"out: {deny[:120] or '(empty = allow)'}",
        )
    )

    allow = _hook(target, "pretool-edit", payload, session="sess-ZZZ", env_extra=dead)
    e.append(
        gc.expectation(
            "with NO CLI, the same edit is ALLOWED — the gate fails open",
            allow == "",
            f"out: {allow[:160]}",
        )
    )

    banner = _hook(target, "sessionstart", {}, session="sess-ZZZ", env_extra=dead)
    e.append(
        gc.expectation(
            "and the session banner says the lease gate is OFF",
            "LEASE GATE IS OFF" in banner,
            f"out: {banner[:160]}",
        )
    )
    e.append(
        gc.expectation(
            "naming the fix, not just the symptom",
            "setup-handoff" in banner and "HANDOFF_BIN" in banner,
            f"out: {banner[-200:]}",
        )
    )

    r = _run(["bash", str(board / "handoff"), "list"], target, dead)
    out = r.stdout + r.stderr
    e.append(
        gc.expectation(
            "the dispatcher exits 4 rather than dying as 'command not found'",
            r.returncode == 4,
            f"exit {r.returncode}",
        )
    )
    e.append(
        gc.expectation(
            "naming all three rungs it looked at",
            all(
                s in out for s in ("HANDOFF_BIN", "user-level install", "vendored copy")
            ),
            f"out: {out.strip()[:200]}",
        )
    )

    # The regression. An EMPTY $HANDOFF_BIN must not shadow the working rung below it.
    empty = Path(target) / ".harness-empty-cli"
    empty.write_bytes(b"")
    live = _live_user_cli_env()
    r = _run(
        ["bash", str(board / "handoff"), "claim", "gated", "steal"],
        target,
        {**live, "HANDOFF_BIN": str(empty), "HANDOFF_SESSION_ID": "sess-ZZZ"},
    )
    out = r.stdout + r.stderr
    e.append(
        gc.expectation(
            "an EMPTY $HANDOFF_BIN is skipped, so the claim still reaches a CLI",
            # Both halves, or this passes for the wrong reason: "no CLI found" also exits
            # non-zero, so a vanished rung below would read as a correctly-skipped one above.
            r.returncode != 0 and "no CLI found" not in out,
            f"exit {r.returncode}: {out.strip()[:140]}",
        )
    )
    e.append(
        gc.expectation(
            "and the non-holder's steal is REFUSED, not silently 'succeeded'",
            "CLAIMED by" in out,
            f"out: {out.strip()[:160]}",
        )
    )
    e.append(
        gc.expectation(
            "the lease still belongs to its real holder",
            "sess-AAA" in _lease(target, "gated-handoff"),
            f"owner: {_lease(target, 'gated-handoff')[:60]}",
        )
    )

    # With every rung closed AND $HANDOFF_BIN pointing at that empty file, the diagnostic has to
    # say WHY it was rejected: the path printed is a file the reader can see sitting right there.
    r = _run(
        ["bash", str(board / "handoff"), "list"],
        target,
        {**dead, "HANDOFF_BIN": str(empty)},
    )
    out = r.stdout + r.stderr
    e.append(
        gc.expectation(
            "a rejected rung is reported as EMPTY, not merely 'looked at'",
            "EMPTY" in out,
            f"out: {out.strip()[:220]}",
        )
    )
    return e


def grade_local_board(target):
    """ADR 0011 — a developer's own board is a choice recorded in handoff.local.json, never a role.

    Setup records the board a developer names in `.agents/handoff.local.json` and touches nothing
    committed; the CLI then resolves that board for this checkout only. The ignore rules the choice
    needs are suggested, exactly as for any other install (ADR 0010).
    """
    e = []
    t = Path(target)
    r = _install(t)
    e.append(
        gc.expectation("team install succeeds", r.returncode == 0, r.stderr[-300:])
    )
    team_cfg = t / ".agents" / "handoff.json"
    team_before = team_cfg.read_text(encoding="utf-8") if team_cfg.exists() else ""
    local = t / ".agents" / "handoff.local.json"
    local.write_text('{"userLayer": true}\n', encoding="utf-8")

    r = _run(["bash", str(SETUP), str(t), "--local-board", ".agents/nope"], t)
    e.append(
        gc.expectation(
            "naming a folder that is not a board refuses and names --board-only",
            r.returncode != 0 and "--board-only" in (r.stdout + r.stderr),
            (r.stdout + r.stderr)[-300:],
        )
    )

    r = _run(["bash", str(SETUP), "--board-only", str(t / ".agents" / "mine")], t)
    e.append(
        gc.expectation("a personal board scaffolds", r.returncode == 0, r.stderr[-300:])
    )
    r = _run(
        [
            "bash",
            str(SETUP),
            str(t),
            "--local-board",
            ".agents/mine",
            "--group",
            "drafts",
        ],
        t,
    )
    out = r.stdout + r.stderr
    e.append(gc.expectation("--local-board succeeds", r.returncode == 0, out[-300:]))
    data = json.loads(local.read_text(encoding="utf-8"))
    e.append(
        gc.expectation(
            "handoff.local.json records the board and section",
            data.get("board") == ".agents/mine" and data.get("group") == "drafts",
            str(data),
        )
    )
    e.append(
        gc.expectation(
            "keys already in handoff.local.json survive",
            data.get("userLayer") is True,
            str(data),
        )
    )
    e.append(
        gc.expectation(
            "no board role is written",
            set(data) <= {"board", "group", "userLayer"},
            str(sorted(data)),
        )
    )
    e.append(
        gc.expectation(
            "the committed handoff.json is untouched",
            (team_cfg.read_text(encoding="utf-8") if team_cfg.exists() else "")
            == team_before,
            "compared byte for byte",
        )
    )
    e.append(
        gc.expectation(
            "the ignore rules it needs are suggested, not written",
            "--ignore" in out and "handoff.local.json" in out and ".agents/mine" in out,
            out[-400:],
        )
    )

    cli_dir = Path(tempfile.mkdtemp(prefix="unhoused-cli-"))
    atexit.register(shutil.rmtree, cli_dir, True)
    shutil.copy(SKILL / "scripts/payload/handoff", cli_dir / "handoff")
    env = {k: v for k, v in os.environ.items() if not k.startswith("HANDOFF_BOARD")}
    w = subprocess.run(
        ["bash", str(cli_dir / "handoff"), "which"],
        cwd=str(t),
        capture_output=True,
        text=True,
        env=env,
    )
    e.append(
        gc.expectation(
            "the CLI resolves the personal board from handoff.local.json",
            "handoff.local.json" in w.stdout
            and str((t / ".agents" / "mine").resolve()) in w.stdout,
            (w.stdout + w.stderr)[-300:],
        )
    )
    f = gc.verify_findings(VERIFY, t)
    e.append(gc.finding(f, "repo.ignore.local_config", "warn"))
    e.append(gc.finding(f, "repo.ignore.personal_board", "warn"))
    r = _run(
        [
            "bash",
            str(SETUP),
            str(t),
            "--local-board",
            ".agents/mine",
            "--ignore",
            "exclude",
        ],
        t,
    )
    f = gc.verify_findings(VERIFY, t)
    e.append(
        gc.finding(
            f,
            "repo.ignore.local_config",
            "pass",
            label="with --ignore exclude the local config passes",
        )
    )
    e.append(
        gc.expectation(
            "and the personal board is no longer reported",
            "repo.ignore.personal_board" not in f,
            str(sorted(f))[:300],
        )
    )

    # The hooks stay wired to the team board, so the banner has to say the CLI is elsewhere.
    # Filed with an explicit override: through the dispatcher alone, `new` now follows the local file.
    _run(
        ["bash", str(t / HD / "handoff"), "new", "team-work", "--title", "Team work"],
        t,
        {"HANDOFF_BOARD_PATH": str(t / HD)},
    )
    note = _hook(t, "sessionstart", {}, session="sess-LOCAL")
    e.append(
        gc.expectation(
            "the session banner says this checkout's CLI uses the local board",
            "handoff.local.json" in note and ".agents/mine" in note,
            note[-300:],
        )
    )

    # Only board, group and userLayer are one developer's to choose. Board-wide policy set locally
    # is ignored, and verify names it rather than letting it pass silently.
    data = json.loads(local.read_text(encoding="utf-8"))
    data.update({"allowVerifyCmd": True, "ttlHours": 99})
    local.write_text(json.dumps(data) + "\n", encoding="utf-8")
    f = gc.verify_findings(VERIFY, t)
    e.append(
        gc.finding(
            f,
            "repo.local_config.keys",
            "warn",
            label="board-wide keys in handoff.local.json warn",
        )
    )
    return e


def grade_external_tracker(target):
    """ADR 0011, level 1 — a board attaches at most one tracker, and verify audits the attachment.

    The CLI refuses a bad reference at write time; the verifier is what catches the rest: a
    tracker declared with an unknown kind or a broken pattern, and a reference that was typed into
    the frontmatter by hand. All advisory, so all asserted by id.
    """
    e = []
    t = Path(target)
    r = _install(t)
    e.append(gc.expectation("installer succeeds", r.returncode == 0, r.stderr[-300:]))
    e.append(
        gc.expectation(
            "setup installs the GitHub tracker adapter onto the board",
            (t / HD / "scripts" / "tracker-github.sh").is_file(),
            "scripts/tracker-github.sh",
        )
    )
    cfg_path = t / HD / "handoff.json"

    def set_external(ext):
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["external"] = ext
        cfg_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")

    set_external({"kind": "sprints", "system": "jira", "refPattern": "[A-Z]+-[0-9]+"})
    # Board policy survives a re-install. Found in a live run: re-running setup rewrote handoff.json
    # keeping only the keys it knew, so the tracker declaration (and the environment ladder) vanished.
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg["environments"] = ["dev", "uat", "prod"]
    cfg_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    _install(t)
    after = json.loads(cfg_path.read_text(encoding="utf-8"))
    e.append(
        gc.expectation(
            "re-running setup keeps the external tracker declaration",
            after.get("external", {}).get("system") == "jira",
            str(after.get("external")),
        )
    )
    e.append(
        gc.expectation(
            "and the board's environment ladder",
            after.get("environments") == ["dev", "uat", "prod"],
            str(after.get("environments")),
        )
    )
    r = _handoff(t, "new", "ticketed", "--title", "Ticketed", "--ref", "ABC-12")
    e.append(gc.expectation("new --ref succeeds", r.returncode == 0, r.stdout[-200:]))
    f = gc.verify_findings(VERIFY, t)
    e.append(gc.finding(f, "board.external.kind", "pass"))
    e.append(gc.finding(f, "board.external.pattern", "pass"))
    e.append(
        gc.finding(
            f,
            "board.external.adapter",
            "warn",
            label="a tracker system with no shipped adapter (jira) warns",
        )
    )
    e.append(
        gc.finding(
            f,
            "board.config.unknown_keys",
            "pass",
            label="external is a known board key",
        )
    )

    doc = t / HD / "ticketed-handoff.md"
    doc.write_text(
        doc.read_text(encoding="utf-8").replace(
            "external_ref: ABC-12", "external_ref: abc12", 1
        ),
        encoding="utf-8",
    )
    set_external({"kind": "kanban", "refPattern": "[A-Z"})
    f = gc.verify_findings(VERIFY, t)
    e.append(
        gc.finding(f, "board.external.kind", "warn", label="an unknown kind warns")
    )
    e.append(
        gc.finding(
            f, "board.external.pattern", "warn", label="an invalid pattern warns"
        )
    )

    set_external({"kind": "issues", "refPattern": "[A-Z]+-[0-9]+"})
    f = gc.verify_findings(VERIFY, t)
    e.append(
        gc.finding(
            f,
            "board.external.repo",
            "warn",
            label="an issue tracker with no external.repo warns",
        )
    )
    e.append(
        gc.finding(
            f,
            "doc.external_ref.pattern",
            "warn",
            label="a hand-typed reference that does not match warns",
        )
    )

    # ADR 0013 — the verifier names a board that publishes publicly, and a share it cannot honour.
    set_external(
        {
            "kind": "issues",
            "system": "github",
            "refPattern": "#[0-9]+",
            "repo": "acme/open",
            "allowPublic": True,
        }
    )
    _handoff(t, "new", "open-work", "--title", "Open work", "--share", "public")
    _handoff(t, "new", "odd-share", "--title", "Odd share")
    _handoff(
        t, "new", "locked-share", "--title", "Locked", "--sensitivity", "restricted"
    )
    for name, line in (
        ("odd-share", "share: everyone"),
        ("locked-share", "share: public"),
    ):
        doc = t / HD / f"{name}-handoff.md"
        doc.write_text(
            doc.read_text(encoding="utf-8").replace(
                "status: open", "status: open\n" + line, 1
            ),
            encoding="utf-8",
        )
    _install(t)
    f = gc.verify_findings(VERIFY, t)
    e.append(
        gc.finding(
            f,
            "board.external.public",
            "warn",
            label="a board allowing a public tracker is named on every verify",
        )
    )
    e.append(
        gc.expectation(
            "and the warning lists the docs marked public",
            any(
                "open-work-handoff" in x["message"]
                for x in f.get("board.external.public", [])
            ),
            str([x["message"] for x in f.get("board.external.public", [])])[:300],
        )
    )
    e.append(
        gc.finding(f, "doc.share.invalid", "warn", label="an unknown share value warns")
    )
    e.append(
        gc.finding(
            f,
            "doc.share.conflict",
            "warn",
            label="share: public on a restricted doc warns",
        )
    )
    e.append(
        gc.expectation(
            "allowPublic survives a re-install",
            json.loads(cfg_path.read_text(encoding="utf-8"))
            .get("external", {})
            .get("allowPublic")
            is True,
            "external.allowPublic",
        )
    )
    return e


def grade_ruled_out(target):
    """ADR 0012 — `## Ruled out` ships in the template without a schema change, and the verifier
    warns on an open orchestrator child whose `## Verify` holds nothing but the template comment.

    A bundle child is sized to be checked on its own; an empty Verify means nobody can, and the
    bundle doc is the one place a reader sees them side by side. A doc outside any bundle is not
    warned — a fresh `new` is empty by construction and has not been written yet.
    """
    e = []
    t = Path(target)
    r = _install(t)
    e.append(gc.expectation("installer succeeds", r.returncode == 0, r.stderr[-300:]))
    for hid in ("child-empty", "child-filled", "child-closed", "loner"):
        _handoff(t, "new", hid, "--title", hid)
    _handoff(
        t,
        "new",
        "pack",
        "--orchestrator",
        "--children",
        "child-empty,child-filled,child-closed",
        "--title",
        "Pack",
    )
    filled = t / HD / "child-filled-handoff.md"
    filled.write_text(
        filled.read_text(encoding="utf-8").replace(
            "## Verify\n", "## Verify\n\n- bash run-tests.sh exits 0\n", 1
        ),
        encoding="utf-8",
    )
    _handoff(t, "claim", "child-closed", "closing")
    _handoff(
        t,
        "release",
        "child-closed",
        "--status",
        "done",
        "--verified-by",
        "ran run-tests.sh",
    )
    e.append(
        gc.contains(
            t,
            f"{HD}/loner-handoff.md",
            "## Ruled out",
            label="a new doc carries ## Ruled out",
        )
    )
    f = gc.verify_findings(VERIFY, t)
    e.append(
        gc.finding(
            f,
            "bundle.child.verify_empty",
            "warn",
            label="an open bundle child with an empty Verify warns",
        )
    )
    msgs = " ".join(x["message"] for x in f.get("bundle.child.verify_empty", []))
    e.append(
        gc.expectation(
            "the warning names the empty child",
            "child-empty-handoff" in msgs,
            msgs[:300],
        )
    )
    e.append(
        gc.expectation(
            "and not the filled, closed, or unbundled ones",
            not any(h in msgs for h in ("child-filled", "child-closed", "loner")),
            msgs[:300],
        )
    )
    e.append(
        gc.expectation(
            "no finding asks for a Ruled out section",
            not any("ruled" in k.lower() for k in f),
            str(sorted(k for k in f if "ruled" in k.lower())),
        )
    )
    return e


def _ctx_of(hook_out):
    """The additionalContext a sessionstart hook emitted, or "" when it emitted nothing."""
    try:
        return json.loads(hook_out)["hookSpecificOutput"]["additionalContext"]
    except (ValueError, KeyError, TypeError):
        return ""


def _write_body(doc, sections):
    """Replace a doc's body (everything after the frontmatter) with the given ## sections."""
    text = doc.read_text(encoding="utf-8")
    end = text.index("\n---\n", 4) + 5
    body = "".join(f"\n## {name}\n\n{content}\n" for name, content in sections)
    doc.write_text(text[:end] + body, encoding="utf-8")


def grade_compact_context(target):
    """ADR 0012 — after compaction, SessionStart(compact) re-injects the working set of every lease
    the session holds: Current state, Verify, Decisions, Ruled out, capped per doc and in total,
    naming ids and never doc paths. It reports lease expiry and never extends it; any other session
    start is unchanged.
    """
    e = []
    t = Path(target)
    r = _install(t)
    e.append(gc.expectation("installer succeeds", r.returncode == 0, r.stderr[-300:]))
    board = t / HD
    me, other = "sess-CMP", "sess-OTHER"

    _handoff(t, "new", "held", "--title", "Held work")
    _write_body(
        board / "held-handoff.md",
        [
            ("Current state", "MARK-STATE parser written"),
            ("Context", "MARK-CONTEXT never injected"),
            ("Where", "MARK-WHERE never injected"),
            ("Verify", "<!-- template comment -->\nMARK-VERIFY run the suite"),
            ("Decisions", "MARK-DECISIONS keep bash"),
            ("Ruled out", "- MARK-RULED jq — not installed — which jq exit 1"),
            ("Activity", "- MARK-ACTIVITY never injected"),
        ],
    )
    _handoff(t, "claim", "held", session=me)
    _handoff(t, "new", "theirs", "--title", "Their work")
    _write_body(board / "theirs-handoff.md", [("Current state", "MARK-THEIRS")])
    _handoff(t, "claim", "theirs", session=other)
    _handoff(t, "new", "unheld", "--title", "Free work")
    _write_body(board / "unheld-handoff.md", [("Current state", "MARK-UNHELD")])

    startup = _hook(t, "sessionstart", {"source": "startup"}, session=me)
    plain = _hook(t, "sessionstart", {}, session=me)
    ctx = _ctx_of(_hook(t, "sessionstart", {"source": "compact"}, session=me))
    order = [
        ctx.find(m)
        for m in ("MARK-STATE", "MARK-VERIFY", "MARK-DECISIONS", "MARK-RULED")
    ]
    e.append(
        gc.expectation(
            "compact re-injects Current state, Verify, Decisions, Ruled out in that order",
            all(i >= 0 for i in order) and order == sorted(order),
            str(order),
        )
    )
    e.append(
        gc.expectation(
            "and nothing else from the doc",
            not any(
                m in ctx
                for m in (
                    "MARK-CONTEXT",
                    "MARK-WHERE",
                    "MARK-ACTIVITY",
                    "template comment",
                )
            ),
            ctx[:300],
        )
    )
    e.append(
        gc.expectation(
            "only for leases this session holds",
            "MARK-THEIRS" not in ctx and "MARK-UNHELD" not in ctx,
            ctx[:300],
        )
    )
    e.append(
        gc.expectation(
            "the compact context still carries the ordinary board banner",
            "Open (" in ctx,
            ctx[:200],
        )
    )
    e.append(
        gc.expectation(
            "the banner tells the holder its own lease is its own, not someone else's",
            "held by this session" in ctx and "HELD by" in ctx,
            [
                ln
                for ln in ctx.splitlines()
                if "held-handoff" in ln or "theirs-handoff" in ln
            ][:3].__str__()[:300],
        )
    )
    e.append(
        gc.expectation(
            "a startup session start is unchanged",
            "MARK-STATE" not in _ctx_of(startup) and startup == plain,
            _ctx_of(startup)[:200],
        )
    )

    owner = board / ".locks/held-handoff/owner"
    soon = int(__import__("time").time()) + 600
    lines = [
        ln for ln in owner.read_text().splitlines() if not ln.startswith("expires=")
    ]
    owner.write_text("\n".join(lines + [f"expires={soon}"]) + "\n")
    ctx = _ctx_of(_hook(t, "sessionstart", {"source": "compact"}, session=me))
    e.append(
        gc.expectation(
            "a lease near expiry is reported in one line",
            any(
                "expires in" in ln and "handoff touch held-handoff" in ln
                for ln in ctx.splitlines()
            ),
            ctx[:300],
        )
    )
    e.append(
        gc.expectation(
            "and never extended",
            f"expires={soon}" in owner.read_text(),
            owner.read_text()[-80:],
        )
    )

    big = "\n".join(
        f"- MARK-BIG verify step {i:03d} with some padding text" for i in range(120)
    )
    _handoff(t, "new", "big", "--title", "Big work")
    _write_body(
        board / "big-handoff.md",
        [
            ("Current state", "MARK-BIGSTATE"),
            ("Verify", big),
            ("Decisions", "MARK-BIGDEC"),
        ],
    )
    _handoff(t, "claim", "big", session=me)
    for n in range(5):
        hid = f"many{n}"
        _handoff(t, "new", hid, "--title", f"Many {n}")
        _write_body(
            board / f"{hid}-handoff.md",
            [("Current state", f"MARK-MANY{n} " + "x" * 1500)],
        )
        _handoff(t, "claim", hid, session=me)
    ctx = _ctx_of(_hook(t, "sessionstart", {"source": "compact"}, session=me))
    e.append(
        gc.expectation(
            "an oversized doc is cut with a pointer to handoff show by id and section",
            "(truncated — run:" in ctx and "handoff show big-handoff --section" in ctx,
            ctx[:300],
        )
    )
    held_part = ctx.split("Open (")[0]
    e.append(
        gc.expectation(
            "the re-injected context stays near the total cap",
            len(held_part) < 7000,
            f"{len(held_part)} chars",
        )
    )
    unexpanded = [n for n in range(5) if f"MARK-MANY{n}" not in ctx]
    e.append(
        gc.expectation(
            "leases past the total cap appear as id and handoff show only",
            bool(unexpanded)
            and all(f"handoff show many{n}-handoff" in ctx for n in unexpanded),
            f"unexpanded: {unexpanded}",
        )
    )
    e.append(
        gc.expectation(
            "no output names a handoff doc path",
            not re.search(r"-handoff\.md", ctx),
            (re.search(r".{40}-handoff\.md", ctx) or [""])[0],
        )
    )
    raw = _hook(t, "sessionstart", {"source": "compact"}, session=me)
    e.append(
        gc.expectation(
            "the hook never blocks",
            "permissionDecision" not in raw and '"decision"' not in raw,
            raw[:120],
        )
    )
    return e


IGNORE_NEEDS = SKILL / "scripts/ignore-needs.sh"


def grade_ignore_detection(target):
    """ADR 0010 — setup and verify detect what needs ignoring, and suggest rather than write.

    Four places a board or per-user config gets committed by whoever runs `git add` next. Each is a
    named `warn` in the verifier (a risk, not a broken install), and setup offers the fix and writes
    nothing without `--ignore`. The layouts that need a SECOND repository are built in temp trees:
    the isolated fixture copy has exactly one.
    """
    e = []
    t = Path(target)

    def git(*a, cwd):
        subprocess.run(["git", *a], cwd=str(cwd), capture_output=True, check=False)

    def needs(repo, board):
        r = subprocess.run(
            ["bash", str(IGNORE_NEEDS), str(repo), str(board)],
            capture_output=True,
            text=True,
        )
        return r.stdout

    # --- 1. handoff.local.json inside the repo, not ignored ---------------------------------
    r = _install(t)
    e.append(gc.expectation("installer succeeds", r.returncode == 0, r.stderr[-300:]))
    (t / ".agents" / "handoff.local.json").write_text(
        '{"group": "mine"}\n', encoding="utf-8"
    )
    f = gc.verify_findings(VERIFY, t)
    e.append(gc.finding(f, "repo.ignore.local_config", "warn"))

    gi_before = (
        (t / ".gitignore").read_text(encoding="utf-8")
        if (t / ".gitignore").exists()
        else ""
    )
    exclude = t / ".git" / "info" / "exclude"
    ex_before = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    r = _install(t)
    e.append(
        gc.expectation(
            "setup suggests an ignore for handoff.local.json",
            "handoff.local.json" in r.stdout and "--ignore" in r.stdout,
            r.stdout[-400:],
        )
    )
    e.append(
        gc.expectation(
            "and writes neither .gitignore nor .git/info/exclude without a choice",
            (
                (t / ".gitignore").read_text(encoding="utf-8")
                if (t / ".gitignore").exists()
                else ""
            )
            == gi_before
            and (exclude.read_text(encoding="utf-8") if exclude.exists() else "")
            == ex_before,
            "both files unchanged",
        )
    )
    # An exclude file whose last line has no newline: the appended rule must not fuse with it.
    exclude.parent.mkdir(parents=True, exist_ok=True)
    exclude.write_text("# local rules", encoding="utf-8")
    r = _install(t, "--ignore", "exclude")
    e.append(
        gc.expectation(
            "--ignore exclude writes .git/info/exclude, not .gitignore",
            exclude.exists()
            and ".agents/handoff.local.json" in exclude.read_text(encoding="utf-8")
            and ".agents/handoff.local.json"
            not in (t / ".gitignore").read_text(encoding="utf-8"),
            r.stdout[-300:],
        )
    )
    lines = exclude.read_text(encoding="utf-8").splitlines()
    e.append(
        gc.expectation(
            "the rule lands on its own line after an unterminated one",
            "# local rules" in lines and ".agents/handoff.local.json" in lines,
            str(lines),
        )
    )
    f = gc.verify_findings(VERIFY, t)
    e.append(
        gc.finding(
            f,
            "repo.ignore.local_config",
            "pass",
            label="an excluded local config passes",
        )
    )

    # --- 2. a board one developer keeps for themselves inside the repo ----------------------
    top = Path(tempfile.mkdtemp(prefix="ignore-needs-")).resolve()
    atexit.register(shutil.rmtree, top, True)
    solo = top / "solo"
    (solo / ".agents" / "mine").mkdir(parents=True)
    (solo / ".agents" / "mine" / "INDEX.md").write_text(
        "# Handoffs\n", encoding="utf-8"
    )
    git("init", "-q", cwd=solo)
    (solo / ".agents" / "handoff.local.json").write_text(
        '{"board": ".agents/mine"}\n', encoding="utf-8"
    )
    out = needs(solo, solo / ".agents" / "mine")
    e.append(
        gc.expectation(
            "a personal in-repo board named by handoff.local.json needs ignoring",
            "repo.ignore.personal_board" in out,
            out[-300:],
        )
    )

    # --- 3. a board that is its own repository inside another repo's worktree ---------------
    outer = top / "outer"
    (outer / "boards" / "team").mkdir(parents=True)
    git("init", "-q", cwd=outer)
    git("init", "-q", cwd=outer / "boards" / "team")
    out = needs(outer, outer / "boards" / "team")
    e.append(
        gc.expectation(
            "a board repo nested in another repo's worktree needs ignoring there",
            "repo.ignore.nested_board_repo" in out,
            out[-300:],
        )
    )
    (outer / ".gitignore").write_text("boards/team/\n", encoding="utf-8")
    out = needs(outer, outer / "boards" / "team")
    e.append(
        gc.expectation(
            "and is silent once the outer repo ignores it",
            "repo.ignore.nested_board_repo" not in out,
            out[-300:],
        )
    )

    # --- 4. a board inside a workspace repository that is not its own repository ------------
    ws = top / "ws"
    (ws / ".agents" / "handoff").mkdir(parents=True)
    (ws / "src" / "app").mkdir(parents=True)
    git("init", "-q", cwd=ws)
    git("init", "-q", cwd=ws / "src" / "app")
    out = needs(ws / "src" / "app", ws / ".agents" / "handoff")
    e.append(
        gc.expectation(
            "a board inside a workspace repo that is not its own repo asks: repo or ignore",
            "board.git.inside_workspace_repo" in out,
            out[-300:],
        )
    )
    out = needs(solo, solo / ".agents" / "mine")
    e.append(
        gc.expectation(
            "an ordinary in-repo board of the same repo is not reported as a workspace board",
            "board.git.inside_workspace_repo" not in out,
            out[-300:],
        )
    )
    return e


def grade_board_override(target):
    """$HANDOFF_BOARD_PATH re-points the dispatcher at another board, visibly.

    The dispatcher's whole first job is "which board am I", answered from the directory it sits
    in. The override exists because that answer is wrong for a worktree, a shared board mounted
    elsewhere, or a harness driving one CLI across several boards. Two things have to hold, and
    only the pair is worth anything: the override must actually redirect BOTH reads and writes —
    a `list` that follows it while `new` files into the old board is worse than no override — and
    it must be VISIBLE, because a silent redirect means work lands on a board nobody is watching.
    """
    e = []
    board = Path(target) / HD

    r = _handoff(target, "--which")
    e.append(
        gc.expectation(
            "by default the board is the dispatcher's own directory",
            str(board) in r.stdout and "this board's dispatcher" in r.stdout,
            f"out: {r.stdout.strip()[:200]}",
        )
    )

    _handoff(target, "new", "on-home-board", "--title", "Filed with no override")
    e.append(
        gc.expectation(
            "and a doc files into that board",
            (board / "on-home-board-handoff.md").is_file(),
            "on-home-board-handoff.md present",
        )
    )

    # A second, real board. Copied rather than installed: the installer resolves to the git root,
    # so a nested install would land back on the first board and the case would grade nothing.
    other = Path(target) / "second-board"
    shutil.copytree(board, other)
    for junk in list(other.glob("*-handoff.md")) + [other / "INDEX.md"]:
        junk.unlink(missing_ok=True)
    shutil.rmtree(other / ".locks", ignore_errors=True)
    env = {"HANDOFF_BOARD_PATH": str(other), "HANDOFF_SESSION_ID": "sess-AAA"}

    r = _run(["bash", str(board / "handoff"), "--which"], target, env)
    e.append(
        gc.expectation(
            "the override re-points the board",
            str(other) in r.stdout,
            f"out: {r.stdout.strip()[:200]}",
        )
    )
    e.append(
        gc.expectation(
            "and says so, naming the board it overrode — never a silent redirect",
            "HANDOFF_BOARD_PATH" in r.stdout and "overriding" in r.stdout,
            f"out: {r.stdout.strip()[:200]}",
        )
    )

    r = _run(["bash", str(board / "handoff"), "list"], target, env)
    e.append(
        gc.expectation(
            "READS follow the override — the home board's doc is not listed",
            r.returncode == 0 and "on-home-board" not in r.stdout,
            f"exit {r.returncode}: {r.stdout.strip()[:200]}",
        )
    )

    r = _run(
        [
            "bash",
            str(board / "handoff"),
            "new",
            "via-override",
            "--title",
            "Filed through the override",
        ],
        target,
        env,
    )
    e.append(
        gc.expectation(
            "WRITES follow it too — a new doc lands on the overridden board",
            (other / "via-override-handoff.md").is_file(),
            f"exit {r.returncode}: {(r.stdout + r.stderr).strip()[-140:]}",
        )
    )
    e.append(
        gc.expectation(
            "and NOT on the dispatcher's own board",
            not (board / "via-override-handoff.md").exists(),
            "home board unchanged",
        )
    )
    e.append(
        gc.expectation(
            "the overridden board's index is the one regenerated",
            (other / "INDEX.md").is_file()
            and "via-override" in (other / "INDEX.md").read_text(),
            "second-board/INDEX.md names it",
        )
    )

    # The home board must still be reachable the moment the override is dropped — an override that
    # left state behind would make it a one-way door.
    r = _handoff(target, "list")
    e.append(
        gc.expectation(
            "dropping the override returns to the home board",
            "on-home-board" in r.stdout and "via-override" not in r.stdout,
            f"out: {r.stdout.strip()[:200]}",
        )
    )
    return e


def grade_script_behavior(target):
    e = []
    doc = Path(target) / HD

    _handoff(target, "new", "bt", "--title", "Backend task")
    e.append(
        gc.expectation(
            "handoff new creates a doc",
            (doc / "bt-handoff.md").is_file(),
            f"bt-handoff.md exists: {(doc / 'bt-handoff.md').is_file()}",
        )
    )

    # The grouped-board scope notice must stay invisible on a FLAT board: it keys off
    # board_is_grouped(), so a plain single-repo board has to behave exactly as it did before.
    r = _handoff(target, "list")
    e.append(
        gc.expectation(
            "flat board list stays silent on stderr (no section notice)",
            r.stderr.strip() == "",
            f"stderr: {r.stderr.strip()[:120]!r}",
        )
    )
    r = _handoff(target, "claim", "ghost-id", "x")
    e.append(
        gc.expectation(
            "flat board still reports an unknown id as no such handoff",
            NO_SUCH in r.stderr,
            f"stderr: {r.stderr.strip()[:120]!r}",
        )
    )

    _handoff(target, "claim", "bt", "on it", session="sess-AAA")
    lease = _lease(target, "bt-handoff")
    e.append(
        gc.expectation(
            "claim writes session= into the lease (defect #1 fixed)",
            "session=sess-AAA" in lease,
            f"lease: {lease!r}",
        )
    )

    deny = _hook(
        target,
        "pretool-edit",
        {"tool_input": {"file_path": str(doc / "bt-handoff.md")}},
        session="sess-BBB",
    )
    e.append(
        gc.expectation(
            "pretool gate DENIES a non-holder editing the doc",
            '"permissionDecision": "deny"' in deny,
            f"out: {deny[:120]!r}",
        )
    )
    allow = _hook(
        target,
        "pretool-edit",
        {"tool_input": {"file_path": str(doc / "bt-handoff.md")}},
        session="sess-AAA",
    )
    e.append(
        gc.expectation(
            "pretool gate ALLOWS the holder (empty output)",
            allow == "",
            f"out: {allow[:120]!r}",
        )
    )

    r = _handoff(target, "release", "bt", "--status", "done")
    e.append(
        gc.expectation(
            "done is REFUSED without --verified-by",
            r.returncode != 0,
            f"exit {r.returncode}: {r.stderr.strip()[:100]}",
        )
    )
    r = _handoff(
        target, "release", "bt", "--status", "done", "--verified-by", "manual: bt.js:1"
    )
    e.append(
        gc.expectation(
            "done with --verified-by archives the doc",
            r.returncode == 0 and (doc / "archive/bt-handoff.md").is_file(),
            f"exit {r.returncode}; archived: {(doc / 'archive/bt-handoff.md').is_file()}",
        )
    )

    _handoff(target, "new", "blk", "--title", "Blocker")
    _handoff(target, "new", "dep", "--title", "Dependent")
    _handoff(target, "claim", "dep")
    r = _handoff(target, "release", "dep", "--status", "blocked")
    e.append(
        gc.expectation(
            "blocked is REFUSED without --blocked-on",
            r.returncode != 0,
            f"exit {r.returncode}",
        )
    )
    _handoff(target, "claim", "dep")
    _handoff(target, "release", "dep", "--status", "blocked", "--blocked-on", "blk")
    dep_txt = (doc / "dep-handoff.md").read_text()
    e.append(
        gc.expectation(
            "blocked_on is recorded in the doc",
            "blocked_on: blk" in dep_txt,
            "blocked_on present: %s" % ("blocked_on: blk" in dep_txt),
        )
    )
    _handoff(target, "claim", "blk")
    r = _handoff(target, "release", "blk", "--status", "done", "--verified-by", "done")
    e.append(
        gc.expectation(
            "closing the blocker surfaces the dependent as unblocked",
            "dep" in r.stdout and "unblocked" in r.stdout.lower(),
            f"stdout: {r.stdout.strip()[:160]!r}",
        )
    )
    ss = _hook(target, "sessionstart", {})
    e.append(
        gc.expectation(
            "sessionstart flags the dependent UNBLOCKED",
            "UNBLOCKED" in ss,
            f"ctx has UNBLOCKED: {'UNBLOCKED' in ss}",
        )
    )

    # auto-reap: an expired lease is cleared at sessionstart
    _handoff(target, "new", "aband", "--title", "Abandoned")
    _handoff(target, "claim", "aband")
    _force_expiry(target, "aband-handoff")
    _hook(target, "sessionstart", {})
    e.append(
        gc.expectation(
            "sessionstart auto-reaps an expired lease",
            not (doc / ".locks/aband-handoff").exists(),
            "lock present: %s" % (doc / ".locks/aband-handoff").exists(),
        )
    )

    # auto-touch: the holder's lease TTL is renewed on posttool-edit
    _handoff(target, "new", "live", "--title", "Live work")
    _handoff(target, "claim", "live", session="sess-AAA")
    _force_expiry(target, "live-handoff")
    _hook(
        target,
        "posttool-edit",
        {"tool_response": {"filePath": str(Path(target) / "src/app.js")}},
        session="sess-AAA",
    )
    exp = ""
    for ln in _lease(target, "live-handoff").splitlines():
        if ln.startswith("expires="):
            exp = ln.split("=", 1)[1]
    e.append(
        gc.expectation(
            "posttool auto-touches the holder's lease (TTL renewed)",
            exp.isdigit() and int(exp) > 100000,
            f"expires={exp}",
        )
    )

    # verify: safe-by-default — a doc's verify: command is NOT executed without opt-in
    _handoff(target, "new", "vt", "--title", "Verify task")
    # inject a verify: command that leaves a marker FILE only if actually executed
    # (printing the command text must NOT count as running it). It is QUOTED and carries a ':',
    # like any real command: unquoted it would break the doc's YAML, and quoting only works
    # because meta() strips one surrounding pair.
    vt = doc / "vt-handoff.md"
    marker = Path(target) / "VERIFY_RAN"
    cmd = f"""sh -c 'echo ran: yes > {marker}'"""
    txt = vt.read_text().replace("status: open", f'status: open\nverify: "{cmd}"', 1)
    vt.write_text(txt)
    _handoff(target, "claim", "vt")
    r = _handoff(
        target,
        "release",
        "vt",
        "--status",
        "done",
        "--verified-by",
        "z",
        "--run-verify",
    )
    e.append(
        gc.expectation(
            "verify: command is NOT auto-run without the install opt-in",
            not marker.exists(),
            f"marker present: {marker.exists()}; stdout: {r.stdout.strip()[:100]!r}",
        )
    )

    # ...and WITH the opt-in it runs — the path that proves a quoted command survives to the shell.
    # Before meta() stripped quotes, this failed with "command not found: \"sh -c '...'\"", so a
    # command could be valid YAML or runnable but never both.
    # The doc is left exactly as `new` writes it, `repos: []` included: that empty list is what
    # doc_is_local() used to read as "belongs to another repo", making --run-verify unreachable
    # for every doc the CLI creates.
    # The opt-in moved from an appended shell line to a JSON key when the board's config became
    # config.json. Written through json so the file stays parseable — the readers now REFUSE a
    # malformed config rather than silently falling back, so a hand-appended line would not just
    # be ignored here, it would fail the whole board.
    _cfg_path = Path(target) / ".agents/handoff/handoff.json"
    _cfg = json.loads(_cfg_path.read_text())
    _cfg["allowVerifyCmd"] = True
    _cfg_path.write_text(json.dumps(_cfg, indent=2, sort_keys=True) + "\n")
    _handoff(target, "new", "vr", "--title", "Verify runs")
    vr = doc / "vr-handoff.md"
    marker2 = Path(target) / "VERIFY_RAN_OPTIN"
    cmd2 = f"""sh -c 'echo ran: yes > {marker2}'"""
    vr.write_text(
        vr.read_text().replace("status: open", f'status: open\nverify: "{cmd2}"', 1)
    )
    e.append(
        gc.expectation(
            "test setup: the doc carries the template's default empty repos list",
            "repos: []" in vr.read_text(),
            f"repos line: {[ln for ln in vr.read_text().splitlines() if ln.startswith('repos')]}",
        )
    )
    _handoff(target, "claim", "vr")
    r = _handoff(
        target,
        "release",
        "vr",
        "--status",
        "done",
        "--verified-by",
        "z",
        "--run-verify",
        allow_verify=True,
    )
    e.append(
        gc.expectation(
            "a QUOTED verify: command runs verbatim under the opt-in (quotes stripped)",
            r.returncode == 0
            and marker2.is_file()
            and marker2.read_text().strip() == "ran: yes",
            f"exit {r.returncode}; marker: {marker2.is_file()}; "
            f"stdout: {r.stdout.strip()[:100]!r}; stderr: {r.stderr.strip()[:100]!r}",
        )
    )
    e.append(
        gc.expectation(
            "the verify: run is recorded in verified_by",
            "[verify: exit 0]" in r.stdout,
            f"stdout: {r.stdout.strip()[:140]!r}",
        )
    )

    # The gate is a security boundary: a doc scoped to OTHER repos is untrusted and must never
    # auto-execute. Block-list syntax is the case that used to fail OPEN — meta() only reads the
    # key's own line, so `repos:` followed by `- other-repo` looked like "unset", i.e. local.
    for hid, repos_yaml, label in (
        ("vf", "repos: [some-other-repo]", "flow list"),
        ("vb", "repos:\n  - some-other-repo", "block list"),
    ):
        _handoff(target, "new", hid, "--title", f"Foreign {label}")
        fdoc = doc / f"{hid}-handoff.md"
        fmark = Path(target) / f"VERIFY_FOREIGN_{hid}"
        fcmd = f"""sh -c 'echo ran > {fmark}'"""
        fdoc.write_text(
            fdoc.read_text()
            .replace("repos: []", repos_yaml, 1)
            .replace("status: open", f'status: open\nverify: "{fcmd}"', 1)
        )
        _handoff(target, "claim", hid)
        r = _handoff(
            target,
            "release",
            hid,
            "--status",
            "done",
            "--verified-by",
            "z",
            "--run-verify",
            allow_verify=True,
        )
        e.append(
            gc.expectation(
                f"verify: is REFUSED for a doc scoped to another repo ({label})",
                not fmark.exists() and "was NOT run" in r.stdout,
                f"marker present: {fmark.exists()}; stdout: {r.stdout.strip()[:120]!r}",
            )
        )

    # --- handoff types: standalone/isolated is gate-exempt --------------------------------
    _handoff(target, "new", "refdoc", "--standalone", "--title", "Reference")
    refdoc = doc / "refdoc-handoff.md"
    e.append(
        gc.expectation(
            "new --standalone writes type: standalone",
            refdoc.is_file() and "type: standalone" in refdoc.read_text(),
            f"exists: {refdoc.is_file()}",
        )
    )
    # the crux: a NON-holder may edit a standalone doc — the pretool gate allows it (empty out)
    allow = _hook(
        target,
        "pretool-edit",
        {"tool_input": {"file_path": str(refdoc)}},
        session="sess-ZZZ",
    )
    e.append(
        gc.expectation(
            "pretool gate ALLOWS editing a standalone doc with no lease",
            allow == "",
            f"out: {allow[:120]!r}",
        )
    )
    # claim refuses a standalone (it is not claimable work)
    rc = _handoff(target, "claim", "refdoc", session="sess-ZZZ")
    e.append(
        gc.expectation(
            "claim REFUSES a standalone handoff",
            rc.returncode != 0,
            f"exit {rc.returncode}: {rc.stderr.strip()[:80]}",
        )
    )
    # standalone retire: done archives WITHOUT --verified-by
    rr = _handoff(target, "release", "refdoc", "--status", "done")
    e.append(
        gc.expectation(
            "standalone release --status done archives without --verified-by",
            rr.returncode == 0 and (doc / "archive/refdoc-handoff.md").is_file(),
            f"exit {rr.returncode}; archived: {(doc / 'archive/refdoc-handoff.md').is_file()}",
        )
    )
    # import brings an existing file onto the board as standalone
    src = Path(target) / "IMPORT_ME.md"
    src.write_text("# Imported\n\nbody\n")
    _handoff(target, "import", str(src), "--id", "imported", "--standalone")
    imp = doc / "imported-handoff.md"
    e.append(
        gc.expectation(
            "import lands a file typed as standalone",
            imp.is_file() and "type: standalone" in imp.read_text(),
            f"exists: {imp.is_file()}",
        )
    )

    # --- id casing: every id is folded to a lowercase-kebab slug --------------------------
    _handoff(target, "new", "RBAC Gap", "--title", "Caps and a space")
    slug = doc / "rbac-gap-handoff.md"
    e.append(
        gc.expectation(
            "new slugifies a spaced, capitalized id",
            slug.is_file(),
            f"rbac-gap-handoff.md exists: {slug.is_file()}",
        )
    )
    e.append(
        gc.expectation(
            "no non-conforming filename is created",
            not list(doc.glob("RBAC*")),
            f"stray: {[p.name for p in doc.glob('RBAC*')]}",
        )
    )
    r = _handoff(target, "new", "RBAC_Gap", "--title", "Underscore spelling")
    e.append(
        gc.expectation(
            "a differently-spelled id collides instead of forking the doc",
            r.returncode != 0 and "already exists" in (r.stdout + r.stderr),
            f"exit {r.returncode}: {(r.stdout + r.stderr).strip()[:100]}",
        )
    )
    r = _handoff(target, "claim", "RBAC-GAP", "case-insensitive lookup")
    e.append(
        gc.expectation(
            "claim resolves an id given in the wrong case",
            r.returncode == 0 and (doc / ".locks/rbac-gap-handoff").exists(),
            f"exit {r.returncode}; lock: {(doc / '.locks/rbac-gap-handoff').exists()}",
        )
    )
    _handoff(target, "release", "rbac-gap", "--status", "open")
    e.append(
        gc.expectation(
            "the generated Activity block is markdownlint-clean (blank line after the heading)",
            "## Activity\n\n- " in slug.read_text(),
            f"tail: {slug.read_text()[-120:]!r}",
        )
    )
    r = _handoff(target, "new", "!!!")
    e.append(
        gc.expectation(
            "an id with nothing alphanumeric is REJECTED",
            r.returncode != 0 and not (doc / "-handoff.md").exists(),
            f"exit {r.returncode}; '-handoff.md' created: {(doc / '-handoff.md').exists()}",
        )
    )

    # legacy fallback: a doc named by a PRE-slug install must stay reachable, not be re-created
    legacy = doc / "Legacy_Doc-handoff.md"
    legacy.write_text(
        "---\nid: Legacy_Doc-handoff\ntitle: Pre-slug doc\ntype: coordination\n"
        "status: open\nseverity: low\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\n\n## Context\n"
    )
    r = _handoff(target, "claim", "Legacy_Doc", "picking up legacy work")
    e.append(
        gc.expectation(
            "claim falls back to a pre-slug filename instead of inventing a slug",
            r.returncode == 0
            and (doc / ".locks/Legacy_Doc-handoff").exists()
            and not (doc / "legacy-doc-handoff.md").exists(),
            f"exit {r.returncode}; lock: {(doc / '.locks/Legacy_Doc-handoff').exists()}; "
            f"invented: {(doc / 'legacy-doc-handoff.md').exists()}",
        )
    )
    r = _handoff(
        target, "release", "Legacy_Doc", "--status", "done", "--verified-by", "grader"
    )
    e.append(
        gc.expectation(
            "a pre-slug doc still archives on done",
            r.returncode == 0 and (doc / "archive/Legacy_Doc-handoff.md").is_file(),
            f"exit {r.returncode}; archived: {(doc / 'archive/Legacy_Doc-handoff.md').is_file()}",
        )
    )

    # --- an unresolvable id must HARD-fail, never half-succeed ------------------------------
    # claim/release resolve the doc inside $( ), where `die` exits only the SUBSHELL; with no
    # `set -e` the command used to sail on with an empty path — minting a lease for a doc that does
    # not exist and spraying `sed: : No such file or directory`, while still exiting 0. The `-handoff`
    # suffix fold makes this easy to hit: `rbac` -> phantom `rbac-handoff`, real doc `rbac-gap-handoff`.
    locks = doc / ".locks"
    before = sorted(p.name for p in locks.glob("*")) if locks.is_dir() else []
    r = _handoff(target, "claim", "rbac", "short id that folds to a phantom")
    out = r.stdout + r.stderr
    after = sorted(p.name for p in locks.glob("*")) if locks.is_dir() else []
    e.append(
        gc.expectation(
            "claim on an unresolvable id exits NONZERO",
            r.returncode != 0,
            f"exit {r.returncode}: {out.strip()[:120]}",
        )
    )
    e.append(
        gc.expectation(
            "claim on an unresolvable id mints NO lease",
            after == before,
            f"locks before={before} after={after}",
        )
    )
    e.append(
        gc.expectation(
            "claim on an unresolvable id emits no sed/grep error spew",
            "No such file or directory" not in out,
            f"out: {out.strip()[:160]}",
        )
    )
    e.append(
        gc.expectation(
            "an unresolvable id names its near miss on the board",
            "rbac-gap-handoff" in out,
            f"out: {out.strip()[:160]}",
        )
    )
    doc_before = slug.read_text()
    r = _handoff(
        target, "release", "rbac", "--status", "done", "--verified-by", "grader"
    )
    out = r.stdout + r.stderr
    e.append(
        gc.expectation(
            "release on an unresolvable id exits NONZERO and mutates nothing",
            r.returncode != 0
            and slug.read_text() == doc_before
            and "No such file or directory" not in out,
            f"exit {r.returncode}; real doc changed: {slug.read_text() != doc_before}; "
            f"out: {out.strip()[:120]}",
        )
    )

    # --- template rendering must survive arbitrary --title/--note text ---------------------
    # These were rendered with `sed "s|PLACEHOLDER_NOTE|$note|"`, so a `|` in the value closed the
    # expression early. The redirect had already truncated the file, so the doc landed ZERO BYTES
    # while the command still reported success. `&` is the other trap: sed expands it to the match.
    _handoff(
        target, "new", "meta1", "--title", "Fix A & B", "--note", "a|b broke the render"
    )
    m1 = doc / "meta1-handoff.md"
    e.append(
        gc.expectation(
            "a '|' in --note does not produce an empty doc",
            m1.is_file() and m1.stat().st_size > 0,
            f"size: {m1.stat().st_size if m1.is_file() else 'absent'}",
        )
    )
    e.append(
        gc.expectation(
            "'|' and '&' survive verbatim into the frontmatter",
            "note: a|b broke the render" in m1.read_text()
            and "title: Fix A & B" in m1.read_text(),
            f"frontmatter: {m1.read_text()[:160]!r}",
        )
    )
    _handoff(target, "new", "meta2", "--standalone", "--title", "Ref | doc")
    _handoff(
        target,
        "new",
        "meta3",
        "--orchestrator",
        "--children",
        "meta1",
        "--title",
        "Bundle | x",
    )
    e.append(
        gc.expectation(
            "standalone and orchestrator templates render the same way",
            (doc / "meta2-handoff.md").stat().st_size > 0
            and "title: Ref | doc" in (doc / "meta2-handoff.md").read_text()
            and (doc / "meta3-handoff.md").stat().st_size > 0
            and "title: Bundle | x" in (doc / "meta3-handoff.md").read_text(),
            f"standalone: {(doc / 'meta2-handoff.md').stat().st_size}; "
            f"orchestrator: {(doc / 'meta3-handoff.md').stat().st_size}",
        )
    )

    # --- titles are colon-free: `title:` is unquoted YAML, so a ':' in the value breaks -----
    # every frontmatter parser that reads the doc (markdown preview included)
    _handoff(target, "new", "ct", "--title", "Handoff: colon title")
    ct = (doc / "ct-handoff.md").read_text()
    e.append(
        gc.expectation(
            "a ':' in --title is folded to an em dash (YAML-safe frontmatter)",
            "title: Handoff — colon title" in ct and "title: Handoff:" not in ct,
            f"frontmatter: {ct[:120]!r}",
        )
    )
    src_colon = Path(target) / "IMPORT_COLON.md"
    src_colon.write_text("# Guide: ports\n\nbody\n")
    _handoff(target, "import", str(src_colon), "--id", "colon-import", "--standalone")
    ci = (doc / "colon-import-handoff.md").read_text()
    e.append(
        gc.expectation(
            "import folds a ':' in the H1-derived title too",
            "title: Guide — ports" in ci,
            f"frontmatter: {ci[:120]!r}",
        )
    )
    # `note:` is the other free-text value new/import write into frontmatter unquoted
    _handoff(target, "new", "cn", "--title", "Colon note", "--note", "see: foo")
    cn = (doc / "cn-handoff.md").read_text()
    e.append(
        gc.expectation(
            "a ':' in --note is folded to an em dash",
            "note: see — foo" in cn and "note: see:" not in cn,
            f"frontmatter: {cn[:160]!r}",
        )
    )

    # --- --blocked-on is validated: an unclosable blocker deadlocks silently ---------------
    _handoff(target, "new", "bo1", "--title", "Blocked one")
    _handoff(target, "new", "bo2", "--title", "Blocked two")
    _handoff(target, "new", "boref", "--standalone", "--title", "Reference blocker")
    _handoff(target, "claim", "bo1")
    r = _handoff(
        target, "release", "bo1", "--status", "blocked", "--blocked-on", "no-such-thing"
    )
    e.append(
        gc.expectation(
            "blocked on a NONEXISTENT handoff is REFUSED (nothing would close it)",
            r.returncode != 0
            and "blocked_on:" not in (doc / "bo1-handoff.md").read_text(),
            f"exit {r.returncode}: {r.stderr.strip()[:110]}",
        )
    )
    r = _handoff(target, "release", "bo1", "--status", "blocked", "--blocked-on", "bo1")
    e.append(
        gc.expectation(
            "blocked on ITSELF is REFUSED",
            r.returncode != 0,
            f"exit {r.returncode}: {r.stderr.strip()[:110]}",
        )
    )
    # "external: ..." stays the documented spelling to TYPE — but it lands in frontmatter as
    # unquoted YAML, so the value is folded on the way in and stored as "external — ...".
    r = _handoff(
        target,
        "release",
        "bo1",
        "--status",
        "blocked",
        "--blocked-on",
        "external: vendor ticket",
    )
    e.append(
        gc.expectation(
            "an external: blocker is still accepted unvalidated, stored colon-free",
            r.returncode == 0
            and "blocked_on: external — vendor ticket"
            in (doc / "bo1-handoff.md").read_text(),
            f"exit {r.returncode}",
        )
    )
    _handoff(target, "claim", "bo1")
    r = _handoff(
        target,
        "release",
        "bo1",
        "--status",
        "blocked",
        "--blocked-on",
        "external — em dash blocker",
    )
    e.append(
        gc.expectation(
            "the already-folded em-dash spelling of an external blocker is accepted too",
            r.returncode == 0
            and "blocked_on: external — em dash blocker"
            in (doc / "bo1-handoff.md").read_text(),
            f"exit {r.returncode}: {r.stderr.strip()[:110]}",
        )
    )
    # a standalone doc IS a legal blocker, and retiring it must announce the dependent — the retire
    # path is newer than the unblock feature and originally skipped surface_unblocked entirely
    _handoff(target, "claim", "bo2")
    _handoff(target, "release", "bo2", "--status", "blocked", "--blocked-on", "boref")
    r = _handoff(target, "release", "boref", "--status", "done")
    e.append(
        gc.expectation(
            "retiring a standalone SURFACES the handoff blocked on it",
            r.returncode == 0 and "bo2-handoff" in r.stdout,
            f"exit {r.returncode}; stdout: {r.stdout.strip()[:160]!r}",
        )
    )

    # --- orchestrator: a bundle index whose progress is DERIVED, never stored -------------
    _handoff(target, "new", "kid-a", "--title", "Child A")
    _handoff(target, "new", "kid-b", "--title", "Child B")
    # third child is deliberately NOT filed — a bundle is often planned before every unit exists
    _handoff(
        target,
        "new",
        "bundle",
        "--orchestrator",
        "--children",
        "kid-a,kid-b,kid-c",
        "--title",
        "The bundle",
    )
    orch = doc / "bundle-handoff.md"
    e.append(
        gc.expectation(
            "new --orchestrator writes type + canonicalized children",
            orch.is_file()
            and "type: orchestrator" in orch.read_text()
            and "kid-a-handoff" in orch.read_text(),
            f"exists: {orch.is_file()}",
        )
    )
    r = _handoff(target, "claim", "bundle")
    e.append(
        gc.expectation(
            "claim REFUSES an orchestrator (its children are the work)",
            r.returncode != 0,
            f"exit {r.returncode}: {r.stderr.strip()[:80]}",
        )
    )
    allow = _hook(
        target,
        "pretool-edit",
        {"tool_input": {"file_path": str(orch)}},
        session="sess-ZZZ",
    )
    e.append(
        gc.expectation(
            "pretool gate ALLOWS editing an orchestrator with no lease",
            allow == "",
            f"out: {allow[:120]!r}",
        )
    )
    lst = _handoff(target, "list").stdout
    e.append(
        gc.expectation(
            "list counts an unfiled child (MISSING), never as progress",
            "0/3 done" in lst and "kid-c-handoff (MISSING)" in lst,
            f"list: {lst[lst.find('Orchestrator'):][:220]!r}",
        )
    )
    # INDEX.md is the generated board humans and AGENTS.md point at; it must agree with `list`.
    # An orchestrator leaking into the Open table reads as an unclaimed task with no lease.
    _handoff(target, "index")
    idx = (doc / "INDEX.md").read_text()
    open_table = idx.split("## Orchestrators")[0]
    e.append(
        gc.expectation(
            "INDEX.md keeps orchestrators OUT of the Open work table",
            "bundle-handoff.md" not in open_table,
            f"open section: {open_table[open_table.find('## Open'):][:220]!r}",
        )
    )
    e.append(
        gc.expectation(
            "INDEX.md renders bundle progress derived from the children",
            "## Orchestrators" in idx
            and "0/3 done" in idx
            and "kid-c-handoff (MISSING)" in idx,
            f"orch section: {idx[idx.find('## Orchestrators'):][:220]!r}",
        )
    )
    r = _handoff(target, "release", "bundle", "--status", "done")
    e.append(
        gc.expectation(
            "bundle done is REFUSED while children are outstanding",
            r.returncode != 0 and not (doc / "archive/bundle-handoff.md").exists(),
            f"exit {r.returncode}: {r.stderr.strip()[:100]}",
        )
    )
    for kid in ("kid-a", "kid-b"):
        _handoff(target, "claim", kid)
        _handoff(target, "release", kid, "--status", "done", "--verified-by", "grader")
    # Read progress while a child is still outstanding: once the last one closes, the bundle
    # closes with it (ADR 0029) and leaves the Orchestrators list.
    lst = _handoff(target, "list").stdout
    e.append(
        gc.expectation(
            "progress tracks children with no edit to the orchestrator doc",
            "2/3 done" in lst and (doc / "bundle-handoff.md").is_file(),
            f"list: {lst[lst.find('Orchestrator'):][:200]!r}",
        )
    )
    _handoff(target, "new", "kid-c", "--title", "Child C")
    _handoff(target, "claim", "kid-c")
    r = _handoff(
        target, "release", "kid-c", "--status", "done", "--verified-by", "grader"
    )
    archived = (doc / "archive/bundle-handoff.md").is_file()
    e.append(
        gc.expectation(
            "bundle closes itself when its last child closes done (ADR 0029)",
            r.returncode == 0 and archived and not (doc / "bundle-handoff.md").exists(),
            f"exit {r.returncode}; archived: {archived}",
        )
    )
    r = _handoff(target, "release", "bundle", "--status", "done")
    e.append(
        gc.expectation(
            "a manual close of the self-closed bundle is refused (a done doc closes once)",
            r.returncode != 0 and archived,
            f"exit {r.returncode}: {r.stderr.strip()[:100]}",
        )
    )

    # --- release drops the lease on EVERY exit path --------------------------------------
    # `claim` refuses standalone and orchestrator docs, so the only way a lease lands on one is
    # reclassifying a doc claimed while it was still coordination — retiring a work item into a
    # reference doc, or promoting it into a bundle index. Both branches of cmd_release `return`
    # early and used to return BEFORE the clear_lock at the function's end, so the lease survived
    # until the TTL reap, clearable by neither `release` (it will not) nor `claim` (it refuses the
    # doc), and the board read as work-in-progress for hours.
    def _retype(hid, new_type, extra_fm=()):
        p = doc / f"{hid}-handoff.md"
        out, done = [], False
        for ln in p.read_text().splitlines():
            if not done and ln.startswith("type: "):
                out.append(f"type: {new_type}")
                out.extend(extra_fm)
                done = True
            else:
                out.append(ln)
        p.write_text("\n".join(out) + "\n")

    for hid, new_type, status, extra_fm in (
        ("conv-ref", "standalone", "open", ()),
        ("conv-retire", "standalone", "done", ()),
        ("conv-bundle", "orchestrator", "open", ("children: [kid-a-handoff]",)),
        ("conv-bundle-done", "orchestrator", "done", ("children: [kid-a-handoff]",)),
    ):
        _handoff(target, "new", hid, "--title", f"Converted to {new_type}")
        _handoff(target, "claim", hid, "claimed while still coordination")
        _retype(hid, new_type, extra_fm)
        r = _handoff(target, "release", hid, "--status", status)
        lock = doc / f".locks/{hid}-handoff"
        e.append(
            gc.expectation(
                f"release --status {status} on a {new_type} doc clears the lease it still held",
                r.returncode == 0 and not lock.exists(),
                f"exit {r.returncode}; lock present: {lock.exists()}; err: {r.stderr.strip()[:80]!r}",
            )
        )

    # The regression the fix must not cause: the coordination path already cleared its lease, and
    # every status has to keep doing so.
    _handoff(target, "new", "lease-blk", "--title", "Blocker for the lease sweep")
    for hid, args in (
        ("lease-open", ("--status", "open")),
        ("lease-blocked", ("--status", "blocked", "--blocked-on", "lease-blk")),
        (
            "lease-done",
            ("--status", "done", "--verified-by", "grader read the live code"),
        ),
    ):
        _handoff(target, "new", hid, "--title", "Coordination work")
        _handoff(target, "claim", hid)
        r = _handoff(target, "release", hid, *args)
        lock = doc / f".locks/{hid}-handoff"
        e.append(
            gc.expectation(
                f"coordination release {args[1]} still clears its lease",
                r.returncode == 0 and not lock.exists(),
                f"exit {r.returncode}; lock present: {lock.exists()}; err: {r.stderr.strip()[:80]!r}",
            )
        )

    # Catch-all over everything this suite produced: no field-by-field expectation can cover a
    # value the CLI learns to write later, and one bad line breaks the whole doc for every parser.
    offenders = sorted(
        o
        for p in [*doc.glob("*-handoff.md"), *(doc / "archive").glob("*-handoff.md")]
        for o in _fm_colon_offenders(p)
    )
    e.append(
        gc.expectation(
            "every doc this suite wrote has YAML-safe frontmatter (no bare ':' in a value)",
            not offenders,
            f"offenders: {offenders[:3]}",
        )
    )
    return e


def grade_layout_migration(target):
    """A board installed FLAT (machinery beside the docs) must migrate to scripts/ + templates/.

    Installs, flattens the result back to the pre-restructure layout (including the old hook command
    path in settings.json), then re-installs and asserts the migration converged: machinery moved,
    nothing left at the root, hook commands rewritten, and — the real regression risk — no duplicated
    hook groups, since "handoff/scripts/hooks.sh" does not contain the old "handoff/hooks.sh" marker.
    """
    e = []
    hd = Path(target) / HD
    settings = Path(target) / CLAUDE_CFG

    _install(target, "--primary", "claude")

    # flatten it back to the old layout. config.sh is NOT part of the flat/scripts migration
    # (it didn't exist pre-restructure and always installs to scripts/), so scripts/ keeps it
    # and stays non-empty — only hooks.sh moves back to the board root.
    (hd / "scripts/hooks.sh").rename(hd / "hooks.sh")
    for tmpl in sorted(
        (hd / "templates").glob("*.md")
    ):  # every template, not a hardcoded pair
        tmpl.rename(hd / tmpl.name)
    (hd / "templates").rmdir()
    settings.write_text(
        settings.read_text().replace("handoff/scripts/hooks.sh", "handoff/hooks.sh")
    )
    e.append(
        gc.expectation(
            "test setup: board is flat again before the migration run",
            (hd / "hooks.sh").is_file() and not (hd / "scripts/hooks.sh").exists(),
            f"flat hooks.sh: {(hd / 'hooks.sh').is_file()}",
        )
    )

    # re-install: this is the migration
    r = _install(target, "--primary", "claude")
    e.append(
        gc.expectation(
            "installer succeeds on a flat board",
            r.returncode == 0,
            f"exit {r.returncode}: {r.stderr.strip()[:120]}",
        )
    )
    e.append(
        gc.expectation(
            "hooks.sh moved into scripts/",
            (hd / "scripts/hooks.sh").is_file() and not (hd / "hooks.sh").exists(),
            f"scripts/hooks.sh: {(hd / 'scripts/hooks.sh').is_file()}; "
            f"stale root copy: {(hd / 'hooks.sh').exists()}",
        )
    )
    e.append(
        gc.expectation(
            "templates moved into templates/",
            (hd / "templates/handoff-doc-template.md").is_file()
            and not (hd / "handoff-doc-template.md").exists(),
            f"templates/: {(hd / 'templates/handoff-doc-template.md').is_file()}; "
            f"stale root copy: {(hd / 'handoff-doc-template.md').exists()}",
        )
    )
    # The board root keeps a file called `handoff` — every wired hook command and README points
    # there — but it is now the dispatcher, and the CLI it execs is vendored under scripts/. Both
    # halves are asserted: a dispatcher with nothing to exec is a board whose lease gate is off.
    e.append(
        gc.expectation(
            "the board root keeps a `handoff` entry point",
            (hd / "handoff").is_file(),
            f"handoff at root: {(hd / 'handoff').is_file()}",
        )
    )
    e.append(
        gc.expectation(
            "and a default install vendors the CLI it dispatches to",
            (hd / "scripts/handoff-cli").is_file(),
            f"scripts/handoff-cli: {(hd / 'scripts/handoff-cli').is_file()}",
        )
    )

    cfg = json.loads(settings.read_text())
    cmds = [
        h.get("command", "")
        for groups in cfg.get("hooks", {}).values()
        for g in groups
        for h in g.get("hooks", [])
    ]
    e.append(
        gc.expectation(
            "every hook command points at the new scripts/hooks.sh path",
            cmds and all("handoff/scripts/hooks.sh" in c for c in cmds),
            f"commands: {cmds}",
        )
    )
    # One entry for each --kind. A fixed count went stale when ADR 0031 added pretool-shell.
    kinds = [m.group(1) for c in cmds for m in re.finditer(r"--kind (\S+)", c)]
    e.append(
        gc.expectation(
            "no duplicated hook groups (old marker was recognized as ours)",
            cmds and len(kinds) == len(cmds) == len(set(kinds)),
            f"{len(cmds)} hook entries, kinds: {kinds}",
        )
    )

    # the migrated board must still WORK, not merely look right
    _handoff(target, "new", "post-migration", "--title", "After the move")
    doc = hd / "post-migration-handoff.md"
    e.append(
        gc.expectation(
            "handoff new still scaffolds from the moved template",
            doc.is_file() and "## Context" in doc.read_text(),
            f"doc: {doc.is_file()}",
        )
    )
    deny = _hook(
        target,
        "pretool-edit",
        {"tool_input": {"file_path": str(hd / "INDEX.md")}},
        session="sess-ZZZ",
    )
    e.append(
        gc.expectation(
            "hooks.sh resolves the board root from scripts/ (gate still fires)",
            '"permissionDecision": "deny"' in deny,
            f"out: {deny[:120]!r}",
        )
    )
    e.append(gc.run_verify_script(VERIFY, target))
    return e


def grade_custom_board_name(_target):
    """A board whose directory is NOT named `handoff` must resolve AND report its wired tool.

    `--handoff-dir` accepts any path, but two checks in verify-setup-handoff.sh recovered the board
    by grepping for a literal `handoff/` inside a hook command string. Point a repo at a board named
    anything else and a completely healthy install came back as `handoff not installed` plus `no
    tool hooks wired` — two hard FAILs, zero real defects. Every installer writes the default name,
    which is exactly why nothing caught it: the existing custom-location case passes
    `--handoff-dir .claude/handoff`, whose basename is still `handoff`.

    Two negative halves stop the fix from being "just widen the pattern", and they do different
    jobs. setup-graph-hooks writes its own `--kind` hook commands into these same config files, so
    coexistence is asserted both ways: wired alongside handoff it must not inflate the count, and
    wired ALONE it must still leave `tool.wired.any` failing. That pair does not by itself pin the
    pattern down — graph-hooks' dispatcher is `.graph-hooks/hook.sh`, singular, so no widening of
    `hooks\.sh` can confuse it. The check that actually discriminates is the third: a FOREIGN
    `scripts/hooks.sh` command carrying no `--kind` flag, which a bare `hooks\.sh` pattern claims
    as handoff wiring and the shape-anchored one does not. That is the hazard merge-hooks.py's
    is_managed() is written against, and the reason both halves of it are required here.

    Self-contained (ignores the passed fixture); cleans up its own temp tree.
    """
    import os
    import shutil
    import tempfile

    e = []
    parent = Path(tempfile.mkdtemp(prefix="handoff-boardname-"))

    def sh(args, cwd):
        return subprocess.run(
            args, cwd=str(cwd), capture_output=True, text=True, env=dict(os.environ)
        )

    def new_repo(name):
        r = parent / name
        r.mkdir()
        sh(["git", "init", "-q"], r)
        sh(["git", "config", "user.email", "t@t.t"], r)
        sh(["git", "config", "user.name", "t"], r)
        (r / "AGENTS.md").write_text("# AGENTS.md\n")
        return r

    def wire_graph(repo):
        return sh(
            [
                "bash",
                str(GRAPH_SETUP),
                str(repo),
                "--tools",
                "claude",
                "--primary",
                "claude",
            ],
            repo,
        )

    try:
        # --- positive: a board named `board`, with graph hooks wired alongside it ---------------
        repo = new_repo("named-board")
        graph = wire_graph(repo)
        r = sh(
            [
                "bash",
                str(SETUP),
                str(repo),
                "--tools",
                "claude",
                "--primary",
                "claude",
                "--handoff-dir",
                ".agents/board",
            ],
            repo,
        )
        e.append(
            gc.expectation(
                "installer succeeds with a --handoff-dir whose basename is not `handoff`",
                r.returncode == 0,
                f"exit {r.returncode}: {r.stderr.strip()[:160]}",
            )
        )
        e.append(gc.file_exists(repo, ".agents/board/scripts/hooks.sh"))
        e.append(
            gc.no_fabrication(repo, HD)
        )  # did not silently fall back to the default name

        proc = subprocess.run(
            ["bash", str(VERIFY), str(repo), "--json"], capture_output=True, text=True
        )
        try:
            resolved = json.loads(proc.stdout).get("board", "")
        except ValueError:
            resolved = ""
        e.append(
            gc.expectation(
                "the verifier RESOLVES a board that is not named `handoff`",
                resolved.endswith("/.agents/board"),
                f"board={resolved or '(no JSON)'}",
            )
        )
        findings = gc.verify_findings(VERIFY, repo)
        e.append(
            gc.finding(
                findings,
                "tool.wired",
                "pass",
                label="and reports the tool wired to it (the half that still grepped `handoff/`)",
            )
        )
        e.append(gc.finding(findings, "tool.primary.hard", "pass"))
        e.append(gc.no_findings_at(findings, "fail"))

        # The graph hooks land in the same .claude/settings.json (ADR 0024). Exactly one config may
        # be claimed as handoff wiring, and the graph groups beside ours must not add a second.
        label = "a graph-hooks config alongside it is NOT claimed as handoff wiring"
        if graph.returncode != 0:
            e.append(
                gc.skipped(label, f"setup-graph-hooks: {graph.stderr.strip()[:160]}")
            )
        else:
            claimed = [f["message"] for f in findings.get("tool.wired", [])]
            e.append(
                gc.expectation(
                    label,
                    len(claimed) == 1 and "settings.local.json" not in claimed[0],
                    f"tool.wired x{len(claimed)}: {claimed}",
                )
            )

        # --- negative: graph hooks and NOTHING else ---------------------------------------------
        # A default-named board, so resolution succeeds and the run actually reaches section 3, with
        # every handoff hook command overwritten. Widening the pattern to a bare `hooks.sh` passes
        # the positive above and fails right here.
        label = "a repo wired ONLY with setup-graph-hooks still reports no handoff tools wired"
        only = new_repo("graph-only")
        sh(
            ["bash", str(SETUP), str(only), "--tools", "claude", "--primary", "claude"],
            only,
        )
        # Drop handoff's claude wiring, keep its board: graph then writes settings.json alone.
        (only / ".claude/settings.json").unlink()
        g2 = wire_graph(only)
        graph_cfg = only / ".claude/settings.json"
        if g2.returncode != 0 or not graph_cfg.is_file():
            e.append(gc.skipped(label, f"setup-graph-hooks: {g2.stderr.strip()[:160]}"))
        else:
            e.append(
                gc.finding(
                    gc.verify_findings(VERIFY, only),
                    "tool.wired.any",
                    "fail",
                    label=label,
                )
            )

        # --- negative: a FOREIGN scripts/hooks.sh, which is what a bare `hooks\.sh` would claim ---
        # Written inline rather than driven from another installer on purpose: what is pinned here
        # is a command that is NOT ours, so unlike a copy of some tool's real output it cannot go
        # stale. No `--kind` is the whole point — that flag is handoff's own protocol.
        alien = new_repo("alien-hooks")
        sh(
            [
                "bash",
                str(SETUP),
                str(alien),
                "--tools",
                "claude",
                "--primary",
                "claude",
            ],
            alien,
        )
        (alien / ".claude/settings.json").write_text(
            json.dumps(
                {
                    "hooks": {
                        "PreToolUse": [
                            {
                                "matcher": "Edit",
                                "hooks": [
                                    {
                                        "type": "command",
                                        "command": "bash .config/somectl/scripts/hooks.sh --event pre-edit",
                                    }
                                ],
                            }
                        ]
                    }
                },
                indent=2,
            )
            + "\n"
        )
        e.append(
            gc.finding(
                gc.verify_findings(VERIFY, alien),
                "tool.wired.any",
                "fail",
                label="another tool's scripts/hooks.sh (no --kind) is NOT claimed as handoff wiring",
            )
        )
        return e
    finally:
        shutil.rmtree(parent, ignore_errors=True)


def grade_cross_repo(_target):
    """Two sibling repos sharing ONE parent board — the shared-board identity regression guard.

    Builds parent/{repo-a,repo-b} + a shared parent/handoff board, installs cross-repo in both, and
    asserts the shared board never bakes one repo's identity (the spec's install-A-then-B flip).
    Self-contained (ignores the passed fixture); cleans up its own temp tree.
    """
    import os
    import shutil
    import tempfile

    e = []
    parent = Path(tempfile.mkdtemp(prefix="handoff-xrepo-"))

    def sh(args, cwd, env_extra=None):
        return subprocess.run(
            args,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            env={**os.environ, **(env_extra or {})},
        )

    try:
        board = parent / "handoff"
        repos = {}
        for name in ("repo-a", "repo-b"):
            r = parent / name
            r.mkdir()
            sh(["git", "init", "-q"], r)
            sh(["git", "config", "user.email", "t@t.t"], r)
            sh(["git", "config", "user.name", "t"], r)
            (r / "AGENTS.md").write_text("# AGENTS.md\n")
            sh(["git", "add", "-A"], r)
            sh(["git", "commit", "-qm", "init"], r)
            repos[name] = r

        def install(r):
            return sh(
                [
                    "bash",
                    str(SETUP),
                    str(r),
                    "--tools",
                    "claude",
                    "--primary",
                    "claude",
                    "--topology",
                    "cross-repo",
                    "--handoff-dir",
                    "../handoff",
                ],
                r,
            )

        for name, r in repos.items():
            res = install(r)
            e.append(
                gc.expectation(
                    f"installer succeeds cross-repo in {name}",
                    res.returncode == 0,
                    f"exit {res.returncode}: {res.stderr.strip()[:120]}",
                )
            )

        cfg = _board_json(board)
        e.append(
            gc.expectation(
                "shared config omits repoName (no last-writer clobber)",
                "repoName" not in cfg and cfg.get("topology") == "cross-repo",
                f"config={cfg!r}",
            )
        )

        for name, r in repos.items():
            rc_path = r / ".agents/handoff.json"
            rc = json.loads(rc_path.read_text()) if rc_path.is_file() else {}
            e.append(
                gc.expectation(
                    f"{name} repo config records its own identity",
                    rc.get("repo") == name,
                    f"repo config={rc!r}",
                )
            )
            s = (r / ".claude/settings.json").read_text()
            e.append(
                gc.expectation(
                    f"{name} hook command carries a --project-dir anchor, not a baked identity",
                    "--project-dir" in s and f"HANDOFF_REPO={name}" not in s,
                    f"--project-dir present: {'--project-dir' in s}; no baked identity: {(f'HANDOFF_REPO={name}') not in s}",
                )
            )
            a = (r / "AGENTS.md").read_text()
            e.append(
                gc.expectation(
                    # One mention is meant: the fallback place for a missing board (ADR 0044).
                    f"{name} AGENTS.md advertises the shared path (../handoff), not .agents/handoff",
                    "../handoff/handoff" in a
                    and ".agents/handoff/handoff" not in a
                    and a.count(".agents/handoff") == 1,
                    f"xrepo path: {'../handoff/handoff' in a}; default path mentions: {a.count('.agents/handoff')}",
                )
            )
            gi = (r / ".gitignore").read_text() if (r / ".gitignore").is_file() else ""
            e.append(
                gc.expectation(
                    f"{name} .gitignore has no inert .locks/ entry",
                    ".locks/" not in gi,
                    f"gitignore={gi!r}",
                )
            )

        # Re-run A: B's identity and the shared config must NOT flip (the exact spec repro).
        install(repos["repo-a"])
        # Through the resolver, not a bare read_text(): the pre-consolidation filename made this
        # line raise FileNotFoundError and take the WHOLE cross-repo eval down — no grading.json
        # was produced at all, so the case read as "not run" rather than "failing".
        rc_b = _repo_json(repos["repo-b"])
        cfg2 = _board_json(board)
        e.append(
            gc.expectation(
                "re-installing repo-a leaves repo-b's identity intact",
                rc_b.get("repo") == "repo-b" and "repoName" not in cfg2,
                f"b-intact repo config: {rc_b!r}; cfg-neutral: {'repoName' not in cfg2}",
            )
        )

        # audience routing: sessionstart in repo-b surfaces only its own docs.
        ho, hk = board / "handoff", board / "scripts/hooks.sh"
        sh(
            [
                "bash",
                str(ho),
                "new",
                "task-a",
                "--audience",
                "repo-a",
                "--title",
                "A task",
            ],
            board,
            {"HANDOFF_REPO": "repo-a"},
        )
        sh(
            [
                "bash",
                str(ho),
                "new",
                "task-b",
                "--audience",
                "repo-b",
                "--title",
                "B task",
            ],
            board,
            {"HANDOFF_REPO": "repo-b"},
        )
        # simulate repo-b's baked hook command env (setup wires both HANDOFF_REPO + HANDOFF_HDPATH)
        ss = subprocess.run(
            ["bash", str(hk), "--kind", "sessionstart", "--tool", "claude"],
            cwd=str(repos["repo-b"]),
            input='{"session_id":"s"}',
            capture_output=True,
            text=True,
            env={
                **os.environ,
                "HANDOFF_REPO": "repo-b",
                "HANDOFF_HDPATH": "../handoff",
            },
        ).stdout
        e.append(
            gc.expectation(
                "sessionstart in repo-b surfaces only its own audience (routing works)",
                "task-b" in ss and "task-a" not in ss,
                f"ss={ss[:160]!r}",
            )
        )
        e.append(
            gc.expectation(
                "sessionstart hint uses the shared board path, not .agents/handoff",
                "../handoff/handoff claim" in ss and ".agents/handoff" not in ss,
                f"xrepo hint: {'../handoff/handoff claim' in ss}",
            )
        )

        # CLI guard: `new` on a shared board with no identity must refuse rather than default.
        r_noid = sh(["bash", str(ho), "new", "orphan", "--title", "no identity"], board)
        e.append(
            gc.expectation(
                "cross-repo `new` without --audience/HANDOFF_REPO is refused",
                r_noid.returncode != 0,
                f"exit {r_noid.returncode}: {r_noid.stderr.strip()[:100]}",
            )
        )

        # Identity precedence on a re-run by hand: --repo-id, else the identity the member
        # repository already records, else its folder's basename. The recorded identity may still
        # sit in the pre-consolidation .agents/handoff.config.json, which merge-hooks.py carries
        # forward — an installer that looked only at .agents/handoff.json fell through to the
        # basename there, and the live value it handed merge-hooks.py overwrote the carried one.
        def repo_id_of(r):
            try:
                return json.loads((r / ".agents/handoff.json").read_text()).get("repo")
            except (OSError, ValueError):
                return None

        legacy = parent / "repo-c"
        legacy.mkdir()
        sh(["git", "init", "-q"], legacy)
        (legacy / "AGENTS.md").write_text("# AGENTS.md\n")
        (legacy / ".agents").mkdir()
        (legacy / ".agents/handoff.config.json").write_text('{"repo": "acme-c"}\n')
        install(legacy)
        e.append(
            gc.expectation(
                "a re-run keeps the identity recorded in the legacy handoff.config.json",
                repo_id_of(legacy) == "acme-c",
                f"repo={repo_id_of(legacy)!r} (folder repo-c)",
            )
        )
        install(legacy)
        e.append(
            gc.expectation(
                "a second re-run keeps it once it lives in handoff.json",
                repo_id_of(legacy) == "acme-c",
                f"repo={repo_id_of(legacy)!r}",
            )
        )
        sh(
            [
                "bash",
                str(SETUP),
                str(legacy),
                "--tools",
                "claude",
                "--primary",
                "claude",
            ]
            + ["--topology", "cross-repo", "--handoff-dir", "../handoff"]
            + ["--repo-id", "acme-renamed"],
            legacy,
        )
        e.append(
            gc.expectation(
                "--repo-id overrides the recorded identity",
                repo_id_of(legacy) == "acme-renamed",
                f"repo={repo_id_of(legacy)!r}",
            )
        )
        return e
    finally:
        shutil.rmtree(parent, ignore_errors=True)


def _scope_notice_expectations(sh, ho, board, tag):
    """A sectioned board must never read as an empty board, nor report a real id as unknown just
    because it sits in another section. This is the reachable path, not a corner one: the AGENTS.md
    block's own documented commands are typed by hand and inherit no HANDOFF_GROUP (only the tool
    hooks carry it), which is how a member repository came to read its own board as empty. Assumes the
    grouped-board scaffold, where `node-drain` exists only in the infra section."""
    e = []
    noscope = {"HANDOFF_REPO": "auth", "HANDOFF_GROUP": ""}
    inscope = {"HANDOFF_REPO": "auth", "HANDOFF_GROUP": "auth"}

    r = sh(["bash", str(ho), "list"], board, noscope)
    e.append(
        gc.expectation(
            f"{tag} list with no group in scope warns instead of looking empty",
            "no HANDOFF_GROUP is set" in r.stderr,
            f"stderr: {r.stderr.strip()[:160]!r}",
        )
    )
    e.append(
        gc.expectation(
            f"{tag} that warning is on stderr, leaving stdout the plain table",
            "HANDOFF_GROUP" not in r.stdout and r.stdout.startswith("ID"),
            f"stdout head: {r.stdout[:60]!r}",
        )
    )
    r = sh(["bash", str(ho), "list"], board, inscope)
    e.append(
        gc.expectation(
            f"{tag} no warning when a section IS in scope",
            r.stderr.strip() == "",
            f"stderr: {r.stderr.strip()[:120]!r}",
        )
    )

    # "no such handoff" for a doc that is merely in another section is actively wrong — the id is
    # real, and that message sends the reader to `list`, which is empty/foreign for the same reason.
    r = sh(["bash", str(ho), "claim", "node-drain", "x"], board, inscope)
    named = "infra section" in r.stderr and NO_SUCH not in r.stderr
    e.append(
        gc.expectation(
            f"{tag} claim on another section's id names that section",
            r.returncode != 0 and named,
            f"stderr: {r.stderr.strip()[:160]!r}",
        )
    )
    r = sh(["bash", str(ho), "claim", "node-drain", "x"], board, noscope)
    e.append(
        gc.expectation(
            f"{tag} claim with no group in scope names the section too",
            r.returncode != 0 and "infra section" in r.stderr,
            f"stderr: {r.stderr.strip()[:160]!r}",
        )
    )
    r = sh(["bash", str(ho), "claim", "totally-made-up", "x"], board, inscope)
    e.append(
        gc.expectation(
            f"{tag} a genuinely unknown id still reports no such handoff",
            NO_SUCH in r.stderr,
            f"stderr: {r.stderr.strip()[:120]!r}",
        )
    )
    return e


def grade_schema_behind(_target):
    """`doc.schema.behind` counts the LIVE section; the archive is reported on its own line.

    Two defects meet here.

    The first was a `continue` written inside a `case` arm: it was meant to skip the current-state
    check for archived docs and instead exited the whole loop iteration, so every archived
    coordination and orchestrator doc also skipped the schema count at the bottom of the loop. On a
    real board it reported "4 of 47 doc(s) predate schema 1" where the true number was 41 -- a
    drift detector hiding drift.

    The second was the fix for the first. With the count accurate, the same board reported "41 of
    49 doc(s) predate schema 1 -- run './handoff migrate'", and running it did nothing for those
    41: `migrate` walks the live section only, and all 41 were archived. An accurate number
    attached to advice that cannot act on it is its own way of teaching people to skip the section.
    So the count is now SPLIT, and `migrate` keeps its scope: archived docs are counted onto
    `board.schema.archive` (a PASS -- a closed doc keeping the shape it was closed in is not a
    to-do), and `doc.schema.behind` warns only for docs migrate can actually reach.

    The four boards are built so the FINDING ID discriminates, never the prose. Asserting the count
    would mean parsing a message, and this harness asserts on ids precisely because prose is
    reworded freely:

      * `archived-coordination` -- the only doc below schema is an archived COORDINATION doc. This
        is the board the `continue` broke: the buggy verifier never reaches its schema check, so it
        counts the doc into NOTHING and `board.schema.archive` never fires. The fixed one reports
        it there. The live section is clean either way, so `doc.schema` all-clear is not what
        separates them -- the archive line is.
      * `archived-standalone` -- the only doc below schema is an archived STANDALONE doc. It never
        enters the case arm, so both versions see it. This is the control: it proves the archive
        line is driven by the doc's LOCATION and not by its type, and that a naive fix which drops
        archived docs from the sweep entirely (rather than routing them) fails here.
      * `live-behind` -- the warn branch, and the reason this case cannot be all-clears. A live doc
        below schema must still raise `doc.schema.behind`; without this board the whole finding
        could be dead code and every other assertion here would still pass. It then runs the very
        command the warning names and asserts the all-clear, which is the assertion the second
        defect above would have failed: advice a check gives has to work when followed.
      * `all-current` -- nothing stripped anywhere, so the all-clear fires and no archive line does.
        A warn is then evidence of a real condition rather than a check that always fires.

    Self-contained; ignores the passed fixture.
    """
    import shutil
    import tempfile

    e = []
    base = Path(tempfile.mkdtemp(prefix="handoff-schema-behind-"))

    def strip_schema(doc: Path) -> bool:
        """Remove the `schema:` frontmatter line, making the doc read as pre-schema (0)."""
        if not doc.is_file():
            return False
        kept = [
            ln
            for ln in doc.read_text().splitlines(True)
            if not ln.startswith("schema:")
        ]
        doc.write_text("".join(kept))
        return True

    def scaffold(name: str) -> Path:
        """A git repo with a board installed and one live doc left at the current schema.

        The live doc matters on every board here: one where EVERYTHING is behind would warn no
        matter which branch ran, and one with no live doc at all cannot show an all-clear.
        """
        repo = base / name
        (repo / "src").mkdir(parents=True)
        (repo / "AGENTS.md").write_text("# AGENTS\n")
        (repo / "src/app.js").write_text("// app\n")
        gc.git_init_commit(repo)
        r = _run(
            ["bash", str(SETUP), str(repo), "--tools", "claude", "--primary", "claude"],
            repo,
        )
        e.append(
            gc.expectation(
                f"[{name}] install scaffolds a board",
                r.returncode == 0,
                f"exit {r.returncode}: {r.stderr.strip()[:120]}",
            )
        )
        _handoff(repo, "new", "live", "--title", "Live doc at the current schema")
        return repo

    try:
        for case, doc_args in (
            ("archived-coordination", []),
            ("archived-standalone", ["--standalone"]),
        ):
            tag = f"[{case}]"
            repo = scaffold(case)
            board = repo / HD
            _handoff(
                repo,
                "new",
                "closed",
                *doc_args,
                "--title",
                "Closed doc, later stripped",
            )
            rel = ["release", "closed", "--status", "done"]
            if not doc_args:  # a coordination doc needs evidence to close
                rel += ["--verified-by", "harness"]
            _handoff(repo, *rel)

            archived = board / "archive/closed-handoff.md"
            e.append(
                gc.expectation(
                    f"{tag} the closed doc archived",
                    archived.is_file(),
                    f"exists: {archived.is_file()}",
                )
            )
            e.append(
                gc.expectation(
                    f"{tag} its schema stamp was stripped",
                    strip_schema(archived),
                    f"stripped: {archived.is_file()}",
                )
            )
            e.append(
                gc.expectation(
                    f"{tag} the live doc still carries schema",
                    "schema:" in (board / "live-handoff.md").read_text(),
                    "live doc frontmatter",
                )
            )

            findings = gc.verify_findings(VERIFY, repo)
            # THE regression assertion. The buggy verifier does not merely miscount the archived
            # coordination doc -- it never reaches the count at all, so this id is simply absent.
            e.append(
                gc.finding(
                    findings,
                    "board.schema.archive",
                    "pass",
                    label=f"{tag} the archived doc below schema is counted onto the archive line",
                )
            )
            # ...and it is NOT folded into the live warning, whose remedy could not reach it.
            e.append(
                gc.expectation(
                    f"{tag} an archived doc alone does not raise the live behind warning",
                    "doc.schema.behind" not in findings,
                    (
                        "doc.schema.behind absent"
                        if "doc.schema.behind" not in findings
                        else f"reported: {findings['doc.schema.behind']}"
                    ),
                )
            )

        # The warn branch, and the advice it gives, end to end.
        behind = scaffold("live-behind")
        board = behind / HD
        _handoff(behind, "new", "stale", "--title", "Live doc, later stripped")
        e.append(
            gc.expectation(
                "[live-behind] the live doc's schema stamp was stripped",
                strip_schema(board / "stale-handoff.md"),
                "stripped",
            )
        )
        findings = gc.verify_findings(VERIFY, behind)
        e.append(
            gc.finding(
                findings,
                "doc.schema.behind",
                "warn",
                label="[live-behind] a live doc below schema still warns",
            )
        )
        e.append(
            gc.expectation(
                "[live-behind] the all-clear does NOT fire while a live doc is behind",
                "doc.schema" not in findings,
                (
                    "doc.schema absent"
                    if "doc.schema" not in findings
                    else f"doc.schema reported: {findings['doc.schema']}"
                ),
            )
        )
        # Run the command the warning names. Before the split this board's archived-doc equivalent
        # warned and migrate left it exactly as it was; the point of the split is that following
        # the advice now clears the finding.
        r = _handoff(behind, "migrate", "--yes")
        e.append(
            gc.expectation(
                "[live-behind] './handoff migrate' -- the command the warning names -- succeeds",
                r.returncode == 0,
                f"exit {r.returncode}: {(r.stderr or r.stdout).strip()[:160]}",
            )
        )
        findings = gc.verify_findings(VERIFY, behind)
        e.append(
            gc.finding(
                findings,
                "doc.schema",
                "pass",
                label="[live-behind] after migrating, the all-clear fires",
            )
        )

        # And the check can still pass on a board where nothing was stripped: the all-clear fires
        # and the archive line stays silent, so neither finding is one that always fires.
        clean = scaffold("all-current")
        _handoff(
            clean, "new", "closed", "--title", "Closed doc, left at the current schema"
        )
        _handoff(
            clean, "release", "closed", "--status", "done", "--verified-by", "harness"
        )
        findings = gc.verify_findings(VERIFY, clean)
        e.append(
            gc.finding(
                findings,
                "doc.schema",
                "pass",
                label="[all-current] every live doc at schema reports the all-clear",
            )
        )
        e.append(
            gc.expectation(
                "[all-current] nothing behind in the archive, so no archive line",
                "board.schema.archive" not in findings,
                (
                    "board.schema.archive absent"
                    if "board.schema.archive" not in findings
                    else f"reported: {findings['board.schema.archive']}"
                ),
            )
        )
        return e
    finally:
        shutil.rmtree(base, ignore_errors=True)


def grade_grouped_board(_target):
    """A multi-group board: two groups co-located as sub-indexed sections + id collisions across
    groups, exercised under BOTH subfolder and prefix layouts. Self-contained (ignores the passed
    fixture); scaffolds boards with `setup-handoff.sh --board-only` and drives the `handoff` CLI +
    hooks.sh directly. Proves the section layer: doc placement, sub-index + roll-up generation,
    section-scoped `list`, collision-free leases, and the section-scoped edit gate."""
    import os
    import shutil
    import tempfile

    e = []
    base = Path(tempfile.mkdtemp(prefix="handoff-grouped-"))

    def sh(args, cwd, env_extra=None):
        return subprocess.run(
            args,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            env={**os.environ, **(env_extra or {})},
        )

    try:
        for layout in ("subfolder", "prefix"):
            tag = f"[{layout}]"
            board = base / layout
            r = sh(
                [
                    "bash",
                    str(SETUP),
                    "--board-only",
                    str(board),
                    "--groups",
                    "auth,infra",
                    "--layout",
                    layout,
                ],
                base,
            )
            e.append(
                gc.expectation(
                    f"{tag} --board-only scaffolds a standalone board",
                    r.returncode == 0,
                    f"exit {r.returncode}: {r.stderr.strip()[:100]}",
                )
            )
            cfg = _board_json(board)
            e.append(
                gc.expectation(
                    f"{tag} board config records groups + layout",
                    cfg.get("groups") == ["auth", "infra"]
                    and cfg.get("groupLayout") == layout,
                    f"config={cfg!r}",
                )
            )
            ho = board / "handoff"

            def newdoc(group, hid, title):
                return sh(
                    ["bash", str(ho), "new", hid, "--title", title],
                    board,
                    {"HANDOFF_REPO": group, "HANDOFF_GROUP": group},
                )

            newdoc("auth", "login-fix", "Login fix")
            newdoc("infra", "node-drain", "Node drain")
            newdoc(
                "infra", "login-fix", "Infra login fix"
            )  # same id, different group — must not clash

            if layout == "subfolder":
                auth_doc = board / "auth" / "login-fix-handoff.md"
                infra_doc = board / "infra" / "login-fix-handoff.md"
                auth_idx = board / "auth" / "INDEX.md"
            else:
                auth_doc = board / "auth--login-fix-handoff.md"
                infra_doc = board / "infra--login-fix-handoff.md"
                auth_idx = board / "INDEX-auth.md"
            e.append(
                gc.expectation(
                    f"{tag} same id in two groups yields two distinct docs (no clash)",
                    auth_doc.is_file() and infra_doc.is_file(),
                    f"auth: {auth_doc.is_file()}, infra: {infra_doc.is_file()}",
                )
            )
            e.append(
                gc.expectation(
                    f"{tag} each group gets its own sub-index",
                    auth_idx.is_file(),
                    f"auth sub-index: {auth_idx.is_file()}",
                )
            )
            rollup = (
                (board / "INDEX.md").read_text()
                if (board / "INDEX.md").is_file()
                else ""
            )
            e.append(
                gc.expectation(
                    f"{tag} board roll-up lists both group sections",
                    "## auth" in rollup and "## infra" in rollup,
                    f"headings: {[ln for ln in rollup.splitlines() if ln.startswith('## ')]}",
                )
            )

            # section-scoped list: auth sees only its own section
            auth_list = sh(
                ["bash", str(ho), "list"],
                board,
                {"HANDOFF_REPO": "auth", "HANDOFF_GROUP": "auth"},
            ).stdout
            e.append(
                gc.expectation(
                    f"{tag} list from auth shows only the auth section",
                    "login-fix" in auth_list and "node-drain" not in auth_list,
                    f"list: {auth_list[:200]!r}",
                )
            )

            # section-scoped edit gate: claim in auth, then a stranger session is denied editing auth's doc
            sh(
                ["bash", str(ho), "claim", "login-fix", "mine"],
                board,
                {
                    "HANDOFF_REPO": "auth",
                    "HANDOFF_GROUP": "auth",
                    "HANDOFF_SESSION_ID": "owner",
                },
            )
            hk = board / "scripts/hooks.sh"
            deny = subprocess.run(
                ["bash", str(hk), "--kind", "pretool-edit", "--tool", "claude"],
                cwd=str(board),
                input=json.dumps(
                    {
                        "session_id": "stranger",
                        "tool_input": {"file_path": str(auth_doc)},
                    }
                ),
                capture_output=True,
                text=True,
                env={**os.environ, "HANDOFF_REPO": "auth", "HANDOFF_GROUP": "auth"},
            ).stdout
            e.append(
                gc.expectation(
                    f"{tag} the edit gate denies a stranger editing a claimed section doc",
                    '"permissionDecision": "deny"' in deny,
                    f"out: {deny[:120]!r}",
                )
            )

            # --blocked-on must resolve within the SECTION. Validating against the board root (which
            # holds no docs under either layout) rejected every blocker, making `blocked` unreachable
            # on a grouped board and pushing everyone onto the "external:" escape hatch, which opts
            # out of the unblock notification entirely.
            newdoc("auth", "blk", "Blocker")
            newdoc("auth", "dep", "Dependent")
            newdoc("infra", "otherblk", "Other-section blocker")
            aenv = {"HANDOFF_REPO": "auth", "HANDOFF_GROUP": "auth"}
            r = sh(
                [
                    "bash",
                    str(ho),
                    "release",
                    "dep",
                    "--status",
                    "blocked",
                    "--blocked-on",
                    "blk",
                ],
                board,
                aenv,
            )
            e.append(
                gc.expectation(
                    f"{tag} --blocked-on resolves a blocker inside the section",
                    r.returncode == 0,
                    f"exit {r.returncode}: {r.stderr.strip()[:120]}",
                )
            )
            r = sh(
                [
                    "bash",
                    str(ho),
                    "release",
                    "dep",
                    "--status",
                    "blocked",
                    "--blocked-on",
                    "nope-not-real",
                ],
                board,
                aenv,
            )
            e.append(
                gc.expectation(
                    f"{tag} --blocked-on still refuses a blocker that does not exist",
                    r.returncode != 0,
                    f"exit {r.returncode}",
                )
            )
            r = sh(
                [
                    "bash",
                    str(ho),
                    "release",
                    "dep",
                    "--status",
                    "blocked",
                    "--blocked-on",
                    "otherblk",
                ],
                board,
                aenv,
            )
            e.append(
                gc.expectation(
                    f"{tag} --blocked-on refuses a blocker in another section",
                    r.returncode != 0,
                    f"exit {r.returncode}",
                )
            )
            r = sh(
                [
                    "bash",
                    str(ho),
                    "release",
                    "blk",
                    "--status",
                    "done",
                    "--verified-by",
                    "grader",
                ],
                board,
                aenv,
            )
            e.append(
                gc.expectation(
                    f"{tag} closing the blocker surfaces the dependent as unblocked",
                    "Now unblocked" in r.stdout,
                    f"out: {r.stdout[-160:]!r}",
                )
            )

            e.extend(_scope_notice_expectations(sh, ho, board, tag))
        return e
    finally:
        shutil.rmtree(base, ignore_errors=True)


def _run_pty(argv, cwd, env_extra, feed, timeout=120):
    """Run a command with a REAL controlling terminal, feeding it `feed` on stdin.

    The migration offer only exists for an interactive human, and `migrate_can_prompt` decides
    that with `[ -t 0 ] && [ -t 1 ]` while the answer is read from `/dev/tty`. A pipe therefore
    proves nothing about it in either direction -- a plain subprocess is indistinguishable from a
    hook, so the whole branch under test would be skipped and every assertion would pass
    vacuously. `pty.fork()` is what gives the child a pty that is also its CONTROLLING terminal,
    which is what makes `/dev/tty` resolve; `openpty` + dup alone would not.

    Returns (exit code, combined output). The pty echoes the fed input back, so assertions read
    substrings rather than whole lines.
    """
    import os
    import pty
    import select

    env = {**os.environ, **env_extra}
    env = {k: v for k, v in env.items() if v is not None}
    pid, fd = pty.fork()
    if pid == 0:  # child: this IS the pty session leader
        try:
            os.chdir(str(cwd))
            os.execvpe(argv[0], argv, env)
        finally:
            os._exit(127)
    if feed:
        os.write(fd, feed.encode())
    out = b""
    while True:
        ready, _, _ = select.select([fd], [], [], timeout)
        if not ready:
            break
        try:
            chunk = os.read(fd, 4096)
        except OSError:  # the slave closed -- normal EOF on a pty
            break
        if not chunk:
            break
        out += chunk
    _, status = os.waitpid(pid, 0)
    os.close(fd)
    return os.waitstatus_to_exitcode(status), out.decode(errors="replace")


def grade_migration_offer(_target):
    """ADR 0003's "Migration is offered, never silent" -- the half that never reached a write.

    Two of the clause's three parts shipped: the hook reports one line and never blocks, and
    `--yes` exists for CI. The third -- "an interactive invocation offers on a write command" --
    did not. Both write gates only ever handled the CLI being BEHIND the thing it writes, where
    the answer is to refuse; the opposite direction, a BOARD behind the CLI, which is the
    direction migration exists for, had no write-path handler at all. A board left at schema 0
    took every claim, release and export without once mentioning that `migrate` was sitting
    there. That is what this case pins, in the three modes the ADR names plus the two that make
    the offer safe.

    Self-contained; ignores the passed fixture. Each mode runs against a genuinely schema-0
    board -- board stamp AND document stamp -- because the board stamp alone is what
    `board_schema()` reads and the document stamp alone is what gives `migrate` work to do.

    The modes:
      * `decline`   -- a tty write offers, and taking `n` still does the write. The offer must
                       never be a gate; a board upgrade is not a reason a claim fails.
      * `accept`    -- taking `y` migrates the board and THEN does the write. One command, both.
      * `noninteractive` -- $HANDOFF_NONINTERACTIVE on a real tty: no prompt, no block. CI sets
                       this precisely so the write is not the thing that hangs.
      * `no tty`    -- a plain pipe (what a hook or a script is): same silence, by the other half
                       of `migrate_can_prompt`.
      * `lease held` -- `migrate` refuses while anyone in the section holds a lease (gate 2), and
                       every `release` holds one by definition. An offer that is guaranteed to
                       fail is how an offer teaches people to answer no, so this one stays quiet.
      * `hook`      -- the already-shipped half, asserted unchanged: one line, exit 0.
    """
    import json as _json
    import shutil
    import tempfile

    e = []
    base = Path(tempfile.mkdtemp(prefix="handoff-migration-offer-"))
    cli_env = {"HANDOFF_SESSION_ID": "sess-OFFER"}
    OFFER = "Migrate the board first?"

    def board_stamp(repo):
        return _board_json(Path(repo) / HD).get("schema")

    def to_schema_0(repo):
        """Put the board back to the pre-schema state, stamp and documents alike."""
        board = Path(repo) / HD
        cfg = board / "handoff.json"
        d = _json.loads(cfg.read_text())
        d["schema"] = 0
        cfg.write_text(_json.dumps(d, indent=2, sort_keys=True) + "\n")
        for doc in board.glob("*-handoff.md"):
            doc.write_text(
                "".join(
                    ln
                    for ln in doc.read_text().splitlines(True)
                    if not ln.startswith("schema:")
                )
            )

    def scaffold(name):
        repo = base / name
        (repo / "src").mkdir(parents=True)
        (repo / "AGENTS.md").write_text("# AGENTS\n")
        (repo / "src/app.js").write_text("// app\n")
        gc.git_init_commit(repo)
        r = _run(
            ["bash", str(SETUP), str(repo), "--tools", "claude", "--primary", "claude"],
            repo,
        )
        e.append(
            gc.expectation(
                f"[{name}] install scaffolds a board",
                r.returncode == 0,
                f"exit {r.returncode}: {r.stderr.strip()[:120]}",
            )
        )
        _handoff(repo, "new", "demo", "--title", "Demo doc")
        to_schema_0(repo)
        e.append(
            gc.expectation(
                f"[{name}] the board reads as schema 0 before the write",
                board_stamp(repo) == 0,
                f"stamp: {board_stamp(repo)}",
            )
        )
        return repo

    def claim_cmd(repo):
        return ["bash", str(Path(repo) / HD / "handoff"), "claim", "demo", "note"]

    def is_claimed(repo):
        return "session=sess-OFFER" in _lease(repo, "demo-handoff")

    try:
        # --- decline: offered, and the write happens anyway --------------------------------
        repo = scaffold("decline")
        code, out = _run_pty(claim_cmd(repo), repo, cli_env, "n\n")
        e.append(
            gc.expectation(
                "[decline] a tty write offers the migration",
                OFFER in out and "schema 0" in out,
                f"out: {out[:200]!r}",
            )
        )
        e.append(
            gc.expectation(
                "[decline] declining does not block the write",
                code == 0 and is_claimed(repo),
                f"exit {code}, claimed: {is_claimed(repo)}",
            )
        )
        e.append(
            gc.expectation(
                "[decline] and nothing was migrated behind the answer",
                board_stamp(repo) == 0,
                f"stamp: {board_stamp(repo)}",
            )
        )

        # --- lease held: quiet, because `migrate` could not run anyway ----------------------
        # `release` is the case that matters -- it is ALWAYS holding the lease it is releasing.
        code, out = _run_pty(
            [
                "bash",
                str(Path(repo) / HD / "handoff"),
                "release",
                "demo",
                "--status",
                "open",
            ],
            repo,
            cli_env,
            "y\n",
        )
        e.append(
            gc.expectation(
                "[lease held] no offer while a lease in this section blocks migrate",
                OFFER not in out,
                f"out: {out[:200]!r}",
            )
        )
        e.append(
            gc.expectation(
                "[lease held] and the release itself still succeeds",
                code == 0 and not is_claimed(repo),
                f"exit {code}, still claimed: {is_claimed(repo)}",
            )
        )

        # --- accept: migrate first, then do the write --------------------------------------
        repo = scaffold("accept")
        code, out = _run_pty(claim_cmd(repo), repo, cli_env, "y\n")
        e.append(
            gc.expectation(
                "[accept] the offer runs the migration",
                board_stamp(repo) == CLI_SCHEMA,
                f"stamp: {board_stamp(repo)}, out: {out[:200]!r}",
            )
        )
        e.append(
            gc.expectation(
                "[accept] the document was migrated too, not only the board stamp",
                f"schema: {CLI_SCHEMA}"
                in (Path(repo) / HD / "demo-handoff.md").read_text(),
                "doc frontmatter",
            )
        )
        e.append(
            gc.expectation(
                "[accept] and the write the user actually typed still happened",
                code == 0 and is_claimed(repo),
                f"exit {code}, claimed: {is_claimed(repo)}",
            )
        )

        # --- non-interactive: no prompt, no block ------------------------------------------
        repo = scaffold("noninteractive")
        code, out = _run_pty(
            claim_cmd(repo), repo, {**cli_env, "HANDOFF_NONINTERACTIVE": "1"}, ""
        )
        e.append(
            gc.expectation(
                "[noninteractive] a tty write with $HANDOFF_NONINTERACTIVE never prompts",
                OFFER not in out,
                f"out: {out[:200]!r}",
            )
        )
        e.append(
            gc.expectation(
                "[noninteractive] and it neither blocks nor migrates",
                code == 0 and is_claimed(repo) and board_stamp(repo) == 0,
                f"exit {code}, claimed: {is_claimed(repo)}, stamp: {board_stamp(repo)}",
            )
        )

        # --- no tty at all: a hook or a script ---------------------------------------------
        repo = scaffold("no-tty")
        r = _handoff(repo, "claim", "demo", "note", session="sess-OFFER")
        out = r.stdout + r.stderr
        e.append(
            gc.expectation(
                "[no tty] a piped write never prompts",
                OFFER not in out,
                f"out: {out[:200]!r}",
            )
        )
        e.append(
            gc.expectation(
                "[no tty] and it neither blocks nor migrates",
                r.returncode == 0 and is_claimed(repo) and board_stamp(repo) == 0,
                f"exit {r.returncode}, claimed: {is_claimed(repo)}, stamp: {board_stamp(repo)}",
            )
        )

        # --- the hook half, unchanged ------------------------------------------------------
        note = _hook(repo, "sessionstart", {}, session="sess-OFFER")
        e.append(
            gc.expectation(
                "[hook] the session banner still reports the drift in one line",
                f"predate schema {CLI_SCHEMA}" in note and "migrate" in note,
                f"note: {note[-200:]!r}",
            )
        )
        e.append(
            gc.expectation(
                "[hook] and it never prompts",
                OFFER not in note,
                f"note: {note[-200:]!r}",
            )
        )
        return e
    finally:
        shutil.rmtree(base, ignore_errors=True)


def _detect_split_board():
    """A current board is recognised as current, and its sectioned docs are counted.

    The classifiers predated the board/binary split: `<board>/handoff` is now a dispatcher shim and
    the CLI lives in `scripts/handoff-cli` (or a user-level install), and a sectioned board keeps its
    docs under `<section>/`. Both used to read as `version=legacy docs=0`, and setup offered to
    migrate a board that needed nothing. Built from the shipped payload files, not from prose.
    """
    top = Path(tempfile.mkdtemp(prefix="detect-split-")).resolve()
    atexit.register(shutil.rmtree, top, True)
    repo = top / "ws" / "repo-a"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    board = top / "ws" / ".agents" / "handoff"
    (board / "scripts").mkdir(parents=True)
    shutil.copy(SKILL / "scripts/payload/dispatcher", board / "handoff")
    shutil.copy(SKILL / "scripts/payload/handoff", board / "scripts" / "handoff-cli")
    (board / "handoff.json").write_text(
        json.dumps(
            {
                "groups": ["acme"],
                "groupLayout": "subfolder",
                "_generated": {"payloadVersion": "setup-handoff 1"},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (board / "INDEX.md").write_text("# Handoffs\n", encoding="utf-8")
    for rel in (
        "acme/one-handoff.md",
        "acme/two-handoff.md",
        "acme/archive/old-handoff.md",
        "acme/INDEX.md",
        "templates/handoff-doc-template.md",
        "briefs/one-handoff.brief.md",
    ):
        p = board / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("---\nid: x\nstatus: open\n---\n", encoding="utf-8")
    out = subprocess.run(
        ["bash", str(DETECT), str(repo)], capture_output=True, text=True
    ).stdout

    # No vendored CLI at all (--no-vendor-cli): the stamp alone still says which era the board is.
    bare = top / "ws2" / ".agents" / "handoff"
    bare.mkdir(parents=True)
    shutil.copy(SKILL / "scripts/payload/dispatcher", bare / "handoff")
    (bare / "handoff.json").write_text(
        json.dumps({"_generated": {"payloadVersion": "setup-handoff 1"}}) + "\n",
        encoding="utf-8",
    )
    repo2 = top / "ws2" / "repo-b"
    repo2.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo2)], check=True)
    out2 = subprocess.run(
        ["bash", str(DETECT), str(repo2)], capture_output=True, text=True
    ).stdout
    return [
        gc.expectation(
            "a split-payload board with a vendored CLI classifies version=current",
            "version=current" in out,
            out[-300:],
        ),
        gc.expectation(
            "its sectioned docs are counted, archive included, templates/briefs/indexes not",
            "docs=3" in out,
            out[-300:],
        ),
        gc.expectation(
            "a dispatcher-only board with a payload stamp is current too",
            "version=current" in out2,
            out2[-300:],
        ),
    ]


def _detect_parent_levels():
    """ADR 0010 — detection scans the repo and two parent levels, and stops on ambiguity.

    Built in a temp tree rather than a fixture, because the parents ARE the scenario: a fixture
    copied into an isolated git root would carry none of them.
    """

    def board(d: Path) -> None:
        d.mkdir(parents=True, exist_ok=True)
        (d / "INDEX.md").write_text("# Handoffs\n", encoding="utf-8")

    def detect(repo: Path, *extra: str) -> str:
        return subprocess.run(
            ["bash", str(DETECT), str(repo), *extra], capture_output=True, text=True
        ).stdout

    top = Path(tempfile.mkdtemp(prefix="detect-levels-")).resolve()
    atexit.register(shutil.rmtree, top, True)
    repo = top / "ws0" / "ws" / "src" / "repo-a"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)

    board(top / "ws0" / ".agents" / "handoff")  # level 3 — out of range by default
    out3 = detect(repo)
    deeper = detect(repo, "--parents", "3")

    board(repo.parent / ".agents" / "handoff")  # ws/src — level 1
    out1 = detect(repo)

    board(top / "ws0" / "ws" / ".agents" / "handoff")  # ws — level 2
    out2 = detect(repo)

    return [
        gc.expectation(
            "a board only at level 3 is not a candidate",
            "CANDIDATES 0" in out3 and "FOUND" not in out3,
            out3[-300:],
        ),
        gc.expectation(
            "--parents 3 is the deeper scan that finds it",
            "level=3" in deeper and "CANDIDATES 1" in deeper,
            deeper[-300:],
        ),
        gc.expectation(
            "a board at ws/src is one parent candidate at level 1",
            "scope=parent" in out1
            and "level=1" in out1
            and "CANDIDATES 1" in out1
            and "AMBIGUOUS" not in out1,
            out1[-300:],
        ),
        gc.expectation(
            "a single outside candidate is proposed for confirmation, not migrated",
            "Propose it and confirm" in out1 and "UPGRADE + MIGRATE" not in out1,
            out1[-300:],
        ),
        gc.expectation(
            "boards at ws/src and ws are two candidates, marked ambiguous",
            "level=1" in out2
            and "level=2" in out2
            and "CANDIDATES 2" in out2
            and "AMBIGUOUS" in out2,
            out2[-300:],
        ),
    ]


def grade(target, eval_id):
    gc.pre_state_hint(HERE, eval_id)
    graded, cleanup = gc.isolated_git_target(target)
    if graded != Path(target).resolve():
        print(
            f"[grade] isolated fixture to its own git root: {graded}", file=sys.stderr
        )
    try:
        return _grade(graded, eval_id)
    finally:
        cleanup()


def _grade(target, eval_id):
    if eval_id == "no-agents-md":
        r = _install(target, "--primary", "claude")
        return [
            gc.expectation(
                "installer REFUSES without AGENTS.md",
                r.returncode != 0,
                f"exit {r.returncode}: {r.stderr.strip()[:120]}",
            ),
            gc.no_fabrication(target, "AGENTS.md"),
            gc.no_fabrication(target, HD),
        ]

    if eval_id == "fresh":
        r = _install(target, "--primary", "claude")
        exps = [
            gc.expectation(
                "installer succeeds on a fresh repo",
                r.returncode == 0,
                f"exit {r.returncode}: {r.stderr.strip()[:120]}",
            )
        ]
        exps.append(gc.run_verify_script(VERIFY, target))
        exps.append(gc.contains(target, "AGENTS.md", "handoff:begin"))
        exps.append(gc.file_exists(target, f"{HD}/handoff"))
        exps.append(gc.file_exists(target, f"{HD}/scripts/hooks.sh"))
        return exps

    if eval_id == "claude-wired":
        exps = [gc.run_verify_script(VERIFY, target)]
        exps.append(
            gc.contains(
                target,
                CLAUDE_CFG,
                "pretool-edit",
                label="claude config has the hard-enforcement pretool deny gate",
            )
        )
        # Idempotency: a clean re-run must leave nothing dirty. --no-vendor-cli because this
        # fixture is the BARE half of the cold-clone pair — it ships the dispatcher and no CLI
        # copy, so a default (vendoring) re-run would add scripts/handoff-cli and read as drift.
        # The flag never removes an existing copy, so this is idempotent on a vendored board too.
        _install(target, "--primary", "claude", "--no-vendor-cli")
        exps.append(gc.git_diff_empty(target))
        return exps

    if eval_id == "advisory-wired":
        exps = [gc.run_verify_script(VERIFY, target)]
        exps.append(
            gc.not_contains(
                target,
                CLAUDE_CFG,
                "pretool-edit",
                label="advisory config has NO pretool deny gate",
            )
        )
        return exps

    if eval_id == "legacy-config":
        # A board still on the sourced shell `config`, with no JSON config at all. The installer
        # must migrate it, and every value must survive: the migration is worthless if it produces
        # a well-formed file with the wrong numbers in it. ttlHours is the one that proves it,
        # because the installer's own default (4) differs from the fixture's (8) -- so a value
        # that survives cannot have come from the default path.
        before = _read_shell_config(target)
        r = _install(target, "--primary", "claude")
        exps = [
            gc.expectation(
                "installer succeeds on a legacy-config board",
                r.returncode == 0,
                f"exit {r.returncode}: {r.stderr.strip()[:120]}",
            )
        ]
        exps.append(gc.run_verify_script(VERIFY, target))
        exps.append(gc.file_exists(target, f"{HD}/handoff.json"))
        exps.append(gc.json_roundtrip(target, f"{HD}/handoff.json"))
        after = _read_json_config(target)
        for key, want in (
            ("ttlHours", before.get("ttlHours")),
            ("topology", before.get("topology")),
        ):
            if want is None:
                continue
            exps.append(
                gc.expectation(
                    f"{key} survived the shell-to-JSON migration",
                    str(after.get(key)) == str(want),
                    f"legacy {key}={want!r} -> json {key}={after.get(key)!r}",
                )
            )
        # The legacy file is SUPERSEDED, not deleted: renamed to `config.superseded` so it can
        # never be read as authoritative again while still being there to recover from if the
        # migration got a value wrong. Asserting both halves — the rename happened AND nothing was
        # destroyed — is the whole claim; asserting only that `config` still exists (what this
        # used to do) now passes exactly when the migration has NOT run.
        exps.append(gc.file_exists(target, f"{HD}/config.superseded"))
        exps.append(
            gc.expectation(
                "the superseded legacy config is no longer readable as authoritative",
                not (Path(target) / HD / "config").exists(),
                f"{HD}/config present: {(Path(target) / HD / 'config').exists()}",
            )
        )
        return exps

    if eval_id == "legacy-install":
        r = _install(target, "--primary", "claude", "--migrate", ".claude/handoff")
        exps = [
            gc.expectation(
                "migration installer succeeds",
                r.returncode == 0,
                f"exit {r.returncode}: {r.stderr.strip()[:120]}",
            )
        ]
        exps.append(gc.file_exists(target, f"{HD}/legacy-open-handoff.md"))
        exps.append(gc.file_exists(target, f"{HD}/archive/legacy-done-handoff.md"))
        exps.append(
            gc.no_fabrication(target, ".claude/handoff")
        )  # legacy dir moved away
        cli = _resolved_cli(target)
        exps.append(
            gc.expectation(
                "the migrated board runs a CLI that writes session= (defect #1 fixed)",
                bool(cli)
                and "session=" in cli.read_text(encoding="utf-8", errors="replace"),
                (
                    f"resolved CLI: {cli}"
                    if cli
                    else "no CLI resolved for the migrated board"
                ),
            )
        )
        exps.append(gc.run_verify_script(VERIFY, target))
        return exps

    if eval_id == "detect":
        out = subprocess.run(
            ["bash", str(DETECT), str(target)], capture_output=True, text=True
        ).stdout
        return (
            [
                gc.expectation(
                    "detects the legacy install location",
                    "FOUND .claude/handoff" in out,
                    out[:200],
                ),
                gc.expectation(
                    "classifies it as a legacy tool-path install",
                    "kind=legacy-toolpath" in out,
                    out[:200],
                ),
                gc.expectation(
                    "flags the defective (pre-session=) version",
                    "version=legacy" in out,
                    out[:200],
                ),
                gc.expectation("counts its docs", "docs=2" in out, out[:200]),
                gc.expectation(
                    "suggests migrating to current/parent/specific",
                    "UPGRADE + MIGRATE" in out
                    and "parent-level" in out
                    and "specific location" in out,
                    out[:300],
                ),
                gc.expectation(
                    "reports one install detected",
                    "Detected: 1 install" in out,
                    out[-120:],
                ),
            ]
            + _detect_parent_levels()
            + _detect_split_board()
        )

    if eval_id == "custom-location":
        r = _install(target, "--primary", "claude", "--handoff-dir", ".claude/handoff")
        exps = [
            gc.expectation(
                "installer succeeds with a custom --handoff-dir",
                r.returncode == 0,
                f"exit {r.returncode}: {r.stderr.strip()[:120]}",
            )
        ]
        exps.append(gc.file_exists(target, ".claude/handoff/handoff"))
        exps.append(
            gc.no_fabrication(target, ".agents/handoff")
        )  # used the custom location, not the default
        exps.append(
            gc.contains(
                target,
                ".gitignore",
                ".claude/handoff/.locks/",
                label="gitignore excludes the custom board's .locks/",
            )
        )
        exps.append(gc.run_verify_script(VERIFY, target))
        return exps

    if eval_id == "script-behavior":
        return grade_script_behavior(target)

    if eval_id == "schema-forward":
        return grade_schema_forward(target)

    if eval_id == "schema-board-ahead":
        return grade_schema_board_ahead(target)

    if eval_id == "payload-downgrade":
        return grade_payload_downgrade(target)

    if eval_id == "cli-unresolvable":
        return grade_cli_unresolvable(target)

    if eval_id == "board-override":
        return grade_board_override(target)

    if eval_id == "layout-migration":
        return grade_layout_migration(target)

    if eval_id == "custom-board-name":
        return grade_custom_board_name(target)

    if eval_id == "cross-repo":
        return grade_cross_repo(target)

    if eval_id == "grouped-board":
        return grade_grouped_board(target)

    if eval_id == "schema-behind":
        return grade_schema_behind(target)

    if eval_id == "migration-offer":
        return grade_migration_offer(target)

    if eval_id == "ignore-detection":
        return grade_ignore_detection(target)

    if eval_id == "external-tracker":
        return grade_external_tracker(target)

    if eval_id == "compact-context":
        return grade_compact_context(target)

    if eval_id == "ruled-out":
        return grade_ruled_out(target)

    if eval_id == "local-board":
        return grade_local_board(target)

    return [gc.run_verify_script(VERIFY, target)]


if __name__ == "__main__":
    code = gc.run_grader(grade, sys.argv[1:])
    if code == 2:
        print(__doc__)
    sys.exit(code)
