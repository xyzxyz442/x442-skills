#!/usr/bin/env python3
"""Session-start reminder for the upstream watch: one line when the check is due, else nothing.

Reads only the file names in ~/.agents/audit/upstream/. Never fails a session: any error is quiet
and the exit is always 0. Installed by `audit-skills.py upstream install-reminder`.
"""

from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import upstream

    home = Path(os.environ.get("HOME") or Path.home())
    line = upstream.due(home / ".agents" / "audit", date.today())
    if line:
        print(line)
except Exception:  # noqa: BLE001 - a reminder must never break a session
    pass
sys.exit(0)
