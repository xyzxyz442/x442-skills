"""Git fixtures for the upstream source tests. Real git, temp folders, `acme` names only.

The module sets a clean git environment at import: no user or system config, and a fixed
author and committer. Code that runs git afterwards, such as `sources.git`, inherits it.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

os.environ["GIT_CONFIG_GLOBAL"] = "/dev/null"
os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
os.environ["GIT_AUTHOR_NAME"] = "Acme Tester"
os.environ["GIT_AUTHOR_EMAIL"] = "tester@acme.invalid"
os.environ["GIT_COMMITTER_NAME"] = "Acme Tester"
os.environ["GIT_COMMITTER_EMAIL"] = "tester@acme.invalid"


def run(cwd: Path, *args: str) -> str:
    p = subprocess.run(
        ["git", "-C", str(cwd)] + list(args),
        capture_output=True,
        text=True,
        check=True,
    )
    return p.stdout.strip()


def commit(clone: Path, files: dict, message: str = "change") -> str:
    """Write `files` (relative path -> text), commit them, and return the new SHA."""
    for rel, text in files.items():
        f = clone / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    run(clone, "add", "-A")
    run(clone, "commit", "-q", "-m", message)
    return run(clone, "rev-parse", "HEAD")


def tag(clone: Path, name: str) -> None:
    run(clone, "tag", name)


def second_clone(bare: Path, dest: Path) -> Path:
    """Clone the bare repo again, so a test can push as another person."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "clone", "-q", str(bare), str(dest)], check=True, capture_output=True
    )
    return dest


def make_source(
    tmp: Path, owner: str = "acme", repo: str = "skills", github: bool = True
) -> tuple:
    """Make `tmp/OWNER/REPO.git` (bare) and a clone of it with one commit on `main`.

    The clone sits at `tmp/clones/OWNER/REPO` and tracks `origin/main`. Returns (clone, bare).
    With `github` the origin URL reads `https://github.com/OWNER/REPO.git`, and a local
    `insteadOf` rule sends every fetch and push to the bare repo, so nothing leaves the machine.
    Without it the origin is the bare repo path, which is not a GitHub origin.
    """
    bare = tmp / owner / (repo + ".git")
    bare.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "init", "-q", "--bare", "-b", "main", str(bare)],
        check=True,
        capture_output=True,
    )
    clone = tmp / "clones" / owner / repo
    clone.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "clone", "-q", str(bare), str(clone)], check=True, capture_output=True
    )
    run(clone, "checkout", "-q", "-b", "main")
    commit(clone, {"README.md": "acme\n"}, "initial")
    run(clone, "push", "-q", "-u", "origin", "main")
    if github:
        url = "https://github.com/%s/%s.git" % (owner, repo)
        run(clone, "config", "url.%s.insteadOf" % bare, url)
        run(clone, "remote", "set-url", "origin", url)
    return clone, bare
