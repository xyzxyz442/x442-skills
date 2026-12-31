# harness/

Skill evaluation harness for x442-skills. The design doc is
[../docs/harness-structure.md](../docs/harness-structure.md) — it owns the contracts
(file formats, library API surface, exit codes, fixture guidance). This file says what is
here and how to run it, and does not restate them.

A skill is prose that changes an assistant's behavior, so "does it work" is an
**evaluation**, not a unit test: run the skill against a realistic fixture project, then
grade the artifacts it produces — ideally A/B, the same case with the skill on vs off. This
directory holds the fixtures, eval cases, graders, and aggregated results that make that
repeatable.

## Layout

The shared library is not here. It ships with the
[`check-skill`](../skills/engineering/check-skill/SKILL.md) skill, in `scripts/harness/`, so a repo that
has the skill can grade its own skills. `LIB` below stands for that folder.

```text
harness/
├── README.md                       # this file
├── lib/                            # the fake tracker and approval fixtures of some selftests
├── initial-project-workspace/      # one workspace per skill under test
├── setup-project-tooling-workspace/
├── setup-graph-hooks-workspace/
├── register-cross-repo-graph-workspace/
├── repair-graph-hooks-workspace/
├── setup-handoff-workspace/
├── run-handoff-workspace/
├── delegate-handoff-workspace/
├── repair-handoff-workspace/
├── register-cross-repo-handoff-workspace/
├── setup-delegate-agent-workspace/
├── setup-secret-guard-workspace/
├── setup-vault-workspace/
├── check-skill-workspace/
├── release-announcement-workspace/
├── setup-skill-routing-workspace/
├── audit-skills-workspace/
├── debug-workspace/
├── review-handoff-workspace/
├── retro-workspace/
├── swarm-handoff-workspace/
├── run-afk-workspace/
├── ground-workspace/
├── promote-workspace/
├── research-workspace/
└── agents-md-blocks-workspace/     # cross-skill: the shared AGENTS.md managed-block invariant
```

Each `<skill>-workspace/` holds `evals/evals.json`, `fixtures/`, `grade.py`, and
`iterations/` (results). Workspace directories use the skill's **unprefixed** folder name;
the `x442-` prefix lives only in the skill's frontmatter `name` and in `evals.json`'s
`skill_name`.

`agents-md-blocks-workspace/` is the exception and names an invariant instead of a skill: five
skills splice a managed block into the same `AGENTS.md` through five separate implementations,
and every one of them shipped the same defect — no blank line survived between a managed block
and whatever followed it, and one deleted every byte after its own end marker on removal. No
per-skill workspace could have caught it, because each grades one skill against one repo and the
defect is only reachable once two skills write the same file. Its `evals.json` carries no
`skill_path` and no `verify_script`; it discovers every splice implementation under `skills/` by its head/tail surgery and grades each directly and then
runs `setup-graph-hooks` and `setup-handoff` for real into one isolated repo. Put a case here
whenever the thing under test is a contract _between_ skills.

## Two layers: `verify-*.sh` vs `grade.py`

Each shipped skill bundles a read-only verifier in its own `scripts/` that ends with a
`Summary: N passed, W warnings, F failed` line and exits non-zero on any FAIL. That line plus
the exit code **is** the contract; the harness parses nothing else.

The harness **reuses** those verifiers rather than duplicating them: a workspace `grade.py`
runs the skill's own verifier, turns its summary into one `grading.json` expectation, and
then adds only the assertions a verifier structurally cannot make — it sees the end state of
one repo, with no memory of what the repo looked like before and no notion of a case that was
supposed to fail:

- **idempotency** — a re-run leaves an empty diff
- **precondition refusal / non-fabrication** — the skill correctly stopped, and invented nothing
- **behavioral** — fire the artifact the skill produced and assert on what it decides at runtime

The verifier stays the single source of truth for "wired correctly."

## Grading every scripted case (no agent)

Post-state, precondition and behavioral cases need no agent: their fixture already is the state
to grade. `LIB/run-evals.py` grades every one of them on a scratch copy of its fixture
and exits non-zero if any assertion fails. A pre-state case is an input that fails by design until
an agent runs the skill, so it is graded untouched and must fail. `pnpm run ci` runs it as the `harness` job,
and the `harness` workflow runs it on `main`.

```bash
uv run --no-project --python 3.12 skills/engineering/check-skill/scripts/harness/run-evals.py [--workspace NAME]
```

