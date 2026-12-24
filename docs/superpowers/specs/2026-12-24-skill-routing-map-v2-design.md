# Routing map v2 — GitHub Copilot render and the task router (SDLC step 6)

Status: approved by the owner, 2026-12-24. Handoff `sdlc-routing-map-v2`. Approach B, picked by the owner.

## Intent

The routing map decides which skills a session sees. Today `sync` renders it for Claude Code only.
GitHub Copilot still lists every skill in `~/.agents/skills`, about 10,100 tokens of descriptions
on the owner's machine.

This step adds two parts:

1. **The Copilot render.** The same map also hides skills in Copilot CLI.
2. **The task router.** One generated skill names the owner of each work phase. The phase skills
   then need no description of their own in the listing.

## Goals

- One edit in `~/.agents/skills.json` and one `sync` change both tools.
- Copilot lists only the skills that the map leaves visible in that folder.
- One router row replaces the descriptions of the phase skills, in both tools.
- The router names the hat that owns each phase and the gate where the session stops.
- `check` finds drift in every new file, as it does for the Claude Code render.

## Non-goals

- No render for Antigravity or Gemini CLI.
- No router row chosen by a hook or an embedding model.
- No new board field. The hat follows from what the session claims.
- No change to a third-party skill's frontmatter.
- No way to hide one plugin skill in Claude Code. The router names it as "do not use" instead.

## Anti-goals

- A phase skill that nobody can reach, because it is hidden and the router does not name it.
- A committed file that holds a machine path or names a private suite.
- A change for a user who does not opt in.

## Facts this design rests on

Probed on 2026-12-24 with Copilot CLI 1.0.122, dummy skills and a throwaway `COPILOT_HOME`:

| Fact                                                                                    | Effect on the design                                               |
| --------------------------------------------------------------------------------------- | ------------------------------------------------------------------ |
| `disabledSkills` works in the user, repo and local files, for project and user skills   | The render has a native switch                                     |
| The three lists are a union, so a repo cannot show a skill that the user file hides     | The user file holds only the names that are hidden in every target |
| A name matches the `name` in the frontmatter, not the folder. A pattern matches nothing | The render expands patterns and reads each `name`                  |
| The repo and local files have no effect in a folder that Copilot does not trust         | `check` warns about untrusted targets                              |
| Trust of a parent folder covers every repo below it                                     | One trusted workspace folder is enough                             |
| The local file works from a subfolder of the repo                                       | One file for each repo is enough                                   |
| The local file has no effect outside a git repo                                         | `sync` writes no local file there, and warns                       |

From the documentation:

