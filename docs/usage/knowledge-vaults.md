# Knowledge vaults — what you can turn on, and how to use it

A knowledge **vault** is one folder of Markdown pages with one audience. Your assistant reads it before
a decision, and proposes a page for it after finished work. You can have several vaults, and each folder
on your machine reads only the vaults that you allow.

Read this page to choose your options before you set anything up. Three skills hold the exact rules:
[`setup-vault`](../../skills/engineering/setup-vault/SKILL.md) makes a vault ready,
[`ground`](../../skills/sdlc/ground/SKILL.md) reads it, and
[`promote`](../../skills/sdlc/promote/SKILL.md) saves to it.

---

## What it is for

- You decided something last year, and the assistant asks you again.
- A lesson from one project helps in the next one, but nobody finds it.
- You work for more than one client, and the detail of one must not reach the other.

It is not a code search, a session log or a copy of your ADRs. A decision about one repo stays in that
repo.

## What a run looks like

You start a design in `acme-api`, and ask what you already know:

```text
/x442-ground what do I know about event consumers?

reference#KB-7f3k9q  Idempotent consumers  [concept, public, 2026-12-25]
acme#KB-2m8x4d       One topic for each event type  [preference, internal, 2026-11-02]
```

The assistant answers with these sources. When your preference differs from an ADR of the repo, it follows
the ADR and tells you about the difference.

When the work is done, you keep one lesson:

```text
/x442-promote keep the main lesson from this work
```

It drafts one page, checks it, shows you the page and the changed files, and saves after your yes.
"Nothing here is worth keeping" is also a good result.

---

## Features

| Feature                                                                    | Available     |
| -------------------------------------------------------------------------- | ------------- |
| Setup of a vault in one run, with a preview and one yes (`setup-vault`)    | Yes           |
| Several vaults, each with a name that you choose                           | Yes           |
| A map that says which folder reads which vault                             | Yes           |
| A level on each page, so a folder can read a part of a vault               | Yes           |
| Search and read with a source for each answer (`ground`)                   | Yes           |
| One page from finished work, saved after one yes (`promote`)               | Yes           |
| A refusal of blocked terms, private links and credentials before a save    | Yes, see note |
| A refusal to save to a wider vault after the session opened a private page | Yes, see note |
| A health check of all vaults (`verify`)                                    | Yes           |
| A company vault that several teams write, with reviews                     | Planned       |
| Redacted pages                                                             | Planned       |
| A sealed vault that only a local AI reads, with encrypted pages            | Planned       |

Two checks depend on your setup:

- The credential check always refuses known tokens. To find other key values, it needs the scanner of
  [secret guard](secret-guard.md). Without the scanner, `promote` tells you so.
- The private-page check needs a session ID from your assistant. Without one, a save to a public vault is
  refused, and a save to another vault only gets a note.

---

## Choose your options

### 1. Which vaults

Make a vault for each **audience**, not for each topic. Ask who may read it.

| Vault     | Who reads it         | Preset     | Make one when                                     |
| --------- | -------------------- | ---------- | ------------------------------------------------- |
| Reference | Anyone               | `public`   | You want general ideas in every project           |
| Personal  | Only you             | `internal` | You keep your own notes and preferences           |
| Project   | The project team     | `internal` | A project has knowledge that spans its repos      |
| Company   | Several teams        | Planned    | Wait. One writer at a time is the limit today     |
| Sealed    | You and one local AI | Planned    | Wait. A normal vault is not safe for this content |

Start with two: a reference vault and a personal one. A vault may link only to a `public` vault, so without
a reference vault no page can link to another vault.

### 2. The preset

The preset sets the default level of a page.

| Preset                               | Default level | Available                                     |
| ------------------------------------ | ------------- | --------------------------------------------- |
| `public`                             | `public`      | Yes. It also asks for a file of blocked terms |
| `internal`                           | `internal`    | Yes                                           |
| `confidential`                       |               | Planned, with redacted pages                  |
| `restricted`, `restricted-eyes-only` |               | Planned, as a sealed vault                    |

A page can be stricter than its vault, never looser. Set `kb_level: confidential` in a page of an `internal`
vault to keep it from a folder that reads up to `internal`.

### 3. What each folder may do

| Option                      | Choose                                   | Effect                                                      |
| --------------------------- | ---------------------------------------- | ----------------------------------------------------------- |
| Folders that read the vault | One repo, or a parent folder             | A parent folder covers every repo inside it                 |
| Highest level               | `public`, `internal` or `confidential`   | Pages above it are counted and never listed                 |
| May save                    | Yes for one vault, or none               | A folder saves to one vault only                            |
| Excluded paths              | Patterns, such as `private/**`           | No folder finds them. Agent files at the root need no entry |
| Blocked terms               | Names of companies, clients and services | A page with one of them cannot go into a `public` vault     |
| Old names                   | `aliases` of a vault                     | Links to the old name still work after a rename             |

**The nearest folder in the map decides alone.** Entries do not add up. If `~/src` and `~/src/acme-api` are both
in the map, `acme-api` uses only its own entry. A folder that is not in the map reads nothing.

