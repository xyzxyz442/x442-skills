#!/usr/bin/env python3
"""Grader for the x442-setup-secret-guard skill.

Wraps the skill's read-only verify-secret-guard.sh (via --json for the stable finding ids) for
environment sanity, and adds what a stateless verifier structurally cannot check: that a
pre-existing file survives an install, that a re-run leaves the tree clean, that a precondition
refusal fabricates nothing, that a divergent payload file is refused and then adopted correctly
-- and, the load-bearing reason this workspace exists, that a planted synthetic credential never
appears in secret-scan's or redact-view's OUTPUT. The verifier only asserts the guard DECIDED
correctly (see its own module docstring); it deliberately never plants a real-shaped value of its
own to check against. This harness does, on fixtures under fixtures/leaks/, so the "never leaks"
property has independent coverage beyond the verifier's built-in self-test.

CRITICAL ENVIRONMENT RULE: the installer's home layer resolves against $SECRET_GUARD_HOME,
falling back to $HOME/.claude. Every subprocess this grader launches sets SECRET_GUARD_HOME
explicitly to a throwaway temp directory -- see _isolated_home() -- so nothing here can ever
read from or write to the operator's real ~/.claude.

Usage: grade.py <fixture-or-produced-dir> <eval-id> [--out grading.json]
"""

import json
import os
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
SKILL = REPO / "skills/engineering/setup-secret-guard"
SETUP = SKILL / "scripts/setup-secret-guard.sh"
VERIFY = SKILL / "scripts/verify-secret-guard.sh"
PAYLOAD = SKILL / "scripts/payload"

# The stable finding ids a fully-wired home layer must report `pass` on. Asserted by id, never by
# message -- ids are the stable contract per verify-secret-guard.sh's own docstring; prose is
# reworded freely and must never be what a grader keys on.
HOME_WIRED_PASS_IDS = (
    "engine.secret_redact.py",
    "engine.secret-file-guard.py",
    "engine.redact-view",
    "engine.secret-scan",
    "payload.version",
    "payload.content",
    "payload.depersonalised",
    "engine.detects",
    "engine.no_false_positive",
    "engine.masks",
    "engine.passthrough",
    "engine.findings_quiet",
    "engine.masks_helm",
    "engine.masks_k8s_secret",
    "guard.rewrites_read",
    "guard.rewrite_runs",
    "guard.rewrites_envrc",
    "guard.rewrites_backup_unresolved",
    # The command the AGENTS.md block tells an agent to run must work as written. The tools are
    # not on PATH by design, so a bare name there is a documentation bug, not a user's problem.
    "docs.invocation",
    # The Read tool returns a file raw, so content-bearing config must prompt -- and clean
    # config must not, or the prompt becomes one people dismiss by reflex.
    "guard.read_tool_asks",
    "guard.read_tool_clean_allowed",
    "guard.denies_extraction",
    "guard.passthrough",
    "guard.consumer_allowed",
    # The over-firing half. A guard that refuses honest commands gets switched off, so a
    # clean COMMAND matters here as much as the clean FILE the leak cases already cover.
    "guard.filter_denied",
    "guard.no_false_deny_downstream",
    "guard.no_rewrite_of_quoted_data",
    "wiring.json_valid",
    "wiring.hook",
    "wiring.hook_matcher",
    "wiring.deny",
    "wiring.allow",
    "selftest.splice-agents-block",
    "selftest.merge-settings",
    # Reads inside an embedded shell (docker/ssh/kubectl exec, multi-line -c scripts). The
    # host's redact-view has no meaning in another filesystem namespace, so these assert the
    # two halves that only work together: guest reads pass through untouched, but a
    # credential-named one asks rather than printing the value into the transcript.
    "guard.embedded.multiline_config",
    "guard.embedded.multiline_credential",
    "guard.embedded.docker_exec",
    "guard.embedded.docker_exec_config",
    "guard.embedded.ssh",
    "guard.embedded.kubectl_exec",
    "guard.embedded.ssh_prefix_not_remote",
    "guard.embedded.compose_exec",
    "guard.embedded.compose_exec_config",
    "guard.embedded.vm_shell",
    "guard.embedded.cloud_ssh_wrapper",
    "guard.host_read_still_rewritten",
    "guard.host_ssh_config_rewritten",
)


