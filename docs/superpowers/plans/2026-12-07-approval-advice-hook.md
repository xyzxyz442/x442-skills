# Approval Advice Hook Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Claude Code and Copilot ask the person before a shell command runs `handoff approve`.

**Architecture:** A new `pretool-shell` kind in the board's `hooks.sh` answers "ask" when the
command text runs the handoff CLI with `approve`, and nothing otherwise. It exits before any board
setup, in one `python3 -I` call. `merge-hooks.py` wires it as a soft hook for claude and copilot,
never gemini.

**Tech Stack:** bash, python3 (stdlib), the existing selftest and harness suites.

**Spec:** `docs/superpowers/specs/2026-12-07-approval-advice-hook-design.md`

## Global Constraints

- The hook never denies. Any error, parse failure, missing `python3`, or non-match prints nothing
  and exits 0.
- Gemini is never wired. `--tool gemini --kind pretool-shell` prints nothing.
- Every `python3` one-liner or stdin program carries `-I` (`scripts/verify-python-isolated.sh`).
- No `rm`; selftests clean up the way the existing ones do (`mktemp -d`, left for the OS).
- No emojis in skill content. Voice: imperative, second person.
- Payload stamp: `skills/engineering/setup-handoff/scripts/payload.version` goes from
  `setup-handoff 92` to `setup-handoff 93` in the FIRST commit that touches `scripts/payload/`.
  The pre-commit gate refuses otherwise.
- After any payload edit, run `bash scripts/sync-fixture-boards.sh` from the repo root and stage
  what it changes.
- Commits: `type(scope): subject`, scope from the allowed list, trailer
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never `--no-verify`.
- Work in `/Users/xyzxyz442/Work/Projects/x442-skills-approval-advice-hook` (branch
  `feature/approval-advice-hook`). `node_modules` is a real install, never a symlink.

## Review Focus

1. **Copilot CLI merges `.claude/settings.json` and `.github/hooks/handoff.json`**, so the hook
   fires twice on one command. Expected: one prompt, since both answers are "ask". Check the
   vendor precedence note; no test can run Copilot here.
2. **VS Code ignores matchers (ADR 0024)**, so `pretool-shell` runs on every tool call there.
   Expected: a non-shell payload (an edit, a read) prints nothing. Pinned in Task 1.
3. **The CLI reached through a variable** (`"$HANDOFF_BIN" approve x`) does not match. Expected:
   no prompt; an accepted miss, since the hook is advice. The reviewer confirms that no common
   form in the run-handoff docs is missed.
4. **A first re-run of setup-handoff on a primary-claude repo** moves the managed `PreToolUse`
   groups to `[shell, edit]`. Expected: the edit gate still fires, and a second re-run changes
   nothing. Pinned in Task 2.
5. **A command that only mentions the words** (`grep 'handoff approve' docs`) gets a prompt.
   Expected and accepted by the spec; the reviewer confirms that the reason text reads sensibly
   in that case.

---

### Task 1: `pretool-shell` hook kind

**Files:**

- Modify: `skills/engineering/setup-handoff/scripts/payload/hooks.sh` (usage line 4; new branch
  directly after the argument loop that ends near line 69, before the config load)
- Modify: `skills/engineering/setup-handoff/scripts/payload.version` (`setup-handoff 93`)
- Test: `skills/engineering/setup-handoff/scripts/payload/approval.selftest.sh` (append a section)
- Fixture payload copies: whatever `scripts/sync-fixture-boards.sh` updates

**Interfaces:**

- Produces: `hooks.sh --kind pretool-shell --tool claude|copilot|gemini`, reading a hook payload
  on stdin. On a match it prints exactly one JSON object:
  - claude: `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": REASON}}`
  - copilot: the same with `"hookEventName": "preToolUse"`.
    Otherwise it prints nothing. It always exits 0.
- REASON (exact copy): ``This command runs `handoff approve`. An approval records that a person reviewed this handoff. Approve it yourself, and touch the key only if you meant to.``

