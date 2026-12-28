#!/usr/bin/env python3
"""merge-settings.py — put the secret guard's hook, deny and allow rules into a settings file.

    merge-settings.py --file <settings.json> --rules <deny-rules.json> --guard <path> \\
                      [--inventory <path>] [--dry-run]
    merge-settings.py --selftest

JSON carries no comments, so a managed block cannot be marked in the file the way it is in
AGENTS.md. Instead the installer keeps an **inventory** beside the settings — the exact rules
it added last time — and on each run removes only what it previously owned and no longer ships.
Anything absent from the inventory was put there by a person and is never touched.

That asymmetry is the whole design: adding a deny rule is safe, removing one is not. A rule
this tool did not add is a rule it must not remove, and a duplicate it did not create is
reported rather than deleted, because a deny rule removed on a guess is a silent hole.

The hook entry is matched by the script it runs, not by position, so re-running relocates
nothing and a user's own Bash hooks in the same matcher survive.

Allow rules go the other way: removing one is safe, and adding one widens what runs without a
prompt. So the installer adds only full-path rules for its own viewers, and withdraws only an
allow rule that its inventory lists. Deny and allow rules share one flat inventory. Each merge
withdraws only entries of its own shape (Read/Edit for deny, Bash for allow).
"""

import argparse
import json
import os
import sys

# Read joined in payload v8: the hook asks before the Read tool opens a file whose CONTENT
# holds a credential, which a filename deny rule cannot see. An install carrying the older
# "Bash|Grep" matcher is upgraded in place by merge_hook.
HOOK_MATCHER = "Bash|Grep|Read"
HOOK_MARK = "secret-file-guard.py"
# A hook that times out is cancelled and its command runs unguarded (ADR 0033). The guard takes
# ~60 ms; the timeout exists for a stalled machine, where 5 s let commands through. An install
# carrying an older value is raised in place by merge_hook.
HOOK_TIMEOUT = 30
DENY_PREFIXES = ("Read(", "Edit(")


def _load(path, default):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read().strip()
    except OSError:
        return default
    if not text:
        return default
    return json.loads(text)


def merge_hook(settings, guard_path):
    """Install (or refresh) the PreToolUse entry, leaving sibling hooks alone."""
    hooks = settings.setdefault("hooks", {})
    pre = hooks.setdefault("PreToolUse", [])
    command = 'python3 "%s"' % guard_path
    entry = {
        "type": "command",
        "command": command,
        "timeout": HOOK_TIMEOUT,
        "statusMessage": "Checking for credential exposure...",
    }
    for at, group in enumerate(pre):
        if not isinstance(group, dict):
            continue
        inner = group.get("hooks") or []
        for i, h in enumerate(inner):
            if isinstance(h, dict) and HOOK_MARK in str(h.get("command", "")):
                if inner[i] == entry and group.get("matcher") == HOOK_MATCHER:
                    return False
                if group.get("matcher") != HOOK_MATCHER and len(inner) > 1:
                    # Someone else's hook shares this group. A new matcher would change when
                    # theirs runs, so ours moves to a group of its own, just before.
                    inner.pop(i)
                    pre.insert(at, {"matcher": HOOK_MATCHER, "hooks": [entry]})
                    return True
                inner[i] = entry
                group["matcher"] = HOOK_MATCHER
                return True
    pre.append({"matcher": HOOK_MATCHER, "hooks": [entry]})
    return True


def merge_deny(settings, rules, previous):
    """Union our rules into permissions.deny; drop only rules we added and no longer ship.

    Returns (changed, duplicates) where duplicates are entries appearing more than once that
    we do not own -- reported, never removed.
    """
    perms = settings.setdefault("permissions", {})
    deny = perms.setdefault("deny", [])
    ours = owned_deny(rules)

    before = list(deny)
    # The inventory is one flat list that also holds allow rules; only deny-shaped entries
    # are ours to withdraw here.
    stale = [r for r in previous if r not in ours and r.startswith(DENY_PREFIXES)]
    deny[:] = [r for r in deny if r not in stale]
    for rule in ours:
        if rule not in deny:
            deny.append(rule)

    seen, dupes = set(), []
    for r in deny:
        if r in seen and r not in ours:
            dupes.append(r)
        seen.add(r)
    deny[:] = list(dict.fromkeys(deny))
    return deny != before, sorted(set(dupes))


def owned_deny(rules):
    """The deny rules the installer owns."""
    ours = ["Read(%s)" % p for p in rules.get("read", [])]
    ours += ["Edit(%s)" % p for p in rules.get("edit", [])]
    return ours


