# Handoff Archive Index, Search and JSON Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`)
> syntax for tracking.

**Goal:** Move closed handoffs out of the section index into one generated file for each month, and add
`handoff search` and `--json` output.

**Architecture:** One `awk` pass reads the frontmatter of every closed handoff of a section and feeds
the month files and the month table. Month files are generated state, so each place that knows an index
by its name learns the new name. Search and JSON are read-only commands built on the same reader.

**Tech Stack:** bash 3.2 and 5, POSIX awk (BSD awk, mawk, gawk), `python3 -I` for JSON only, the bash
selftest suite.

**Spec:** `docs/superpowers/specs/2026-12-30-handoff-archive-index-design.md`

## Global Constraints

- No handoff file moves or changes. No schema bump, no new frontmatter field, no change to a lease.
- The CLI deletes no file. An emptied month file says `No closed handoffs in this month.`
- A month file has no generation time and is written only when its content differs.
- bash 3.2 safe: no associative arrays, no `case` inside `$( )`, no regex intervals in awk.
- Bash and awk must build the index. Only `--json` may need `python3`, and it says so when it is absent.
- Every commit that touches `skills/engineering/setup-handoff/scripts/payload/` also moves
  `skills/engineering/setup-handoff/scripts/payload.version` by one. The base is `setup-handoff 131`, so
  the tasks set `132`, `133` and `134`. Then run `bash scripts/sync-fixture-boards.sh` and stage the
  result.
- New cases go in new files that `handoff.selftest.sh` sources after `writescan.selftest.sh`. Copy the
  header guard of `ready.selftest.sh`.
- Run selftests from `skills/engineering/setup-handoff/scripts/payload` with
  `env -u CLAUDE_CODE_SESSION_ID /bin/bash handoff.selftest.sh`.
- Docs follow 80% ASD-STE100, no emoji, neutral ids such as `auth-suite`.

## Review Focus

1. Two machines close the first handoff of a new month at the same time. Both create the same file.
   The second release pushes on its retry. Task 1.
2. A title or a `children` list that a formatter wrapped. Also a quoted value, a pipe, a tab or a CRLF
   line ending. The month file shows the same text as the old table did. Task 1.
3. A closed handoff with no valid `verified_at`. It is listed under its `updated` month, never lost.
   Task 1.
4. A search word that holds regex or shell characters, such as `a.b*` or `$HOME`. It is literal. Task 2.
5. A restricted handoff whose text matches but whose title does not. It is not in the result. Task 2.

## Files

| File, under `skills/engineering/setup-handoff/` unless a path is given | Change                       |
| ---------------------------------------------------------------------- | ---------------------------- |
| `scripts/payload/handoff`                                              | reader, writer, two commands |
| `scripts/payload/hooks.sh`                                             | edit gate covers month files |
| `scripts/detect-handoff.sh`                                            | month files are not handoffs |
| `scripts/payload/archive.selftest.sh`                                  | new, Task 1                  |
| `scripts/payload/search.selftest.sh`                                   | new, Task 2                  |
| `scripts/payload/json.selftest.sh`                                     | new, Task 3                  |
| `docs/adr/0052-closed-handoffs-are-indexed-by-month.md`                | new, Task 1                  |

---

### Task 1: Monthly archive index

**Files:**

- Create: `scripts/payload/archive.selftest.sh`, `docs/adr/0052-closed-handoffs-are-indexed-by-month.md`
- Modify: `scripts/payload/handoff` (`is_generated_index`, `board_generated_dirty`,
  `drop_generated_indexes`, `write_section_index`, new helpers beside `each_archive`)
- Modify: `scripts/payload/hooks.sh` (`doc_id_under`), `scripts/detect-handoff.sh` (`count_docs`)
- Modify: `scripts/payload/README.md` (Layout, "Two rules" list), `CONTEXT.md` (Board terms),
  `skills/engineering/repair-handoff/SKILL.md` (Index drift), `scripts/payload.version`

**Interfaces:**