- [ ] **Step 1: Write the failing tests** — append to `approval.selftest.sh` a section
      `printf '\nthe approve advice hook asks before an agent signs\n'` with a helper and these cases.
      `hooks.sh` is run straight from `$SRC`; the branch exits before it needs a board.

```bash
adv() { # tool payload -> what pretool-shell prints
  printf '%s' "$2" | bash "$SRC/hooks.sh" --kind pretool-shell --tool "$1" 2> /dev/null
}
bash_cmd() { python3 -I -c 'import json,sys; print(json.dumps({"tool_name":"Bash","tool_input":{"command":sys.argv[1]}}))' "$1"; }
ASKS='"permissionDecision": "ask"'
chk_contains "an env-prefixed approve asks" "$(adv claude "$(bash_cmd 'HANDOFF_GROUP=x442 ../.agents/handoff/handoff approve my-doc --decision approve')")" "$ASKS"
chk_contains "the claude answer is a PreToolUse decision" "$(adv claude "$(bash_cmd 'handoff approve x')")" '"hookEventName": "PreToolUse"'
chk_contains "the reason names the command" "$(adv claude "$(bash_cmd 'handoff approve x')")" 'runs `handoff approve`'
chk_contains "a relative path asks" "$(adv claude "$(bash_cmd './.agents/handoff/handoff approve x')")" "$ASKS"
chk_contains "a bash -c string asks" "$(adv claude "$(bash_cmd "bash -c 'cd /w && handoff approve x'")")" "$ASKS"
chk_contains "the vendored CLI asks" "$(adv claude "$(bash_cmd '.agents/handoff/scripts/handoff-cli approve x')")" "$ASKS"
chk "verify-approval does not ask" "" "$(adv claude "$(bash_cmd 'handoff verify-approval x')")"
chk "list does not ask" "" "$(adv claude "$(bash_cmd 'handoff list')")"
chk "a longer word after handoff does not ask" "" "$(adv claude "$(bash_cmd 'handoff approved-list')")"
chk "an edit payload does not ask (VS Code ignores matchers)" "" "$(adv claude '{"tool_name":"Edit","tool_input":{"file_path":"a.md"}}')"
chk_contains "copilot toolArgs as an object asks" "$(adv copilot '{"toolName":"bash","toolArgs":{"command":"handoff approve x"}}')" '"hookEventName": "preToolUse"'
chk_contains "copilot toolArgs as a JSON string asks" "$(adv copilot '{"toolName":"bash","toolArgs":"{\"command\":\"handoff approve x\"}"}')" "$ASKS"
chk "gemini is never asked" "" "$(adv gemini "$(bash_cmd 'handoff approve x')")"
chk "a garbage payload prints nothing" "" "$(adv claude 'not json')"
chk "a garbage payload exits 0" "0" "$(
  printf 'not json' | bash "$SRC/hooks.sh" --kind pretool-shell --tool claude > /dev/null 2>&1
  echo $?
)"
ADV_PLANT="$(mktemp -d)"
printf 'raise SystemExit(0)\n' > "$ADV_PLANT/json.py"
chk_contains "a json.py planted in the working directory cannot silence the advice" \
  "$(cd "$ADV_PLANT" && adv claude "$(bash_cmd 'handoff approve x')")" "$ASKS"
```

- [ ] **Step 2: Run the suite and see the new cases fail**

Run: `cd skills/engineering/setup-handoff/scripts/payload && bash handoff.selftest.sh > SCRATCH/hs.log 2>&1; tail -5 SCRATCH/hs.log; grep -c FAIL SCRATCH/hs.log`
(`SCRATCH` = the session scratchpad directory, in every task)
Expected: the "asks" cases FAIL (the kind does not exist, so the hook prints nothing or falls
through); the "does not ask" cases may already pass. Every other case still passes.

- [ ] **Step 3: Implement the branch in `hooks.sh`**

Directly after the argument loop: `if [ "$KIND" = pretool-shell ]; then ... exit 0; fi`.
Inside: exit 0 at once when `$TOOL` is not `claude` or `copilot`, or when `python3` is absent.
Otherwise pipe stdin into one `python3 -I - "$TOOL"` heredoc program that:

