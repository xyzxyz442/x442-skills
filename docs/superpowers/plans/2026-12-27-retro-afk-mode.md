# Retro AFK Mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `x442-retro` can score the predictions of earlier retros, and it can return its picks as checked JSON when no person is present.

**Architecture:** `retro-evidence.py` reads the predictions and scores that earlier retro records hold, and works out one word for each open prediction. A new script, `retro_record.py`, owns the JSON contract of the AFK mode: the schema, the check and the record text. The skill text gets one short section and one reference file. Nothing here starts a session or writes to a board.

**Tech Stack:** Python 3.9 standard library, the existing bash selftest.

**Spec:** [2026-12-25-run-afk-design.md](../specs/2026-12-25-run-afk-design.md), section "The retro".

This is slice 3a. Slice 3b is [the runner side](2026-12-27-run-afk-retro-loop.md): it starts the session, files the picks and the record, and builds the picks.

## Rulings on the spec

The spec leaves these open. The owner approves them with this plan.

1. **`done` on the board stands for merged.** The board closes a handoff only with evidence, after the owner merged it. The script asks git nothing.
2. **The clock starts when the fix is done, not when the retro ran.** `due = fix_done + (by − record date)`. A fix that waits two weeks for the merge still gets its full 30 days.
3. **The script gives `not merged`, `too early` and `held`. The session gives only `failed`.** It must cite an evidence key dated after the fix. The three other words need no judgment.
4. **A `not merged` class returns to the evidence, but a second fix is not filed while the first one is open.** Its keys come back with the flag `returned`. When the fix handoff is gone from the board, the class can be picked again.
5. **A key that the session did not judge goes to the watch list.** The first digest holds about 200 items. One forgotten key must not void the whole retro. The record says how many keys were not judged.
6. **A fix that needs a check, a hook or a test names the past mistake that it must fail on.** The field is `fails_on`, and it is one of the class's own keys.
7. **Predictions are written only by the AFK mode.** An attended retro scores open predictions when there are any, and makes none. So its output stays the same on a board with no prediction.

## Global Constraints

- Change only `skills/sdlc/retro/**`, `CONTEXT.md` and `skills/README.md`. Do not touch `harness/`, `scripts/ci.sh`, `.check-skill.json`, `package.json` or `skills/sdlc/run-afk/`.
- The harness of the attended retro passes with no change to it.
- Python standard library only, Python 3.9 or later. Each script runs as `python3 -I FILE` and sets `sys.dont_write_bytecode = True`.
- The scripts write no file and start no session.
- `scripts/ci.sh` calls only `retro-evidence.selftest.sh`. New tests run from that file.
- Writing rules: at most 25 words in a sentence, 20 in an ordered-list step. No emoji, no real project names, no `:` in a frontmatter value.
- Commits: `type(scope): subject`, lowercase imperative, with the attribution trailer.
- No A/B run is needed for the skill text. The owner decided this with the plan.

## The two line formats

Both scripts and the tests use these exact lines. The separator is a space, an em dash and a space.

```text
## Predictions
- prediction:RECORD:N — by YYYY-MM-DD — fix HANDOFF-ID — level LEVEL — keys KEY1, KEY2 — CLASS — WHAT

## Scores
- prediction:RECORD:N — WORD — REASON
```

- `RECORD` is the id of the retro record without `-handoff`. `N` counts from 1.
- `LEVEL` is one of `structure`, `check`, `hook`, `test`, `text`, the highest first.
- `WORD` is one of `held`, `failed`, `too early`, `not merged`. The first two close a prediction.

## Review Focus

1. A person edited a record by hand and broke a prediction line. The line is named on stderr, and the other lines still count. (Task 1)
2. A fix handoff was moved to another board, or retired. The archive then holds a doc that is not finished work. The word is `not merged`, not `held`. (Task 1)
3. The text of a commit or a board line contains an evidence key, `[expired]` or `<!--`. The record that holds it must still read back right. (Task 3)
4. The session picks a class that an open handoff already fixes. The check refuses it. (Task 2)
5. A retro runs twice on one day. The records `retro-DATE` and `retro-DATE-2` have separate predictions. (Task 1)

