# Antigravity tool, Gemini legacy — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Antigravity gets real hooks from setup-graph-hooks and setup-handoff through one shared
`.agents/hooks.json`, and every Gemini install or verify warns that Gemini CLI is legacy.

**Architecture:** Each skill owns one named entry in `.agents/hooks.json` (`graph-hooks`,
`handoff`) and rewrites only that entry. The per-tool protocol tables (graph-hooks
`extract.py`/`emit.py`, handoff `hooks.sh` `py_field`/`_emit`) gain an Antigravity row from the
probe-confirmed contract. Gemini wiring is unchanged except for the warnings.

**Tech Stack:** bash (3.2 and 5.x), python3 standard library, JSON.

**Spec:** `docs/superpowers/specs/2026-12-08-antigravity-tool-design.md`. Contract evidence: the
archived `antigravity-contract-probe` handoff on the x442 board (its Context section).

## Global Constraints

- Named entries: `graph-hooks` and `handoff`. Never touch another top-level key of `.agents/hooks.json`.
- `PreToolUse` / `PostToolUse` are grouped `[{"matcher": "<regex>", "hooks": [handler]}]`;
  `SessionStart` / `Stop` are flat `[handler]`. Handler: `{"type": "command", "command": "...", "timeout": N}`.
- A hook runs with cwd `<repo>/.agents`. Every Antigravity command starts with `cd .. || exit 0; `.
- Payload (camelCase): `toolCall.name`, `toolCall.args`, `conversationId`, `cwd` (repo root),
  `workspacePaths`, `hookEventName`; Stop adds `continuationActive`.
- Edit tools matcher: `write_file|edit_file|write_to_file|replace_file_content|multi_replace_file_content`.
  Path keys, in order: `Path`, `TargetFile`, `AbsolutePath`. Shell tool `run_command`, command key `CommandLine`.
  Read tools matcher: `read_file|view_file`.
- PreToolUse output: top-level `{"decision": "deny"|"ask", "reason": "..."}`. Print nothing on pass;
  never print an explicit `allow`. SessionStart output: `{"injectSteps": [{"systemMessage": {"systemMessage": "..."}}]}`.