- loads the payload; on any exception, exits 0 with no output;
- takes `tool_input`, else `toolArgs`; if that is a string, `json.loads` it; if the result is not
  a dict, exits 0;
- reads `command` (must be a non-empty string);
- matches `(?:^|[\s/;&|(`'"])handoff(?:-cli)?\s+approve(?=$|[\s;&|)`'"])`;
- on a match prints the per-tool JSON from the Interfaces block with `json.dumps` (default
  separators).
  Add `pretool-shell` to the usage comment on line 4, with one comment line that it is advice
  (ADR 0031) and never denies. Bump `payload.version` to `setup-handoff 93`.

- [ ] **Step 4: Run the suite and see it pass**

Run: the Step 2 command.
Expected: `0` failures; the summary line shows every case passed.

- [ ] **Step 5: Sync fixtures and run the gates**

Run (repo root): `bash scripts/sync-fixture-boards.sh && bash scripts/verify-python-isolated.sh && bash scripts/verify-payload-version.sh --staged` after `git add`.
Expected: fixtures updated; both gates print `[PASS]` or "nothing in scope".

- [ ] **Step 6: Commit**

`git add` the hook, the selftest, `payload.version` and the synced fixtures, then commit
`feat(feature): ask before an agent session runs handoff approve`.

---

### Task 2: wire the hook for claude and copilot

**Files:**

- Modify: `skills/engineering/setup-handoff/scripts/merge-hooks.py` (`SCHEMAS` near line 294;
  `_selftest` near line 398)
- Modify: `skills/engineering/setup-handoff/scripts/verify-setup-handoff.sh` (beside the
  `hook.pretool.deny_index` check near line 693)
- Modify: every harness fixture hook config whose wiring is current on `main` (see Step 5)

**Interfaces:**

- Consumes: Task 1's `hooks.sh --kind pretool-shell` contract.
- Produces: `SCHEMAS["claude"]["soft"]` gains `("PreToolUse", "pretool-shell", "Bash")`;
  `SCHEMAS["copilot"]["soft"]` gains `("preToolUse", "pretool-shell", "bash")`; gemini unchanged.
  New verify finding id `hook.pretool.shell_ask`.

- [ ] **Step 1: Write the failing selftest assertions** in `merge-hooks.py` `_selftest`:
  - `("PreToolUse", "pretool-shell", "Bash") in events_for("claude", False)` and the same for
    `primary=True`;
  - `("preToolUse", "pretool-shell", "bash") in events_for("copilot", False)`;
  - no `pretool-shell` kind in `events_for("gemini", True)`;
  - wire a temp claude settings file with `primary=True` twice: after each run `PreToolUse` holds
    exactly two managed groups, one with matcher `Bash` and one with `Edit|Write|MultiEdit`, and
    the file bytes after run 2 equal those after run 1;
  - start from a file that holds only the old primary wiring (the edit group alone), wire once:
    the edit group is still present (Review Focus 4).

- [ ] **Step 2: Run and see it fail**

Run: `python3 -I skills/engineering/setup-handoff/scripts/merge-hooks.py --selftest`
Expected: `AssertionError` on the first new assertion.

- [ ] **Step 3: Add the two `SCHEMAS` entries.** Update the comment above `SCHEMAS` to say the
      soft list also carries the approve advice, and why gemini has none (no "ask" decision).

- [ ] **Step 4: Run and see it pass**

Run: the Step 2 command. Expected: `merge-hooks selftest OK`.

- [ ] **Step 5: Re-wire the fixtures**

BEFORE this task's change (use `git stash` or a `main` checkout of `merge-hooks.py`), list the
fixture hook configs under `harness/` that reference `hooks.sh` and for which
`merge-hooks.py FILE --board B --check` (with `HANDOFF_TOOL`/`HANDOFF_PRIMARY` set the way
`verify-setup-handoff.sh` `check_tool` sets them) returns 0. Only those are current; leave the
others (for example `legacy-config`, which tests a migration) untouched. Then, with the change,
run `merge-hooks.py FILE --board B` (no `--check`) on each listed file.
Expected: each listed file gains exactly one shell group; `git diff --stat` touches no other file.