## File structure

All paths are under `skills/sdlc/retro/`.

| File                                                       | Change                                                         |
| ---------------------------------------------------------- | -------------------------------------------------------------- |
| `scripts/retro-evidence.py`                                | Reads predictions and scores; `--exclude`; the flag `returned` |
| `scripts/retro-evidence.selftest.sh`                       | New cases, and one call of `test_retro_record.py` at the end   |
| `scripts/retro_record.py`, `scripts/test_retro_record.py`  | New: `schema`, `check` and `render`                            |
| `references/afk-mode.md`                                   | New: what the session does and returns in the AFK mode         |
| `SKILL.md`, and `CONTEXT.md` and `skills/README.md` (root) | The AFK section, the score step, two terms, the catalog line   |

---

### Task 1: The evidence script reads predictions and scores

**Files:**

- Modify: `skills/sdlc/retro/scripts/retro-evidence.py`
- Test: `skills/sdlc/retro/scripts/retro-evidence.selftest.sh`

**Interfaces:**

- Consumes: `Doc`, `read_docs`, `MARKER_RE`, `KEY_RE`, `commit_items(repo, start, watch)` of the same file.
- Produces, in the `--json` output, a fourth top-level list `predictions`, always present and holding only open ones, in record order:

```json
{
  "id": "prediction:retro-2026-11-01:1",
  "record": "retro-2026-11-01",
  "by": "2026-12-01",
  "fix": "stop-stale-cache",
  "fix_status": "done",
  "fix_done": "2026-11-10",
  "due": "2026-12-10",
  "level": "check",
  "keys": ["commit:demo:abc1234", "verdict:a:1"],
  "class": "Stale cache",
  "what": "no fix commit for a stale cache",
  "word": "too early"
}
```

- Produces: `python3 -I retro-evidence.py ... --exclude ID`, repeatable. It leaves out the items of that doc. `ID` counts with or without `-handoff`.
- Produces: the item flag `returned`.
- Produces: `read_predictions(docs: List[Doc], today: str) -> Tuple[List[Dict[str, object]], List[str]]`, the open predictions and the lines that did not parse.

The rules:

| `fix_status` | When                                                                | `word`                                              |
| ------------ | ------------------------------------------------------------------- | --------------------------------------------------- |
| `done`       | A `coordination` doc with status `done`                             | `too early` when today is before `due`, else `held` |
| `open`       | A `coordination` doc with status `open`                             | `not merged`                                        |
| `blocked`    | A `coordination` doc with status `blocked`                          | `not merged`                                        |
| `missing`    | No such doc in the section or its archive, or a doc of another type | `not merged`                                        |

`fix_done` is the `verified_at` of the doc, else its `updated`, else `null`. With no date for a done fix, the word is `too early` and `due` is `null`. `due` is `fix_done` plus the days between the record's date and `by`. The record's date comes from its id.

- [ ] **Step 1: Write the failing tests** in `retro-evidence.selftest.sh`, before the `markdown` part. Each builds a section with `mkdoc`. Use `--today 2026-12-05`.

| Test             | Planted                                                                                                                   | Expected                                                                         |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| `pred-words`     | Record `retro-2026-10-01` with four predictions by `2026-10-31`. Fixes: done on 10-02, done on 12-01, open, absent        | words `held,too early,not merged,not merged`                                     |
| `pred-due`       | The same record                                                                                                           | `due` of the first two is `2026-11-01,2026-12-31`                                |
| `pred-closed`    | A later record scores 1 as `held`, 2 as `failed`, 3 as `too early`                                                        | only 3 and 4 are listed                                                          |
| `pred-returned`  | An open prediction, word `not merged`, on keys of a doc from before the window. The marker cites the keys under `Classes` | both items are in the digest with the flag `returned`                            |
| `pred-not-again` | The same, but the fix is done                                                                                             | neither key is in the digest                                                     |
| `pred-type`      | The fix id names an archived `standalone` doc with status `done`                                                          | `fix_status` is `missing`                                                        |
| `pred-same-day`  | Records `retro-2026-10-01` and `retro-2026-10-01-2`, one prediction each                                                  | ids `prediction:retro-2026-10-01:1,prediction:retro-2026-10-01-2:1`              |
| `pred-broken`    | One line with no `by` part, then one good line                                                                            | exit 0, one prediction, and stderr names the record and `prediction line`        |
| `pred-none`      | A record with the five sections only                                                                                      | `predictions` is `[]`, and the markdown output holds no word `prediction`        |
| `pred-md`        | One open prediction, no `--json`                                                                                          | one line `open prediction prediction:retro-2026-10-01:1  too early  Stale cache` |
| `exclude`        | Docs `a` and `b` with one item each, `--exclude a-handoff`                                                                | only the key of `b`                                                              |

