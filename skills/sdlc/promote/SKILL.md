---
name: x442-promote
description: >-
  Use after a handoff closes, or when the user says "promote this", "keep this lesson", "add this to
  my vault", or "is anything here worth keeping". Proposes at most one page for the vault that this
  folder may write to, checks it for blocked terms, private links and credentials, and saves it only
  after one yes. Nothing worth keeping is a valid result. Not for a whole session log, and not for a
  restricted handoff. Chains after run-handoff and review-handoff.
---

# x442-promote

Turn one lesson of finished work into one page that a later session can find. You propose the page.
The owner says yes or no.

## When to use

- A handoff closed, and it taught something that holds outside its repo.
- The user asks to keep a lesson, a concept or a preference.

Do not use it in these cases:

- **A decision about one repo.** It belongs in an ADR of that repo. A page may cite it.
- **A handoff with a `sensitivity` other than `normal`.** Stop, and say why.
- **A log of a session.** A page holds one idea.

## The script

The commands come from the `ground` skill, which is installed beside this one. Its folder is
`x442-ground` when installed, and [`ground`](../ground/SKILL.md) in this repo. The file is
`scripts/knowledge.py`, called `KNOWLEDGE` below. If neither folder exists, stop and name the missing
skill. Run each command from the folder of the work, because the map looks at that folder.

## Steps

1. **Pick one idea.** Take the one fact, concept or preference that a later session needs. With none, say
   "nothing here is worth keeping" and stop.
2. **Search first.** Run `python3 -I KNOWLEDGE find TERMS`. Prefer an update of a page to a new page.
3. **Draft the page** in a file from `mktemp`, outside every vault and repo. The format is below.
4. **Test a page for a `public` vault.** Could the owner write it from public sources or general
   experience? If it needs private knowledge, stop.
5. **Check it.** Run `python3 -I KNOWLEDGE check-draft FILE`. A refusal stops the save.
6. **Preview the save.** Use `claude-obsidian:save` with an explicit `--vault`. The path is in the `ok`
   line of `check-draft`.
7. **Ask once.** Show the page, the vault, the changed paths and each note of `check-draft`.
8. **Save on a yes.** The yes covers that preview only. A changed page goes back to step 5.

Report the reference of the page, for example `reference#KB-7f3k9q`. Then run
`python3 -I KNOWLEDGE verify`.

### When `check-draft` refuses

| Refusal                    | Do this                                                              |
| -------------------------- | -------------------------------------------------------------------- |
| A blocked term on a line   | Rewrite the idea without the detail. If it needs the detail, stop.   |
| A link to another vault    | Remove the link. A page may link to its own vault or a `public` one. |
| A page that is too private | Tell the user to start a new session for this save. Stop here.       |
| A credential               | Remove it, and tell the user where it came from. Never print it.     |
| This folder may not write  | Say so. The owner changes the map with `init` in a terminal.         |

Never change the map, the blocked terms or the session record to pass a refusal. Never write the
page with a file tool.

### Without the save tool

When the `claude-obsidian` plugin is off or missing, stop after step 5. Give the path of the draft and
the name of the vault. The owner saves it.

## The page

Get the ID with `python3 -I KNOWLEDGE new-id VAULT`. An update keeps the ID of its page.

```markdown
---
title: Idempotent consumers
type: concept
status: seed
created: 2026-12-25
updated: 2026-12-25
tags: [events]
kb_id: KB-4t6w8y
kb_kind: concept
kb_level: public
kb_links:
  - 'reference#KB-7f3k9q'
---

# Idempotent consumers

One idea, in a few short paragraphs. Say when it holds, and when it does not.
```

- `kb_kind` is `concept` for an idea, and `preference` for a choice that the owner likes.
- `kb_level` is `public`, `internal` or `confidential`. A page is never less strict than its vault.
- `kb_links` is optional. Each entry is `VAULT#ID`. Never use a wikilink to another vault.
- State where the idea comes from. A lesson from one case is one case, so say that.

The save also changes the index, the log and the recent-context page of the vault. In those files,
write only the title and the ID of the page. The check reads the draft only.

## What it cannot check

No script can judge if an idea is confidential. A blocked term catches a name, and not an idea that
describes the same thing. Tell the owner what the page would give away when you ask for the yes.
