# Slices and the hand-back

`x442-run-handoff` links to this file for the detail behind slicing, execution modes, verification
boxes and open calls. The design is in
[ADR 0041](../../../../docs/adr/0041-a-slice-declares-its-boxes-and-hands-back-its-open-calls.md).
The person owns two gates on each slice. One gate is the approval at the start. The other gate is
the close at the end. Between the gates, the agent keeps working and collects every decision that
only the person can make.

## Slicing rules

A slice must pass the three tests in `SKILL.md`. Two more rules apply when you cut a bundle.

- **A slice fits one fresh context window.** An agent that starts with no history must be able to
  read the plan, build the slice and check it. If it cannot, cut the slice again.
- **Ask about the slices until the person approves them.** Show the child list and the
  `depends_on` edges. If the person asks for a change, change the list and show it again. Run
  `handoff new --orchestrator` only after an explicit approval.

## Execution modes

Pick the mode when you claim a slice. The lease wraps each mode. Claim before the mode starts and
release after it ends.

| Slice                                                     | Mode                                               |
| --------------------------------------------------------- | -------------------------------------------------- |
| It has a plan, linked with `plan:`                        | Give the plan to the tool's plan-execution engine. |
| It is mechanical and has one checkable definition of done | Delegate it. See `x442-delegate-handoff`.          |
| It is anything else                                       | Stay in this session and do the work by hand.      |

- A slice with a plan still ends with your own check. Run the boxes yourself after the engine
  finishes. The engine's final review is not your evidence.
- Work with `sensitivity: restricted` never leaves this session.
- A handoff that the person cannot let go of stays in this session, whatever the table says.

Link a plan when you file the slice. The path is repo-relative and the file may come later.

```text
handoff new ID --title "…" --plan docs/plans/slice.md
```

The CLI refuses a leading `/`, a `..` segment, a `:` and an empty path. It also refuses `|`, `<`,
`>`, `)`, a carriage return, a tab and a line break, in `--plan` and in `--spec`. A spec URL that
holds `)` cannot go in `spec:`. Put it in the doc body instead. It refuses `--plan` on an
orchestrator or a standalone doc. It warns `plan file not found: PATH (may be filed later)` when
the file is absent, and it goes on.

On a board inside the repository, `INDEX.md` links the plan with the path from its own folder to
the file, such as `[plan](../../docs/plans/slice.md)`. It writes `[plan](<PATH>)` when the path
holds a space. It shows plain text `· plan PATH` when the file is absent. A dedicated or cross-repo
board always shows plain text, because it has no single repository root. `handoff list` shows
`· plan` on the row.

## Implement a slice

1. Claim the slice. Read `## Verify` and `## Open calls` first.
2. Read the linked plan, if any. Read the boxes in `## Verify`.
3. Build test-first. Write the failing check, then the code that passes it.
4. Run the repo's own checks, such as lint, types and tests.
5. Run each box. Write what it showed, one clause for each box.
6. Write each open call in `## Open calls`.
7. Release. Use `--for-review` if any call is unanswered. Use `--status done` when all are answered.

## Verification boxes

A **verification box** is a check that the slice declares and the evidence must name. Declare each
box as one list line in `## Verify`:

```text
- NAME — HOW TO CHECK IT
```

- NAME is one lowercase word that matches `[a-z][a-z0-9-]*`. Common names are `unit`, `live` and
  `perf`. The set is open.
- The separator is a space, an em dash and a space. A line without it is prose, not a box.
- A box that does not apply reads `- perf — n/a — no hot path in this slice`. A text that starts
  with `n/a` makes the box never missing.
- A line inside a code fence or inside an HTML comment is not a box. The template comments are safe.
- Boxes live in `## Verify`, which is an approved section. **Never tick a box there.** A tick edits
  an approved section and voids the approval. Write the result in the release evidence.

The release evidence names each box. The good form is one clause per box:

```text
handoff release ID --status done --verified-by "unit — pytest 14 passed; live — list shows 2 open calls; perf — n/a"
```

- At `--status done`, the CLI reads `--verified-by`.
- At `--for-review`, the CLI reads the release note. The reviewer then runs the boxes again and
  names each one in its own `--verified-by` at `done`.
- A name counts when it appears as a whole word, in any case. The word `unittest` does not name
  `unit`. The word `unit-tests` does.
- A missing name prints one warning and the release goes on. The warning lists every missing box,
  such as `live, perf`, and asks you to name each box and what it showed. At `--for-review` it
  speaks of the release note instead of `--verified-by`.
- A doc with no box lines gets no warning.

## Open calls

An **open call** is a decision that only the person can make. You met it inside the slice, and you
did not stop for it. Write each one as a list line in `## Open calls`:

```text
- CALL — RECOMMENDED PICK — RISK IF THE PICK IS WRONG
```

- The person answers on the same line, after the marker `— answered —`. The line stays as a
  record. Nobody deletes it.
- A call is unanswered when its line lacks the marker. A line that says only "answered" is still
  unanswered.
- Only `- ` list lines count. Prose, code fences and HTML comments in the section do not count. A
  line that starts with a date, such as `- 2026-12-19`, is an Activity log line, not a call.
- `## Open calls` is not an approved section. A new call or an answer voids no approval.
- An agent only records the answer the person gave. It never supplies an answer. It claims the
  doc first, as for any edit.

Hand a slice with an unanswered call back with `--for-review`. The doc stays on the board, marked
`AWAITING REVIEW`, so the calls stay in front of the person.

- `handoff list` shows `· 1 open call` or `· N open calls` on a row with unanswered calls. The
  session banner shows the same count. A doc with every call answered shows no count.
- `--status done` with an unanswered call still archives the doc. The CLI prints a warning that
  lists each call, and it adds the Activity line `closed with N unanswered open call(s)`.
- The way back after such a `done` is two releases. Run `handoff release ID --status open`. That
  reopens the doc. Then run `handoff release ID --for-review --reviewer HANDLE`.