- Stop nag (owner's call): continue once — `{"decision": "continue", "reason": "..."}` only when
  `continuationActive` is not true and no marker exists for this `conversationId`; write the marker
  when it continues.
- `--local-wiring` skips Antigravity.
- Payload stamps: `setup-handoff 97`, `setup-graph-hooks 12`, each in the first commit that changes
  that skill's payload (pre-commit refuses otherwise).
- Python one-liners in shipped shell carry `-I`; no apostrophes inside single-quoted `python3 -c` programs.
- Commits: `type(scope): subject`, scope from the allowed list, trailer
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. A repo with a user's own entry in `.agents/hooks.json` — both installers keep it byte-for-byte as
   data; pinned in Task 3 (graph-hooks) and Task 6 (handoff).
2. Installing graph-hooks after handoff and the reverse — each keeps the other's entry; pinned in Task 6.
3. A stop where `continuationActive` is true, or the marker exists — the nag says nothing (no loop); pinned in Task 5.
4. An Antigravity edit with a relative `Path` — resolved against the payload `cwd`; pinned in Task 5.
5. A `.agents/hooks.json` with a top-level `"hooks"` key (Claude shape) — kept, and the verifiers
   warn; pinned in Task 3 and Task 6.

---

### Task 1: CI runs the hook-config Python selftests

**Files:**

- Modify: `scripts/ci.sh` (`job_installer`)

Ruling to record: these five selftests pin the per-tool tables this plan changes, and no CI job runs
them today. Adding them is the only way "pinned by selftest" holds after merge.

- [ ] **Step 1:** Add one `step` per selftest to `job_installer`, each run as `python3 -I <file> --selftest`
      from its directory: `setup-graph-hooks/scripts/config/render.py`, `config/merge.py`,
      `graph-hooks/core/emit.py`, `graph-hooks/core/extract.py`, `setup-handoff/scripts/merge-hooks.py`.
- [ ] **Step 2:** Run `bash scripts/ci.sh installer`. Expected: all steps pass on the unchanged code.
- [ ] **Step 3:** Commit `ci(ci): run the hook config python selftests`.

### Task 2: graph-hooks reads and writes the Antigravity protocol

**Files:**

- Modify: `skills/engineering/setup-graph-hooks/scripts/graph-hooks/core/extract.py`
- Modify: `skills/engineering/setup-graph-hooks/scripts/graph-hooks/core/emit.py`
- Modify: `skills/engineering/setup-graph-hooks/scripts/payload.version` → `setup-graph-hooks 12`

**Interfaces:**

- Produces: `args_container(payload)` also returns `payload["toolCall"]["args"]` (after `tool_input`,
  `toolArgs`); `extract(p, "command")` reads `command` or `CommandLine`; `extract(p, "readtarget")`
  also reads `Path` and `AbsolutePath`. `translate(n, "antigravity", event)` per the table below.

- [ ] **Step 1: failing tests** in each `_selftest`:
  - extract: `{"toolCall": {"name": "run_command", "args": {"CommandLine": "grep -rn foo src/"}}}` →
    `command` = `"grep -rn foo src/"`; `{"toolCall": {"name": "read_file", "args": {"Path": "/r/a.ts"}}}`
    → `readtarget` = `"/r/a.ts"`; `{"toolCall": {"args": None}}` → `""` for both.
  - emit: `translate(deny, "antigravity", "pretool") == {"decision": "deny", "reason": "use the graph"}`;
    `translate(ctx, "antigravity", "pretool") == {}`;
    `translate(ctx, "antigravity", "session") == {"injectSteps": [{"systemMessage": {"systemMessage": "graph says X"}}]}`;
    `"permissionDecision" not in json.dumps(translate(deny, "antigravity", "pretool"))`.
- [ ] **Step 2:** `python3 -I extract.py --selftest` and `python3 -I emit.py --selftest`. Expected: AssertionError.
- [ ] **Step 3:** Implement; replace the UNVERIFIED header lines with the confirmed contract and the probe date.
      A session `systemMessage` becomes a second `injectSteps` entry of the same shape.
- [ ] **Step 4:** Both selftests print OK.
- [ ] **Step 5:** Commit with the stamp: `feat(feature): read and write the antigravity hook protocol in graph-hooks`.

### Task 3: graph-hooks writes an active named entry

**Files:**

- Modify: `config/render.py` (`antigravity()`, header), `config/merge.py` (named-entry mode),
  `setup-graph-hooks.sh` (the `antigravity)` branch), `verify-graph-hooks.sh` (wiring, fire loop,
  refresh owners, the two inert-example lines), `SKILL.md` (tool table, "Antigravity is gated" paragraph).

**Interfaces:**

- Produces: `render.py --tool antigravity` prints `{"graph-hooks": {...}}`: `PreToolUse` groups
  `run_command` → `pretool-shell` (timeout 6) and `read_file|view_file` → `pretool-read`;
  `SessionStart` flat → `sessionstart` (timeout 10); `Stop` flat → `endturn` (timeout 5) only when primary.
  Each command is `cd .. || exit 0; ` + the existing `cmd("antigravity", kind)`.
- Produces: `merge.py --file F --entry NAME` sets `F[NAME]` to stdin's `[NAME]` and keeps every other key.
- Produces: `events_of(tool: str, cfg: dict) -> dict` in render.py — `cfg["hooks"]` for the three
  hooks-keyed tools, `cfg["graph-hooks"]` for antigravity; the existing selftest uses it.

- [ ] **Step 1: failing tests.** render selftest: the existing owner/bystander loop runs over
      antigravity through `events_of`; plus `cfg = antigravity(False)`: `list(cfg) == ["graph-hooks"]`,
      `"hooks" not in cfg`, every command starts with `cd .. || exit 0; `, `SessionStart` items have no
      `"hooks"` key. merge selftest: an existing file `{"mine": {"Stop": []}, "graph-hooks": {"old": 1}, "hooks": {"x": []}}`
      merged with `--entry graph-hooks` keeps `mine` and `hooks` unchanged and replaces `graph-hooks`;
      a second identical run leaves the file byte-identical.
- [ ] **Step 2:** Run both selftests. Expected: AssertionError.
- [ ] **Step 3:** Implement render and merge. Installer: `render antigravity | python3 "$HERE/config/merge.py" --file .agents/hooks.json --entry graph-hooks`,
      print `+ .agents/hooks.json (antigravity hooks)`, and if `.agents/hooks.json.example` exists print
      that it is stale and safe to remove (never delete it).
- [ ] **Step 4:** Verifier: wired when `.agents/hooks.json` is valid JSON and holds a `graph-hooks`
      entry containing `--tool antigravity` (`add_wired antigravity`); `warn antigravity.stale_example`
      when the `.example` exists; `warn antigravity.claude_shape` when the file has a top-level `"hooks"`
      key; refresh-owner count includes antigravity (`--kind endturn` inside the file); `payload()` gains
      `antigravity:pretool-shell` → `{"toolCall":{"name":"run_command","args":{"CommandLine":"grep -rn something src/app.ts"}}}`
      and `antigravity:pretool-read` → `{"toolCall":{"name":"read_file","args":{"Path":"src/app.ts"}}}`;
      the silent-output message treats antigravity pretool-shell like copilot's. The `tool.any_wired`
      message lists antigravity.
- [ ] **Step 5:** Scratch check: `git init` a repo, write `.agents/hooks.json` with `{"mine": {"Stop": []}}`,
      run the installer with `--tools antigravity --primary antigravity`, then `verify-graph-hooks.sh`.
      Expected: `mine` kept, `graph-hooks` present with `Stop`, verifier shows `tool.wired` for antigravity
      and no `[FAIL]`. Re-run the installer: `git diff --stat` empty after the first commit.
- [ ] **Step 6:** Selftests OK; commit `feat(feature): activate antigravity hooks in setup-graph-hooks`.

### Task 4: handoff wiring writes a named `handoff` entry

**Files:**

- Modify: `skills/engineering/setup-handoff/scripts/merge-hooks.py`
- No stamp: `merge-hooks.py` is not payload (`verify-payload-version.sh` lists only `scripts/payload`
  and `assets` for setup-handoff). The stamp moves in Task 5.

**Interfaces:**

- Produces: `ANTIGRAVITY_EDIT_MATCHER` (the Global Constraints value); `SCHEMAS["antigravity"]`
  soft `[("SessionStart","sessionstart",None), ("PostToolUse","posttool-edit",ANTIGRAVITY_EDIT_MATCHER), ("PreToolUse","pretool-shell","run_command")]`,
  hard `[("PreToolUse","pretool-edit",ANTIGRAVITY_EDIT_MATCHER), ("Stop","stop",None)]`.
- Produces: `command(hdpath, "antigravity", kind)` = `cd .. || exit 0; ` + the bare form with `--tool antigravity`.
- Produces: `wire()` / `check()` for antigravity read and write `data["handoff"]` (grouped vs flat per
  Global Constraints); every other top-level key is kept. `missing_board()` for antigravity
  sessionstart prints the `injectSteps` shape.

- [ ] **Step 1: failing tests** in `_selftest`: events for antigravity primary equal the schema above;
      `wire()` into a file holding `{"graph-hooks": {"Stop": []}, "mine": {}}` keeps both and adds
      `handoff`; a second `wire()` leaves the data equal; `wire(..., primary=False)` after primary
      removes `Stop` and the `pretool-edit` group; `check()` returns 0 after wire, 2 after a hand edit
      of one command; the missing-board loop (tools list) includes antigravity and its sessionstart
      stdout parses to `injectSteps[0].systemMessage.systemMessage` containing `clone`.
- [ ] **Step 2:** `python3 -I merge-hooks.py --selftest`. Expected: AssertionError.
- [ ] **Step 3:** Implement. Keep the antigravity writer separate from the `hooks`-keyed path.
- [ ] **Step 4:** Selftest OK; commit `feat(feature): wire antigravity in the handoff hook config`.

### Task 5: the handoff hook speaks Antigravity

**Files:**

- Modify: `skills/engineering/setup-handoff/scripts/payload/hooks.sh` (`py_field`, `sed_field`,
  the `pretool-shell` block, `_emit`, the `stop` branch, the usage line)
- Modify: `payload/release.selftest.sh`, `payload/approval.selftest.sh`
- Modify: `skills/engineering/setup-handoff/scripts/payload.version` → `setup-handoff 97` (this commit)

**Interfaces:**

- Consumes: Task 4's command form (`--tool antigravity`).
- Produces: `field tool` reads `toolCall.name`; `field session` reads `conversationId`; `field path(s)`
  reads `toolCall.args` keys `Path`, `TargetFile`, `AbsolutePath` (then the existing keys), relative
  paths joined to `cwd`. `_emit deny` → `{"decision": "deny", "reason": s}`; `_emit context` →
  `injectSteps` shape; `_emit stop` for antigravity → `{"decision": "continue", "reason": s}`.

- [ ] **Step 1: failing tests** in `release.selftest.sh`, beside the Gemini cases, with a helper
      `ag_gate SESSION TOOL PATH` sending `{"conversationId":S,"cwd":"$XS","toolCall":{"name":T,"args":{"Path":P}}}`
      to `--kind pretool-edit --tool antigravity`:
  - `write_file` of `beta/b-other-handoff.md` by `xs-sess` → output contains `CLAIMED by`, and
    `decision` = `deny`; the same by `xs-other` → allow; `edit_file` with `TargetFile` absolute → deny;
  - posttool-edit by the holder renews the lease (same check as the Copilot case);
  - stop for a session holding a lease: first call → `decision` = `continue`; second call with the
    same `conversationId` → no output; a call with `"continuationActive": true` → no output;
  - sessionstart → JSON with `injectSteps[0].systemMessage.systemMessage` non-empty.
    In `approval.selftest.sh`: `{"toolCall":{"name":"run_command","args":{"CommandLine":"./.agents/handoff/handoff approve x"}}}`
    through `--kind pretool-shell --tool antigravity` → `{"decision": "ask", ...}`; `echo hi` → no output.
- [ ] **Step 2:** `env -u CLAUDE_CODE_SESSION_ID bash handoff.selftest.sh` (from `payload/`; it sources
      both files). Expected: the new cases FAIL, the rest pass. Do not edit payload files while it runs.
- [ ] **Step 3:** Implement. The stop marker is `${TMPDIR:-/tmp}/handoff-stop-nag-<conversationId>`
      (created with `: >`, never deleted by the hook). The `pretool-shell` tool allow-list gains
      `antigravity`, reading `toolCall.args.CommandLine`.
- [ ] **Step 4:** Suite passes (expect about 1075/0). `bash -n` on `hooks.sh`.
- [ ] **Step 5:** `bash scripts/sync-fixture-boards.sh` then `--check` → PASS.
- [ ] **Step 6:** Commit with the stamp and fixtures: `feat(feature): make the handoff hook speak antigravity`.

### Task 6: installer and verifier accept `--tools antigravity`

**Files:**

- Modify: `skills/engineering/setup-handoff/scripts/setup-handoff.sh` (`render_and_merge`, header usage)
- Modify: `skills/engineering/setup-handoff/scripts/verify-setup-handoff.sh` (`check_tool`, config list ~line 145)
- Modify: `skills/engineering/setup-handoff/scripts/setup-handoff.selftest.sh`
- Modify: `skills/engineering/setup-handoff/SKILL.md` (tool table, a bullet like the Gemini one)

- [ ] **Step 1: failing tests** in `setup-handoff.selftest.sh`:
  - install `--tools antigravity --primary antigravity` into a repo whose `.agents/hooks.json` holds
    `{"graph-hooks": {"Stop": [{"type": "command", "command": "x"}]}}` → file keeps `graph-hooks`
    unchanged and has `handoff` with `PreToolUse`, `PostToolUse`, `SessionStart`, `Stop`;
  - `verify-setup-handoff.sh` on it → `tool.wired` names antigravity, `tool.hook.current` ok;
  - `--local-wiring --tools antigravity` → no `.agents/hooks.json` written, stderr names the skip;
  - a top-level `"hooks"` key in the file → kept, and the verifier warns `antigravity.claude_shape`.
- [ ] **Step 2:** `bash setup-handoff.selftest.sh`. Expected: the new cases FAIL.
- [ ] **Step 3:** Implement: `antigravity)` sets `cfg="$REPO/.agents/hooks.json"` (skip under
      `--local-wiring`, same message as gemini/copilot); `check_tool antigravity "$ROOT/.agents/hooks.json"`.
- [ ] **Step 4:** Scratch check: a repo wired by both installers with antigravity, in both orders —
      both entries present after each order; simulated payloads (Task 5 shapes) give deny/allow as in Task 5.
- [ ] **Step 5:** Suites pass; commit `feat(feature): install and verify antigravity in setup-handoff`.

### Task 7: Gemini CLI is legacy — warnings

**Files:**

- Modify: `setup-graph-hooks.sh`, `verify-graph-hooks.sh`, `setup-handoff.sh`, `verify-setup-handoff.sh`
- Modify: `setup-handoff.selftest.sh`; harness graders only if a case asserts zero warnings
  (`harness/setup-graph-hooks-workspace/grade.py`, `harness/setup-handoff-workspace/grade.py`)

Warning text (both installers, to stderr, once per run):
`! Gemini CLI is legacy — consumer Gemini CLI no longer serves requests. Switch to Antigravity: re-run with --tools antigravity in place of gemini.`
Verifier: `warn gemini.legacy "gemini is wired — Gemini CLI is legacy; re-run setup with --tools antigravity"`.
Trigger: the run wires gemini, or `.gemini/` exists in the repo.

- [ ] **Step 1: failing tests** in `setup-handoff.selftest.sh`: install `--tools gemini` → stderr
      contains `Gemini CLI is legacy`; install `--tools claude` into a repo with `.gemini/` → same;
      `--tools claude` with no `.gemini/` → no warning; verifier on the gemini install → `gemini.legacy` warn.
- [ ] **Step 2:** Run it. Expected: FAIL.
- [ ] **Step 3:** Implement in all four scripts.
      setup-graph-hooks has no installer selftest: check it in a scratch repo — `--tools gemini` and
      `--tools claude` with a `.gemini/` folder both print the warning, `--tools claude` alone does not,
      and `verify-graph-hooks.sh` shows `[warn] gemini.legacy` on the gemini install.
- [ ] **Step 4:** `uv run --no-project --python 3.12 harness/lib/run-evals.py`. A case that now sees
      `gemini.legacy` and asserted no warnings: update its expectation and note the case in the commit body.
- [ ] **Step 5:** Commit `feat(feature): warn that gemini cli is legacy`.

### Task 8: docs, ADR 0032, porting-guide entry

**Files:**

- Create: `docs/adr/0032-antigravity-replaces-gemini-cli-as-the-third-tool.md`
- Modify: `skills/README.md`, `skills/engineering/initial-project/SKILL.md`, setup-graph-hooks and
  setup-handoff `SKILL.md` (Gemini rows marked legacy), root `GEMINI.md`, `ANTIGRAVITY.md`,
  `AGENTS.md` skill index rows that list Gemini, `CONTEXT.md` only if a term changes
- Board (no commit here): a section in `x442-engineering-skills-handoff` for the team port

- [ ] **Step 1:** ADR (domain-modeling format): context (consumer Gemini CLI refused 2026-12-08;
      the probe), decision (Antigravity first-class, Gemini legacy, named entries in one file, continue-once
      stop nag), consequences (enterprise Gemini keeps working; `gemini-ask-decision` stays low priority;
      removal is a later decision). Note in ADR 0031's text where it says Gemini has no ask: a pointer to 0032.
- [ ] **Step 2:** Docs edits. No `:` in frontmatter values; no emoji; no other project names.
- [ ] **Step 3:** `bash scripts/verify-standalone.sh` and `pnpm exec prettier --check` on the changed files.
- [ ] **Step 4:** Commit `docs(docs): record antigravity as the supported third tool`.
- [ ] **Step 5:** Full gates: `env -u CLAUDE_CODE_SESSION_ID pnpm run ci`, then
      `DOCKER_HOST=unix:///Users/xyzxyz442/.kiri/run/docker.sock pnpm run ci:linux`. Both pass.
- [ ] **Step 6:** Porting-guide entry on the board (standalone doc, edit freely), then the board's
      normal commit.