# --------------------------------------------------------------------- home-layer isolation


def _isolated_home(seed):
    """Return (home_dir, cleanup) -- a throwaway directory used as SECRET_GUARD_HOME.

    `seed` is either a fixture/produced directory to copy in (the pre-existing home-layer
    state a case starts from) or None for a truly empty home. NEVER the real $HOME/.claude,
    and never touched in place: every eval gets its own temp copy so grading one case cannot
    leak state into another or onto the machine running the grader.
    """
    tmp = tempfile.mkdtemp(prefix="x442-secret-guard-home-")
    dest = Path(tmp) / "home"
    if seed is not None and Path(seed).is_dir():
        shutil.copytree(seed, dest)
    else:
        dest.mkdir(parents=True)
    return dest, (lambda: shutil.rmtree(tmp, ignore_errors=True))


def _env(home_dir, extra=None):
    env = dict(os.environ)
    env["SECRET_GUARD_HOME"] = str(home_dir)
    env.update(extra or {})
    return env


def _run(args, home_dir, extra_env=None):
    return subprocess.run(
        args,
        cwd=str(SKILL),
        capture_output=True,
        text=True,
        env=_env(home_dir, extra_env),
    )


def _install_home(home_dir, *extra):
    return _run(["bash", str(SETUP), "--home", *extra], home_dir)


def _install_repo(repo_dir, home_dir):
    # SECRET_GUARD_HOME is set even here though install_repo never reads it -- the repo layer
    # never resolves the engine -- purely so no invocation in this file is the one that forgot.
    return _run(["bash", str(SETUP), str(repo_dir)], home_dir)


# ------------------------------------------------------------------------------- dispatch


def grade(target, eval_id):
    if eval_id == "home-fresh":
        return _grade_home_fresh(target)
    if eval_id == "home-diverged-adopt":
        return _grade_home_diverged(target)
    if eval_id == "repo-fresh":
        return _grade_repo_fresh(target)
    if eval_id == "repo-precondition-no-agents-md":
        return _grade_repo_precondition(target)
    if eval_id == "leak-dotenv":
        return _grade_leak_dotenv(target)
    if eval_id == "leak-connection-string":
        return _grade_leak_connection_string(target)
    if eval_id == "leak-false-positive":
        return _grade_leak_false_positive(target)
    if eval_id == "leak-helm-values":
        return _grade_leak_structured(
            target,
            "values.yaml",
            secrets=[f"not-a-real-secret-gamma-00{n}" for n in (3, 4, 5, 6)],
            survivors=[
                "repository: ghcr.io/acme/acme-api",
                "value: info",
                "enabled: true",
            ],
        )
    if eval_id == "leak-k8s-secret":
        return _grade_leak_structured(
            target,
            "secret.yaml",
            secrets=[
                "bm90LWEtcmVhbC1zZWNyZXQtZGVsdGEtMDA3",
                "bm90LWEtcmVhbC1zZWNyZXQtZGVsdGEtMDA4",
                "not-a-real-secret-delta-009",
            ],
            survivors=["LOG_LEVEL: info", "kind: Secret", "type: Opaque"],
        )
    if eval_id == "leak-backup-suffix":
        # The same planted values as leak-helm-values, under a name that no longer ends in
        # .yaml. The raw name once routed this to the dotenv grammar and printed it raw.
        return _grade_leak_structured(
            target,
            "values.staging.yaml.pre-rotation.20260101",
            secrets=[f"not-a-real-secret-gamma-00{n}" for n in (3, 4, 5, 6)],
            survivors=[
                "repository: ghcr.io/acme/acme-api",
                "value: info",
                "enabled: true",
            ],
        )
    if eval_id == "leak-helm-false-positive":
        return _grade_leak_false_positive(target, "values.yaml")
    if eval_id == "leak-jsonl-transcript":
        # A transcript stores a printed file as one escaped JSON string per line. No key and
        # no whole string looks secret, so the engine once returned the file verbatim.
        return _grade_leak_structured(
            target,
            "session.jsonl",
            secrets=[f"not-a-real-secret-epsilon-01{n}" for n in (0, 1)],
            survivors=["NODE_ENV=development", "host: db.internal", '"type": "user"'],
        )
    if eval_id == "leak-jsonl-false-positive":
        return _grade_leak_false_positive(target, "session.jsonl")
    if eval_id == "guard-shell-oracle":
        return _grade_guard_shell_oracle()
    return [
        gc.expectation(
            f"eval id '{eval_id}' is recognized", False, "no grader for this id"
        )
    ]