- [ ] **Step 2: Run them to see them fail.** Run `bash skills/sdlc/retro/scripts/retro-evidence.selftest.sh`. Expected: each new test prints `FAIL`, and each old test prints `ok`.

- [ ] **Step 3: Implement.** Read the predictions of every doc whose id matches `MARKER_RE` and whose type is `standalone`, before `--bundle` narrows the docs. The keys of each `not merged` prediction form the set `returned`. Pass `watch | returned` to `commit_items`. In the filter, a returned key is kept whatever its date and whatever the marker's Classes say. A line in `## Predictions` that starts with `- ` and does not parse goes to stderr as `retro-evidence: RECORD has a prediction line that does not parse; it is left out`. The markdown lines come after the items and before the skipped children.

- [ ] **Step 4: Run the selftest.** Expected: `0 failed`, exit 0. Then run `python3 -I skills/engineering/check-skill/scripts/harness/run-evals.py --workspace retro-workspace`. Expected: exit 0.

- [ ] **Step 5: Commit** `feat(feature): read retro predictions and scores in the evidence digest`.

### Task 2: The answer of an AFK retro, and its check

**Files:**

- Create: `skills/sdlc/retro/scripts/retro_record.py`
- Create: `skills/sdlc/retro/scripts/test_retro_record.py`
- Modify: `skills/sdlc/retro/scripts/retro-evidence.selftest.sh` (one call at the end)

**Interfaces:**

- Consumes: the digest of Task 1, as JSON. `KEY_RE` of `retro-evidence.py`, loaded with `importlib.util.spec_from_file_location` from the folder of the script, because the file name has a dash.
- Produces: `SCHEMA: dict`, JSON Schema draft-07. Every object has `additionalProperties: false` and lists every property as required.
- Produces: `check(digest: dict, answer: dict, slots: int) -> list[str]`. Each string is one defect. An empty list means that the answer is good.
- Produces: the commands `retro_record.py schema` and `retro_record.py check --digest FILE --answer FILE --slots N`. `check` prints one defect per line. Exit 0 is good, 1 is a defect, 2 is a bad argument or a file that is not JSON.

The answer:

```json
{
  "scores": [{ "prediction": "prediction:R:1", "word": "failed", "evidence": "KEY", "reason": "..." }],
  "classes": [
    {
      "name": "Stale cache",
      "keys": ["KEY1", "KEY2"],
      "level": "check",
      "skipped": "why each higher level does not work",
      "proposal": "the change and the reason",
      "fails_on": "KEY1",
      "pick": "build",
      "why_not": "",
      "handoff": {
        "id": "stop-stale-cache",
        "title": "...",
        "context": "...",
        "where": [{ "path": "src/cache.py", "what": "..." }],
        "verify": [{ "name": "stale", "how": "..." }]
      },
      "prediction": { "what": "...", "days": 30 }
    }
  ],
  "watch": [{ "key": "KEY3", "reason": "..." }]
}
```

`pick` is `build`, `file` or `none`. `file` means that the handoff is filed and not built. With `none`, `handoff` and `prediction` are `null`. `evidence` is `""` for every word but `failed`. `fails_on` may be `""` for the levels `structure` and `text`. `days` is a whole number from 7 to 180.

`check` reports a defect for each of these, and its text names the prediction, the class or the key:

