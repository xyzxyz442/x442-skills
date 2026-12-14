# Skill routing map v1 — design

Status: approved by the owner on 2026-12-14. Handoff: `sdlc-routing-map-v1` (bundle
`sdlc-revision`, step 2). Source: the research report
[2026-12-03-sdlc-skills-comparison.md](../../research/2026-12-03-sdlc-skills-comparison.md),
sections "1. Skill routing map (D5)", "6. Memory and context (D8)", "Token reduction, ranked" (T1,
T2), and questions Q1, Q3, Q7 and Q8. The scope decisions in this document were settled with the
owner on 2026-12-14. Do not reopen them.

## Intent

Every Claude Code session lists every visible skill. On this machine that costs about 9.5k tokens
for each session, about 87 tokens for each skill. Most of the list does not apply to the repo in
front of the agent. In a team repo, the personal suite is noise. In a personal repo, the team suite
is noise. Skills that a person starts by hand (`repair-*`, `register-*`) do not need a description
that the model reads in every session.

Today `~/.claude/settings.json` holds 113 hand-written `skillOverrides` entries. 22 of them name
plugin skills, and they do nothing, because `skillOverrides` does not reach plugin skills. In
x442-skills, `.claude/settings.local.json` turns the 12 team-suite skills off by hand. Nothing
records why an entry exists, and nothing checks that the entries still match the installed skills.

v1 makes one file the source of these switches. A new skill, `x442-setup-skill-routing`, holds the
file, renders it into the settings that Claude Code reads, and checks for drift. It goes in
`skills/engineering/setup-skill-routing/` (Q3).

## Goals

- One `.agents/skills.json` cascade (user, workspace, repo) is the only source of `skillOverrides`.
- The user layer starts as an import of the 113 hand entries, minus the 22 plugin-skill entries.
- By default the user layer turns `x442-*` off and leaves the team suite on. A named list of
  personal places turns `x442-*` on and the team suite off.
- Person-started skills get `name-only` or `user-invocable-only` (T2).
- A repo layer can turn a plugin off in that repo through `enabledPlugins`.
- The user layer records the memory tools (D8) in a marked block in `~/.claude/CLAUDE.md`.
- A read-only `verify-skill-routing.sh` fails on drift. A harness workspace proves it.
- Tier 1 falls from about 88 tokens to 30-60 tokens for each routed skill (Q1).

## Non-goals

- **No `paths`, and no edit to third-party frontmatter (T7).** That is
  `sdlc-routing-pack-paths-handoff`.
- **No task-level router, no hats, no Copilot.** That is `sdlc-routing-map-v2-handoff` (step 6).
- **No single-skill switch for plugin skills.** `skillOverrides` cannot hide one claude-mem skill
  (`make-plan`, `do`, `build`, `babysit`, `handoff`). v1 can turn a whole plugin off per repo. v2
  takes the single-skill case.
- **No committed render.** v1 writes only `settings.local.json`, never a committed
  `.claude/settings.json` (Q7 allows team packs there later). No `AGENTS.md` routing block.
- **No subdirectory layer.** Claude Code reads settings from the project root only, so a
  subdirectory layer has nowhere to render.
- **No session-start cost of instruction files.** That is `sdlc-instruction-file-cost-handoff`.

## Anti-goals

- **A render during a session.** It would change the cached prompt prefix. The render runs only
  from the sync command that a person starts.
- **A lost hand entry.** A sync must never drop an entry that someone added by hand without
  saying so.
- **A key the render does not own changes.** Every other key in `~/.claude/settings.json` (including
  `enabledPlugins`) and every line outside the marked block in `~/.claude/CLAUDE.md` stays as is.
- **A team-suite or personal name in this repo.** The committed skill, harness and docs use
  placeholders (`acme-*`). Real names live only in the user layer, outside every repo.

## Constraints

- **Claude Code facts, confirmed by the 2026-12-08 probe** (`~/.agents/audit/2026-12-08/routing-check.md`):
  `skillOverrides` takes `on`, `name-only`, `user-invocable-only` and `off` in user, project and
  local settings. A project `off` hides a skill that the user level leaves on. The key is the
  skill's folder name under `~/.claude/skills/`, not its frontmatter `name`. The key is an exact
  name: there is no pattern match.