# ---------------------------------------------------------------------------- home: fresh


def _grade_home_fresh(target):
    home, cleanup = _isolated_home(target)
    try:
        proc = _install_home(home)
        exps = [
            gc.expectation(
                "installer exits 0 on a fresh home",
                proc.returncode == 0,
                (proc.stderr or proc.stdout or "").strip()[-300:] or "no output",
            )
        ]
        for rel in (
            "scripts/secret_redact.py",
            "scripts/secret-file-guard.py",
            "bin/redact-view",
            "bin/secret-scan",
            "scripts/.secret-guard.version",
            "settings.json",
        ):
            exps.append(gc.file_exists(home, rel))
        for rel in (
            "scripts/secret-file-guard.py",
            "bin/redact-view",
            "bin/secret-scan",
        ):
            executable = os.access(home / rel, os.X_OK)
            exps.append(
                gc.expectation(
                    f"{rel} is executable", executable, "yes" if executable else "no"
                )
            )

        findings = gc.verify_findings(VERIFY, home, env=_env(home))
        for fid in HOME_WIRED_PASS_IDS:
            exps.append(gc.finding(findings, fid, "pass"))
        exps.append(gc.no_findings_at(findings, "fail"))
        exps.append(gc.run_verify_script(VERIFY, home, env=_env(home)))

        # Idempotency: re-run leaves the home tree clean.
        gc.git_init_commit(home, "post-install baseline")
        proc2 = _install_home(home)
        exps.append(
            gc.expectation(
                "re-run exits 0", proc2.returncode == 0, proc2.stdout.strip()[-200:]
            )
        )
        exps.append(gc.git_diff_empty(home))

        # A viewer that redacts nothing and exits 1, and a scanner that prints the value. Under
        # pipefail the exit code must not hide the leak from the verifier.
        for tool in ("redact-view", "secret-scan"):
            (home / "bin" / tool).write_text(
                '#!/bin/sh\nfor f in "$@"; do :; done\ncat "$f" 2> /dev/null\nexit 1\n'
            )
        findings = gc.verify_findings(VERIFY, home, env=_env(home))
        for fid in ("engine.masks", "engine.masks_k8s_secret", "engine.findings_quiet"):
            exps.append(
                gc.finding(
                    findings,
                    fid,
                    "fail",
                    label=f"{fid} fails for a tool that prints the value and exits 1",
                )
            )
        return exps
    finally:
        cleanup()


# ----------------------------------------------------------------- home: diverged + adopt