1. The answer does not have the shape of `SCHEMA`. Check the shape by hand, with no library, and return at once.
2. A prediction of the digest has no score or two scores, or a score names no prediction of the digest.
3. A word differs from the digest's `word` and is not `failed`.
4. `failed` for a fix that is not `done`, with a key that is not in the digest, or with an item dated on or before `fix_done`.
5. A key of `classes` or `watch` that is not in the digest, or that stands in two places.
6. A class whose keys come from fewer than two cases. The case of a commit or audit key is the whole key. The case of a board key is its `DOC` part.
7. More `build` and `file` picks than `slots`.
8. A pick with an empty `context`, `where` or `verify`, or with no handoff or no prediction. A `none` with an empty `why_not`, or with a handoff or a prediction.
9. A handoff id that is not lowercase kebab-case, that ends in `-handoff`, or that two picks share.
10. A `where` path that is absolute, holds `..` or starts with `~`.
11. A box name that is not lowercase kebab-case, or that two boxes of one handoff share.
12. Level `check`, `hook` or `test` with a `fails_on` that is not a key of the class.
13. A picked class with a key of an open prediction whose `fix_status` is `open` or `blocked`. The text names the fix handoff.
14. A class that holds the `evidence` key of a `failed` score, and whose level is not higher than the level of that prediction. When that level was `structure`, `structure` is allowed.
15. A `failed` score whose `evidence` key is in no class.

A digest key that is in no class and not in `watch` is not a defect (ruling 5).

- [ ] **Step 1: Write the failing tests.** `good()` returns a digest with five items and three open predictions, one each with the word `held`, `too early` and `not merged`. It also returns an answer that is right for it. Each test changes one thing and compares the whole defect list.

| Test                                       | Change                                                                 | Expected                                     |
| ------------------------------------------ | ---------------------------------------------------------------------- | -------------------------------------------- |
| `test_a_good_answer_has_no_defect`         | none                                                                   | `[]`                                         |
| `test_no_class_is_a_good_answer`           | `classes` is empty, all keys in `watch`                                | `[]`                                         |
| `test_a_key_not_judged_is_no_defect`       | one watch entry removed                                                | `[]`                                         |
| `test_each_rule_has_one_defect`            | a table of cases, at least one for each rule 1 to 15, run in `subTest` | one defect, which names the id or the key    |
| `test_a_fix_in_flight_is_not_picked_again` | the class of the `not merged` prediction gets the pick `build`         | one defect that names the fix handoff        |
| `test_a_failed_fix_goes_up_one_level`      | prediction level `check`, class level `hook`, then `structure`         | one defect, then `[]`                        |
| `test_the_schema_lists_every_property`     | walk `SCHEMA`                                                          | each object has `required` equal to its keys |
| `test_check_exits_1_and_prints_defects`    | run the script on two files                                            | exit 1, one line per defect, empty stderr    |
| `test_a_broken_file_exits_2`               | the answer file holds `{`                                              | exit 2, and stderr names the file            |

- [ ] **Step 2: Run them to see them fail.** Run `python3 -I skills/sdlc/retro/scripts/test_retro_record.py`. Expected: `ModuleNotFoundError` for `retro_record`.

- [ ] **Step 3: Implement `retro_record.py`** with `SCHEMA`, `check` and the two commands.

- [ ] **Step 4: Call the tests from the selftest.** Before its last summary, run `python3 -I "$HERE/test_retro_record.py"` and record one `ok` or `bad` named `test_retro_record.py`. On a failure, print the output.

- [ ] **Step 5: Run both.** Expected: the unittest prints `OK`, and the selftest prints `0 failed`. Then break one assertion on purpose, see the selftest exit 1, and put it back.

- [ ] **Step 6: Commit** `feat(feature): check the answer of an afk retro`.

### Task 3: The record text, and the round trip

**Files:**

- Modify: `skills/sdlc/retro/scripts/retro_record.py`
- Test: `skills/sdlc/retro/scripts/test_retro_record.py`

**Interfaces:**

