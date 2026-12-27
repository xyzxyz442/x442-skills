# Run AFK Retro Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `run-afk.py run --retro` scores the last fixes, picks new ones from the evidence, files them on the board and builds them. The owner starts it with one yes, or with the alias skill `run-rsi`.

**Architecture:** A new module, `retro.py`, owns the retro step: it finds the retro skill, makes the digest, writes the prompt and checks the answer. It calls the scripts of `x442-retro` and holds no rule of its own. `board.py` files the record and the picks. `run.py` runs the step when the queue is empty, and then builds the picks with the loop that exists.

**Tech Stack:** Python 3 standard library, the handoff CLI, Claude Code 2.1.259 or later.

**Spec:** [2026-12-25-run-afk-design.md](../specs/2026-12-25-run-afk-design.md), sections "The skill", "One run", "The retro" and "The report and the return".

This is slice 3b. It needs two things on `main` first:

- [slice 3a](2026-12-27-retro-afk-mode.md), which gives `retro-evidence.py` and `retro_record.py`;
- `handoff scan FILE` in the board CLI, from the handoff `handoff-cli-secret-scan-command`.

An AFK run cannot build this plan. It changes the runner, and the runner is a frozen path.

## Rulings on the spec

The owner approves these with this plan.

1. **The runner runs the evidence script, not the session.** The session gets the digest as a file. So the keys, the scores and the checks all use the same bytes.
2. **An answer with one defect gives no pick and no record.** The run ends with the reason, and no second session repairs the answer. The next retro reads the same evidence.
3. **All text of the retro passes the board's secret scan before the first write.** One match means that nothing is filed. The CLI does not scan a standalone doc today, so the runner calls `handoff scan`.
4. **The record is filed before the picks.** When the filing of a pick then fails, its prediction names a handoff that does not exist. The next retro scores it `not merged`, and the evidence returns.
5. **A pick that needs a frozen path is filed and not built.** The runner changes `build` to `file` when a `where` path is frozen. The owner builds it.
6. **The retro leaves out the restricted handoffs of the section**, and the handoffs of the current run.
7. **`--retro` needs a free slot.** With as many handoffs as `limits.handoffs`, the plan refuses it.

## Global Constraints

- Python standard library only. Each script and test runs as `python3 -I FILE`, adds its own folder to `sys.path` and sets `sys.dont_write_bytecode = True`.
- No test starts a real `claude`. Tests use `testdata/fake-claude`.
- Never `rm -r`, `shutil.rmtree`, `git reset --hard` or a force push. Worktrees and branches stay after a run.
- The retro session may change nothing: no edit tools, a guard with no branch, the plugins of `reviewPluginsOff` off. A changed tree makes its answer void.
- No `HANDOFF_*` variable reaches a session. A failed test never prints a value from the environment.
- The report holds no worker text that the board has not scanned.
- No number is guessed in the plan output. An unmeasured number prints as `unknown`.
- A run with no `--retro` behaves as before. Each test of slices 1 and 2 passes with no change to its assertions.
- Sessions: at most `handoffs × (2 + 2 × fixRounds) + 1`.
- Writing rules: at most 25 words in a sentence, 20 in an ordered-list step, no emoji, no real project names.
- Commits: `type(scope): subject`, lowercase imperative, with the attribution trailer.

## Review Focus

1. The user folder of skills holds another skill named `retro`. The runner must not run its scripts. (Task 2)
2. The checkout has another folder name than the one in the keys of the last record. Its commit keys do not match, and a handled class comes back. The plan output names the repository name that the keys use. (Task 4)
3. The run stops on a limit after the picks are filed and before they are built. The picks stay open on the board with no lease, and the report names them. (Task 3)
4. A second retro on one day, or a pick whose id is taken. Nothing is overwritten. (Task 1)
5. The board CLI is older than `handoff scan`. The preflight refuses `--retro` and names the fix, before any session. (Task 4)

## File structure

All paths are under `skills/sdlc/run-afk/` unless they say otherwise.