## Running an eval (agent-driven)

`LIB/ab-eval.py NAME-workspace` plans, runs and grades an A/B. It starts no session by default. See
[tier 2 of `check-skill`](../skills/engineering/check-skill/SKILL.md#tier-2--measure-a-skill). The
steps below are the same work by hand.

Only step 1 needs an agent. **Steps 2-4 make no LLM calls** — they post-process local files,
so they are always safe to rerun by hand or in CI.

1. Copy the fixture to a scratch workspace and `git init` it; run the eval prompt, with the
   skill loaded (`with_skill`) or not (`without_skill`). Capture produced files into
   `run-N/outputs/` and metrics into `run-N/timing.json`.
2. `python3 <skill>-workspace/grade.py <produced-dir> <eval-id> --out <run-N>/grading.json`
   — the graders self-isolate (`grade_common.isolated_git_target`): if you point one at a
   fixture nested inside this repo, it copies it to its own temp git root first, so the bundled
   `verify-*.sh` and the git-clean check grade the fixture, not x442-skills. You can grade a
   post-state fixture in place without staging it out yourself.
3. `python3 -I LIB/aggregate.py <iteration-dir>` → `benchmark.json` + `benchmark.md`
4. Write `analyst_notes.md` — what the deltas mean and what to change in the skill.

Self-test the shared library at any time:

```bash
for m in grade_common aggregate reorg; do python3 -I skills/engineering/check-skill/scripts/harness/$m.py --selftest; done
```

## Keeping fixture boards in sync with the payload

A handoff fixture board is a committed snapshot of an installed board, so the files the installer
copies verbatim — the dispatcher, `hooks.sh`, `config.sh`, `README.md`, the doc templates — are
**mirrors of `setup-handoff`'s payload**. Edit the payload and they drift, and the idempotency
evals fail with "re-run produces an empty diff", which names the symptom and not the file.

```bash
bash scripts/sync-fixture-boards.sh         # refresh every mirror
bash scripts/sync-fixture-boards.sh --check # report drift, write nothing (exit 1 if any)
```

It only refreshes files a fixture already carries, never adds new ones, and skips the fixtures
whose board is a deliberately old install (`stale-stamp`, `legacy-install`) — there, the stale
mirror _is_ the scenario.

`--check` is a **gate**, not advice: the pre-commit hook (`scripts/husky.sh pre-commit`) runs it
over the whole tree and refuses the commit on drift, and `pnpm run ci` (before a merge) and the
`harness-fixtures` workflow (on `main`) run it for the case where the hook was bypassed or never
installed. The stamp is the reason it is
whole-tree rather than staged-only — a bump to `payload.version` is what makes every fixture
stale, and the fixtures are not what is staged. Payloads 28, 29 and 30 each shipped without
this refresh and the graders were the first thing to notice; the gate exists so that cannot
recur.

The `handoff` CLI is deliberately **not** mirrored into fixtures. A board's `handoff` is a small
dispatcher; the harness points `$HANDOFF_BIN` at the skill's payload
(`grade_common.payload_cli`), so every fixture runs the binary under test by construction and a
stale committed copy is impossible rather than merely discouraged.

That pin makes one class of case impossible to write by accident: anything about how a board
behaves when the CLI **cannot** be resolved. `setup-handoff-workspace`'s `cli-unresolvable` case
closes all three rungs at once — `$HANDOFF_BIN` genuinely unset (a `None` value in `_run`'s
`env_extra` unsets rather than blanks, since an empty string is still a set variable the ladder
would read), `$XDG_DATA_HOME` pointed at an empty directory so the harness machine's own install
cannot answer, and fixture boards vendoring no copy. Its sibling `board-override` drives one
dispatcher against a second board through `$HANDOFF_BOARD_PATH`. Both grade behavior no
post-state fixture can hold, because what they assert about is the resolution step that happens
before the CLI ever starts.

## Guardrail

Do not launch automated multi-run LLM loops without first computing the expected call count
and getting explicit confirmation. Default to at most 3 runs per configuration.

## Status

- **The library** (in `check-skill`) — implemented and self-tested. `grade_common.py` (assertions, verifier wrapper,
  shared `grade.py` CLI), `aggregate.py` (→ `benchmark.json`/`.md` with with/without/delta),
  `reorg.py` (raw runs → canonical tree).
- **`initial-project-workspace/`** — fixtures `nest-new` (fresh), `nest-existing`
  (preserve-existing; the grader asserts the `orders-ingest-v2` consumer-group note survives),
  `ts-library` (already wired → idempotency), `old-section`, `stale-stamp` and `bad-markers`
  (a governance block with no end marker, so the verifier fails). Grader wraps
  `verify-initial-project.sh`.
- **`setup-project-tooling-workspace/`** — fixtures `scaffolded` (a fully wired Node/TS post-state
  → 1.00 + idempotent) and `fresh` (a bare Node project — a pre-state input that fails until an
  agent scaffolds the tooling). The skill ships no scaffolder, so `scaffolded` is hand-assembled
  from its `assets/`; the verifier is Node-rooted for every language. Grader wraps
  `verify-project-tooling.sh`.
- **`setup-graph-hooks-workspace/`** — fixtures `no-agents-md` (precondition: the skill must
  stop and defer to `initial-project`), `fresh-wired`, `all-wired`, `copilot-primary-wired`,
  `both-wired` (single-refresh-owner invariant across two tools), and `graph-built` — a
  **behavioral** fixture carrying a real, hand-built `graph.db` + `graphify-out/graph.json`,
  so the grader can fire the wired dispatcher and prove it actually steers grep and reads
  toward the graph rather than merely being installed. Grader wraps `verify-graph-hooks.sh`.
- **`register-cross-repo-graph-workspace/`** — fixtures `not-configured` (a wired repo with no
  `.graph-repos.json`: the verifier must `[skip]` and exit 0, not FAIL) and `single-sibling` (a
  consumer + a sibling carrying a prebuilt `graph.db`). A synced repo cannot ship as a static
  fixture — its post-state embeds absolute registry/block/merged-graph paths — so the fixtures
  ship only portable inputs and the grader manufactures the machine-specific state **hermetically**:
  an isolated copy under a throwaway `$HOME` with a seeded registry, then it runs the skill's own
  LLM-free `sync-cross-repo-graph.sh` (building each repo's graphify graph in the sandbox) and
  verifies. The real `~/.code-review-graph` is never touched. The grader is explicit about its tool
  dependencies: it **fails fast** with a legible precondition when `code-review-graph` is absent,
  and records the graphify merged-graph facet as a `skipped()` expectation (visible in
  `summary.skipped`) when `graphify` is absent, rather than silently covering less. Grader wraps
  `verify-cross-repo-graph.sh`.
- **`repair-graph-hooks-workspace/`** — `repair-graph-hooks` ships no verifier of its own; its
  success condition is that `setup-graph-hooks`' `verify-graph-hooks.sh` goes green again, so the
  grader wraps that. Fixtures: `healthy` (repair is a no-op → directly gradeable), `broken-json`
  and `missing-core` (repair TARGETS — drifted inputs that fail the verifier by design until an
  agent runs the skill, then re-graded to 0 failed).
- **`run-handoff-workspace/`** — behavioral: `run-handoff` ships no scripts of its own, so the
  grader drives the installed `handoff` CLI directly against fixture `board-wired`, following the
  claim → work → release discipline. `discipline-done` asserts that claiming, doing the work, and
  releasing `--status done --verified-by` leaves a schema-valid doc archived with `verified_at`
  stamped, the lease released, and `INDEX.md` regenerated under Archive; `discipline-blocked`
  asserts that claiming and releasing `--status blocked --blocked-on` sets `status`/`blocked_on`
  and releases the lease while keeping the doc on the open board; `slice-hand-back` drives a slice
  with a plan link, three verification boxes and two open calls through a `--for-review` release
  that leaves a box out, the `list` open-call count, and a `done` that names every box and answers
  every call, and asserts the warnings, the archived `plan` link and `verified_by`. Grader wraps
  `verify-setup-handoff.sh` for environment sanity.
- **`delegate-handoff-workspace/`** — `delegate-handoff` ships no verifier of its own, so the
  grader wraps `verify-setup-handoff.sh` for environment sanity (same pattern as
  `run-handoff-workspace`'s grader) and then drives the board's own installed `handoff` binary
  directly. Fixtures: `unwired` (pre-state baseline, no `.agents/handoff` at all → 0.00),
  `exportable` and `bundle` (post-state boards the grader exports itself, asserting the produced
  brief's `repo_root_commit` matches the isolated copy's real HEAD and the doc is stamped
  `delegated_to` with a held lease), `returned-clean` (an already-exported board with a clean
  filled-in brief — import must splice the result and leave `status` open, never closing it) and
  `returned-hostile` (three hostile briefs — unfilled, wrong-repo, secret-bearing — each refused
  with its own message while leaving the doc byte-for-byte unchanged).
- **`release-announcement-workspace/`** — the harness's first **text-output** grader: the skill
  ships no scripts and produces prose, so there is no `verify-*.sh` to wrap (`evals.json` omits
  `verify_script`; nothing in the library reads it) and the produced `ANNOUNCEMENT.md` is graded
  directly against the skill's own `## Rules`/`## Verification` sections — structure, attribution
  (the non-public upstream is never named), no marketing language, no invented numbers (every
  digit run must trace to the input files), status promotions stated, no destructive commands.
  Emoji are never graded — announcements may carry them by house style. Fixtures: `release-input`
  (a pre-state input project with a changelog engineered to exercise every rule), and two
  deterministic controls proving the grader can both pass and fail: `announcement-good`
  (post-state, grades 1.00) and `violations` (breaks each rule, grades well below 1.00 with
  failing expectations naming the rule broken).
- **All twelve engineering skills now have a workspace** — every skill in `skills/README.md`'s
  `engineering/` catalog table (`initial-project`, `setup-project-tooling`, `setup-graph-hooks`,
  `repair-graph-hooks`, `register-cross-repo-graph`, `setup-secret-guard`, `setup-handoff`,
  `run-handoff`, `delegate-handoff`, `repair-handoff`, `register-cross-repo-handoff`, `check-skill`). Every grader wraps its target with
  `isolated_git_target` (a fixture nested in this repo is relocated to its own git root, so the
  bundled `verify-*.sh` grades the fixture, not x442-skills) and may emit `skipped()` expectations —
  counted in `summary.skipped` and excluded from `pass_rate` — so a run that covers less (an
  optional graph tool absent) is never silently green. Each eval carries a `kind`
  (`pre-state` | `post-state` | `precondition`); graders print a hint when a pre-state fixture is
  graded raw, so its expected 0.00 doesn't read as breakage.
- **First iterations committed (deterministic).** `setup-graph-hooks` and `setup-project-tooling`
  each have an `iterations/iteration-1/` with a `+1.00` benchmark: `with_skill` is the skill's own
  tooling applied to the pre-state fixture, `without_skill` is the untouched fixture. Executor is
  `deterministic (no LLM)`, so the delta is structural — it exercises the grade → aggregate →
  benchmark pipeline end-to-end and is the template for an agent A/B. The first agent A/B is
  `review-handoff-workspace/iterations/iteration-1`, which `ab-eval.py` ran with LLM sessions. Only `benchmark.{json,md}`, `analyst_notes.md`, and per-run
  `grading.json`/`timing.json` are committed; the produced `outputs/` trees are gitignored.

## Fixtures are inputs, not source

Fixtures are sample projects the harness feeds to a skill. They are held to a different
standard than repo source, and two rules keep them honest.

**Never "fix" a fixture.** They are _deliberately_ imperfect — a fixture's whole job can be to
start out unwired, or to carry a stale config — so an autofix destroys the case it exists to
test. Prettier does normalize fixture `.json`/`.md` via the repo's pre-commit hook, which is
safe today because graders assert on content (`@AGENTS.md` is present, a routing block exists),
never on byte-exact formatting. If you ever add a fixture whose exact bytes are the thing under
test, exclude it from [.lintstagedrc.json](../.lintstagedrc.json) rather than letting the hook
rewrite it.

**Regenerate the wired ones; never hand-edit them.** A wired fixture is the installer's output,
so it goes stale the moment the skill changes — and a stale fixture fails the idempotency evals
for a reason that has nothing to do with the skill being wrong. Rebuild with the tools/primary
combination the eval id names:

```bash
INSTALLER=skills/engineering/setup-graph-hooks/scripts/setup-graph-hooks.sh
bash "$INSTALLER" harness/setup-graph-hooks-workspace/fixtures/all-wired --tools claude --primary claude
```

Because they are the installer's output rather than hand-maintained files, a wired fixture
cannot silently drift from the skill it tests — regenerating simply reveals the drift. One
thing the installer clobbers on the way through and you must restore: `graph-built/.gitignore`,
whose negations are what keep the prebuilt graph committable.
