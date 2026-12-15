# Suite audit skill — design

Status: approved by the owner on 2026-12-15. Handoff: `sdlc-suite-audit-skill` (bundle
`sdlc-revision`, step 3). Source: the research report
[2026-12-03-sdlc-skills-comparison.md](../../research/2026-12-03-sdlc-skills-comparison.md),
decision D10, section "Suite audit — the retro for the skill suite itself (D10)", and questions
Q14, Q15 and Q16. The owner settled the scope (compare and gate) and the approach (one
deterministic script) on 2026-12-15. Do not reopen them.

## Intent

The skills, plugins and MCP servers on a machine change all the time. A person installs a
third-party skill. A plugin updates itself. A big x442 change ships. Nothing records what the installed set was before. So nothing shows what a change did. It can add security findings or raise the listing cost. It can make a skill visible or move a source's commit.

The suite audit is the retro for the skill suite itself. It takes a snapshot of everything
installed, compares it with the last snapshot, and proposes changes. A person decides what to
apply. It also scans a third-party skill before the person installs it.

`check-skill` grades one skill in its repo at commit time, and it blocks. The suite audit looks at
the whole installed set, and it never blocks (Q14). The two skills are separate.

The step-1 snapshot at `~/.agents/audit/2026-12-08/` was made by hand: three scripts and five notes.
It is the "before" for every later SDLC step. The skill must read it, give the same results, and
make the next snapshot without hand work.

## Goals

- A new skill, `x442-audit-skills`, in `skills/engineering/audit-skills/` (Q3).
- One standard-library Python script, `scripts/audit-skills.py`, with these commands:
  - `snapshot` writes one snapshot of the installed set.
  - `import` turns the 2026-12-08 folder into a snapshot.
  - `diff` compares two snapshots and writes the report.
  - `gate` scans one source before install.
  - `accept` records a finding that stays, with a reason.
- A snapshot has five parts: inventory, cost, use, security, quality.
- `import` of 2026-12-08 gives the step-1 numbers: 200 skills (132 user, 68 plugin), and SkillSpector
  verdicts of 134 SAFE, 27 CAUTION and 39 DO_NOT_INSTALL.
- A diff between 2026-12-08 and a snapshot taken today names every change the owner made since. The handoff's Verify has the list.
- A harness workspace grades the script with fixtures. It includes a planted new finding that the
  diff must report, and the check is seen to fail first.

## Non-goals

- **No session-start "audit due" reminder.** It needs a hook in the user's settings. That is state
  outside the skill's own files, so a `repair-*` sibling would follow (`AGENTS.md`, "When a
  `setup-*` skill owes a `repair-*` sibling"). A later version adds it. The snapshot still records
  the install hash that the reminder will compare.
- **No agent-scan.** It is opt-in per run (Q15) and not installed. A later version adds `scan` as
  opt-in and `inspect` as the MCP default.
- **No SkillSpector LLM stage.** Q16 settles it for later: `claude_cli`, CAUTION findings only,
  call count shown first.
- **No upstream ledger.** That is `sdlc-upstream-watch`. The inventory records what the machine
  already knows (plugin version and `gitCommitSha`, a content hash of each skill folder). The
  ledger adds source repo and license later.
- **No `context: fork`.** The script keeps its own output short. A fork is added later only if the
  output proves too large.
- **No Copilot, Antigravity or Gemini use data.** The inventory lists Copilot's skill folders, as
  step 1 did. Use data comes only from Claude Code.
- **No change to anything installed.** The audit proposes. It never edits a skill, a setting, a
  plugin or a baseline file that it did not write.

## Anti-goals

- **Something leaves the machine by default.** A default run calls no LLM and no hosted scanner.
  The SkillSpector static stage sends only dependency names and versions to OSV.dev, as the report
  records. The skill says so before the first scan.
- **A secret reaches the snapshot.** MCP server configs (`~/.claude.json`, `.mcp.json`, plugin
  `.mcp.json`) can hold tokens in `env`, `args`, `headers` and URLs. The snapshot records a
  server's name, scope and transport only. It never stores `env`, `args`, `headers` or a URL query.
- **An MCP server starts.** The audit reads config files. It never starts a server and never passes
  `--dangerously-run-mcp-servers` to any tool.
- **A finding disappears.** An accepted finding stays in the accept file with its reason and date.
  Nothing deletes an entry.
- **A snapshot lands inside a repo.** Snapshots live under `~/.agents/audit/`, outside every repo.
  Nothing from a snapshot is committed to x442.
- **A real name in the repo.** The skill, harness and docs use placeholders (`acme-*`), per the
  standalone rule. The 2026-12-08 import is tested on the owner's machine, not as a fixture.

## Constraints