- Consumes: `check` and the answer of Task 2, and `parse_doc`, `marker_keys` and `read_predictions` of `retro-evidence.py`.
- Produces: `render(digest: dict, answer: dict, record: str, run: str) -> str`, the body of the record from `## Window` on. `record` is an id such as `retro-2026-12-28` or `retro-2026-12-28-2`. `render` expects an answer that `check` accepted.
- Produces: `retro_record.py render --digest FILE --answer FILE --record ID --run RUN`. Exit 2 when the record id does not match `MARKER_RE`.

The body, in this order. A section marked optional is left out when it has no line.

| Section                     | Lines                                                                                                                                                    |
| --------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `## Window`                 | `Start DATE, rule RULE, N items.` then `AFK run RUN. No person picked.` and, when N is not 0, `N items were not judged. They are on the watch list.`     |
| `## Scores` (optional)      | The score line. The reason of `failed` starts with its evidence key                                                                                      |
| `## Classes`                | `- NAME — level LEVEL — PICK — keys K1, K2 — PROPOSAL`, or `No class — no item repeated.` `PICK` is `afk, build ID`, `afk, file ID` or `not picked, WHY` |
| `## Watch`                  | `- KEY — REASON`. An item with the flag `watch` gets ` [expired]` at the end. A key that was not judged has the reason `not judged by the AFK session`   |
| `## Filed`                  | `- ID — CLASS` for each pick, or `Nothing.`                                                                                                              |
| `## Applied`                | `Nothing. An AFK retro applies no change.`                                                                                                               |
| `## Predictions` (optional) | The prediction line for each pick, numbered from 1. `by` is the record's date plus `days`                                                                |

Free text of the session goes through `plain(text: str) -> str`: whitespace becomes one space, `—` becomes `, `, `<!--` becomes `<!`, `[expired]` becomes `expired`, and each `:` inside a match of `KEY_RE` becomes a space. So free text cannot make a key, a heading, a comment or a watch token.

- [ ] **Step 1: Write the failing tests.**

| Test                                           | Setup                                                                                              | Expected                                                                                                                    |
| ---------------------------------------------- | -------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| `test_the_sections_are_in_order`               | the good answer                                                                                    | headings `Window, Scores, Classes, Watch, Filed, Applied, Predictions`                                                      |
| `test_no_class_and_no_prediction`              | empty digest predictions, no class                                                                 | headings `Window, Classes, Watch, Filed, Applied`, and Classes holds `No class — no item repeated.`                         |
| `test_the_record_reads_back`                   | write the body with standalone frontmatter as `retro-2026-12-28-handoff.md` in a temp section      | `marker_keys` returns exactly the class keys and the watch keys that are not expired                                        |
| `test_the_predictions_read_back`               | the same, plus an open doc for each picked handoff                                                 | `read_predictions` returns one open prediction for each pick, with the same keys, level, class and `by`, and no broken line |
| `test_a_score_closes_the_prediction`           | the old record and the new one in one section                                                      | the predictions scored `held` and `failed` are gone, and the other two are still there                                      |
| `test_hostile_text_does_not_change_the_marker` | a watch reason and a proposal with another key, `[expired]`, `<!-- x`, a line break and `## Watch` | `marker_keys` is the same as with plain text                                                                                |
| `test_a_carried_item_expires`                  | an item with the flag `watch`, put on the watch list again                                         | its line ends with `[expired]`                                                                                              |
| `test_a_key_not_judged_is_on_the_watch_list`   | one watch entry removed                                                                            | its line is there, and Window says `1 items were not judged.`                                                               |
| `test_a_bad_record_id_exits_2`                 | `--record notes`                                                                                   | exit 2                                                                                                                      |

- [ ] **Step 2: Run them to see them fail.** Expected: `AttributeError` for `render`.
- [ ] **Step 3: Implement `plain` and `render`** and the command.
- [ ] **Step 4: Run the unittest and the selftest.** Expected: `OK`, and `0 failed`.
- [ ] **Step 5: Commit** `feat(feature): write the record of an afk retro`.

### Task 4: The skill text

**Files:**