def _grade_home_diverged(target):
    home, cleanup = _isolated_home(target)
    try:
        marker = "LOCAL FIX: hand-edited, must not be silently overwritten"
        pre = (home / "scripts/secret_redact.py").read_text()
        exps = [
            gc.expectation(
                "fixture actually seeds a diverged secret_redact.py",
                marker in pre,
                "marker present" if marker in pre else "marker missing from fixture",
            )
        ]

        proc = _install_home(home)
        combined = (proc.stdout or "") + (proc.stderr or "")
        exps.append(
            gc.expectation(
                "installer refuses on divergence without --adopt (exit 3)",
                proc.returncode == 3,
                f"exit {proc.returncode}: {combined.strip()[-200:]}",
            )
        )
        exps.append(
            gc.expectation(
                "refusal names --adopt as the way forward",
                "--adopt" in combined,
                "mentioned" if "--adopt" in combined else "not mentioned",
            )
        )
        post = (home / "scripts/secret_redact.py").read_text()
        exps.append(
            gc.expectation(
                "the diverged file is left untouched on refusal",
                post == pre,
                "unchanged" if post == pre else "OVERWRITTEN despite refusal",
            )
        )
        exps.append(
            gc.expectation(
                "no backup is made before anything was actually overwritten",
                not (home / ".secret-guard-backup").exists(),
                (
                    "absent (correct)"
                    if not (home / ".secret-guard-backup").exists()
                    else "present too early"
                ),
            )
        )
        for rel in (
            "scripts/secret-file-guard.py",
            "bin/redact-view",
            "bin/secret-scan",
        ):
            present = (home / rel).is_file()
            exps.append(
                gc.expectation(
                    f"non-diverging {rel} is still installed despite the refusal",
                    present,
                    "installed" if present else "missing",
                )
            )

        proc2 = _install_home(home, "--adopt")
        exps.append(
            gc.expectation(
                "--adopt proceeds (exit 0)",
                proc2.returncode == 0,
                (proc2.stdout or proc2.stderr).strip()[-200:],
            )
        )
        adopted = (home / "scripts/secret_redact.py").read_bytes()
        shipped = (PAYLOAD / "secret_redact.py").read_bytes()
        exps.append(
            gc.expectation(
                "adopted file now matches the shipped payload byte for byte",
                adopted == shipped,
                f"{len(adopted)} vs {len(shipped)} bytes"
                + (" (match)" if adopted == shipped else " (DIFFER)"),
            )
        )
        backups = (
            list((home / ".secret-guard-backup").rglob("secret_redact.py"))
            if (home / ".secret-guard-backup").is_dir()
            else []
        )
        exps.append(
            gc.expectation(
                "the previous copy was backed up before being replaced",
                bool(backups),
                f"{len(backups)} backup copy(ies) found",
            )
        )
        if backups:
            exps.append(
                gc.expectation(
                    "the backed-up copy is the pre-adopt hand-edited version, not the payload",
                    backups[0].read_text() == pre,
                    (
                        "matches the hand-edited fixture"
                        if backups[0].read_text() == pre
                        else "does not match"
                    ),
                )
            )
        exps.append(
            gc.contains(
                home,
                "settings.json",
                "unrelated-hook.sh",
                label="pre-existing unrelated PreToolUse hook survives adoption",
            )
        )
        exps.append(
            gc.contains(
                home,
                "settings.json",
                "someServer",
                label="pre-existing unrelated settings.json key survives",
            )
        )
        exps.append(
            gc.contains(
                home,
                "settings.json",
                "Read(**/private.txt)",
                label="pre-existing unrelated deny rule survives",
            )
        )
        exps.append(
            gc.contains(
                home,
                "settings.json",
                "Bash(ls:*)",
                label="pre-existing unrelated allow rule survives",
            )
        )
        exps.append(gc.json_roundtrip(home, "settings.json"))

        findings = gc.verify_findings(VERIFY, home, env=_env(home))
        exps.append(gc.finding(findings, "payload.content", "pass"))
        exps.append(gc.no_findings_at(findings, "fail"))
        return exps
    finally:
        cleanup()


# --------------------------------------------------------------------------- repo: fresh