- Python standard library only, run as `python3 -I` (house rule). Any shell wrapper runs on bash 3.2.
- **No `rm -r`** (ADR 0028). A temporary tree the script cannot delete by name stays where it is.
  The `gate` command therefore keeps its copy of the scanned source in the audit folder, as
  evidence of what was scanned.
- SkillSpector is optional. When `skillspector` is not on `PATH`, the security part says "not
  available" with the install command (`uv tool install`). The script never installs it.
- `/skill-doctor` runs only in the Claude Code terminal CLI and prints to the screen only. `/context`
  gives the Skills row after the listing budget. No script can capture either one. The person
  pastes them.
- Claude Code facts from step 1 (`~/.agents/audit/2026-12-08/routing-check.md`): `skillOverrides`
  does not reach plugin skills. The override key is the skill's folder name. The listing cuts a
  description at 1,536 characters. The listing is capped at a budget, so a total in tokens shows
  demand, not what the model receives.
- `skillOverrides` and `enabledPlugins` differ per repo, so a snapshot belongs to one project
  folder (default: the current folder). The snapshot records which one. A diff between snapshots of
  two different projects says so at the top.
- The step-1 SkillSpector baseline (`skillspector/baseline.json`) stores `rule|file|severity`
  only. It cannot tell three findings of one rule in one file apart. The 200 raw reports are kept,
  so the import computes the new identity from them and ignores the old `baseline.json`.

## Approaches

Three ways were considered. The owner picked the first.

1. **One deterministic Python script, with `SKILL.md` as the driver (picked).** The same shape as
   `check-skill`. No LLM. The harness can grade it, and a planted finding proves it can fail.
2. **The same script, run in a forked subagent (`context: fork`).** It keeps large scan output out
   of the session. But `context` is a Claude-only frontmatter key, and nobody has checked how the
   other tools treat it. Deferred until the output proves too large.
3. **Markdown only.** The agent runs the tools by hand and writes the diff, as step 1 did. Dropped: an LLM makes the diff, so two runs differ and it costs tokens. Also, no check can be seen to fail.

**The script's language.** Rust and shell were considered for speed. The measurement below shows
that the script's own work takes under a tenth of a second, and SkillSpector (itself Python) takes
the rest. A faster language for the wrapper saves nothing a person can see. Rust also needs a
toolchain or a binary for each platform, which no other x442 skill ships. Shell on bash 3.2 has no
JSON parser and would call Python for each JSON step, as the other x442 scripts do. So the script
stays Python, like `check-skill`, and the speed comes from scanning less and scanning in parallel.

### Performance

Measured on 2026-12-15 on the owner's machine:

| Step                                                       | Time                 |
| ---------------------------------------------------------- | -------------------- |
| Step 1's `inventory.py` over 200 skills (read, parse, sum) | 0.07 s               |
| `skillspector scan --no-llm` on a 288 KB skill             | 6.5 s                |
| `skillspector scan --no-llm` on a 24 MB skill              | over 300 s (stopped) |

Two hundred scans in series take tens of minutes. Most skill folders do not change between two
audits, so the reuse rule removes most scans. Parallel scans and the time limit bound the rest.

## The design

### The audit folder

```text
~/.agents/audit/
  accepted.json              # accepted findings, shared by every snapshot
  YYYY-MM-DD/                # one snapshot; a second one on the same day gets YYYY-MM-DD-2
    snapshot.json            # the five parts
    skillspector/SOURCE/NAME.json   # raw report per skill, as in step 1
    use-skill-doctor.txt     # pasted by the person (optional)
    use-context.txt          # pasted by the person (optional)
    diff.md, diff.json       # written by `diff`, into the newer snapshot's folder
  gate/NAME-YYYY-MM-DD/      # `gate`: the scanned copy, the raw report, and the verdict
```

`--audit-dir` overrides the root, so the harness runs against a fake home.

### The snapshot

`snapshot.json` carries a `schema` number (1), the creation time, the project folder, the tool
versions (SkillSpector, Python), and five parts.

**Inventory.** One row for each skill that a Claude Code session in the project can load.

- The sources are user (`~/.claude/skills`), project (`.claude/skills`) and every enabled plugin.
- A plugin is enabled by `enabledPlugins` in user, project and local settings; a later scope wins.
  Its folder comes from `installed_plugins.json`.
- Each row has the source, full name, folder, real path, override and `disable-model-invocation`.
- Each row also has `paths`, `context`, the listed state and a content hash of the skill folder.
  The listed state is `full`, `name-only` or `hidden`.
- A plugin row also has the plugin version and `gitCommitSha`.
- Step 1's `inventory.py` is the reference for the listed-state rules.
- The part lists MCP servers by name, scope and transport, and nothing else.
- It lists Copilot's skill folders (count and description characters), as step 1 did.
- It ends with the **install hash**, for the later reminder (see "The content hash").

