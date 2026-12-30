# Handoff archive index, search and JSON — design

Status: approach A and the design were approved by the owner on 2026-12-30. Points marked "my call"
are the author's, not the owner's.

## Intent

Closed handoffs fill the index of a long-lived board. The owner wants them out of the way, grouped by
month, and still easy for an agent to find.

Measured on 2026-12-30, on the section with the most history:

- The archive table is 91% of the section index, 42 of 47 KB. It lists 287 closed handoffs by file name.
- Every claim and release rewrites and commits that table.
- One full `handoff index` took 12 seconds on a busy machine. It starts several processes for each
  closed handoff.
- The CLI has no search. An agent must grep the archive folder.
- Only `handoff ready` prints JSON, so another program cannot read a board.

## Goals

- A section index shows live work and one line for each month of closed work.
- A closed handoff is found by month in a generated file, or by words with one command.
- A claim changes no file that lists closed work.
- Another program can read a board as JSON.

## Non-goals

- No closed handoff moves to another folder. Links and lookups by path stay valid.
- No change to the claim rules, the lease, the schema or the frontmatter.
- No service, web page or sync between machines. Those belong to other tools that read the JSON.
- No search index on disk and no ranking model (my call). One pass over the files is fast enough.

## Approaches

- **A. A generated index file for each month.** The handoff files stay where they are. The cost is a few
  more generated files. **The owner picked this one.**
- **B. A folder for each month.** The files move to `archive/2026-12/`. Every lookup by path in the CLI
  and the hooks changes, and existing links to closed handoffs break.
- **C. No archive index.** The section index shows a total, and search is the only way in. The web view
  of the board then has no list of closed work.

## Monthly archive index

**Files.** One file for each month and section, in the archive folder of that section:

| Layout    | File                              |
| --------- | --------------------------------- |
| flat      | `archive/INDEX-2026-12.md`        |
| subfolder | `GROUP/archive/INDEX-2026-12.md`  |
| prefix    | `archive/INDEX-GROUP--2026-12.md` |

**Section index.** The archive part of `INDEX.md` becomes this table, newest month first:

```markdown
## Archive (done / superseded)

| Month                                 | Handoffs |
| ------------------------------------- | -------- |
| [2026-12](./archive/INDEX-2026-12.md) | 123      |
```

**Month of a handoff.** The month of `verified_at`. Without a valid date there, the month of `updated`.
Without either, the handoff goes to `INDEX-undated.md`, and that line comes last (my call).

**Order.** Newest date first, then by id. The children of a closed bundle follow their bundle, marked
with `↳`, in the month of the bundle. These rules settle the edge cases (my call):

- A child of a bundle that is still open is listed in its own month until the bundle closes.
- A child that is on two closed bundles is listed once, under the first bundle by id.
- A bundle that is a child of another bundle keeps its own row in its own month.

**When a month file changes.** A month file has no generation time. The CLI writes it only when its
content differs from the file on disk, so a claim leaves every month file as it is. A close, a reopen or
an edit of a closed handoff changes only the months it touches.

**An empty month.** When the last handoff of a month is reopened, the section index drops the line. The
month file stays and says `No closed handoffs in this month.` (my call). The CLI deletes no file.

**Generated files.** A month file follows every rule that `INDEX.md` follows. The lease commit of its
section carries it, a catch-up drops local changes to it, and the edit gate denies a hand edit.

**A new month on two machines.** Both can create the same month file before either one pushes. The
second push must still succeed on its retry, with no manual merge.

**Speed.** One `awk` process reads the frontmatter of every closed handoff of a section. A test read 287
files in 0.08 seconds. Each value must equal what `meta` returns for that file.

**Existing boards.** The first `index`, claim or release after the update writes the month files. There
is no migration step.

## Search

```text
handoff search WORD... [--month YYYY-MM] [--repo NAME] [--status STATUS] [--limit N] [--json]
```

- Every word must occur in the handoff, in any order. Case is ignored, and a word is literal text.
- `--repo` matches the `audience` or an entry of `repos`. `--status` matches the frontmatter value.
- `--month` matches closed handoffs only, by the month rule above.
- At least one word or one filter is required.
- Live handoffs come first, then closed ones, newest first.
- The default limit is 20 (my call). When more match, the last line says how many are not shown.
- Each result is one line with id, status, month and title. A second line shows the first matching line
  of the text, cut at 160 characters.
- Search reads the caller's section. With no section set on a grouped board, it reads every section.
- Search is read-only and offline. No match prints `No handoff matches.` and exits 0.

**Restricted handoffs.** Search matches only the id, the title and the filters, and never shows a line of
the text (my call). The title is already public on the board (ADR 0005).

## JSON

`list`, `show` and `search` accept `--json`. It needs `python3`, as `ready --json` does. The output is one
object with `"schema": 1`, so a reader can refuse a shape it does not know.

`list` prints `{"schema": 1, "handoffs": [...]}`. Each entry has these keys:

```text
id  group  type  title  status  archived  month  audience  repos  environment  severity
updated  verified_at  external_ref  blocked_on  review  reviewer  delegated_to  restricted
lease  open_calls  children  path
```

- `lease` is `null`, or `{"state": "held" | "expired", "owner": ..., "expires": EPOCH}`.
- `children` is `null`, or `{"done": N, "total": N}` for a bundle.
- `path` is relative to the board. An absent value is `null`.
- With no section set on a grouped board, `list --json` covers every section (my call). The text form
  keeps its notice and prints nothing, as today.

`show --json` prints `{"schema": 1, "handoff": {...}}`: the same keys, plus `verified_by` and `body`. A
restricted handoff prints its banner on stderr and is otherwise shown, as today.

`search --json` prints `{"schema": 1, "total": N, "handoffs": [...]}`. Each entry has `id`, `group`,
`title`, `status`, `archived`, `month`, `restricted`, `path` and `match`.

## Left to the builder

- The names and the split of the helper functions.
- The exact words of help and error text.

## Decisions to record

ADR 0052 records the month files, the reason that no handoff moves, and the JSON `schema` number. ADR
0051 is in use on another branch.