- Produces: `archive_rows [group]` prints one line for each closed handoff, tab separated:
  `MONTH DATE ID STATUS TITLE BUNDLE`. `MONTH` is `YYYY-MM` or `undated`. `BUNDLE` is the id of the
  closed bundle that lists it, or empty. The rows are in the display order of the spec.
- Produces: `month_index MONTH [group]` prints the absolute path of a month file.
- Produces: `write_archive_indexes` writes the changed month files of the caller's section and prints the
  month table for `INDEX.md`.

- [ ] **Step 1: Write the failing tests** in `archive.selftest.sh`. Build closed handoffs by writing the
      frontmatter straight into `archive/`, so that the dates are fixed. Assert:

| Case                                                              | Expected                                                             |
| ----------------------------------------------------------------- | -------------------------------------------------------------------- |
| closed 2026-11-03, 2026-12-01, 2026-12-20, then `index`           | table rows `2026-12`, 2, then `2026-11`, 1                           |
| the same board                                                    | `INDEX.md` holds no `./archive/ID.md` link                           |
| `archive/INDEX-2026-12.md`                                        | the 2026-12-20 handoff is above the 2026-12-01 one                   |
| no `verified_at`, `updated: 2026-10-05`                           | listed in `INDEX-2026-10.md`                                         |
| `verified_at: soon`, no `updated`                                 | listed in `INDEX-undated.md`, last row of the table                  |
| bundle closed in 12, child closed in 11                           | child row starts with `↳`, below the bundle, in 12 only              |
| the same child, bundle still live                                 | child in 11, no `↳`                                                  |
| child on two closed bundles                                       | one row, under the first bundle id                                   |
| second `index` with no change                                     | `cksum` and mtime of each month file stay the same                   |
| the only handoff of a month is reopened                           | no table row; file says `No closed handoffs in this month.`          |
| title wrapped on two lines, quoted, with a pipe, with a tab, CRLF | each title equals `strip_pipes "$(meta FILE title)"`, tab as a space |
| subfolder and prefix layouts                                      | `alpha/archive/INDEX-2026-12.md`, `archive/INDEX-alpha--2026-12.md`  |
| prefix board, group `alpha`                                       | no handoff of group `beta` in the file                               |

- [ ] **Step 2: Write the failing tests for a shared board** in the same file, with `mkshared_grouped`
      and `mkclone`. Assert:

| Case                                                              | Expected                                            |
| ----------------------------------------------------------------- | --------------------------------------------------- |
| `claim` on a board that has month files                           | the claim commit names no `archive/INDEX-` path     |
| `release --status done`                                           | the release commit holds the month file, tree clean |
| two clones each close a handoff, the month file is new on both    | both pushes land; after a pull the file lists both  |
| a local hand edit of a month file, then `claim`                   | the claim succeeds and the edit is gone             |
| `pretool-edit` on `archive/INDEX-2026-12.md`, all three layouts   | denied with the text `INDEX.md is generated`        |
| `count_docs` on a board with one live, one closed, one month file | `2`                                                 |

- [ ] **Step 3: Run the suite and see the new cases fail.** Expected: every new `chk` prints `[FAIL]`, and
      the older cases still pass.

- [ ] **Step 4: Implement `archive_rows`.** Feed the paths of `each_archive` to one `awk` on stdin and read
      each file with `getline line < file`, then `close(file)`. No argument list can then grow too long. Take
      the parsing rules from the `awk` in `meta`, with the quote strip that its `sed` does. The bundle
      relation needs the whole set, so resolve it in the `END` block. A child id in `children` can lack the
      `-handoff` suffix; give it the form that `resolve_id` gives.

- [ ] **Step 5: Implement `month_index` and `write_archive_indexes`,** and call the second one from
      `write_section_index` in place of the archive loop. Build the content in a variable and write only when
      it differs from the file. Also visit month files on disk that have no rows, so that an emptied month is
      rewritten. The file starts with the `GENERATED by ./handoff index` line, then
      `# Closed handoffs — 2026-12`, then a table with the columns `Handoff`, `Status`, `Verified`.