**Cost.** Per skill: listing characters and body characters. Listing characters are the name plus
the description, cut at 1,536, and zero when hidden. Totals go per source and listed state. Tokens
are characters divided by four, the method of the 2026-12-03 report.

**Use.** Read from the two pasted files when they exist.

- From `/context`: the Skills row, the number of skill rows, and the rows cut to name only.
  A row under 20 tokens counts as cut to name only.
- From `/skill-doctor`: uses and last used, per skill.
- A part with no paste says "not provided".
- A paste that does not parse is kept as raw text, and the part says "not parsed".

**Security.** SkillSpector static, `skillspector scan DIR --no-llm --format json`.

- The scan runs once per skill folder, on its real path.
- Per skill, the part records the verdict, the score, and the findings by identity (below).
- Step 1's `skillspector-run.sh` is the reference.
- A scan that exits non-zero with a report is a verdict, not a crash.
- A scan with no report is recorded as failed.

**Quality.** `check-skill` tier 0, for each skill inside a git repo that has a `.check-skill.json`.

- The real path decides which repo a skill is in.
- The script runs `check-skill.py --root REPO --all --json` once per repo.
- It records the finding count per skill folder: the sum over the files under that folder.
- Other skills say "not checked". Tier 0 encodes x442's own rules, and third-party skills do not
  follow them.
- The script looks for `check-skill.py` in `../check-skill/scripts/`, beside its own skill folder.
  Next it looks in the installed `x442-check-skill` under `~/.claude/skills/`.
- When it finds neither, the part says "not available" and names the paths it tried.

### The finding identity

A finding is an entry of a report's `issues` list. Its identity is `rule|file|key`. The rule is the
SkillSpector rule ID (`AE1`). The file is the path inside the scanned folder. The key is the
first of these that exists:

1. SkillSpector's own `match_fingerprint`. 2,058 of the 2,092 step-1 findings carry one.
2. The first 12 hex characters of SHA-256 over `code_snippet`, with whitespace collapsed.
3. `line:N`, the start line.

Builder check, 2026-12-15: a copy of `check-skill` was scanned. Four lines were then inserted above
its findings, and it was scanned again. All 51 findings moved down 4 lines, and every
`match_fingerprint` stayed equal. So an edit above a finding does not make it new. Only the 34
findings with no fingerprint fall back. The line fallback is for a finding with no snippet either.

Identities are counted, not deduplicated. When a skill has three findings with one identity before
and four after, the diff reports one new finding.

### The content hash

One hash rule serves the reuse rule and, later, the reminder hook, so the ADR records it as a
contract. The hash of a folder is SHA-256 over its files in sorted relative-path order. Each file
adds its relative path and its bytes. A symlink adds its path and its target text and is not
followed. `.git` and `.DS_Store` are skipped. `__pycache__` is hashed, because Python runs the
compiled files in it. The audit sets `sys.dont_write_bytecode`, so its own runs change no hash.
This changed after the final review. There is no size cap. The install hash is SHA-256 over the sorted list
of `full name|folder hash` rows and `plugin|version|gitCommitSha` rows.

### The commands

- **`snapshot`** writes a new folder and `snapshot.json`, once. Its flags: `--project DIR`,
  `--context FILE`, `--skill-doctor FILE`, `--skip-security`, `--jobs N`, `--rescan`,
  `--reuse-days N` and `--scan-timeout S`. `--context` and `--skill-doctor` name the person's pasted
  files. The command copies them into the folder as `use-context.txt` and `use-skill-doctor.txt`. It
  then parses them into the use part. It prints the folder path and one line per part. That line
  gives counts, or "not available" with the reason. `--skip-security` is for a quick cost check. The
  security scan is the slow part (see "Performance"), so the command:
  - **reuses a report** when all four of these hold:
    - the skill folder's content hash equals its hash in the newest earlier snapshot;
    - that snapshot used the same SkillSpector version;
    - its scan ran at most 30 days ago (`--reuse-days`). A reused report keeps the time of its
      first scan, so a chain of reuses cannot keep it past the limit.
    - its scan of that folder finished: not `timed out`, not `failed`.

    It copies that raw report and marks the row `reused`. The static stage checks dependencies
    against OSV.dev, and a new advisory can flag a folder that did not change. That is why reuse
    has an age limit. 30 days matches the monthly cadence. `--rescan` turns reuse off.

  - **runs scans in parallel**, `--jobs N` at once (default 4).
  - **gives each scan a time limit** (default 120 s). A scan over the limit is recorded as
    `timed out`, with the folder size, and the run goes on. `--scan-timeout 0` removes the limit.
    The diff lists a timed-out skill on its own line, never as "no findings".
  - prints progress, one line per finished scan.