| File                                                                          | Change                                                                  |
| ----------------------------------------------------------------------------- | ----------------------------------------------------------------------- |
| `scripts/board.py`, `scripts/test_board.py`                                   | `scan`, `section`, `free_id`, `file_record`, `file_pick`                |
| `scripts/retro.py`, `scripts/test_retro.py`                                   | New: the skill lookup, the digest, the prompt, the answer               |
| `scripts/run.py`, `scripts/report.py` and their tests                         | One session starter with no handoff, the retro step, the report section |
| `scripts/run-afk.py`, `scripts/plan.py`, `test_run_afk.py`                    | `--retro`, the preflight, the plan lines                                |
| `SKILL.md`, `references/*.md`                                                 | The retro run, its refusals, its report                                 |
| `skills/sdlc/run-rsi/SKILL.md`                                                | New: the alias                                                          |
| `harness/run-afk-workspace/`, `scripts/ci.sh`                                 | Proofs of a retro run, and the CI step of `test_retro.py`               |
| `docs/adr/0050-*.md`, the spec, `AGENTS.md`, `CONTEXT.md`, `skills/README.md` | The decision, the rulings, the index                                    |

---

### Task 1: The board takes a record and a pick

**Files:** Modify `scripts/board.py`. Test in `scripts/test_board.py`, on a scratch board with the real CLI.

**Interfaces:**

- Consumes: `Board._cli`, `_exists`, `_path`, `_commit`, `_parse`, `_block`, `_one`, `_arg`.
- Produces:
  - `Board.section -> Path`: the folder of the group, or the board folder on a flat board.
  - `Board.restricted() -> list[str]`: the ids of the restricted docs of the section and its archive.
  - `Board.scan(texts: dict[str, str]) -> list[str]`: writes each text to a file of mode 600 in a new temporary folder and runs `handoff scan` on it. It returns the names of the texts that matched. Any exit but 0 and 1 raises `BoardError`.
  - `Board.free_id(stem: str) -> str`: `stem`, else `stem-2`, `stem-3`, and so on.
  - `Board.file_record(id: str, run: str, body: str) -> str`: a standalone doc with role `reference` and title `Retro — DATE`. The body replaces the template sections as it is, with its own `##` headings.
  - `Board.file_pick(pick: Pick, record: str, run: str) -> str`: a coordination handoff with `## Context`, `## Where`, `## Verify` and `## Decisions`. It returns the doc id.
  - `@dataclass(frozen=True) class Pick: id, title, context, where: tuple[tuple[str, str], ...], verify: tuple[tuple[str, str], ...], keys: tuple[str, ...], cls: str, build: bool`

`## Decisions` of a pick holds these lines: `Picked by AFK run RUN from RECORD. No person picked it.`, `The owner's yes to --retro covers the build. The merge stays with the owner.` and, for a filed pick, `Not built in the run: it needs a frozen path or a decision of the owner.` The note of the doc is `afk pick, RECORD`. Its Context ends with the evidence keys.

- [ ] **Step 1: Write the failing tests.**
  - `test_a_record_is_a_marker`: file a record. `handoff show ID` prints it, its type is `standalone`, and `retro-evidence.py --json` names it as the marker.
  - `test_a_pick_can_be_selected`: file a pick, then `select([id], 3)` accepts it. `verify_boxes` returns its boxes.
  - `test_a_pick_says_afk`: the note, and the first line of Decisions.
  - `test_text_of_a_pick_makes_no_heading`: a context with `## Verify` and a fence gives the same four sections.
  - `test_free_id_counts_up`: with `retro-D` live and `retro-D-2` archived, the answer is `retro-D-3`.
  - `test_scan_names_the_text_and_not_the_value`: a planted fake token gives `["record"]`. The value is in no output and no exception.
  - `test_scan_needs_a_cli_that_has_it`: a stub CLI that exits 3 raises `BoardError`.
  - `test_restricted_lists_live_and_archived_docs`.
- [ ] **Step 2: Run them to see them fail.** `python3 -I scripts/test_board.py`. Expected: `AttributeError` for each new name.
- [ ] **Step 3: Implement.** `file_report` and `file_record` share one helper for `new`, the body and `_commit`. `_commit` gets the words of its message from the caller.
- [ ] **Step 4: Run the tests.** Expected: `OK`.
- [ ] **Step 5: Commit** `feat(feature): file a retro record and its picks from an afk run`.

### Task 2: The retro step without a session

**Files:** Create `scripts/retro.py` and `scripts/test_retro.py`. Modify `scripts/ci.sh` at the root (one `step` line after `run-afk test_chain.py`).

**Interfaces:**

