#!/usr/bin/env python3
"""Grader for the x442-setup-project-tooling skill.

Wraps the skill's bundled verify-project-tooling.sh and adds the per-eval assertions a verifier
cannot make (idempotency, post-state markers). Read-only and LLM-free.

Pre-state vs post-state (same split as setup-graph-hooks' fresh-wired)
----------------------------------------------------------------------
- `scaffolded` is a post-state: a fully wired Node/TS project. Directly gradeable — verify passes
  and the tree stays clean (idempotent).
- `fresh` is a pre-state INPUT: a bare Node project. Grading the raw fixture fails by design (the
  tooling is not there yet); an agent runs setup-project-tooling, and the produced dir is re-graded
  to 0 failed.

The target is isolated to its own git root before grading, because verify-project-tooling.sh
resolves the git toplevel (falling back to $PWD) — a fixture nested inside x442-skills would
otherwise be graded against x442-skills. See grade_common.isolated_git_target.

Usage:
    python3 grade.py <produced-project-dir> [eval_id] [--out grading.json]

`eval_id` is one of the ids in evals/evals.json (scaffolded | unity-scaffolded | rust-scaffolded |
go-scaffolded | vault-scaffolded | fresh | legacy-commitizen). With no eval_id, only the
verifier-wrap assertion runs. Exits 0 iff nothing failed.
"""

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
VERIFY = (
    REPO / "skills/engineering/setup-project-tooling/scripts/verify-project-tooling.sh"
)
VAULT_TOOLING = VERIFY.with_name("vault-tooling.py")
GUARD = REPO / "skills/engineering/setup-secret-guard/scripts/payload"

COMMITLINT_CONFIG = "commitlint.config.mjs"
# The pass-level verifier findings each language post-state fixture must produce.
LANGUAGE_CHECKS = {
    "rust-scaffolded": (
        "rust.module",
        "rust.toolchain_pinned",
        "rust.components",
        "rust.lintstaged",
        "rust.cargo_lock_tracked",
    ),
    "go-scaffolded": ("go.module", "go.tool_pinned", "go.config", "go.lintstaged"),
}
VAULT_CHECKS = (
    "vault.detected",
    "vault.commitlint",
    "vault.hook",
    "vault.devdeps",
    "vault.ignore",
    "vault.raw_bytes",
    "vault.agent_files_hidden",
    "vault.backup_message",
    "vault.root_tooling",
    "gitattributes.eol_lf",
    "gitignore.husky",
    "payload.version",
)
EDITORCONFIG = ".editorconfig"
GITATTRIBUTES = ".gitattributes"


def grade_vault(target: Path) -> list[gc.Expectation]:
    """The verifier passes every vault check, and the script finds nothing to do.

    Both read the settings of the plugins, so a scratch HOME gets a secret scanner.
    """
    with tempfile.TemporaryDirectory() as home:
        for name, where in (("secret-scan", "bin"), ("secret_redact.py", "scripts")):
            folder = Path(home, ".claude", where)
            folder.mkdir(parents=True)
            shutil.copy2(GUARD / name, folder / name)
        env = {**os.environ, "HOME": home}
        findings = gc.verify_findings(VERIFY, target, env=env)
        r = subprocess.run(
            [sys.executable, "-I", str(VAULT_TOOLING), str(target), "--apply"],
            capture_output=True,
            text=True,
            env=env,
        )
    exps = [gc.finding(findings, fid, "pass") for fid in VAULT_CHECKS]
    # A fixture has no installed packages, so the hook is not active in it.
    exps.append(gc.no_findings_at(findings, "warn", ignore={"vault.installed"}))
    exps.append(
        gc.expectation(
            "no section for code is graded",
            not {"package_json.valid", "lintstaged.config", "editorconfig.present"}
            & set(findings),
            ", ".join(sorted(findings)),
        )
    )
    exps.append(
        gc.expectation(
            "a second run finds nothing to do",
            r.returncode == 0 and "has all of its tooling" in r.stdout,
            r.stdout + r.stderr,
        )
    )
    return exps


def grade(target: Path, eval_id: str | None) -> list[gc.Expectation]:
    """Grade in an isolated copy when `target` is nested in a larger repo.

    verify-project-tooling.sh and git_diff_empty resolve the git toplevel; a fixture inside
    x442-skills would otherwise be graded against x442-skills.
    """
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