def _grade_repo_fresh(target):
    graded, cleanup_git = gc.isolated_git_target(target)
    home, cleanup_home = _isolated_home(None)
    try:
        proc = _install_repo(graded, home)
        exps = [
            gc.expectation(
                "installer exits 0",
                proc.returncode == 0,
                (proc.stderr or proc.stdout or "").strip()[-200:],
            )
        ]
        exps.append(gc.file_exists(graded, "AGENTS.md"))
        text = (graded / "AGENTS.md").read_text()
        n_begin = text.count("<!-- secret-guard:begin")
        n_end = text.count("<!-- secret-guard:end -->")
        exps.append(
            gc.expectation(
                "AGENTS.md has exactly one managed secret-guard block",
                n_begin == 1 and n_end == 1,
                f"begin={n_begin} end={n_end}",
            )
        )
        exps.append(
            gc.contains(
                graded,
                "AGENTS.md",
                "This paragraph must survive the secret-guard install untouched.",
                label="pre-existing AGENTS.md prose survives",
            )
        )
        exps.append(gc.file_exists(graded, ".agents/secret-guard.json"))
        exps.append(gc.json_roundtrip(graded, ".agents/secret-guard.json"))
        exps.append(gc.contains(graded, ".agents/secret-guard.json", "safe_keys"))
        exps.append(gc.contains(graded, ".agents/secret-guard.json", "paths"))

        gc.git_init_commit(graded, "post-install baseline")
        _install_repo(graded, home)
        exps.append(gc.git_diff_empty(graded))
        return exps
    finally:
        cleanup_home()
        cleanup_git()


# ------------------------------------------------------------------- repo: precondition


def _grade_repo_precondition(target):
    graded, cleanup_git = gc.isolated_git_target(target)
    home, cleanup_home = _isolated_home(None)
    try:
        proc = _install_repo(graded, home)
        combined = (proc.stderr or "") + (proc.stdout or "")
        return [
            gc.expectation(
                "installer refuses without AGENTS.md",
                proc.returncode != 0,
                f"exit {proc.returncode}: {combined.strip()[:200]}",
            ),
            gc.expectation(
                "refusal names the fix (initial-project)",
                "initial-project" in combined,
                combined.strip()[:200] or "no output",
            ),
            gc.no_fabrication(graded, "AGENTS.md"),
            gc.no_fabrication(graded, ".agents/secret-guard.json"),
        ]
    finally:
        cleanup_home()
        cleanup_git()


# ------------------------------------------------------------------------- leak cases
#
# These are the reason this workspace exists. verify-secret-guard.sh proves the guard DECIDES
# correctly using its own synthetic fixture; it deliberately never asserts on a leak because it
# runs read-only in a live environment. This harness plants a distinct, obviously-synthetic
# credential in a realistic file and checks the actual bytes of secret-scan's and redact-view's
# stdout/stderr for it -- the assertion the verifier structurally cannot make.


def _grade_leak_dotenv(target):
    home, cleanup = _isolated_home(None)
    try:
        f = Path(target) / "app.env"
        secret = "not-a-real-secret-alpha-001"
        raw = f.read_text()
        exps = [
            gc.expectation(
                "fixture actually plants the secret value",
                secret in raw,
                "planted" if secret in raw else "MISSING FROM FIXTURE",
            )
        ]
        scan = _run(["python3", str(PAYLOAD / "secret-scan"), str(f)], home)
        exps.append(
            gc.expectation(
                "secret-scan detects the credential (exit 0)",
                scan.returncode == 0,
                f"exit {scan.returncode}",
            )
        )
        scan_out = scan.stdout + scan.stderr
        exps.append(
            gc.expectation(
                "secret-scan's own output never echoes the planted value",
                secret not in scan_out,
                (
                    "absent (correct)"
                    if secret not in scan_out
                    else "LEAKED into secret-scan output"
                ),
            )
        )
        exps.append(
            gc.expectation(
                "the finding names a rule, tab-separated from the file path",
                "\t" in scan.stdout
                and scan.stdout.split("\t", 1)[0] == "credential-shaped-value",
                scan.stdout.strip()[:160] or "(no finding line)",
            )
        )
        view = _run(["python3", str(PAYLOAD / "redact-view"), str(f)], home)
        view_out = view.stdout + view.stderr
        exps.append(
            gc.expectation(
                "redact-view's output never contains the planted value",
                secret not in view_out,
                (
                    "absent (correct)"
                    if secret not in view_out
                    else "LEAKED into redact-view output"
                ),
            )
        )
        exps.append(
            gc.expectation(
                "redact-view carries a stable sha256 fingerprint in place of the value",
                "sha256:" in view.stdout,
                view.stdout.strip()[:160],
            )
        )
        exps.append(
            gc.expectation(
                "the surrounding keys and structure survive the mask",
                "SERVICE=billing" in view.stdout and "API_TIMEOUT=30" in view.stdout,
                view.stdout.strip()[:200],
            )
        )
        return exps
    finally:
        cleanup()