- Consumes: `retro-evidence.py --section --repo --exclude --json`, and `retro_record.py schema | check | render`, all of slice 3a. `Board.section`, `Board.restricted`, `Pick`.
- Produces:
  - `find_skill(here: Path) -> Path | None`: the first of `x442-retro` and `retro`, beside the folder that `here` resolves to, that holds `scripts/retro_record.py`.
  - `class Retro(skill: Path, folder: Path)`, where `folder` is `RUN/retro`, mode 700.
  - `Retro.digest(section: Path, repo: Path, exclude: Iterable[str]) -> dict`, and it writes `digest.json`.
  - `Retro.schema() -> dict`.
  - `Retro.prompt(repo: Path, slots: int, frozen: tuple[str, ...]) -> str`.
  - `Retro.check(answer: dict, slots: int) -> list[str]`, and it writes `answer.json`.
  - `Retro.picks(answer: dict, frozen: tuple[str, ...], free: Callable[[str], str]) -> tuple[Pick, ...]`. It gives each pick a free id, turns `build` into `file` for a frozen path, and writes both back to `answer.json`.
  - `Retro.record(id: str, run: str) -> str`.
  - `class RetroError(Exception)`: a script exited 2, printed no JSON, or passed its limit of 120 seconds.

Each script runs with `sys.executable -I`, through `run_group`, with `child_env({})`.

The prompt holds these parts, in this order. It names the digest file and does not copy it.

1. Read `SKILL_DIR/SKILL.md` and `SKILL_DIR/references/afk-mode.md`, and work in the AFK mode.
2. The path of the digest, the number of slots, and the frozen paths.
3. Change nothing, ask nothing, and return the answer.

- [ ] **Step 1: Write the failing tests**, on a scratch section and a scratch repository, with the real scripts of `x442-retro`.
  - `test_another_retro_skill_is_not_used`: beside a link named `x442-run-afk`, a folder `retro` with only a `SKILL.md` gives `None`. The link itself resolves to the repository, and then the answer is its `retro`.
  - `test_the_digest_leaves_out_this_run_and_restricted_docs`.
  - `test_a_defect_comes_back_as_text`: an answer with an unknown key gives one line that names it.
  - `test_a_frozen_path_is_filed_and_not_built`: `where` holds `scripts/ci.sh`, and frozen holds `scripts/ci.sh`. The pick has `build=False`, and the record says `afk, file ID`.
  - `test_a_taken_id_changes_in_the_pick_and_the_record`: `free` returns `x-2`. The pick, `## Filed` and `## Predictions` all say `x-2`.
  - `test_the_prompt_names_the_files_and_the_slots`.
  - `test_a_failing_script_is_a_retro_error`.
- [ ] **Step 2: Run them to see them fail.** Expected: `ModuleNotFoundError` for `retro`.
- [ ] **Step 3: Implement `retro.py`**, and add the CI step.
- [ ] **Step 4: Run the tests and `bash scripts/ci.sh python-isolated`.** Expected: `OK`, and exit 0.
- [ ] **Step 5: Commit** `feat(feature): prepare and check the retro of an afk run`.

### Task 3: The run does the retro and builds its picks

**Files:** Modify `scripts/run.py` and `scripts/report.py`. Test in `scripts/test_run_afk.py` and `scripts/test_report.py`.

**Interfaces:**

- Consumes: Tasks 1 and 2, and `Plan.retro: Path | None`, the skill folder. This task adds the field with the default `None`. Task 4 sets it.
- Produces:
  - `Run.launch(role, label, cwd, folder, added, prompt, *, lease: str | None, schema=None, agents=None, read_only=False) -> session.Result`. It holds what `start` does now, but for `rec`. `start(rec, ...)` calls it and then sets `rec.end` and `rec.denials`.
  - `Run.tick(lease: str | None, model: str)`. With `None` it keeps no lease alive.
  - `Run.retro_step() -> list[board.Doc]`: the picks to build, in order.
  - A ledger event `retro` with `end`, `reason`, `record`, `unjudged`, `scores` (`id`, `word`) and `picks` (`id`, `title`, `class`, `build`).

The step, in order:

1. Return at once when `plan.retro` is `None`, when the run is halted, or when no slot is left. The free slots are `cfg.handoffs − len(plan.work)`.
2. `await_go("retro")`. The first usage reading also stores the week start of the retro model.
3. Make a detached worktree `REPO-afk-retro-RUN` at the tip of the run branch. Make the digest from the main checkout, because the keys use its folder name.
4. Start one read-only session with the schema, and at most `REVIEW_AGENTS` sub-agents.
5. The answer is void when the session did not end `ok`. It is also void when a guard hook or the tree changed.
6. `check`, then `picks`, then the record text. Scan the record and each pick.
7. File the record, and then each pick. A pick that cannot be filed becomes a note, and the others go on.
8. Read each `build` pick with `select`, and return the docs.

