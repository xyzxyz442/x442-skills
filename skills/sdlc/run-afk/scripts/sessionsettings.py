"""sessionsettings — the settings file of one run-afk session, and its sub-agent count file.

`write_settings` makes the file that `claude --settings` reads: the deny rules that stop a session
from publishing, and the hook that counts the `Agent` calls and denies each call above the cap. The
module writes new files for each session and never reads one.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from afkconfig import Config

CAP_HOOK = Path(__file__).resolve().parent / "agent-cap.py"
COUNT_FILE = "agent-count"

# The settings file of a session denies these, so a session cannot publish.
DENY = (
    "Bash(git push)",
    "Bash(git push *)",
    "Bash(gh pr *)",
    "Bash(gh release *)",
    "Bash(npm publish *)",
    "Bash(pnpm publish *)",
    "Bash(yarn publish *)",
    "Bash(cargo publish *)",
    "Bash(uv publish *)",
    "Bash(pnpm run release*)",
)


# A review session reads and runs, and it never changes the work.
DENY_EDITS = ("Edit", "Write", "NotebookEdit")


def write_settings(
    dest: Path, cfg: Config, *, agents: int | None = None, read_only: bool = False
) -> Path:
    """Write the settings file of one session at dest, mode 600, and reset its sub-agent count.

    `agents` is the sub-agent cap when it is not the one of the config. `read_only` also denies the
    edit tools. `Bash` stays, because a review runs checks, so the caller compares the tree after.
    It also turns off the plugins of `reviewPluginsOff`: a memory plugin would hand the notes of the
    build session to the review.

    The count file sits next to dest, so each session needs its own folder. The hook command holds
    absolute paths only, because it runs in the worktree of the session, with a PATH that may lack
    python3. An exit code of 127 does not block a call, so a bare `python3` would let each call pass.
    """
    if not sys.executable:
        raise RuntimeError(
            "cannot write the hook command: the Python interpreter path is unknown"
        )
    dest = dest.absolute()
    dest.parent.mkdir(parents=True, exist_ok=True)
    count = dest.parent / COUNT_FILE
    command = " ".join(
        shlex.quote(word)
        for word in (
            sys.executable,
            "-I",
            str(CAP_HOOK),
            str(count),
            str(cfg.agents_per_session if agents is None else agents),
        )
    )
    settings = {
        "permissions": {"deny": [*DENY, *(DENY_EDITS if read_only else ())]},
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Agent|Task",
                    "hooks": [{"type": "command", "command": command}],
                }
            ]
        },
    }
    if read_only and cfg.review_plugins_off:
        settings["enabledPlugins"] = dict.fromkeys(cfg.review_plugins_off, False)
    _private(count, "")
    _private(dest, json.dumps(settings, indent=2) + "\n")
    return dest


def _private(path: Path, text: str) -> None:
    """Write text to path, which ends up mode 600 whatever the umask or an older file was."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        os.fchmod(fh.fileno(), 0o600)
        fh.write(text)