def _grade_leak_connection_string(target):
    home, cleanup = _isolated_home(None)
    try:
        f = Path(target) / "appsettings.json"
        secret = "not-a-real-secret-beta-002"
        raw = f.read_text()
        exps = [
            gc.expectation(
                "fixture actually plants the secret value",
                secret in raw,
                "planted" if secret in raw else "MISSING FROM FIXTURE",
            )
        ]
        scan = _run(["python3", str(PAYLOAD / "secret-scan"), str(f)], home)
        exps.append(
            gc.expectation(
                "secret-scan detects a credential embedded in a connection-string value, "
                "even though no key name in the document looks secret ('AppName', "
                "'Default', 'Logging', 'LogLevel')",
                scan.returncode == 0,
                f"exit {scan.returncode}: {scan.stdout.strip()[:160]}",
            )
        )
        scan_out = scan.stdout + scan.stderr
        exps.append(
            gc.expectation(
                "secret-scan's own output never echoes the planted value",
                secret not in scan_out,
                (
                    "absent (correct)"
                    if secret not in scan_out
                    else "LEAKED into secret-scan output"
                ),
            )
        )
        view = _run(["python3", str(PAYLOAD / "redact-view"), str(f)], home)
        view_out = view.stdout + view.stderr
        exps.append(
            gc.expectation(
                "redact-view masks the embedded credential",
                secret not in view_out,
                (
                    "absent (correct)"
                    if secret not in view_out
                    else "LEAKED into redact-view output"
                ),
            )
        )
        exps.append(
            gc.expectation(
                "redact-view carries a stable sha256 fingerprint in place of the value",
                "sha256:" in view.stdout,
                view.stdout.strip()[:200],
            )
        )
        body = (
            view.stdout.split("\n", 1)[1]
            if view.stdout.startswith("#")
            else view.stdout
        )
        try:
            json.loads(body)
            valid_json = True
        except (ValueError, IndexError):
            valid_json = False
        exps.append(
            gc.expectation(
                "the masked output is still valid JSON (structure preserved, not just blanked)",
                valid_json,
                "parses" if valid_json else "does not parse",
            )
        )
        exps.append(
            gc.expectation(
                "an unrelated value elsewhere in the document is left untouched",
                "acme-billing-service" in view.stdout,
                view.stdout.strip()[:200],
            )
        )
        return exps
    finally:
        cleanup()


def _grade_leak_structured(target, filename, secrets, survivors):
    """A YAML leak whose values are only visible through structure.

    Each planted value sits where a line-local reader cannot see it is a credential: on the
    lines after its key, in a sibling key, or in a document whose `kind` is Secret. The
    viewer once printed exactly this raw while the scanner flagged it, so both are asserted.
    """
    home, cleanup = _isolated_home(None)
    try:
        f = Path(target) / filename
        raw = f.read_text()
        missing = [s for s in secrets if s not in raw]
        exps = [
            gc.expectation(
                "fixture actually plants every secret value",
                not missing,
                "planted" if not missing else f"{len(missing)} MISSING FROM FIXTURE",
            )
        ]
        scan = _run(["python3", str(PAYLOAD / "secret-scan"), str(f)], home)
        exps.append(
            gc.expectation(
                "secret-scan detects the credential (exit 0)",
                scan.returncode == 0,
                f"exit {scan.returncode}",
            )
        )
        scan_out = scan.stdout + scan.stderr
        echoed = [s for s in secrets if s in scan_out]
        exps.append(
            gc.expectation(
                "secret-scan's own output never echoes a planted value",
                not echoed,
                (
                    "absent (correct)"
                    if not echoed
                    else f"{len(echoed)} LEAKED into secret-scan output"
                ),
            )
        )
        view = _run(["python3", str(PAYLOAD / "redact-view"), str(f)], home)
        view_out = view.stdout + view.stderr
        leaked = [s for s in secrets if s in view_out]
        exps.append(
            gc.expectation(
                "redact-view's output contains none of the planted values",
                not leaked,
                (
                    "absent (correct)"
                    if not leaked
                    else f"{len(leaked)} LEAKED into redact-view output"
                ),
            )
        )
        exps.append(
            gc.expectation(
                "redact-view fingerprints each planted value",
                view.stdout.count("sha256:") >= len(secrets),
                f"{view.stdout.count('sha256:')} fingerprint(s) for {len(secrets)} value(s)",
            )
        )
        lost = [s for s in survivors if s not in view.stdout]
        exps.append(
            gc.expectation(
                "ordinary keys and values survive the mask",
                not lost,
                "all survive" if not lost else f"lost: {lost}",
            )
        )
        return exps
    finally:
        cleanup()