def _grade(target: Path, eval_id: str | None) -> list[gc.Expectation]:
    exps = [gc.run_verify_script(VERIFY, target)]
    if eval_id == "scaffolded":
        # Post-state: verify green AND the tree stays clean (re-running the skill changes nothing).
        exps.append(gc.git_diff_empty(target))
        exps.append(gc.file_exists(target, COMMITLINT_CONFIG))
        exps.append(gc.file_exists(target, EDITORCONFIG))
        # Git hygiene, the payload stamp and the release-it wiring are all warn-only in the
        # verifier (an unmigrated repo must not fail CI), so run_verify_script above passes
        # whether they fired or not. Assert them on the --json channel: file_exists could only
        # ever say .gitattributes EXISTS, where gitattributes.eol_lf says it actually forces LF —
        # which is the property that keeps a CRLF checkout from breaking the shipped hooks.
        findings = gc.verify_findings(VERIFY, target)
        exps.append(gc.file_exists(target, GITATTRIBUTES))
        exps.append(gc.finding(findings, "gitattributes.eol_lf", "pass"))
        exps.append(gc.finding(findings, "gitignore.husky", "pass"))
        exps.append(gc.finding(findings, "payload.version", "pass"))
        # release-it is optional per profile and this fixture deliberately omits it; everything
        # else advisory must be silent.
        exps.append(gc.no_findings_at(findings, "warn", ignore={"releaseit.present"}))
    elif eval_id == "unity-scaffolded":
        # Post-state: the Unity module applied by hand. The base checks hold as for
        # `scaffolded`, and every section-5b check passes. LFS is declined (the default), so no
        # unity.lfs.* finding may appear at all.
        exps.append(gc.git_diff_empty(target))
        findings = gc.verify_findings(VERIFY, target)
        exps.append(gc.finding(findings, "gitattributes.eol_lf", "pass"))
        exps.append(gc.finding(findings, "gitignore.husky", "pass"))
        for fid in (
            "unity.detected",
            "unity.ignore.Library",
            "unity.ignore.UserSettings",
            "unity.meta_tracked",
            "unity.scripts_tracked",
            "unity.yaml_merge",
            "unity.eol_lf",
            "unity.binary_not_text",
            "unity.manifest",
        ):
            exps.append(gc.finding(findings, fid, "pass"))
        exps.append(gc.no_findings_at(findings, "warn", ignore={"releaseit.present"}))
    elif eval_id in ("rust-scaffolded", "go-scaffolded"):
        # Post-state: the Rust or Go module applied by hand on the common base. Every check of
        # that language's section passes, and nothing advisory fires beyond the optional release-it.
        exps.append(gc.git_diff_empty(target))
        findings = gc.verify_findings(VERIFY, target)
        exps.append(gc.finding(findings, "gitattributes.eol_lf", "pass"))
        exps.append(gc.finding(findings, "gitignore.husky", "pass"))
        exps.append(gc.finding(findings, "payload.version", "pass"))
        for fid in LANGUAGE_CHECKS[eval_id]:
            exps.append(gc.finding(findings, fid, "pass"))
        exps.append(gc.no_findings_at(findings, "warn", ignore={"releaseit.present"}))
    elif eval_id == "vault-scaffolded":
        # Post-state: the vault mode. Its section replaces the sections for code, so nothing asks
        # for a package.json at the root, and the script finds nothing left to do.
        exps += grade_vault(target)
        exps.append(gc.git_diff_empty(target))
    elif eval_id == "fresh":
        # Pre-state: the post-scaffold markers must appear. Both fail on the raw fixture by design.
        exps.append(gc.file_exists(target, COMMITLINT_CONFIG))
    elif eval_id == "legacy-commitizen":
        # Pre-state: after the migration the legacy stack is gone, release-it is wired, and the
        # bare `.husky` ignore rule has become `.husky/_`. All fail on the raw fixture by design.
        findings = gc.verify_findings(VERIFY, target)
        exps.append(gc.file_exists(target, ".release-it.json"))
        exps.append(gc.finding(findings, "legacy.release_tooling", "pass"))
        exps.append(gc.finding(findings, "gitignore.husky", "pass"))
    return exps


if __name__ == "__main__":
    code = gc.run_grader(grade, sys.argv[1:])
    if code == 2:
        print(__doc__)
    sys.exit(code)
