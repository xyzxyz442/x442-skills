---
status: accepted
date: 2026-12-15
---

# A suite-audit finding is known by its fingerprint

`audit-skills` compares two snapshots of the installed skill set. The diff must report only
findings that are new. So a finding needs an identity that stays the same across two scans of an
unchanged skill, and across an edit above the finding.

The hand-made step-1 snapshot recorded `rule|file|severity`. That identity cannot tell three
findings of one rule in one file apart. A line number moves on every edit above a finding. The
upstream watch, `retro` and a later "audit due" reminder will read the same records, so the shape
must be fixed once.

## Decision

**A finding's identity is `rule|file|key`.** The rule is the SkillSpector rule ID. The file is the
path inside the scanned folder. The key is the first of these that exists:

1. SkillSpector's own `match_fingerprint`.
2. The first 12 hex characters of SHA-256 over `code_snippet`, with whitespace collapsed.
3. `line:N`, the start line.

Identities are counted, not deduplicated. A test on 2026-12-15 inserted four lines above every
finding of one skill. All 51 `match_fingerprint` values stayed equal. Of the 2,092 step-1
findings, 2,058 carry a fingerprint.

**A folder hash is SHA-256 over the folder's files in sorted relative-path order.** Each file adds
its path and its bytes. A symlink adds its path and its target text and is not followed. `.git`
and `.DS_Store` are skipped. `__pycache__` is hashed, because Python runs the compiled files in
it. The audit itself writes no bytecode, so its own runs do not change a hash. The install hash is SHA-256 over the sorted
`skill|folder hash` lines and `plugin|version|commit|enabled` lines.

**Snapshots live under `~/.agents/audit/`, outside every repo.** A snapshot is a folder that holds
a `snapshot.json`. `accepted.json` at the root holds accepted findings, and nothing removes an
entry. `gate/` keeps each scanned source.

## Consequences

- An edit above a finding does not make it new. An edit to the matched text does.
- A scan report is reused only when four things hold. The folder hash is equal, and the
  SkillSpector version is equal. The scan finished, and it ran at most 30 days ago. A reused report
  keeps the time of its first scan, so a chain of reuses cannot keep a report past the limit. New
  OSV.dev advisories can flag an unchanged folder, which is why reuse has an age limit.
- A skill's frontmatter `name` is untrusted. A report file name keeps only safe characters.
  It ends in a short hash of the full name, so it cannot leave its folder or collide.
- The hash does not follow a symlink, so a changed link target does not change the hash. No x442
  skill holds a symlink. The gate lists every link that leaves the source.
- A local write into a skill's `.git` folder (a hook or `config`) is not seen. The folder is
  skipped because it changes on every fetch.
- An import of the step-1 folder has no folder hashes, plugins or MCP servers. A diff reports them
  as unknown, never as changed.
- No `repair-*` sibling and no payload stamp are owed. The skill writes only its own audit folder,
  and it copies nothing into a repo.