def _grade_leak_false_positive(target, filename="config.json"):
    home, cleanup = _isolated_home(None)
    try:
        f = Path(target) / filename
        raw_bytes = f.read_bytes()
        scan = _run(["python3", str(PAYLOAD / "secret-scan"), str(f)], home)
        exps = [
            gc.expectation(
                "an ordinary config is reported clean (exit 1)",
                scan.returncode == 1,
                f"exit {scan.returncode}: {scan.stdout.strip()[:160]}",
            )
        ]
        exps.append(
            gc.expectation(
                "no finding is printed for a clean file",
                scan.stdout.strip() == "",
                (
                    repr(scan.stdout.strip()[:160])
                    if scan.stdout.strip()
                    else "(none, correct)"
                ),
            )
        )
        view = _run(["python3", str(PAYLOAD / "redact-view"), str(f)], home)
        view_bytes = view.stdout.encode("utf-8")
        exps.append(
            gc.expectation(
                "redact-view passes the clean file through byte-identical",
                view_bytes == raw_bytes,
                (
                    "byte-identical"
                    if view_bytes == raw_bytes
                    else "REWRITTEN despite nothing to mask"
                ),
            )
        )
        return exps
    finally:
        cleanup()


# ---------------------------------------------------------------- guard: shell oracle

ORACLE = SKILL / "scripts/test-guard-shell-oracle.py"
# The oracle must judge more than this many commands, or a green run proves little.
ORACLE_FLOOR = 1000


def _grade_guard_shell_oracle():
    """Run the generated, shell-judged test of the guard once and report its summary.

    The oracle builds commands from reads, wrappers, prefixes and suffixes, and lets bash
    decide which ones print a synthetic value. The guard must ask, deny or rewrite each of
    those. It needs no fixture: it makes its own temporary folder and sets HOME to it.
    """
    home, cleanup = _isolated_home(None)
    try:
        run = _run(["python3", "-I", str(ORACLE)], home)
        counts = {}
        for line in run.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] in ("judged", "skipped", "failed"):
                if parts[1].isdigit():
                    counts[parts[0]] = int(parts[1])
        summary = " / ".join(
            f"{k} {counts[k]}" for k in ("judged", "skipped", "failed") if k in counts
        )
        failed = [ln.strip() for ln in run.stdout.splitlines() if "FAIL" in ln]
        return [
            gc.expectation(
                "every command that prints a value in bash is asked, denied or rewritten",
                run.returncode == 0,
                (
                    f"exit 0: {summary}"
                    if run.returncode == 0
                    else f"exit {run.returncode}: {summary}; {'; '.join(failed)[:300]}"
                ),
            ),
            gc.expectation(
                f"the test judged more than {ORACLE_FLOOR} commands",
                counts.get("judged", 0) > ORACLE_FLOOR,
                summary or "no summary printed",
            ),
        ]
    finally:
        cleanup()


if __name__ == "__main__":
    code = gc.run_grader(grade, sys.argv[1:])
    if code == 2:
        print(__doc__)
    sys.exit(code)