Never put a wide parent folder in the map when a folder of another client is inside it.

### 4. The tool that writes

Saves go through the [`claude-obsidian`](https://github.com/AgriciDaniel/claude-obsidian) plugin. It previews each
change, and it keeps the index and the log of the vault. Without the plugin, `promote` stops after the check
and gives you the draft to save yourself.

It expects one writer at a time. For a vault that you share, agree who saves, pull before a save and push
after it.

### 5. Where the vault lives

| Option               | Good for                      | Know this                                              |
| -------------------- | ----------------------------- | ------------------------------------------------------ |
| Local git, no remote | The first weeks               | There is no copy outside your machine                  |
| A private git repo   | A backup, or a shared vault   | Everyone with a clone reads every page, at every level |
| A public git repo    | A reference vault you publish | Read each page again before the first push             |

A teammate who clones the vault runs one command, which turns on the check of commit messages:

```bash
pnpm --dir .tooling run install:dev
```

A level guides the assistant. **The repository is the real boundary.** Someone who must not read a vault must
not get a clone of it.

---

## Set it up

You need `git`, Node, `pnpm`, Python 3.9 or later, and the `claude-obsidian` plugin in Claude Code.

1. Install `setup-vault`, `ground` and `promote` side by side. `setup-vault` also needs `initial-project`,
   `setup-project-tooling` and `setup-secret-guard`. Start a new session.
2. Close Obsidian. Then create a vault, or finish one that you have:

   ```text
   /x442-setup-vault ~/vaults/reference
   ```

   It shows one list of files and waits for one yes. It adds the agent rules, a check of each commit message,
   the ignore rules and the secret rules. It makes one local commit, and it never pushes.

3. Put the vault in the map. `setup-vault` proposes the answers, but it never runs this command. Run it
   yourself in a terminal, once for each vault:

   ```bash
   python3 -I ~/.claude/skills/x442-ground/scripts/knowledge.py init
   ```

4. Add your blocked terms to `~/.agents/knowledge-blocked.txt`, one on each line. Do this before the first save.
5. Check the result. It prints `clean: 1 vault` for one vault:

   ```bash
   python3 -I ~/.claude/skills/x442-ground/scripts/knowledge.py verify --all
   ```

You can also write the map by hand. This one has a reference vault, a personal vault and one project:

```json
{
  "vaults": {
    "reference": { "path": "~/vaults/reference", "level": "public" },
    "personal": { "path": "~/vaults/personal", "level": "internal" },
    "acme": { "path": "~/src/acme/docs", "level": "internal" }
  },
  "places": [
    {
      "paths": ["~/vaults/reference"],
      "read": { "reference": "public" },
      "write": "reference"
    },
    {
      "paths": ["~/vaults/personal"],
      "read": { "reference": "public", "personal": "confidential" },
      "write": "personal"
    },
    {
      "paths": ["~/src/acme"],
      "read": { "reference": "public", "acme": "confidential" },
      "write": "acme"
    }
  ],
  "exclude": { "personal": ["private/**"] },
  "blocked_terms": "~/.agents/knowledge-blocked.txt"
}
```

The map stays in your home folder. Never commit it, because it names your private vaults.

## Change it later

| You want to                     | Do this                                                                       |
| ------------------------------- | ----------------------------------------------------------------------------- |
| Add a vault, or a folder        | Run `init` again. For a folder, give the name of the existing vault           |
| Rename a vault                  | Change its key in the map, and add the old name to its `aliases`              |
| Move a vault                    | Move the folder, then change its `path`                                       |
| Stop a folder from reading      | Delete its path from the map. Check that no parent folder is still in the map |
| Keep one page from most folders | Give the page a stricter `kb_level`                                           |
| Remove a vault                  | Delete it from `vaults`, `places` and `exclude`. The pages stay               |

Run `verify --all` after each change.

## When something is refused

| Message                                               | Cause and fix                                                                 |
| ----------------------------------------------------- | ----------------------------------------------------------------------------- |
| `this folder is not in the map, so it reads no vault` | Expected for a new folder. Run `init`, and give the name of an existing vault |
| `2 pages withheld by level`                           | The folder may read the vault, but not up to that level                       |
| `this folder may not write to a vault`                | The entry has no `write`                                                      |
| `line 12 names a blocked term`                        | Write the idea without the detail. If it needs the detail, do not save it     |
| `start a new session for this save`                   | This session opened a more private page. Save from a new session              |

---

## The sealed vault — planned, not available

Some content must never reach a cloud AI. A normal vault cannot promise that, because an assistant with file
access can open any page directly. **Until the sealed vault is released, keep such content out of every vault.**

`setup-vault` does not support a sealed vault, and a sealed vault never goes in the map.

---

## What this does not promise

- **The map is a guide, not a lock.** An assistant with file access can still open a page of a normal vault.
- **No script can judge if an idea is confidential.** A blocked term finds a name. Your yes is the real check.
- **A session memory tool can carry text between projects.** The map does not control it.

The reasons are in [ADR 0048](../adr/0048-a-vault-is-an-audience-and-links-point-to-the-wider-one.md).
