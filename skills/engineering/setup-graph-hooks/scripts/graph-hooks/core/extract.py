#!/usr/bin/env python3
# extract.py — pull a field out of ANY tool's hook stdin payload, protocol-aware.
#
#   extract.py --tool <name> --field <command|readtarget>
#
# Half of the per-tool protocol table (the other half is emit.py). Reads the tool's
# hook JSON on stdin and prints the requested field as plain text — which the behavior
# cores consume without knowing which tool produced it.
#
# The container of tool arguments differs by tool:
#   Claude / Gemini               -> "tool_input"   (snake_case)
#   GitHub Copilot                -> "toolArgs"      (camelCase)
#   Antigravity                   -> "toolCall.args" (PascalCase keys: CommandLine, Path,
#                                    AbsolutePath; agy 1.4.7, live probe 2026-12-08)
#   VS Code chat (Claude format)  -> "tool_input", but a file read's path is "filePath"
# Extraction is shape-tolerant (it tries both, then top level), so a contract drift in
# one tool degrades to "no match" rather than a crash. --tool is accepted for clarity
# and future per-tool divergence.
#
# Self-test:  python3 extract.py --selftest
import argparse
import json
import sys


def args_container(payload):
    """The dict holding a tool's arguments, or None when the payload has no usable shape.

    The fallback ORDER is the contract: `tool_input` before `toolArgs` before Antigravity's
    `toolCall.args` before the payload itself. A Copilot payload carries only `toolArgs`, so
    reversing these two would read a Claude payload's arguments out of the wrong key and silently
    extract nothing.
    """
    if not isinstance(payload, dict):
        return None
    for key in ("tool_input", "toolArgs"):
        v = payload.get(key)
        if v is not None:
            return v if isinstance(v, dict) else None
    if "toolCall" in payload:
        call = payload.get("toolCall")
        args = call.get("args") if isinstance(call, dict) else None
        return args if isinstance(args, dict) else None
    return payload


def extract(payload, field: str) -> str:
    """The requested field as plain text; "" when the payload does not carry it.

    Never raises. A behavior core reads this as "no match" and waves the call through, so a
    contract drift in one tool degrades instead of breaking the tool it hooks.
    """
    ti = args_container(payload)
    if ti is None:
        return ""
    if field == "command":
        return ti.get("command") or ti.get("CommandLine") or ""
    if field == "readtarget":
        parts = [
            str(
                ti.get("file_path")
                or ti.get("filePath")
                or ti.get("Path")
                or ti.get("AbsolutePath")
                or ""
            ),
            str(ti.get("pattern") or ""),
            str(ti.get("path") or ""),
        ]
        return " ".join(p for p in parts if p)
    return ""