- [ ] **Step 6: Teach the name to the four places that match an index by pattern.**
  - `is_generated_index`: add `archive/INDEX-*.md` and `*/archive/INDEX-*.md`.
  - `board_generated_dirty`: this section's month files go in the lease commit. Those of another section
    do not, and that includes another group's files in the shared `archive/` of a prefix board.
  - `doc_id_under` in `hooks.sh`: month files return `INDEX`, so the edit gate denies them.
  - `count_docs`: skip `INDEX-*.md`.

- [ ] **Step 7: Fix the catch-up for a new month file.** `drop_generated_indexes` only unstages a file that
      `HEAD` does not have. It then stays untracked, and git refuses to fast-forward over it. When
      `@{upstream}` has that path, run `board_git checkout --quiet '@{upstream}' -- "$rel"` instead. Its
      content then equals the target of the merge, which git accepts, and the rebuild after the merge
      corrects it. The two-clone case of Step 2 must fail without this step. Confirm that once.

- [ ] **Step 8: Run the suite.** Expected: `0 failed`. Run it with bash 3.2 (`/bin/bash`) and once more
      with `PATH` set so that `awk` is `mawk` or `gawk`, when one is installed.

- [ ] **Step 9: Measure.** In a scratch clone of a board with 200 or more closed handoffs, run
      `time ./handoff index` before and after, back to back. Record both numbers in the commit body. The run
      must be faster after the change.

- [ ] **Step 10: Write the docs.** ADR 0052 holds the decision, options B and C from the spec, and the
      reason for the empty month file. `CONTEXT.md` gets the term **Month index**, with "archive bundle" under
      _Avoid_, because a bundle is already a set of handoffs.

- [ ] **Step 11: Set `payload.version` to `setup-handoff 132`, sync the fixtures and commit.**

```bash
git commit -m "feat(feature): index closed handoffs by month"
```

### Task 2: `handoff search`

**Files:**

- Create: `scripts/payload/search.selftest.sh`
- Modify: `scripts/payload/handoff` (new `cmd_search` after `cmd_show`, the dispatch, the usage line)
- Modify: `scripts/payload/README.md`, `skills/engineering/run-handoff/SKILL.md` (the read commands),
  `skills/engineering/setup-handoff/assets/agents-handoff.md` (one line: search before you grep
  `archive/`), `docs/usage/handoff.md`, `scripts/payload.version`

**Interfaces:**

- Consumes: the month rule of `archive_rows` from Task 1. Do not write it a second time.
- Produces: `search_rows` prints one line for each match, tab separated:
  `GROUP ID STATUS ARCHIVED MONTH TITLE RESTRICTED PATH MATCH`, in display order and without a limit.
  `ARCHIVED` and `RESTRICTED` are `0` or `1`. `MONTH` and `MATCH` can be empty. Task 3 reads this.

- [ ] **Step 1: Write the failing tests.** Assert:

| Case                                                            | Expected                                                           |
| --------------------------------------------------------------- | ------------------------------------------------------------------ |
| two words on different lines of one closed handoff              | found                                                              |
| one of the two words is absent                                  | `No handoff matches.`, exit 0                                      |
| `RBAC` against text `rbac`                                      | found                                                              |
| `a.b*` against `axbb`, and against `a.b*`                       | only the second is found                                           |
| `--month 2026-12`, with a live handoff that also matches        | only the closed one                                                |
| `--month 2026-13` or `--month dec`                              | refused, names the `YYYY-MM` form                                  |
| `--repo acme-lib`, listed only in `repos: [acme-api, acme-lib]` | found; `--repo acme` finds nothing                                 |
| `--status blocked` with no word                                 | found                                                              |
| no word and no filter                                           | usage error, exit not 0                                            |
| live, closed in 12, closed in 11                                | in that order                                                      |
| 25 matches                                                      | 20 results, last line `5 more — narrow the words or use --limit N` |
| `--limit 0`, `--limit x`                                        | refused                                                            |
| a 400-character matching line                                   | the second line is at most 160 characters, plus its indent         |
| restricted, word only in the text                               | not found                                                          |
| restricted, word in the title                                   | found, marked `restricted`, no second line                         |
| `sensitivity: Restrictd` (a typing error)                       | treated as restricted                                              |
| grouped board, no section set                                   | results from both sections, with the group shown                   |
| before and after a search                                       | `git status --porcelain` is the same                               |