- **Not yet proven, and the default depends on it.** A local `on` must win over a user `off` for
  the same skill. A local `enabledPlugins` `false` must win over a user `true`. The first plan task
  proves both in a fresh session, in the probe repo. It is a hard gate: no other task starts
  before it passes. If a local `on` cannot win over a user `off`, stop and bring it back to the
  owner. The team-port default then needs a different shape.
- **Python standard library only** for the sync script. Shell one-liners follow the house rules
  (`python3 -I`, no `rm`).
- **Standalone rule.** No real repo, team or board name in anything committed here.

## Approaches

1. **One skill, `setup-skill-routing` (picked).** It holds the cascade, a Python sync script, a
   read-only `verify-skill-routing.sh` and a harness workspace. The render copies no payload, so
   one skill can own the whole flow.
2. **A `register-*` plus `setup-*` pair, like the delegate suite.** Rejected. The delegate suite
   splits because its setup copies a heavy payload into each repo. This render copies nothing.
3. **Add the render to `initial-project`.** Rejected. One skill, one purpose.

No `repair-*` sibling: the skill writes only files and keys that it owns (`AGENTS.md` rule). No
payload version stamp: every run regenerates the output.

## The design

### The cascade

Each ancestor directory of the target repo can hold one `.agents/skills.json`. `$HOME` is always
included. A nearer layer wins for each skill key. There is no git-root special case, the same as
`.agents/delegate.json`.

| Layer                              | Holds                        |
| ---------------------------------- | ---------------------------- |
| `~/.agents/skills.json` (user)     | `skills`, `memory`, `places` |
| a workspace dir outside a repo     | `skills`, `plugins`          |
| a repo's own `.agents/skills.json` | `skills`, `plugins`          |

A sketch of the user layer:

```json
{
  "skills": {
    "x442-*": "off",
    "x442-repair-*": "user-invocable-only",
    "agents-sdk": "off"
  },
  "memory": { "recall": "claude-mem", "continuity": "claude-mem" },
  "places": [
    {
      "paths": ["~/work/acme-personal-repo", "~/work/.agents/handoff"],
      "skills": {
        "x442-*": "on",
        "x442-repair-*": "user-invocable-only",
        "acme-*": "off"
      },
      "plugins": {}
    }
  ]
}
```

- **`skills`** maps an exact name or a `*` pattern to one of the four states. Within one layer, an
  exact name beats a pattern, and between two patterns the longer one wins.
- **Resolution order (my call).** The resolver expands each layer to concrete skill names first,
  then merges the layers: for each concrete name, the nearest layer that names it wins. So a
  place that sets `x442-*: on` turns the repair skills `on` too, unless the place repeats
  `x442-repair-*`, as the sketch does. This keeps "nearest wins" literal, the same as
  `.agents/delegate.json`.
- **`plugins`** maps a plugin id, as `enabledPlugins` spells it, to `false`. It is valid in a
  repo, workspace or place entry, never at user level. User-level `enabledPlugins` stays as
  `/plugin` leaves it.
- **`memory`** is valid only in the user layer. Each value is a free string that names a tool, and `none` is valid. There is no fixed list, since the tools are per person (my call). When `memory` is
  absent, sync removes the marked block.
- **`places`** is valid only in the user layer. Each entry acts as a repo layer for every path it
  lists. This is how the personal places turn `x442-*` on without a committed file in any repo.
  A repo's own `.agents/skills.json` wins over a place entry for the same key. Each path is an
  exact directory where a person starts Claude Code, not a prefix (my call). A path that does
  not exist on this machine is skipped with a warning.

**Owner's call, settled 2026-12-14:** the personal places are one named list in the user layer (above). The rejected option was one `.agents/skills.json` in each personal repo. One file holds the whole split, and adding a repo is one line. Also, the personal repo that is x442-skills itself would
otherwise commit a file that names the team suite.

### The render

- **Pattern expansion.** The render expands each pattern against the installed skill folders:
  `~/.claude/skills/` for every layer, plus `<repo>/.claude/skills/` for a repo layer. A skill
  installed after the last sync is not covered until the next sync. Verify reports it.