- **`import DIR`** reads a step-1 folder (`inventory.json`, `skillspector/*/*.json`,
  `skill-doctor.md`) and writes `snapshot.json` into that folder. It changes no other file in it.
  The skill-doctor notes are kept as raw text in the use part. Step 1 recorded no folder hash,
  plugin version, `gitCommitSha`, MCP list or install hash, so those fields are `null`. A diff
  reports a `null` field as "unknown", never as "changed", and the first diff after an import says
  so at the top. An import gives no reuse base, so the first real snapshot scans every skill.
- **`diff [OLD] [NEW]`** compares two snapshots, by default the two newest. A snapshot is a folder
  that holds a `snapshot.json`; other folders under the audit root (such as a measurement folder)
  are ignored. It writes `diff.md` and
  `diff.json` into the newer folder and prints a short summary, at most about 40 lines, that names
  the full report. Its sections:
  - inventory: skills added, removed, and changed listed state;
  - sources: plugin version or commit moved, skill folder hash changed;
  - cost: totals and the change, per source;
  - use: skills that became unused, when both snapshots have a skill-doctor paste;
  - security: new findings only, without the accepted ones, and verdict changes;
  - quality: tier 0 counts that rose or fell.
- **`gate SOURCE`** takes a git URL, a local folder or a zip.
  - It copies the source into `gate/NAME-YYYY-MM-DD/`. A URL gets a shallow clone.
  - It scans every folder in the copy that holds a `SKILL.md`.
  - It also scans the copy's root once as a whole. That scan covers a plugin's hooks, scripts and
    MCP configs, which sit outside its skill folders.
  - The verdict is the worst of all scans: `SAFE`, `CAUTION` or `DO_NOT_INSTALL`. It prints the
    verdict with the findings.
  - It never runs anything from the source.
  - `accepted.json` does not apply, because a gate is the first look.
  - Exit codes: 0 for SAFE, and 1 for CAUTION or DO_NOT_INSTALL. Exit 2 means a usage error, or a
    scan that timed out or failed. So an incomplete scan never reads as SAFE.
  - The person decides whether to install.
- **`accept IDENTITY --skill NAME --reason TEXT`** adds an entry to `accepted.json` with the date.
  The reason must not be empty. An entry matches by full skill name and identity. It records the
  count of that identity at the time of acceptance: three accepted findings cover three, and a
  fourth later is new. A diff counts accepted findings apart from new ones.

### The skill

`SKILL.md` covers, in this order:

1. When to run it. Run `gate` before a third-party adoption. Run the before/after flow for a big
   x442 change and after the monthly upstream watch.
2. The before/after flow. Run `snapshot` before the branch starts and again after it merges. Then
   run `diff`.
3. The person's part. Before each snapshot, the person runs `/context` and `/skill-doctor` in a
   terminal. The person saves each output to a file. The agent passes the files with `--context`
   and `--skill-doctor`.
4. What leaves the machine, as in the report's table. Show this before the first scan.
5. Triage. Each finding goes through the retro order. First a structural change, then a check, a
   hook or a test. A line in `AGENTS.md` comes last. The person picks. A finding that stays is
   accepted with a reason.

### The decision record

An ADR in x442 records the finding identity, the content hash and the audit folder layout. The
upstream watch, `retro` and the later reminder hook will read them.

## Done when

The handoff's Verify list is the acceptance test:

1. `import ~/.agents/audit/2026-12-08` gives 200 skills (132 user, 68 plugin) and the verdicts 134
   SAFE, 27 CAUTION, 39 DO_NOT_INSTALL.
2. `diff` between that import and a snapshot taken today names every known change since 2026-12-08.
   A missing change fails the check.
3. The harness workspace has a planted new finding that `diff` reports. The case is seen to fail
   before the code that reports it exists.
4. A default run starts no LLM, no hosted scanner and no MCP server. The snapshot holds no MCP
   `env`, `args`, `headers` or URL query.
5. `pnpm run ci` and `pnpm run ci:linux` pass.

## Left to the builder

- Flag names beyond the ones above, the exact field names in `snapshot.json`, and the layout of
  `diff.md`.
- How the pastes are parsed, as long as a parse failure keeps the raw text.
- The harness fixture shape, per [docs/harness-structure.md](../../harness-structure.md): a fake
  home, and a stub `skillspector` on `PATH` that prints canned reports, so CI needs no real scanner.
  The verifier is read-only (`verify-audit-skills.sh`).
- The skill's catalog status and the rows in `AGENTS.md`, `skills/README.md` and `CONTEXT.md` (a term
  for "suite audit" and "snapshot" if the glossary lacks them).
- The ADR number and title.