- [ ] **Step 6: Add the verify check.** Beside `hook.pretool.deny_index`: pipe
      `{"session_id":"verify","tool_name":"Bash","tool_input":{"command":"handoff approve verify-probe"}}`
      into `bash "$HK" --kind pretool-shell --tool claude`. Valid JSON with
      `"permissionDecision": *"ask"` → `ok hook.pretool.shell_ask "pretool-shell asks before handoff approve"`;
      anything else → `warn hook.pretool.shell_ask "pretool-shell did not ask before handoff approve — re-run setup-handoff"`
      (warn, not fail: the hook is advice).

- [ ] **Step 7: Run the suites**

Run (repo root): `bash skills/engineering/setup-handoff/scripts/setup-handoff.selftest.sh > SCRATCH/sh.log 2>&1; tail -3 SCRATCH/sh.log`
then `uv run --no-project --python 3.12 harness/lib/run-evals.py > SCRATCH/ev.log 2>&1; tail -15 SCRATCH/ev.log`
Expected: selftest all pass; run-evals shows every handoff workspace eval passing, including
`claude-wired` (re-run leaves no diff) and `advisory-wired` (still no `pretool-edit`). The five
by-design failures recorded in memory (`preexisting-eval-failures`) are the only exceptions,
and only if they appear on `main` too.

- [ ] **Step 8: Commit** — `feat(feature): wire the approve advice hook for claude and copilot`.

---

### Task 3: docs

**Files:**

- Modify: `skills/engineering/setup-handoff/SKILL.md` (dispatcher kind list near line 48; the
  paragraph near line 53 on what soft tools get; the per-tool table near line 60)
- Modify: `skills/engineering/run-handoff/SKILL.md` (`## Approval`, near line 559)
- Modify: `docs/adr/0031-an-approval-is-signed-by-a-hardware-key-and-gates-nothing.md` (line 82)

- [ ] **Step 1: Edit the three files.**
  - setup-handoff: add `pretool-shell` to the kind list; say every wired claude and copilot
    config gets it, primary or not, and it only asks; add a table column or a note under the table
    that Gemini has no shell advice because it has no "ask" decision; cite the three vendor links
    already on the page.
  - run-handoff: under "Ask; do not approve", one bullet: Claude Code and Copilot ask the person
    before `handoff approve` runs; Gemini does not, so the key touch is the only prompt there; an
    unattended session (`claude -p`, the Copilot cloud agent, autopilot) gets a deny.
  - ADR 0031: extend the hook sentence with "on Claude Code and Copilot; Gemini CLI has no ask
    decision, so there the touch is the only prompt."
- [ ] **Step 2: Check**

Run (repo root): `pnpm exec prettier --check skills/engineering/setup-handoff/SKILL.md skills/engineering/run-handoff/SKILL.md docs/adr/0031-an-approval-is-signed-by-a-hardware-key-and-gates-nothing.md && bash scripts/verify-standalone.sh`
Expected: prettier clean; `[PASS] standalone rule`.

- [ ] **Step 3: Commit** — `docs(docs): document the approve advice hook`.

---

### Task 4: merge gates

- [ ] **Step 1:** Run `pnpm run ci > SCRATCH/ci.log 2>&1; tail -30 SCRATCH/ci.log`.
      Expected: every job passes.
- [ ] **Step 2:** Run `DOCKER_HOST=unix:///Users/xyzxyz442/.kiri/run/docker.sock pnpm run ci:linux > SCRATCH/cil.log 2>&1; tail -30 SCRATCH/cil.log`
      (start kiri first if it is stopped). Expected: every job passes. A bare exit 137 is the
      runtime: re-run that job alone.
- [ ] **Step 3:** Checkpoint the `approval-advice-hook` handoff with both results. Do not merge
      or push; the owner decides.
