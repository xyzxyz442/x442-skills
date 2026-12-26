---
status: accepted
date: 2026-12-25
---

# A vault is an audience, and links point to the wider one

Agents should read what a person already knows before a decision, and keep what finished work teaches.
Some of that knowledge is general. Some of it belongs to a company, a project or one person. The
detail must stay where it belongs, and the general idea should be usable everywhere.

## Decision

**A vault is defined by who may read it, not by its topic.** A narrower audience gets its own vault in
its own repository, as a board does in
[ADR 0018](0018-a-trust-boundary-is-its-remote-owner-and-a-child-board-narrows-it.md).

**A cross-vault link goes only to a `public` vault.** A page never names a page of a narrower or equal
private vault, because a link alone can disclose that something exists. General ideas live in the
`public` vault, and every other vault may point there. Nothing is copied between vaults.

**One map outside every repo says which folder may read which vault.** It gives the highest level for
each vault, and one vault for saves. A folder that is not in the map reads nothing. The nearest entry
decides alone, so one entry shows the whole answer for a folder.

**The person picks the vault names.** No rule looks at a name. The rules look at the level of a vault.
An old name stays valid as an alias, because pages hold the vault name in their links.

**`x442-ground` reads and `x442-promote` proposes.** Neither one writes to a vault. The save goes
through the tool of that vault, after one yes. For personal vaults that tool is `claude-obsidian`, and
the ledger records it as a dependency.

**One session does not carry private text into a wider vault.** `show` records the vault and level of
each page. `check-draft` refuses a save when the session opened a stricter page of another vault.

**The policy is a guide, and the repository is the boundary.** An agent with file access can still open
a page directly. A person who must not read a vault must not get a clone of it.

## Considered options

- **One tool for every vault, with `claude-obsidian`.** Rejected. It expects one writer at a time, and
  each save writes the same log. A shared vault needs several writers and reviews.
- **One tool for every vault, with `Ar9av/obsidian-wiki`.** Rejected. It has a vault switcher, but its
  main page calls it early and describes no team ownership.
- **One vault for each team.** Rejected. Teams that read the same pages are one audience. Who may
  write is a matter for the folders in that vault.
- **Levels only, in one vault.** Rejected. A level is a flag that a tool follows. A reader of the
  repository sees every page.

## Consequences

- `check-draft` cannot judge if an idea is confidential. The yes of the owner is that check.
- A page that an agent opens without `show` is not in the session record.
- A sealed vault never goes in the map, because a cloud session reads the map. It gets its own design.
- A session memory tool can still carry text between projects. A company vault waits until that is
  solved.