- **User target.** The resolved user layer becomes the `skillOverrides` key of
  `~/.claude/settings.json`. Entries with the state `on` are left out, since absent means `on`.
- **Repo target.** For each repo, the render writes only the keys whose resolved value differs from
  the user value into `<repo>/.claude/settings.local.json`, under `skillOverrides`. Plugin
  switches go under `enabledPlugins` in the same file. The render owns those two keys in that file
  and no other.
- **Which repos (my call).** One sync writes the user target and every path in `places`. It also writes the repo it runs from, when that repo or a workspace above it has a layer. Sync does not search a
  workspace for repos. A workspace layer takes effect in a repo when sync runs there. Verify
  checks the same set.
- **Whole-key rewrite (my call).** Sync rebuilds each owned key from the resolved map, so an entry
  removed from a layer leaves the rendered key at the next sync. When the resolved map for a key
  is empty, sync removes the key. An exact name with no installed folder is rendered as written,
  so the person's intent survives a reinstall. Verify reports it as a warning.
- **Memory line.** The render writes one short line between
  `<!-- x442-skill-routing:begin -->` and `<!-- x442-skill-routing:end -->` in
  `~/.claude/CLAUDE.md`, for example "Memory: recall uses claude-mem. Continuity uses claude-mem."
- **Import.** An `import` subcommand reads today's user `skillOverrides` into the user layer, drops
  every key that holds `:` (a plugin skill), and reports what it dropped. The same subcommand takes
  a repo's local entries into that repo's layer or a place entry. The 12 hand entries in
  x442-skills become generated output this way.
- **No silent loss.** When a rendered key no longer matches the last render (a hand edit), sync
  stops and names the entries. The person imports them or discards them with an explicit flag.
- **Idempotent.** A second sync with no layer change writes nothing.

### Verify

`verify-skill-routing.sh` is read-only. It re-resolves the cascade and compares the result with
the user target, every place, the current repo and the memory block. It fails on a hand edit to a
rendered key, and on a pattern that now matches a skill the render has not written. It reports
the 22 dead plugin entries class of problem: a `skills` key that holds `:`.

### The decision record

An x442 ADR (Q8) records the ownership rule. The routing map is the only source of `skillOverrides`. The render owns that key and the local `enabledPlugins` key and nothing else. It runs only from the sync command. The next number is 0035.

### Build order and the live run

1. The precedence probe (the hard gate in Constraints).
2. The mechanism: resolver, render, import, verify, harness. Every case uses a fake `$HOME`.
3. The live run, last, with the owner's go-ahead (my call). Back up `~/.claude/settings.json`,
   `~/.claude/CLAUDE.md` and the x442-skills `settings.local.json`. Import, fill the real names into
   `~/.agents/skills.json` only, sync, then the owner runs the `/context` measurement.

## Done when

The handoff's Verify list is the acceptance test:

1. Verify passes on a fresh render and fails on a hand edit. A harness case shows each result.
2. A second sync changes no file.
3. Keys the render does not own survive a sync.
4. Tier 1 cost, measured with the method of `~/.agents/audit/2026-12-08/tokens.md`, falls to
   30-60 tokens for each routed skill. The owner records the `/context` Skills row before and
   after, in x442-skills and in one team repo.
5. A fresh session in x442-skills lists `x442-*` and no team-suite skill. A team repo lists the
   reverse.
6. `pnpm run ci` and `pnpm run ci:linux` pass.

## Left to the builder

- The exact text of the memory line, the CLI flag names, and the drift-record mechanism. For example, keep a fingerprint of each owned key at its last render beside the user layer.
- The skill's catalog status and the rows in `AGENTS.md`, `skills/README.md` and `CONTEXT.md`
  (a term for "routing map" if the glossary lacks one).
- Which person-started skills get `name-only` and which get `user-invocable-only`. The rule: a
  skill an agent should still know exists gets `name-only`.
- The harness fixture shape, per [docs/harness-structure.md](../../harness-structure.md), with a
  fake `$HOME` so no case touches the real settings.