def owned_allow(rules, settings_file):
    """The allow rules the installer owns: the viewers, by full path, never by bare name.

    The viewers are deliberately not on PATH. A bare-name rule would approve whatever program
    that name resolves to first, which for a redactor is the silent failure.

    The tilde form is added only when the settings file is the one in ~/.claude, where the
    documented invocation uses it.
    """
    settings_dir = os.path.dirname(os.path.abspath(settings_file))
    bin_dir = os.path.join(settings_dir, "bin")
    names = rules.get("allow", [])
    ours = ["Bash(%s/%s:*)" % (bin_dir, n) for n in names]
    claude_dir = os.path.expanduser("~/.claude")
    if os.path.realpath(settings_dir) == os.path.realpath(claude_dir):
        ours += ["Bash(~/.claude/bin/%s:*)" % n for n in names]
    return ours


def merge_allow(settings, rules, previous, settings_file):
    """Union the viewer allow rules into permissions.allow; drop only ones we added and no
    longer ship. Returns whether permissions.allow changed.

    The hook returns no decision for a call that already goes through the viewer, so without
    an allow rule every such call prompts. A rule is withdrawn only if it is in the inventory
    AND is Bash-shaped: a user's own allow rule is never touched.
    """
    perms = settings.setdefault("permissions", {})
    allow = perms.setdefault("allow", [])
    ours = owned_allow(rules, settings_file)

    before = list(allow)
    stale = [r for r in previous if r not in ours and r.startswith("Bash(")]
    allow[:] = [r for r in allow if r not in stale]
    for rule in ours:
        if rule not in allow:
            allow.append(rule)
    return allow != before


def main(argv):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--file", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--guard", required=True)
    ap.add_argument("--inventory")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    settings = _load(args.file, {})
    if not isinstance(settings, dict):
        print("merge-settings: %s is not a JSON object" % args.file, file=sys.stderr)
        return 1
    rules = _load(args.rules, {})
    inventory_path = args.inventory or (
        os.path.join(
            os.path.dirname(os.path.abspath(args.file)), ".secret-guard-rules.json"
        )
    )
    previous = _load(inventory_path, [])
    if not isinstance(previous, list):
        previous = []

    hook_changed = merge_hook(settings, args.guard)
    deny_changed, dupes = merge_deny(settings, rules, previous)
    allow_changed = merge_allow(settings, rules, previous, args.file)

    for d in dupes:
        print("  ! duplicate deny rule not managed here, left in place: %s" % d)

    # The inventory is compared on its own. Rules can already sit in the settings. A person
    # added them, or a run lost its inventory write. The settings then need no change, but the
    # inventory must still record them. Otherwise a later version cannot withdraw them.
    owned = owned_deny(rules) + owned_allow(rules, args.file)
    settings_changed = hook_changed or deny_changed or allow_changed
    inventory_changed = previous != owned

    if not (settings_changed or inventory_changed):
        print("  = settings up to date")
        return 0
    if args.dry_run:
        if settings_changed:
            print("  ~ would update %s" % args.file)
        else:
            print("  ~ would record the rules it owns in %s" % inventory_path)
        return 0

    os.makedirs(os.path.dirname(os.path.abspath(args.file)) or ".", exist_ok=True)
    if settings_changed:
        with open(args.file, "w", encoding="utf-8") as fh:
            json.dump(settings, fh, indent=2)
            fh.write("\n")
    with open(inventory_path, "w", encoding="utf-8") as fh:
        json.dump(owned, fh, indent=2)
        fh.write("\n")
    if settings_changed:
        print("  + %s (hook, deny and allow rules)" % args.file)
    else:
        print("  + %s (the rules it owns)" % inventory_path)
    return 0