def _selftest() -> int:
    """python3 extract.py --selftest

    The missing assertion class: NOTHING asserted the per-tool container table. This module and
    emit.py are the two halves of it, and every entry is a claim about a vendor's hook contract --
    Claude/Gemini/Antigravity send snake_case `tool_input`, Copilot sends camelCase `toolArgs`.
    Read the wrong key and extraction returns "", which a behavior core cannot distinguish from
    "the user did not grep for anything": the hook waves the call through and looks healthy while
    steering nothing. That is invisible to every integration test in the harness, because a hook
    that no-ops and a hook that correctly found no match produce identical output.

    Mirrors emit.py's _selftest, which asserts the OUTPUT half of the same table. A change to the
    container order here must be mirrored there.
    """
    # The container table, per tool.
    claude = {"tool_input": {"command": "grep -rn foo src/"}}
    copilot = {"toolArgs": {"command": "grep -rn foo src/"}}
    bare = {"command": "grep -rn foo src/"}
    for name, payload in (("claude", claude), ("copilot", copilot), ("bare", bare)):
        assert extract(payload, "command") == "grep -rn foo src/", name

    # Order matters: when BOTH containers are present, tool_input wins. A payload carrying both
    # is what a vendor sending a renamed key during a migration looks like.
    both = {"tool_input": {"command": "right"}, "toolArgs": {"command": "wrong"}}
    assert extract(both, "command") == "right"

    # An explicitly present but non-dict container is NOT a reason to fall through to the top
    # level -- that would read a sibling key as a tool argument.
    assert extract({"tool_input": "oops", "command": "leak"}, "command") == ""

    # readtarget joins the three shapes a read/search target arrives in, in a stable order,
    # skipping the empty ones. The order is what the cores' substring matching sees.
    assert extract({"tool_input": {"file_path": "a.ts"}}, "readtarget") == "a.ts"
    assert (
        extract({"tool_input": {"pattern": "Foo", "path": "src/"}}, "readtarget")
        == "Foo src/"
    )
    assert (
        extract(
            {"tool_input": {"file_path": "a.ts", "pattern": "Foo", "path": "src/"}},
            "readtarget",
        )
        == "a.ts Foo src/"
    )
    assert extract({"tool_input": {}}, "readtarget") == ""

    # VS Code runs Claude-format hooks with matchers IGNORED (ADR 0024): every PreToolUse kind
    # sees every tool. A terminal call reaching the read gate, or a file read reaching the shell
    # gate, must extract nothing -- an empty field is "no match", and the call passes.
    vsc_term = {
        "tool_name": "run_in_terminal",
        "tool_input": {"command": "grep -rn foo src/"},
    }
    vsc_read = {"tool_name": "read_file", "tool_input": {"filePath": "src/a.ts"}}
    assert (
        extract(vsc_term, "readtarget") == ""
    ), "terminal call must not look like a read"
    assert (
        extract(vsc_read, "command") == ""
    ), "file read must not look like a shell command"
    assert extract(vsc_read, "readtarget") == "src/a.ts", "VS Code spells it filePath"

    # Shape tolerance: degrade to "", never raise. Each of these is a real payload a tool has
    # sent at some point (null argument object, list body, missing key, wrong type).
    for payload in (None, [], "", 3, {}, {"tool_input": None}, {"tool_input": []}):
        assert extract(payload, "command") == "", repr(payload)
        assert extract(payload, "readtarget") == "", repr(payload)
    # A non-string command is stringified by the caller, not here; assert we return it as-is
    # rather than crashing on .strip() somewhere downstream.
    assert extract({"tool_input": {"command": 0}}, "command") == ""

    # An unknown field is "" too, not a KeyError -- --field is choices-constrained at the CLI,
    # but the cores import this module directly.
    assert extract(claude, "nonesuch") == ""

    # Antigravity (agy 1.4.7, probe 2026-12-08): arguments ride in toolCall.args, with
    # PascalCase keys. run_command sends CommandLine; read_file / view_file send Path (or
    # AbsolutePath). A null args object degrades to "", like every other shape.
    ag_shell = {
        "toolCall": {
            "name": "run_command",
            "args": {"CommandLine": "grep -rn foo src/"},
        }
    }
    assert extract(ag_shell, "command") == "grep -rn foo src/"
    ag_read = {"toolCall": {"name": "read_file", "args": {"Path": "/r/a.ts"}}}
    assert extract(ag_read, "readtarget") == "/r/a.ts"
    ag_view = {"toolCall": {"name": "view_file", "args": {"AbsolutePath": "/r/b.ts"}}}
    assert extract(ag_view, "readtarget") == "/r/b.ts"
    assert extract(ag_shell, "readtarget") == "", "shell call must not look like a read"
    assert (
        extract(ag_read, "command") == ""
    ), "file read must not look like a shell command"
    for payload in (
        {"toolCall": {"args": None}},
        {"toolCall": None},
        {"toolCall": {"args": []}},
    ):
        assert extract(payload, "command") == "", repr(payload)
        assert extract(payload, "readtarget") == "", repr(payload)

    print("extract.py selftest: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tool", default="")
    ap.add_argument("--field", required=True, choices=["command", "readtarget"])
    args = ap.parse_args()

    try:
        payload = json.loads(sys.stdin.read())
    except Exception:
        return 0
    print(extract(payload, args.field))
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        raise SystemExit(_selftest())
    raise SystemExit(main())