- Copilot has no name-only state, and a disabled skill has no slash command (`copilot help config`).
- Claude Code lists a `name-only` skill by name and keeps its slash command. An `off` skill cannot
  be invoked at all
  ([Claude Code skills](https://code.claude.com/docs/en/skills)).
- VS Code removes its Local harness in February 2027 and points to the Copilot harness
  ([VS Code skills reference](https://code.visualstudio.com/docs/agents/reference/agent-skills-reference)).

## Approaches

- **A. Copilot render only.** It gives most of the token saving. The router waits for evidence of
  wrong routing.
- **B. Copilot render and router — picked.** Both tools get the same phase owners. It costs one more
  generated skill, and one extra step before a phase skill loads.
- **C. Router only.** Copilot keeps its full list.

Inside B, two builder choices:

- **The router is generated, not shipped.** Phase owners differ between machines, and some are
  third-party skills. A shipped table would name skills that a user does not have.
- **Phase skills become `name-only` in Claude Code, not `off`.** The name costs a few tokens. The
  Skill tool and the slash command keep working, so a wrong or missed route is easy to recover.

## Part 1 — the Copilot render

**Opt in.** The user layer gets a `tools` key. The default is `["claude"]`, so nothing changes for a
user who does not set it.

```json
{ "tools": ["claude", "copilot"] }
```

**How a state maps to Copilot:**

| State in the map      | Claude Code   | Copilot                                                       |
| --------------------- | ------------- | ------------------------------------------------------------- |
| `on`                  | listed        | listed                                                        |
| `off`                 | hidden        | disabled                                                      |
| `user-invocable-only` | slash command | listed, because disabling removes the command                 |
| `name-only`           | name only     | disabled where the router is listed and names it, else listed |

**Which file gets a name:**

- `~/.copilot/settings.json` gets each name that is disabled in the user layer and in every target.
- `<repo>/.github/copilot/settings.local.json` gets the other names that are disabled in that repo.
- A skill that one place turns on is therefore visible in a folder that the map does not list. To
  hide it there, add the folder to a place entry. An entry with only `paths` is enough.
- The owner's map turns one suite on in the team places only. So the owner lists the personal repos in
  a place entry, or those repos still show that suite in Copilot.

**Which skills are seen.** The render reads `~/.copilot/skills`, `~/.agents/skills`, and the repo's
`.github/skills`, `.agents/skills` and `.claude/skills`. It writes only names that are installed.

**Guards, the same as for Claude Code:**

- `sync` refuses to write a local file that git tracks or does not ignore. The message gives the
  line to add to the global ignore file.
- The render owns only the `disabledSkills` key. Every other key stays.
- An installed skill that the file hides and the map shows is a hand edit. `sync` names it and stops. A
  name that the map also produces is not drift, so the first `sync` accepts it.
- A name that no installed skill declares and that `sync` did not write stays in the list. It is a
  built-in or plugin skill that the person turned off. The owner approved this change after the review.
- `check` warns `copilot.untrusted` when targets with a local file are not trusted. It prints one line
  with the count and the first three paths. It reads `~/.copilot/config.json` and never writes it,
  because trust is the person's decision.
- `check` and `sync` warn `copilot.no_repo`, in the same form, for targets that are not the top of a
  git repo.

## Part 2 — the task router

**The map.** The user layer gets a `router` key. Order in the file is the order in the table.

```json
{
  "router": {
    "phases": {
      "shape": { "skill": "grilling", "hat": "author", "when": "The idea is still unclear" },
      "debug": { "skill": "x442-debug", "hat": "author", "when": "A bug, a failing test or a crash" },
      "review": {
        "skill": "x442-review-handoff",
        "hat": "reviewer",
        "when": "A handoff waits for review",
        "gate": "The verdict is a release on the board"
      }
    },
    "avoid": ["acme-plugin:plan"]
  }
}
```

- `skill` and `hat` are required. `hat` is `author`, `reviewer` or `lead`.
- `when` is optional. Without it, the row uses the skill's own description.
- `gate` is optional. It says where the session stops for the person.
- `avoid` lists skills that must not own a phase. It is for plugin skills that no switch can hide.
- Two phases can name one skill.

**The output.** `sync` writes one skill, `x442-route-work`, with the same text for both tools:

- `~/.claude/skills/x442-route-work/SKILL.md`
- `~/.copilot/skills/x442-route-work/SKILL.md`, when `tools` holds `copilot`

A pattern such as `x442-*` in a place entry covers the router too. So a place that turns the suite
off also turns the router off. In that place, Copilot keeps every `name-only` phase skill listed, so
none becomes unreachable. The place can set those skills back to `on` for Claude Code.

**The text of the router:**

```text
Use when you start or change a phase of work — shape, debug, review.
Names the skill that owns the phase.

1. Find your hat. You claimed open work: author. You claimed a handoff that waits
   for review: reviewer. The person asked for gates or a close: lead.
2. Find the phase in the table.
3. Invoke that skill by name. If your tool does not list it, read its file.
4. Stop at the gate, if the row has one.

| Phase  | Hat      | When                             | Skill               | Gate | File |
| shape  | author   | The idea is still unclear        | grilling            |      | ...  |
| debug  | author   | A bug, a failing test or a crash | x442-debug          |      | ...  |
| review | reviewer | A handoff waits for review       | x442-review-handoff | ...  | ...  |

A reviewer starts cold. Do not recall notes about the handoff under review.
Do not use these for a phase: acme-plugin:plan
```

**Member states.** The router never changes a member's state, as for packs. The owner sets the
phase skills to `name-only` in the map. `check` gives these results:

| Result                       | When                                                                  |
| ---------------------------- | --------------------------------------------------------------------- |
| FAIL `router.member_missing` | a phase names a skill that is not installed                           |
| FAIL `router.member_off`     | a phase names a skill that is `off` where the router is listed        |
| warn `router.member_on`      | a phase skill is `on`, so its description is listed beside the router |

`x442-run-handoff` stays `on` in the owner's map. The board hooks name it, and it is the most used
skill. Its warning is accepted.

**Ownership.** The render owns both router files whole, as it owns pack pointers. A hand edit is
drift. `sync` deletes only a router file that it recorded, then the folder when it is empty.

## Checks before the build continues

These two facts are not proven yet. Each one is tested before the code that depends on it.

1. **Copilot can read a phase skill's file outside the repo.** The router sends Copilot to a path
   under the home folder, and Copilot may ask for permission. This needs one live Copilot run. If
   it asks each time, phase skills stay listed in Copilot, and the router only orders them.
2. **Copilot inside VS Code obeys `disabledSkills`.** The owner checks the skill list once in VS
   Code. If it does not, the skill documents the limit. The render does not change.

## Slices

1. **`routing-copilot-render`** — part 1. It can land alone.
2. **`routing-task-router`** — part 2. It depends on slice 1, because a `name-only` phase skill
   maps to Copilot through the render.

Each slice lands with unit tests, a harness case, `SKILL.md` text and catalog rows. Slice 1 adds
ADR 0045 (the render owns Copilot's `disabledSkills`), and slice 2 adds ADR 0046 (the router is
generated). Both amend ADR 0035. `CONTEXT.md` gains the terms **Task router** and **Phase skill**.

## Verify

- unit — each state maps to Copilot as in the table, and a pattern expands to frontmatter names.
- union — a name that one place turns on is never written to the user file.
- reachable — where the router is off, no phase skill is disabled in Copilot for being `name-only`.
- opt-in — without `tools` and `router`, `sync` on an existing map prints `no change`.
- idempotent — a second `sync` changes no file.
- drift — `check` fails on a hand edit to each new file.
- guard — `sync` writes nothing when a local file is tracked or not ignored.
- live-copilot — `copilot skill list` in a trusted repo shows the disabled names. No LLM call.
- live-claude — a fresh session lists the router and shows phase skills by name only.
- routing — three prompts (a bug, a review, an unclear idea) load the right phase skill in Claude
  Code. That is 3 LLM sessions, and each needs the owner's yes.
- measure — the description tokens for each tool, before and after, by the method of the v1 record.
- ci — `pnpm run ci` and `pnpm run ci:linux` pass.

## Left to the builder

- Module names, function names and the test layout.
- The exact words of the router, inside the house writing rules.
- How a missing or commented Copilot settings file is read. It must never be rewritten with loss.
