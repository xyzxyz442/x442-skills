---
name: x442-setup-skill-routing
description: >-
  Use when too many skills are listed in a session, or the user says "hide skills in this repo",
  "turn the team suite off here", "show a pack only when its files are touched", "skillOverrides",
  "per-repo plugins", or "record which memory tool I use". Keeps one .agents/skills.json cascade
  (user → workspace → repo, plus named personal places) and renders it into Claude Code
  skillOverrides, per-repo enabledPlugins, pack pointers, a memory line and GitHub Copilot
  disabledSkills, with a read-only drift check. Chains after initial-project.
---

# setup-skill-routing

> **Status: beta.** This skill writes the `skillOverrides` key of `~/.claude/settings.json`, two
> keys of each routed repo's `.claude/settings.local.json`, the pack pointers under each routed
> repo's `.claude/skills/pack-*/`, and one marked block in `~/.claude/CLAUDE.md`. If you opt in, it
> also writes the `disabledSkills` key of two GitHub Copilot files. Preview every change with
> `sync --dry-run` first.

Every Claude Code session lists every visible skill, at about 87 tokens for each one. Most of the
list does not apply to the repo in front of the agent. This skill keeps one file, the **routing map**, as the only source of the switches that hide them. It renders that file into the settings that Claude Code reads.

Read [ADR 0035](../../../docs/adr/0035-the-routing-map-owns-skilloverrides.md) before you change
what the render owns.

## When to use

- A session lists skills that the repo never uses, such as a whole suite for another team.
- A skill that only a person starts (`repair-*`, `register-*`) should show its name and no
  description.
- A repo should run without one plugin.
- The user wants their memory tools recorded in their own instruction file, not in a committed
  `AGENTS.md`.

Do not use it to hide one skill of a plugin. `skillOverrides` cannot reach plugin skills, so this
skill can only turn a whole plugin off in a repo.

## The cascade

Each ancestor folder of a target repo can hold one `.agents/skills.json`. `$HOME` is always
included. A nearer layer wins for each skill.

| Layer                              | Holds                                                        |
| ---------------------------------- | ------------------------------------------------------------ |
| `~/.agents/skills.json` (user)     | `skills`, `memory`, `places`, `packs` (definitions), `tools` |
| a workspace folder outside a repo  | `skills`, `plugins`, `packs` (globs)                         |
| a repo's own `.agents/skills.json` | `skills`, `plugins`, `packs` (globs)                         |

A sketch of the user layer:

```json
{
  "skills": {
    "x442-*": "off",
    "x442-repair-*": "user-invocable-only"
  },
  "memory": { "recall": "claude-mem", "continuity": "claude-mem" },
  "places": [
    {
      "paths": ["~/work/acme-personal-repo"],
      "skills": {
        "x442-*": "on",
        "x442-repair-*": "user-invocable-only",
        "acme-*": "off"
      },
      "plugins": { "acme-plugin@acme": false }
    }
  ]
}
```

- **`skills`** maps a skill name or a `*` pattern to `on`, `off`, `name-only` or
  `user-invocable-only`. A name is the skill's folder under `~/.claude/skills/`.
- **`plugins`** maps a plugin id, as `enabledPlugins` spells it, to `false`. It is not valid in
  the user layer, because `/plugin` owns the user `enabledPlugins`.