The step fails on a void answer, a defect, a scan match or a `RetroError`. Then it writes the event with the reason, and halts the run with `the retro gave no usable answer`. The defects go into the ledger, and the report shows only their number.

`execute` handles `plan.work`, then the docs of `retro_step`, through one shared loop body. So a stop, a limit and two gaps in a row act the same on both.

- [ ] **Step 1: Write the failing tests** with `fake-claude`, a real board and real worktrees.
  - `test_a_retro_files_and_builds_its_pick`: one handoff, `--retro`, one `build` pick. Roles in order: `build, review, retro, build, review`. The pick is merged into the run branch and waits for review. Exit 0.
  - `test_a_retro_alone`: no ids. The first session has the role `retro`.
  - `test_a_file_pick_is_not_built`: no session after the retro. The doc is open and has no lease.
  - `test_no_class_ends_the_run_well`: the record is filed with `No class`, there is no pick, and the exit is 0.
  - `test_a_defect_files_nothing`: no new doc but the report. Exit 1. The report says `the retro gave no usable answer`, and holds no text of the answer.
  - `test_a_secret_in_a_pick_files_nothing`.
  - `test_a_retro_that_writes_a_file_is_void`.
  - `test_no_retro_after_a_stop`: a hard stop in the build gives no session with the role `retro`.
  - `test_a_stop_after_the_filing_leaves_the_picks_open`: the stop file appears during the retro. The picks are on the board with no lease, and the report lists them as `NOT STARTED`.
  - `test_the_week_rise_of_the_retro_model`: a retro model with its own weekly row is compared with its own start.
  - `test_the_retro_session_is_read_only`: its settings deny the edit tools and turn the plugins off, and its environment holds no `HANDOFF_` name.
  - In `test_report.py`: `test_a_retro_has_its_section`, `test_the_picks_are_in_the_table` and `test_a_run_without_a_retro_has_no_section`.
- [ ] **Step 2: Run them to see them fail.**
- [ ] **Step 3: Split `start` into `launch` and `start`** with no change of behavior. Run `test_run_afk.py`: each old test passes.
- [ ] **Step 4: Implement the step and the loop.** The report gets `### Retro` after the table: the record id, each score, each pick with `built` or `filed only`, and the number of items not judged. A pick to build also gets its row in the main table.
- [ ] **Step 5: Run the tests of the folder.** Expected: `OK` for each file.
- [ ] **Step 6: Commit** `feat(feature): run a retro after the queue of an afk run`.

### Task 4: The command and the plan

**Files:** Modify `scripts/run-afk.py` and `scripts/plan.py`. Test in `scripts/test_run_afk.py`.

**Interfaces:**

- Consumes: `retro.find_skill`, `Board.scan`, `Plan.retro`.
- Produces: `plan [ID...] [--retro]` and `run [ID...] [--retro]`. With no id and no `--retro`, exit 2 and `name a handoff, or use --retro`.
- Produces: `make_plan(repo, cfg, env, ids, lock, retro: bool = False)`.

With `--retro`, the preflight adds a problem for each of these:

| Cause                                | Text                                                                               |
| ------------------------------------ | ---------------------------------------------------------------------------------- |
| No retro skill beside this one       | `--retro needs the skill x442-retro next to this one`                              |
| `handoff scan` on a clean text fails | `the board CLI has no scan command: update the board with the setup-handoff skill` |
| No slot is left                      | `--retro needs a free handoff slot, and limits.handoffs is N`                      |
| The digest cannot be made            | `the retro evidence cannot be read: REASON`                                        |

The plan prints these lines after the handoffs:

```text
Retro: yes, when the queue is empty. N evidence items, M open predictions, repository name NAME
     It may pick up to S fixes. Your yes also covers building them. The merge stays with you
```

The session count adds 1 and counts the slots of the picks. The models line adds `retro NAME, effort EFFORT`. The medians add the role `retro`. Without `--retro`, the output is the same as before, byte for byte.

