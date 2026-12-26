#!/usr/bin/env python3
"""agent-cap — the PreToolUse hook that caps the sub-agents of one run-afk session.

Usage: agent-cap.py COUNT_FILE CAP

Each call appends one line to COUNT_FILE under a lock, so parallel calls count right. A call above
CAP gets the documented deny reply on stdout. An allowed call prints nothing and exits 0, so the
normal permission flow goes on. Any error denies, because a cap that cannot count must not let a
call pass. The count file lives next to the settings file of the session, so each session needs its
own settings folder.
https://code.claude.com/docs/en/hooks
"""

from __future__ import annotations

import fcntl
import json
import sys

sys.dont_write_bytecode = True


def count_call(path: str) -> int:
    """Append one line and return how many lines the file holds now."""
    with open(path, "a+", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        fh.seek(0)
        seen = sum(1 for _ in fh)
        fh.write("1\n")
    return seen + 1


def deny(reason: str) -> None:
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason,
                }
            }
        )
    )


def main(argv: list[str]) -> int:
    try:
        sys.stdin.read()  # the payload is not needed, and a writer should not get a broken pipe
        path, cap = argv[1], int(argv[2])
        if count_call(path) <= cap:
            return 0
        deny(f"The sub-agent cap of this session is {cap}, and it is reached.")
    except Exception as err:  # noqa: BLE001
        deny(
            f"The sub-agent cap could not count ({type(err).__name__}), so it denies the call."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
