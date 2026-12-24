#!/usr/bin/env python3
"""Grader for the x442-setup-skill-routing skill.

Each fixture is a fake $HOME. The grader runs the skill's own deterministic, LLM-free
skill-routing.py under HOME=<fixture>/home, then wraps verify-skill-routing.sh and adds the
assertions a verifier cannot make (idempotency, untouched keys, a hand edit caught). The fixture
is the scratch copy run-evals.py made, so the grader may change it. The real ~/.claude is never
read or written.

Usage:
    python3 grade.py <fixture-dir> [eval_id] [--out grading.json]

`eval_id` is one of the ids in evals/evals.json. Exits 0 iff nothing failed.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(
    0, str(HERE.parents[1] / "skills/engineering/check-skill/scripts/harness")
)
import grade_common as gc  # noqa: E402

REPO = gc.repo_root(HERE)
SCRIPTS = REPO / "skills/engineering/setup-skill-routing/scripts"
VERIFY = SCRIPTS / "verify-skill-routing.sh"
CLI = SCRIPTS / "skill-routing.py"


class Sandbox:
    def __init__(self, fixture: Path):
        self.home = (fixture / "home").resolve()
        # Isolate git config and its default $XDG_CONFIG_HOME/git/ignore, so a global `pack-*`
        # ignore line cannot hide the guard's refusal.
        self.env = {
            **{k: v for k, v in os.environ.items() if k != "XDG_CONFIG_HOME"},
            "HOME": str(self.home),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        self.settings = self.home / ".claude" / "settings.json"
        self.md = self.home / ".claude" / "CLAUDE.md"
        self.repo = self.home / "work" / "repo"
        self.local = self.repo / ".claude" / "settings.local.json"

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-I", str(CLI), *args],
            cwd=self.home,
            env=self.env,
            capture_output=True,
            text=True,
        )

    def verify(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(VERIFY), str(self.home)],
            cwd=self.home,
            env=self.env,
            capture_output=True,
            text=True,
        )

    def files(self) -> dict[str, bytes]:
        return {
            str(p.relative_to(self.home)): p.read_bytes()
            for p in sorted(self.home.rglob("*"))
            if p.is_file() and ".git" not in p.parts
        }


def _sync(box: Sandbox) -> gc.Expectation:
    proc = box.cli("sync")
    return gc.expectation(
        "sync exits 0", proc.returncode == 0, proc.stdout + proc.stderr
    )


def grade_not_configured(fixture: Path) -> list[gc.Expectation]:
    box = Sandbox(fixture)
    proc = box.verify()
    return [
        gc.run_verify_script(VERIFY, box.home, env=box.env),
        gc.expectation(
            "verifier skips layer.none", "[skip] layer.none" in proc.stdout, proc.stdout
        ),
    ]


def grade_fresh_render(fixture: Path) -> list[gc.Expectation]:
    box = Sandbox(fixture)
    subprocess.run(["git", "init", "-q", str(box.repo)], check=True, env=box.env)
    before = json.loads(box.settings.read_text())
    md_before = box.md.read_text()
    out = [_sync(box), gc.run_verify_script(VERIFY, box.home, env=box.env)]
    after = json.loads(box.settings.read_text())
    unowned = {k: v for k, v in after.items() if k != "skillOverrides"}
    out.append(
        gc.expectation("unowned user keys unchanged", unowned == before, str(unowned))
    )
    out.append(
        gc.expectation(
            "user skillOverrides rendered",
            after.get("skillOverrides")
            == {"x442-a": "off", "x442-repair-b": "user-invocable-only"},
            str(after.get("skillOverrides")),
        )
    )
    local = json.loads(box.local.read_text()) if box.local.is_file() else {}
    out.append(
        gc.expectation(
            "place settings.local.json rendered",
            local
            == {
                "skillOverrides": {"acme-c": "off", "x442-a": "on"},
                "enabledPlugins": {"acme-plugin@acme": False},
            },
            str(local),
        )
    )
    md_after = box.md.read_text()
    out.append(
        gc.expectation(
            "CLAUDE.md keeps its text and gains the memory block",
            md_after.startswith(md_before)
            and "Memory: recall uses claude-mem." in md_after,
            md_after,
        )
    )
    return out


def grade_idempotent(fixture: Path) -> list[gc.Expectation]:
    box = Sandbox(fixture)
    out = [_sync(box)]
    before = box.files()
    proc = box.cli("sync")
    out.append(
        gc.expectation(
            "second sync prints no change", "no change" in proc.stdout, proc.stdout
        )
    )
    changed = sorted(
        k for k in set(before) | set(box.files()) if before.get(k) != box.files().get(k)
    )
    out.append(gc.expectation("second sync changes no file", not changed, str(changed)))
    return out


def grade_hand_edit(fixture: Path) -> list[gc.Expectation]:
    box = Sandbox(fixture)
    out = [_sync(box)]
    data = json.loads(box.settings.read_text())
    data["skillOverrides"]["acme-c"] = "off"
    box.settings.write_text(json.dumps(data, indent=2) + "\n")
    proc = box.verify()
    out.append(gc.expectation("verifier exits 1", proc.returncode == 1, proc.stdout))
    out.append(
        gc.expectation(
            "verifier names the hand edit",
            "[FAIL] user.skillOverrides" in proc.stdout and "hand edit" in proc.stdout,
            proc.stdout,
        )
    )
    return out


def _pointer(box: Sandbox) -> Path:
    return box.repo / ".claude" / "skills" / "pack-acme" / "SKILL.md"


def _copilot_local(box: Sandbox) -> Path:
    return box.repo / ".github" / "copilot" / "settings.local.json"


def _git_init(box: Sandbox) -> None:
    subprocess.run(["git", "init", "-q", str(box.repo)], check=True, env=box.env)


def grade_pack_render(fixture: Path) -> list[gc.Expectation]:
    box = Sandbox(fixture)
    _git_init(box)
    out = [_sync(box), gc.run_verify_script(VERIFY, box.home, env=box.env)]
    ptr = _pointer(box)
    text = ptr.read_text() if ptr.is_file() else ""
    member = box.home / ".claude" / "skills" / "acme-c" / "SKILL.md"
    out.append(
        gc.expectation(
            "pointer names the pack, its glob and the member file",
            "name: pack-acme\n" in text
            and '  - "src/**/*.acme"\n' in text
            and str(member) in text,
            text,
        )
    )
    proc = box.cli("sync")
    out.append(
        gc.expectation(
            "second sync prints no change", "no change" in proc.stdout, proc.stdout
        )
    )
    return out


def grade_pack_removal(fixture: Path) -> list[gc.Expectation]:
    box = Sandbox(fixture)
    out = [_sync(box)]
    layer_path = box.home / ".agents" / "skills.json"
    layer = json.loads(layer_path.read_text())
    layer["places"][0]["packs"]["acme"] = False
    layer_path.write_text(json.dumps(layer, indent=2) + "\n")
    out.append(_sync(box))
    ptr = _pointer(box)
    out.append(
        gc.expectation(
            "pointer and its folder are gone",
            not ptr.exists() and not ptr.parent.exists(),
            str(ptr),
        )
    )
    out.append(gc.run_verify_script(VERIFY, box.home, env=box.env))
    return out


def grade_pack_guard(fixture: Path) -> list[gc.Expectation]:
    box = Sandbox(fixture)
    _git_init(box)
    (box.repo / ".gitignore").write_text(".claude/settings.local.json\n")
    proc = box.cli("sync")
    return [
        gc.expectation("sync exits 1", proc.returncode == 1, proc.stdout),
        gc.expectation(
            "sync names the ignore line",
            ".claude/skills/pack-*/" in proc.stdout,
            proc.stdout,
        ),
        gc.expectation(
            "no pointer is written", not _pointer(box).exists(), proc.stdout
        ),
    ]


def grade_copilot_render(fixture: Path) -> list[gc.Expectation]:
    box = Sandbox(fixture)
    _git_init(box)
    out = [_sync(box), gc.run_verify_script(VERIFY, box.home, env=box.env)]
    user = json.loads((box.home / ".copilot" / "settings.json").read_text())
    out.append(
        gc.expectation(
            "user list holds the skill hidden everywhere, and other keys stay",
            user == {"theme": "dark", "disabledSkills": ["acme-d"]},
            str(user),
        )
    )
    path = _copilot_local(box)
    local = json.loads(path.read_text()) if path.is_file() else {}
    out.append(
        gc.expectation(
            "repo list holds the skill hidden only there",
            local == {"disabledSkills": ["acme-c"]},
            str(local),
        )
    )
    before = box.files()
    proc = box.cli("sync")
    out.append(
        gc.expectation(
            "second sync changes nothing",
            "no change" in proc.stdout and box.files() == before,
            proc.stdout,
        )
    )
    return out


def grade_copilot_guard(fixture: Path) -> list[gc.Expectation]:
    box = Sandbox(fixture)
    _git_init(box)
    (box.repo / ".gitignore").write_text(".claude/settings.local.json\n")
    before = box.files()
    proc = box.cli("sync")
    return [
        gc.expectation("sync exits 1", proc.returncode == 1, proc.stdout),
        gc.expectation(
            "sync names the ignore line",
            "**/.github/copilot/settings.local.json" in proc.stdout,
            proc.stdout,
        ),
        gc.expectation("no file is written", box.files() == before, proc.stdout),
    ]


CASES = {
    "not-configured": grade_not_configured,
    "fresh-render": grade_fresh_render,
    "idempotent": grade_idempotent,
    "hand-edit": grade_hand_edit,
    "pack-render": grade_pack_render,
    "pack-removal": grade_pack_removal,
    "pack-guard": grade_pack_guard,
    "copilot-render": grade_copilot_render,
    "copilot-guard": grade_copilot_guard,
}


def grade(target: Path, eval_id: str | None) -> list[gc.Expectation]:
    gc.pre_state_hint(HERE, eval_id)
    case = CASES.get(eval_id)
    if case is None:
        # An id with no grader is a harness defect. Never fall back to a grader that passes.
        return [
            gc.expectation(
                "case %r has a grader" % eval_id,
                False,
                "no grader for case %r in CASES; add one to grade.py" % eval_id,
            )
        ]
    return case(target)


if __name__ == "__main__":
    code = gc.run_grader(grade, sys.argv[1:])
    if code == 2:
        print(__doc__)
    sys.exit(code)
