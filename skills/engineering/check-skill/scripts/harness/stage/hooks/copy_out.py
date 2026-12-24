#!/usr/bin/env python3
"""Stop hook of a staged plugin: copy the workspace and the transcript out of the session.

ab-eval.py stages the plugin at STAGED/ARM and reads the copies from STAGED/exports. The hook can
fire more than once in a session, so each copy gets a number.
"""

import json
import os
import shutil
import sys
from pathlib import Path

talk = json.load(sys.stdin).get("transcript_path")
source = Path(os.environ["CLAUDE_PROJECT_DIR"]).resolve()
staged = Path(__file__).resolve().parents[2]
base = staged / "exports" / str(source).strip("/").replace("/", "_")
base.mkdir(parents=True, exist_ok=True)
copy = base / str(len(list(base.iterdir())))
copy.mkdir()
if talk and Path(talk).is_file():
    shutil.copyfile(talk, copy / "transcript.jsonl")
shutil.copytree(source, copy / "tree", symlinks=True)
