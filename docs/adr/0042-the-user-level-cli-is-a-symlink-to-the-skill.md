---
status: accepted
date: 2026-12-22
---

# The user-level CLI is a symlink to the skill

The installer wrote the user-level CLI (`${XDG_DATA_HOME:-$HOME/.local/share}/handoff/handoff`) as
a copy of the payload, with a copied `.payload-version` stamp beside it. A copy goes stale without
a word. On one machine it stayed at payload 84 while every board moved to 117.

The owner then replaced the copy with a symlink by hand. That exposed a second defect. The
installer wrote the file with `cp`, and `cp` follows a symlink at its destination. A later
`--no-vendor-cli` install would write through the link into the file it points at. That file can
be another checkout's payload, or the file of another suite that uses the same path.

## Decision

- Under `--no-vendor-cli`, the installer links the user-level CLI to `$SKILL_DIR/scripts/payload/handoff`
  and the stamp to `$SKILL_DIR/scripts/payload.version`, with `ln -sfn`. It replaces a link
  itself, an old copy, or nothing. It never writes through a link.
- `$SKILL_DIR` keeps the path the installer was called by. A run through the installed skill
  (`~/.agents/skills/...`) links to that stable path.
- The downgrade guard stays. It reads the stamp through the link, so a newer user-level CLI is
  still left alone.
- A vendoring install still writes nothing outside the repo and its board.

## Considered options

- **Keep the copy and refresh it on each install.** Rejected. It goes stale between installs,
  and nothing reports it, because no board stamp names the user-level build.
- **Skip the install when the destination is a symlink.** Rejected. It protects the target but
  leaves an old link in place, so the rung can still point at a removed checkout.

## Consequences

- The user-level CLI always matches the skill it links to. A pull of the skill updates it.
- A run from a temporary checkout, such as a worktree, links into that checkout. The link
  dangles once the checkout is removed. The resolver then skips the rung as not found, and
  `./handoff --which` says so. Re-run the installer from the installed skill to fix it.
- On a system where `ln -s` makes a copy, such as some Windows shells, the result is a copy, as
  before.