- [ ] **Step 2: Run the suite and see the new cases fail.** Expected: `unknown` command or usage errors.

- [ ] **Step 3: Implement `cmd_search`.** Match with `index(tolower(line), tolower(word))` in `awk`, never
      with a regex. Pass the words through `ENVIRON`, because `awk -v` expands backslashes. Call
      `is_restricted` only for files that matched, so its processes do not run for every file. A restricted
      file must then match again on id and title alone.

- [ ] **Step 4: Run the suite.** Expected: `0 failed`.

- [ ] **Step 5: Measure.** On the scratch clone of Task 1, a one-word search over 250 or more handoffs
      takes less than 2 seconds on an idle machine. State the load when you record the time.

- [ ] **Step 6: Write the docs, set `setup-handoff 133`, sync the fixtures and commit.**

```bash
git commit -m "feat(feature): search live and closed handoffs"
```

### Task 3: JSON output for `list`, `show` and `search`

**Files:**

- Create: `scripts/payload/json.selftest.sh`
- Modify: `scripts/payload/handoff` (`cmd_list`, `cmd_show`, `cmd_search`, one shared `python3` printer)
- Modify: `scripts/payload/README.md` (a new "Reading a board from a program" section),
  `docs/usage/handoff.md`, `scripts/payload.version`

**Interfaces:**

- Consumes: `search_rows` from Task 2, and `lock_state`, `child_progress` and `open_calls` as they are.
- Produces: the shapes in the "JSON" section of the spec, with `"schema": 1`. Both `list` and `show` use
  one function for the shared keys, so their keys cannot differ.

- [ ] **Step 1: Write the failing tests.** Read the output with `python3 -I`, as `ready.selftest.sh` does,
      with stderr dropped. Assert:

| Case                                             | Expected                                                     |
| ------------------------------------------------ | ------------------------------------------------------------ |
| `list --json`, one entry                         | its key set equals the list in the spec, in full             |
| a held, an expired and a free handoff            | `lease.state` is `held`, `expired`, and `lease` is `null`    |
| `lease.expires`                                  | an integer                                                   |
| a bundle with one of two children done           | `children` is `{"done": 1, "total": 2}`                      |
| `repos: []`, and `repos: [acme-api, acme-lib]`   | `[]`, and a list of two strings                              |
| a title with a quote, a backslash and an em dash | the same text after parsing                                  |
| `list --json --ref ABC-1`                        | only the handoffs of that ticket                             |
| `list --json --tracker`                          | refused: separate reads                                      |
| `list --json` on an empty board                  | `{"schema": 1, "handoffs": []}`                              |
| grouped board, no section set                    | entries of both sections, each with its `group`              |
| `show ID --json` on a closed handoff             | `archived` true, its `month`, `verified_by`, full `body`     |
| `show ID --json` on a restricted handoff         | stdout parses; the banner is on stderr                       |
| `show ID --json --section Verify`                | refused: separate reads                                      |
| `search WORD --json --limit 1` with 3 matches    | `total` is 3, one entry                                      |
| `search` that matches a restricted title         | `restricted` true, `match` is `null`                         |
| `python3` absent from `PATH`                     | `--json needs python3`, exit not 0; plain `list` still works |

- [ ] **Step 2: Run the suite and see the new cases fail.** Expected: `unknown flag: --json`.

- [ ] **Step 3: Implement the three flags.** Send values to `python3 -I` on stdin, one field on each line,
      as `cmd_ready` does. `body` has many lines, so let Python read the file from a path argument.

- [ ] **Step 4: Run the suite, then every gate.** Expected: `0 failed`, then a pass from
      `pnpm run ci` and `pnpm run ci:linux`.

- [ ] **Step 5: Write the docs, set `setup-handoff 134`, sync the fixtures and commit.**

```bash
git commit -m "feat(feature): print handoffs as json"
```

## After the merge

The owner decides both of these, so no task does them:

- The rollout of payload 134 to each existing board. The first index run there writes the month files.
- The release.