- Create: `skills/sdlc/retro/references/afk-mode.md`
- Modify: `skills/sdlc/retro/SKILL.md`, `CONTEXT.md`, `skills/README.md`

**Interfaces:**

- Consumes: the commands, the flags and the answer of Tasks 1 to 3. The text and the scripts must use the same names.

- [ ] **Step 1: `SKILL.md`, the evidence script.** Add `--exclude ID` to the command and to the list. Say that `--json` also lists the open predictions. Add the flag `[returned]` beside `[watch]`, with one sentence: the fix of that class never landed.

- [ ] **Step 2: `SKILL.md`, the attended score.** In Step 1, add: when the digest lists open predictions, give each one its word. Use the printed word. Use `failed` only when an item from after the fix shows the same mistake, and cite the item. In Step 8, add: with open predictions, put `## Scores` after `## Window`, in the line format of this plan. The five sections stay as they are.

- [ ] **Step 3: `SKILL.md`, a section `## AFK mode`** after "When to use", in at most 60 words. It says: only `x442-run-afk` starts this mode, and the prompt then gives the digest and the free slots. Follow Steps 2 to 5, then return the JSON of `references/afk-mode.md`. Apply nothing, file nothing, and ask nothing. In every other session, ignore the mode.

- [ ] **Step 4: `references/afk-mode.md`**, at most 120 lines:
  - what the session gets: the digest, the slots, and the frozen paths of the repository;
  - the scores first, with the four words and who gives each;
  - then the classes, ranked by how often they happened. Pick the highest ones, up to the slots. A text pick becomes a handoff too;
  - when to use `build` and when `file`: use `file` when the change needs a frozen path or a decision of the owner;
  - the answer, one bullet for each field, with the rules of `check` that a session can break;
  - no class is a valid result;
  - the two line formats of the record, and that `retro_record.py render` writes them, never the session.

- [ ] **Step 5: `CONTEXT.md`**, after **Retro record**:

```markdown
**Prediction**:
What a picked fix must stop, and by which date. An AFK retro writes one for each pick, in its **retro
record**. The clock starts when the fix is done on the board.
_Avoid_: forecast, goal, bet

**Score**:
The word that a later retro gives to a **prediction**: `held`, `failed`, `too early` or `not merged`.
The first two close it.
_Avoid_: grade, verdict, result
```

- [ ] **Step 6: `skills/README.md`.** Add one sentence to the `x442-retro` row: it scores the predictions of earlier AFK retros. Keep the table width that prettier makes.

- [ ] **Step 7: Check.** Run each command and compare.

| Command                                                                                              | Expected                                |
| ---------------------------------------------------------------------------------------------------- | --------------------------------------- |
| `bash scripts/ci.sh check-skill`                                                                     | exit 0, `.check-skill.json` not changed |
| `bash scripts/ci.sh standalone`                                                                      | exit 0                                  |
| `pnpm exec prettier --check skills/sdlc/retro CONTEXT.md skills/README.md`                           | exit 0                                  |
| `python3 -I skills/engineering/check-skill/scripts/harness/run-evals.py --workspace retro-workspace` | exit 0                                  |
| `git diff --stat BASE -- harness scripts .check-skill.json package.json skills/sdlc/run-afk`         | no output                               |

- [ ] **Step 8: Commit** `docs(docs): describe the afk mode of the retro`.

## Verification against the handoff

| Box      | Proof                                                                                                             |
| -------- | ----------------------------------------------------------------------------------------------------------------- |
| score    | `pred-words` gives `held`, `too early` and `not merged` from one record, and rule 4 of `check` gives `failed`     |
| returned | `pred-returned` and `pred-not-again`                                                                              |
| answer   | `test_each_rule_has_one_defect`, one case for each of the 15 rules                                                |
| record   | `test_the_record_reads_back`, `test_the_predictions_read_back` and `test_hostile_text_does_not_change_the_marker` |
| attended | `run-evals.py --workspace retro-workspace` exits 0, and `harness/retro-workspace` has no change                   |
| suite    | `pnpm run ci` exits 0                                                                                             |
