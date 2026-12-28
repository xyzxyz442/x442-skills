# sdlc

Phase skills for an AI-assisted lifecycle that a person supervises at the judgment gates. Each skill
owns one phase of the work, such as build, debug, review or retro. Most of them read or write the
handoff board. `ground` and `promote` work with the knowledge vaults of the person.
For the setup and coordination layer that these skills sit on, see
[engineering](../engineering/README.md).

## Skills in this category

| Skill            | Status         | Purpose                                                                                                                                                                               |
| ---------------- | -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `debug`          | `beta`         | Find a bug's cause and prove the fix. A loop that goes red comes before any theory, every ruled-out theory goes on the board, and a regression test closes it.                        |
| `review-handoff` | `beta`         | Review a handoff's change cold, with the handoff as the spec. The spec and standards axes stay apart, a defect needs a proving run, and the verdict becomes a handoff release.        |
| `retro`          | `beta`         | Learn from finished work. Read the board and git since the last retro, group repeated mistakes into classes, and propose the highest fix for each. A check comes before a rule.       |
| `swarm-handoff`  | `experimental` | Build the ready slices of a bundle in parallel. The person approves the call count, one worker builds each slice in its own worktree, and every slice goes back for review.           |
| `ground`         | `beta`         | Read what the owner already knows before a decision. Finds pages in every vault that the folder may read, cites each one, and names a difference between a preference and a decision. |
| `promote`        | `beta`         | Keep one lesson of finished work. Drafts at most one page, checks it for blocked terms, private links and credentials, and saves it after one yes.                                    |
| `run-afk`        | `experimental` | Build approved handoffs while the owner is away. One yes at a terminal starts a runner, one fresh session builds each handoff, and a report on the board waits for the owner.         |
| `run-rsi`        | `experimental` | An alias that the owner types for a `run-afk` run with `--retro` and no handoffs. It scores the last fixes, picks new ones and builds them.                                           |

Full per-skill detail (prerequisites, verification harness, status meanings) lives in the
[skills catalog](../README.md).

## Authoring conventions

See [../README.md](../README.md) for the catalog's authoring section and [../../AGENTS.md](../../AGENTS.md)
for the full skill-authoring rules (frontmatter, naming, house rules). Folders stay
unprefixed; the `x442-` prefix lives in each skill's frontmatter `name`.