- **`memory`** names a tool for each capability, or `none`. It is valid only in the user layer.
- **`tools`** lists the tools to render for. The default is `["claude"]`. See
  [GitHub Copilot](#github-copilot). It is valid only in the user layer.
- **`places`** is valid only in the user layer. Each entry acts as a repo layer for every path it
  lists. A path is the exact folder where a person starts Claude Code. A git worktree of a place
  repo is another folder, so list its path too. Use a place, not a committed repo layer, when the
  layer would name a suite that the repo must not name.

## How a value is resolved

1. Inside one layer, an exact name beats a pattern, and a longer pattern beats a shorter one.
2. Each layer is expanded to concrete skill names first.
3. Then the nearest layer wins for each name. The order is user, workspace folders, the place
   entry, and the repo's own file.

So a place that sets `x442-*: on` also turns the repair skills `on`, unless it repeats
`x442-repair-*`.

The user target gets the user layer, with `on` entries left out. Each repo target gets only the
names whose value differs from the user target.

## Packs

A **pack** is a group of third-party skills for one technology, such as the cloudflare skills. Keep
its members `off`, and give the repos that use it a **pack pointer**. A pointer is one generated
skill with `paths` set. Claude Code lists it only after a session reads, edits or writes a matching
file.

The user layer defines each pack:

```json
{
  "packs": {
    "cloudflare": {
      "skills": ["cloudflare", "wrangler", "workers-*"],
      "description": "Cloudflare Workers and wrangler"
    }
  }
}
```

- `skills` lists member names or `*` patterns. No member may start with `pack-`. While the map
  defines a pack, a user skill named `pack-*` is refused too.
- `description` is optional text about what the pack covers.

A place entry, a workspace layer or a repo layer turns a pack on with its globs:

```json
{ "packs": { "cloudflare": ["wrangler.*", "src/workers/**"] } }
```

- The value is a non-empty list of globs with no `:`, or `false` to turn off a pack that a farther
  layer turned on. The nearest layer wins.
- `sync` writes `<repo>/.claude/skills/pack-<name>/SKILL.md`. Its body lists each member with its
  description and the full path to its `SKILL.md`. The session reads the member file it needs.
- A pointer holds paths on this machine, so it must never be committed. `sync` refuses to write a
  pointer that git would track. Add `.claude/skills/pack-*/` to the repo's `.gitignore`, or to the
  global ignore file.
- `sync` never changes a member's state. Set it in the map. `check` warns `pack.member_on` when a
  member is listed beside its pointer.
- A match adds the pointer to the listing. It does not run it, so the model still chooses whether
  to use the pack.

## GitHub Copilot

Add this key to the user layer to hide the same skills in Copilot CLI:

```json
{ "tools": ["claude", "copilot"] }
```

`sync` then writes `disabledSkills` in `~/.copilot/settings.json` and in each routed repo's
`.github/copilot/settings.local.json`. Read
[ADR 0045](../../../docs/adr/0045-the-render-owns-copilots-disabled-skills.md) before you change it.

| State in the map      | Claude Code        | Copilot                                     |
| --------------------- | ------------------ | ------------------------------------------- |
| `on`                  | listed             | listed                                      |
| `off`                 | hidden             | disabled                                    |
| `user-invocable-only` | slash command only | listed, because disabling drops the command |
| `name-only`           | name only          | listed, because Copilot has no such state   |

- **Ignore the local file first.** Add `**/.github/copilot/settings.local.json` to the global ignore
  file. `sync` refuses to write a file that git tracks or does not ignore.
- **Trust the folder in Copilot.** Copilot ignores the local file in a folder that it does not trust.
  Trust of one parent folder covers every repo below it. `check` warns `copilot.untrusted`.
- **List every repo that must hide a skill.** Copilot cannot show a skill that its user file hides. So
  a skill that one place turns on stays listed in each folder that the map does not route. A place
  entry with only `paths` is enough to route a folder.
- **Route a repo through a place entry.** `sync` from a repo that only its own layer routes changes the
  user list too, and the next `sync` from another folder changes it back.
- **Use the folder name in the map.** Copilot matches the `name` in the frontmatter, and `sync`
  translates it.
- **Turn off a built-in or plugin skill in Copilot itself.** The map cannot name it. `sync` keeps each
  name that it did not write and that no installed skill has.
- **A folder must be the top of a git repo.** Copilot reads no local file elsewhere, so `sync` skips the
  folder and warns `copilot.no_repo`.
- **Start with a settings file that has no comments.** `sync` stops at a `//` comment and names the file,
  because a rewrite would drop it.
- `sync` reads only skills that sit directly in a skills folder. It does not hide a skill in a group
  folder below that.
- `sync` reads `~/.copilot` only, and not a folder that `COPILOT_HOME` names.
- The rules were tested with Copilot CLI 1.0.122. It is not confirmed that Copilot inside VS Code
  obeys them.

## Run it

```bash
SKILL=~/.claude/skills/x442-setup-skill-routing
python3 -I "$SKILL/scripts/skill-routing.py" import
python3 -I "$SKILL/scripts/skill-routing.py" import --repo ~/work/acme-personal-repo --place
python3 -I "$SKILL/scripts/skill-routing.py" sync --dry-run
python3 -I "$SKILL/scripts/skill-routing.py" sync
bash "$SKILL/scripts/verify-skill-routing.sh"
```

- **`import`** copies today's user `skillOverrides` into the user layer. It drops every key that
  names a plugin skill, and lists each one. With `--repo`, it copies that repo's local entries into
  the repo's own layer, or into a place entry with `--place`. That includes each `enabledPlugins`
  entry set to `false`. A `true` entry is listed and dropped, because a layer can only turn a
  plugin off. When there is nothing to copy, it writes no file.
- **`sync`** writes the user target, every place, and the current repo when a layer applies to it.
  A second run prints `no change`.
- **`verify-skill-routing.sh`** is read-only. It fails when a rendered value no longer matches the
  map, and says whether that is a hand edit or a stale render.

Run `sync` only between sessions. A session reads its settings when it starts, so a sync during a
session changes nothing until the next one.

## What it owns

| File                                         | Owned part                                     |
| -------------------------------------------- | ---------------------------------------------- |
| `~/.claude/settings.json`                    | the `skillOverrides` key                       |
| `<repo>/.claude/settings.local.json`         | the `skillOverrides` and `enabledPlugins` keys |
| `<repo>/.claude/skills/pack-*/`              | each `SKILL.md` that sync wrote, whole         |
| `~/.claude/CLAUDE.md`                        | the `skill-routing` marked block               |
| `~/.copilot/settings.json`                   | the `disabledSkills` key, when you opt in      |
| `<repo>/.github/copilot/settings.local.json` | the `disabledSkills` key, when you opt in      |
| `~/.agents/skills.rendered.json`             | the whole file: a record of each render        |

Every other key and every other line stays as it is. A sync rewrites each owned key whole, so an
entry removed from the map leaves the settings at the next sync. In `disabledSkills`, sync owns only
the names that it wrote and the names of installed skills.

**A tracked local file is refused.** When git tracks a repo's `settings.local.json`, a sync write
shows in `git status`, and a commit carries the routing map into that repo. `sync` and
`sync --dry-run` name the file and write nothing. Stop tracking it with
`git rm --cached .claude/settings.local.json`, or keep it on this machine only with
`git update-index --skip-worktree .claude/settings.local.json`. A skip-worktree file is written.
`check` fails `repo.local_tracked` on a tracked file that is not marked skip-worktree.

**A hand edit is drift.** When an owned value no longer matches the last render, sync names it and
stops before it writes anything. Run `import` to keep the entries, or `sync --discard` to drop
them. `import` does not read Copilot files. To keep a name there, set the skill's folder name to `off`
in the map. A pointer counts as hand-edited when it differs from its record, or when no record exists.
`sync` deletes only a recorded pointer, then its folder when the folder is empty
([ADR 0037](../../../docs/adr/0037-the-render-owns-pack-pointers.md)).

## Not in this version

- No edit to a third-party skill's frontmatter, and no pack for a skill that no file signals.
- No task-level router.
- No committed `.claude/settings.json` render and no `AGENTS.md` block.
- No subdirectory layer, because Claude Code reads settings from the project root only.
