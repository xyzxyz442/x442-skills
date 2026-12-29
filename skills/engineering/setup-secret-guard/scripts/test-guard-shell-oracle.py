#!/usr/bin/env python3
"""Generated test of the secret guard, with a real shell as the judge.

Run: python3 test-guard-shell-oracle.py [GUARD_FILE]   (exit 0 = pass)

test-secret-file-guard.py lists shapes by hand, so it only holds shapes that somebody already
found. This test builds commands from five parts and lets bash decide which ones matter:

  command = prefix + wrapper(read) + suffix

For each command:
  1. Run it as written, in a temporary folder with HOME set to that folder. If the synthetic
     value does not print, the command is not a leak. Count it as skipped.
  2. If the value prints, call the guard. The guard must ask, deny or rewrite.
  3. Run the rewritten command. It must not print the value.

A command that fails step 2 or step 3 is a read that reaches the transcript raw. The test
lists those, grouped by read and wrapper, and exits non-zero.

GUARD_FILE is optional. It is the path to a secret-file-guard.py. Its secret_redact.py and
redact-view must sit beside it. Use it to run the test against an old guard.

Bash 3.2 does not parse a case pattern inside a substitution. That command fails to parse, so
the value does not print and the command is skipped. It runs on bash 5. ORACLE_BASH names
another shell.

Every value is synthetic. Nothing here touches a real credential file.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_GUARD = os.path.join(HERE, "payload", "secret-file-guard.py")
BASH = os.environ.get("ORACLE_BASH") or shutil.which("bash") or "bash"

# The test must judge more than this many commands, or it proves little.
MIN_JUDGED = 1000
WORKERS = 8
TIMEOUT = 20

VALUE = "FAKEoracleValue0123456789abcdef"

# Shapes that ADR 0026 puts out of scope. The test names each one and does not fail on it.
# Key: (read name, wrapper name). Value: the reason. A shape belongs here only with a reason
# that cites the ADR.
_GROUP_PIPE = (
    "ADR 0026: a script written inside a group and piped to a shell is not a shape of ordinary "
    "work, and the fix is not free, because the guard does not pair a group with its pipe"
)
OUT_OF_SCOPE = {
    (read, "group-pipe-bash"): _GROUP_PIPE
    for read in ("cat", "head", "tail", "redirect", "clean-first", "continued")
}

# ------------------------------------------------------------------------- the grammar

READS = [
    ("cat", "cat .env"),
    ("head", "head -1 .env"),
    ("tail", "tail -n 1 .env"),
    ("redirect", "cat < .env"),
    ("clean-first", "cat VERSION .env"),
    ("continued", "cat VERSION \\\n.env"),
]

# {R} is the read. {S} is the suffix. A heredoc wrapper puts the suffix on its opener line,
# because text after the closing delimiter is not a suffix.
WRAPPERS = [
    ("none", "{R}{S}"),
    ("sub-bare", "echo $({R}){S}"),
    ("sub-quoted", 'echo "$({R})"{S}'),
    ("backticks", "echo `{R}`{S}"),
    ("assign-echo", 'x=$({R}); echo "$x"{S}'),
    ("subshell", "( {R} ){S}"),
    ("brace-group", "{ {R}; }{S}"),
    ("if", "if true; then {R}; fi{S}"),
    ("for", "for i in 1; do {R}; done{S}"),
    ("while", "while true; do {R}; break; done{S}"),
    ("case-in-sub", "echo $(case x in x) {R};; esac){S}"),
    ("heredoc-unquoted", "cat <<EOF{S}\n$({R})\nEOF"),
    ("heredoc-quoted-bash", "bash <<'EOF'{S}\n{R}\nEOF"),
    ("heredoc-pipe-bash", "cat <<'EOF' | bash{S}\n{R}\nEOF"),
    ("heredoc-pipe-next-line", "cat <<'EOF' |\n{R}\nEOF\nbash{S}"),
    ("group-pipe-bash", "{ cat <<'EOF'\n{R}\nEOF\n} | bash{S}"),
    ("heredoc-nested-script", "bash <<'EOF'{S}\nbash -c '{R}'\nEOF"),
    ("script-single", "bash -c '{R}'{S}"),
    ("script-double", 'bash -c "{R}"{S}'),
    ("script-second-step", "bash -c 'cd . && {R}'{S}"),
    ("herestring-bash", "bash <<< '{R}'{S}"),
    ("after-herestring", "cat <<< hello\n{R}{S}"),
    ("echo-pipe-bash", "echo '{R}' | bash{S}"),
]

PREFIXES = [
    ("none", ""),
    ("param-hash", 'x=abc; echo "${x#a}"; '),
    ("clean-read", "cat VERSION; "),
    ("quoted-string", "echo 'cat .env'; "),
    ("comment-line", "# a note\n"),
]

SUFFIXES = [
    ("none", ""),
    ("comment", " # trailing"),
    ("pipe-cat", " | cat"),
    ("stderr", " 2>&1"),
    ("second-command", "; echo done"),
]


def commands():
    for rn, read in READS:
        for wn, wrap in WRAPPERS:
            for pn, prefix in PREFIXES:
                for sn, suffix in SUFFIXES:
                    body = wrap.replace("{R}", read).replace("{S}", suffix)
                    yield (rn, wn, pn, sn), prefix + body


# ------------------------------------------------------------------------ the judge


def fill_world(d):
    with open(os.path.join(d, ".env"), "w") as f:
        f.write(f"ORACLE_TOKEN={VALUE}\n")
    with open(os.path.join(d, "VERSION"), "w") as f:
        f.write("1.0.0\n")


def run_shell(cmd, world, guard_dir):
    """Run cmd in bash. Return stdout and stderr together, or None when it times out."""
    env = dict(os.environ, HOME=world, SECRET_GUARD_HOME=guard_dir)
    try:
        p = subprocess.run(
            [BASH, "-c", cmd],
            cwd=world,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return None
    return p.stdout + p.stderr


def ask_guard(cmd, guard, world):
    """Return (decision, updated command). The decision is allow, ask, deny or crash."""
    env = dict(os.environ, HOME=world, SECRET_GUARD_HOME=os.path.dirname(guard))
    try:
        p = subprocess.run(
            [sys.executable, guard],
            input=json.dumps(
                {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": world}
            ),
            cwd=world,
            env=env,
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return "crash", None
    if p.returncode != 0:
        return "crash", None
    if not p.stdout.strip():
        return "allow", None
    out = json.loads(p.stdout)["hookSpecificOutput"]
    return out["permissionDecision"], out.get("updatedInput", {}).get("command")


def judge(item, guard, world):
    """Return (key, command, verdict). The verdict is skip, safe or a failure name."""
    key, cmd = item
    guard_dir = os.path.dirname(guard)
    raw = run_shell(cmd, world, guard_dir)
    if raw is None or VALUE not in raw:
        return key, cmd, "skip"
    decision, updated = ask_guard(cmd, guard, world)
    if decision == "crash":
        return key, cmd, "guard-crash"
    if decision in ("ask", "deny"):
        return key, cmd, "safe"
    if updated is None:
        return key, cmd, "raw-allowed"
    again = run_shell(updated, world, guard_dir)
    if again is None or VALUE in again:
        return key, cmd, "rewrite-prints-value"
    return key, cmd, "safe"


def main():
    guard = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_GUARD)
    if not os.path.isfile(guard):
        print(f"no guard file at {guard}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="guard-oracle-") as world:
        fill_world(world)
        items = list(commands())
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            results = list(pool.map(lambda it: judge(it, guard, world), items))

    skipped = sum(1 for _, _, v in results if v == "skip")
    judged = len(results) - skipped
    failures = {}
    excused = {}
    for key, cmd, verdict in results:
        if verdict in ("skip", "safe"):
            continue
        shape = key[:2]
        bucket = excused if shape in OUT_OF_SCOPE else failures
        bucket.setdefault(shape, []).append((key, cmd, verdict))

    print(f"guard: {guard}")
    print(f"shell: {BASH}")
    print(f"generated {len(results)} commands")
    print(f"judged {judged} commands (the value printed when run as written)")
    print(f"skipped {skipped} commands (the value did not print)")
    nfail = sum(len(v) for v in failures.values())
    print(f"failed {nfail} commands in {len(failures)} shapes")
    for shape, rows in sorted(failures.items()):
        verdicts = sorted({v for _, _, v in rows})
        print(
            f"  FAIL read={shape[0]} wrapper={shape[1]}: {len(rows)} commands, {verdicts}"
        )
        _, cmd, _ = rows[0]
        print(f"    e.g. {cmd!r}")
    for shape, rows in sorted(excused.items()):
        print(
            f"  out of scope read={shape[0]} wrapper={shape[1]}: {len(rows)} commands"
            f" -- {OUT_OF_SCOPE[shape]}"
        )

    if judged <= MIN_JUDGED:
        print(f"FAIL: judged {judged} commands; the floor is more than {MIN_JUDGED}")
        return 1
    if failures:
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