def _selftest():
    import tempfile

    fails = []

    def check(label, cond):
        print("  %-52s %s" % (label, "ok" if cond else "FAIL"))
        if not cond:
            fails.append(label)

    rules = {"read": ["**/.env"], "edit": ["**/*.pem"]}

    # A user's own settings must survive, including their own Bash hook.
    settings = {
        "permissions": {"deny": ["Read(**/private.txt)"], "allow": ["Bash(ls:*)"]},
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [{"type": "command", "command": "echo mine"}],
                }
            ]
        },
        "env": {"KEEP": "1"},
    }
    merge_hook(settings, "/x/secret-file-guard.py")
    changed, dupes = merge_deny(settings, rules, [])
    check(
        "user's unrelated deny rule survives",
        "Read(**/private.txt)" in settings["permissions"]["deny"],
    )
    check(
        "user's allow list survives", settings["permissions"]["allow"] == ["Bash(ls:*)"]
    )
    check("unrelated top-level keys survive", settings.get("env") == {"KEEP": "1"})
    check(
        "user's own PreToolUse hook survives",
        any(
            h.get("command") == "echo mine"
            for g in settings["hooks"]["PreToolUse"]
            for h in g.get("hooks", [])
        ),
    )
    check(
        "our rules were added",
        "Read(**/.env)" in settings["permissions"]["deny"]
        and "Edit(**/*.pem)" in settings["permissions"]["deny"],
    )
    check("deny merge reported a change", changed)
    check("no duplicates reported on a clean merge", dupes == [])

    # Idempotence: a second identical run changes nothing.
    owned = ["Read(**/.env)", "Edit(**/*.pem)"]
    h2 = merge_hook(settings, "/x/secret-file-guard.py")
    d2, _ = merge_deny(settings, rules, owned)
    check("second run is a no-op (hook)", h2 is False)
    check("second run is a no-op (deny)", d2 is False)
    check(
        "hook appears exactly once",
        sum(
            1
            for g in settings["hooks"]["PreToolUse"]
            for h in g.get("hooks", [])
            if HOOK_MARK in str(h.get("command", ""))
        )
        == 1,
    )

    # A timed-out hook lets its command run unguarded (ADR 0033), so the timeout must cover a
    # stalled machine, not just a normal run. Literal 30 on purpose: this pins the shipped value.
    guard_entries = [
        h
        for g in settings["hooks"]["PreToolUse"]
        for h in g.get("hooks", [])
        if HOOK_MARK in str(h.get("command", ""))
    ]
    check(
        "hook timeout is 30 s",
        bool(guard_entries) and guard_entries[0].get("timeout") == 30,
    )
    short = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": HOOK_MATCHER,
                    "hooks": [
                        {
                            "type": "command",
                            "command": 'python3 "/x/secret-file-guard.py"',
                            "timeout": 5,
                            "statusMessage": "Checking for credential exposure...",
                        }
                    ],
                }
            ]
        }
    }
    check(
        "an old 5 s timeout reports a change",
        merge_hook(short, "/x/secret-file-guard.py"),
    )
    check(
        "an old 5 s timeout is raised to 30 s in place",
        short["hooks"]["PreToolUse"][0]["hooks"][0].get("timeout") == 30
        and len(short["hooks"]["PreToolUse"]) == 1,
    )

    # An install from before Read joined the matcher is upgraded in place, not duplicated.
    old = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash|Grep",
                    "hooks": [
                        {
                            "type": "command",
                            "command": 'python3 "/x/secret-file-guard.py"',
                        }
                    ],
                }
            ]
        }
    }
    check(
        "an old Bash|Grep matcher reports a change",
        merge_hook(old, "/x/secret-file-guard.py"),
    )
    groups = old["hooks"]["PreToolUse"]
    check(
        "the old matcher is upgraded in place to cover Read",
        len(groups) == 1 and groups[0]["matcher"] == HOOK_MATCHER,
    )

    # A person's hook in that old group keeps its own matcher: the upgrade is ours, not theirs.
    guard = {"type": "command", "command": 'python3 "/x/secret-file-guard.py"'}
    mine = {"type": "command", "command": "echo mine"}
    shared = {
        "hooks": {"PreToolUse": [{"matcher": "Bash|Grep", "hooks": [guard, mine]}]}
    }
    merge_hook(shared, "/x/secret-file-guard.py")
    groups = shared["hooks"]["PreToolUse"]
    check(
        "a neighbour hook keeps its matcher when ours is upgraded",
        {"matcher": "Bash|Grep", "hooks": [mine]} in groups,
    )
    check(
        "our hook is upgraded in a group of its own",
        [g["matcher"] for g in groups] == [HOOK_MATCHER, "Bash|Grep"]
        and [HOOK_MARK in h["command"] for h in groups[0]["hooks"]] == [True],
    )
    check(
        "a second run after the upgrade is a no-op",
        merge_hook(shared, "/x/secret-file-guard.py") is False,
    )
    # Under the current matcher the two stay together, and only our hook is refreshed.
    together = {
        "hooks": {"PreToolUse": [{"matcher": HOOK_MATCHER, "hooks": [mine, guard]}]}
    }
    merge_hook(together, "/x/secret-file-guard.py")
    groups = together["hooks"]["PreToolUse"]
    check(
        "a neighbour under the same matcher stays beside ours",
        len(groups) == 1
        and groups[0]["hooks"][0] == mine
        and groups[0]["hooks"][1].get("timeout") == HOOK_TIMEOUT,
    )

    # A rule we used to own and no longer ship is withdrawn; one we never owned is not.
    settings2 = {"permissions": {"deny": ["Read(**/legacy)", "Read(**/theirs)"]}}
    merge_deny(settings2, rules, ["Read(**/legacy)"])
    check(
        "withdraws a rule we previously owned",
        "Read(**/legacy)" not in settings2["permissions"]["deny"],
    )
    check(
        "keeps a rule we never owned",
        "Read(**/theirs)" in settings2["permissions"]["deny"],
    )

    # A duplicate we do not own is reported, and deduplicated without losing the rule.
    settings3 = {"permissions": {"deny": ["Read(//**/.env)", "Read(//**/.env)"]}}
    _, dupes3 = merge_deny(settings3, rules, [])
    check("reports an unmanaged duplicate", dupes3 == ["Read(//**/.env)"])
    check(
        "keeps the unmanaged rule itself",
        "Read(//**/.env)" in settings3["permissions"]["deny"],
    )

    # An absent settings file is created rather than refused.
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "settings.json")
        r = os.path.join(d, "rules.json")
        with open(r, "w", encoding="utf-8") as fh:
            json.dump(rules, fh)
        rc = main(["--file", f, "--rules", r, "--guard", "/x/secret-file-guard.py"])
        written = _load(f, {})
        check("creates an absent settings file", rc == 0 and os.path.isfile(f))
        check(
            "written file is valid and carries our rule",
            "Read(**/.env)" in written.get("permissions", {}).get("deny", []),
        )
        check(
            "inventory written beside it",
            os.path.isfile(os.path.join(d, ".secret-guard-rules.json")),
        )

    # Allow rules for the viewers. The hook returns no decision for a call that already goes
    # through the viewer, so without an allow rule every such call prompts.
    arules = {"read": ["**/.env"], "edit": [], "allow": ["redact-view", "secret-scan"]}
    with tempfile.TemporaryDirectory() as d:
        home = os.path.abspath(os.path.join(d, "home"))
        elsewhere = os.path.abspath(os.path.join(d, "elsewhere"))
        os.makedirs(home)
        os.makedirs(elsewhere)
        saved_home = os.environ.get("HOME")
        os.environ["HOME"] = home
        try:
            # (a) absolute rules are added, (b) a user's own allow rule survives, and
            # (d) the tilde form is not written for a settings file outside ~/.claude.
            f_other = os.path.join(elsewhere, "settings.json")
            s_other = {"permissions": {"allow": ["Bash(ls:*)"]}}
            ch = merge_allow(s_other, arules, [], f_other)
            allow = s_other["permissions"]["allow"]
            rv = "Bash(%s/bin/redact-view:*)" % elsewhere
            ss = "Bash(%s/bin/secret-scan:*)" % elsewhere
            check("allow merge reports a change", ch is True)
            check("absolute allow rules are added", rv in allow and ss in allow)
            check("user's own allow rule survives", "Bash(ls:*)" in allow)
            check(
                "no tilde rule outside ~/.claude",
                not any(r.startswith("Bash(~/") for r in allow),
            )
            check(
                "no bare-name rule is written",
                "Bash(redact-view:*)" not in allow
                and "Bash(secret-scan:*)" not in allow,
            )
            check(
                "second allow run is a no-op",
                merge_allow(s_other, arules, [rv, ss], f_other) is False,
            )

            # (d) the tilde form is written when the settings file lives in ~/.claude.
            claude_dir = os.path.join(home, ".claude")
            os.makedirs(claude_dir)
            f_home = os.path.join(claude_dir, "settings.json")
            s_home = {}
            merge_allow(s_home, arules, [], f_home)
            hallow = s_home["permissions"]["allow"]
            check(
                "tilde allow rules are written in ~/.claude",
                "Bash(~/.claude/bin/redact-view:*)" in hallow
                and "Bash(~/.claude/bin/secret-scan:*)" in hallow,
            )
            check(
                "absolute allow rules are written in ~/.claude too",
                "Bash(%s/bin/redact-view:*)" % claude_dir in hallow,
            )

            # (c) a stale owned allow rule is withdrawn; a user's own Bash rule is not.
            stale = "Bash(%s/bin/old-viewer:*)" % elsewhere
            s_stale = {"permissions": {"allow": [stale, "Bash(mine:*)"]}}
            merge_allow(s_stale, arules, [stale], f_other)
            check(
                "withdraws an allow rule we previously owned",
                stale not in s_stale["permissions"]["allow"],
            )
            check(
                "keeps an allow rule we never owned",
                "Bash(mine:*)" in s_stale["permissions"]["allow"],
            )
            # A deny-shaped inventory entry that also sits in allow is not merge_allow's to
            # withdraw: only Bash-shaped entries are.
            s_keep = {"permissions": {"allow": ["Bash(mine:*)", "Read(**/legacy)"]}}
            merge_allow(s_keep, arules, ["Read(**/legacy)"], f_other)
            check(
                "an inventory deny rule never touches allow",
                "Bash(mine:*)" in s_keep["permissions"]["allow"]
                and "Read(**/legacy)" in s_keep["permissions"]["allow"],
            )

            # An allow rule in the inventory never reaches deny.
            allow_rule = "Bash(/old/bin/redact-view:*)"
            s_cross = {"permissions": {"deny": [allow_rule, "Read(**/legacy)"]}}
            merge_deny(s_cross, rules, [allow_rule, "Read(**/legacy)"])
            check(
                "an inventory allow rule never removes from deny",
                allow_rule in s_cross["permissions"]["deny"]
                and "Read(**/legacy)" not in s_cross["permissions"]["deny"],
            )

            # (e) an old inventory holding only deny rules still works and loses nothing,
            # and the new inventory is one flat list of deny plus allow rules.
            rf = os.path.join(elsewhere, "rules.json")
            inv_path = os.path.join(elsewhere, ".secret-guard-rules.json")
            with open(rf, "w", encoding="utf-8") as fh:
                json.dump(arules, fh)
            with open(inv_path, "w", encoding="utf-8") as fh:
                json.dump(["Read(**/.env)", "Read(**/legacy)"], fh)
            with open(f_other, "w", encoding="utf-8") as fh:
                json.dump(
                    {
                        "permissions": {
                            "deny": [
                                "Read(**/.env)",
                                "Read(**/legacy)",
                                "Read(**/theirs)",
                            ],
                            "allow": ["Bash(ls:*)"],
                        }
                    },
                    fh,
                )
            argv = [
                "--file",
                f_other,
                "--rules",
                rf,
                "--guard",
                "/x/secret-file-guard.py",
            ]
            rc = main(argv)
            got = _load(f_other, {})
            inv = _load(inv_path, [])
            check("old deny-only inventory still merges", rc == 0)
            check(
                "old inventory loses no deny rule we still ship or never owned",
                "Read(**/.env)" in got["permissions"]["deny"]
                and "Read(**/theirs)" in got["permissions"]["deny"]
                and "Read(**/legacy)" not in got["permissions"]["deny"],
            )
            check(
                "old inventory keeps the user's allow rule and adds ours",
                "Bash(ls:*)" in got["permissions"]["allow"]
                and rv in got["permissions"]["allow"],
            )
            check(
                "inventory is one flat list of deny and allow rules",
                "Read(**/.env)" in inv
                and rv in inv
                and ss in inv
                and "Bash(ls:*)" not in inv,
            )
            check(
                "a repeat run on the new inventory changes nothing",
                merge_allow(got, arules, inv, f_other) is False
                and merge_deny(got, arules, inv)[0] is False,
            )

            # (f) the rules are already in the settings, but the inventory does not list them.
            # A person added them, or a run lost its inventory write. The settings need no
            # change. The inventory must still record what it owns, or a later version can
            # never withdraw those rules. The settings are stored compact, so any rewrite of
            # the file changes its bytes and the last check can fail.
            installed = _load(f_other, {})
            with open(f_other, "w", encoding="utf-8") as fh:
                json.dump(installed, fh, separators=(",", ":"))
            with open(inv_path, "w", encoding="utf-8") as fh:
                json.dump(owned_deny(arules), fh)
            before_settings = open(f_other, encoding="utf-8").read()
            main(argv + ["--dry-run"])
            check(
                "a dry run does not write the inventory",
                rv not in _load(inv_path, []),
            )
            rc = main(argv)
            inv = _load(inv_path, [])
            check(
                "rules already present are still recorded as owned",
                rc == 0 and rv in inv and ss in inv and "Read(**/.env)" in inv,
            )
            check(
                "recording ownership leaves the settings file untouched",
                open(f_other, encoding="utf-8").read() == before_settings,
            )
        finally:
            if saved_home is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = saved_home

    if fails:
        print("merge-settings selftest FAILED (%d)" % len(fails))
        return 1
    print("merge-settings selftest OK")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    sys.exit(main(sys.argv[1:]))