- [ ] **Step 1: Write the failing tests:** one for each row of the table, `test_a_plan_with_a_retro_names_what_the_yes_covers`, `test_no_id_and_no_retro_is_refused`, `test_a_plan_without_a_retro_is_unchanged`, `test_a_retro_with_no_open_handoff_can_start`.
- [ ] **Step 2: Run them to see them fail.**
- [ ] **Step 3: Implement.** The plan makes its digest in a temporary folder and starts no session.
- [ ] **Step 4: Run the tests.** Expected: `OK`.
- [ ] **Step 5: Commit** `feat(feature): add the retro option to the afk command`.

### Task 5: The alias, the texts and the proofs

**Files:**

- Create: `skills/sdlc/run-rsi/SKILL.md`, `docs/adr/0050-an-afk-retro-files-its-own-picks-and-the-owner-merges.md`
- Modify: `skills/sdlc/run-afk/SKILL.md`, its `references/config.md`, `refusals.md` and `report.md`, the spec, `AGENTS.md`, `CONTEXT.md`, `skills/README.md`, `skills/sdlc/README.md`, `harness/run-afk-workspace/grade.py`, `harness/run-afk-workspace/evals/evals.json`

- [ ] **Step 1: The alias.** Frontmatter: `name: x442-run-rsi`, a description with no trigger phrase, and `disable-model-invocation: true`, with a link to the Claude Code skills documentation in the body. The body, in at most 15 lines: load `x442-run-afk`, prepare a run with `--retro` and no ids, and print its command. The rules of that skill apply.
- [ ] **Step 2: `run-afk/SKILL.md`.** Add the retro run to Steps 1 and 2, with the two commands. In Step 3, add: read `### Retro`, and review the scores and each filed pick. Remove the line `No retro: a run does not learn from its own mistakes yet.` In `references/`, add each new refusal in the words of the plan, `models.retro`, and the report section.
- [ ] **Step 3: ADR 0050.** It records rulings 1 to 5, and rulings 1 to 3 of slice 3a. Amend the spec where they change it.
- [ ] **Step 4: The harness.** Add a retro run to the good world, with its scores, a built pick and a filed pick. Add four bad runs, each with one failing check. The first has a pick with no `afk` note. The second has a filed pick that holds a lease. The third has a record that leaves out a digest key. The fourth filed a doc for an answer with a defect. Add a check of the alias: the frontmatter key, the name and `--retro` in the body. The commands of `SKILL.md` are proved as before.
- [ ] **Step 5: Check.** Run `bash scripts/ci.sh check-skill`, `bash scripts/ci.sh standalone`, and `run-evals.py` for `run-afk-workspace` and `retro-workspace`. Expected: exit 0 for each.
- [ ] **Step 6: Commit** in two parts: `feat(feature): add the x442-run-rsi alias` and `docs(docs): describe the retro run`.

### Task 6: One supervised run

The owner starts it. The agent prepares it and reads the result.

- [ ] **Step 1: Update the board** with `setup-handoff`, so that `handoff scan` exists there. Ask the owner first.
- [ ] **Step 2: Make the first run small.** Offer to set `limits.handoffs` to 1 in the owner's `~/.agents/afk.json`. That is at most 5 sessions: one retro, one build, one review, one fix and one more review. Set it back after the run.
- [ ] **Step 3: Run `plan --retro`** and read it with the owner. Print the run command.
- [ ] **Step 4: Compare the result with the board:** the record cites each key of `RUN/retro/digest.json` once. Each pick has Context, Where and Verify, and says `afk`. The report has `### Retro`.
- [ ] **Step 5: Type the alias as a slash command** in a new session. It loads. In another new session, ask for the list of skills. The alias is not in it.

## Verification against the handoff

| Box    | Proof                                                                                                             |
| ------ | ----------------------------------------------------------------------------------------------------------------- |
| mode   | `test_a_retro_files_and_builds_its_pick`, `test_a_pick_says_afk`, `test_a_file_pick_is_not_built`                 |
| safe   | `test_a_defect_files_nothing`, `test_a_secret_in_a_pick_files_nothing`, `test_a_retro_that_writes_a_file_is_void` |
| before | The tests of slices 1 and 2 pass unchanged, and `test_a_plan_without_a_retro_is_unchanged`                        |
| alias  | The harness check of the frontmatter, and Task 6, Step 5                                                          |
| live   | Task 6, with the run id and the record id                                                                         |
| suite  | `pnpm run ci` and `pnpm run ci:linux` exit 0                                                                      |
