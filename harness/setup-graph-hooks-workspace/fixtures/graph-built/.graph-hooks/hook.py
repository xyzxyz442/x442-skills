#!/usr/bin/env python3
# hook.py — the two pre-tool kinds in ONE process: extract, decide, emit (ADR 0051).
#
#   hook.py --tool <claude|gemini|copilot|antigravity> --kind <pretool-shell|pretool-read>
#
# These kinds run on every tool call, and the process starts were most of their cost: the bash
# cores this replaces started python3 up to seven times per call. hook.sh is the installed entry
# point and starts this file; the command string in the settings files does not change.
#
# hook.sh hides an error here and still exits 0, so a bug costs a missed hint, never a blocked tool.
# To see the error, run this file directly.
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# Importing the cores would write __pycache__ into the user's repo, which the bash cores never did.
sys.dont_write_bytecode = True
# hook.sh runs this with -I, so neither this folder nor the project directory is on sys.path.
sys.path.insert(0, os.path.join(HERE, "core"))


def option(argv, name):
    return argv[argv.index(name) + 1] if name in argv[:-1] else ""


def main():
    tool, kind = option(sys.argv, "--tool"), option(sys.argv, "--kind")
    if kind not in ("pretool-shell", "pretool-read"):
        return
    from extract import extract

    payload = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    field = "command" if kind == "pretool-shell" else "readtarget"
    value = str(extract(payload, field) or "").rstrip("\n")
    if not value:
        return
    from steer import grep_steer, read_nudge

    decision = grep_steer(value) if kind == "pretool-shell" else read_nudge(value)
    if not decision:
        return
    from emit import translate

    out = translate(decision, tool, "pretool")
    if out:
        print(json.dumps(out))


if __name__ == "__main__":
    main()
