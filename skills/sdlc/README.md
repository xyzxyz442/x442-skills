# sdlc

Phase skills for an AI-assisted lifecycle that a person supervises at the judgment gates. Each skill
owns one phase of the work, such as debug, review or retro, and reads or writes the handoff board.
For the setup and coordination layer that these skills sit on, see
[engineering](../engineering/README.md).

## Skills in this category

| Skill            | Status | Purpose                                                                                                                                                                        |
| ---------------- | ------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `debug`          | `beta` | Find a bug's cause and prove the fix. A loop that goes red comes before any theory, every ruled-out theory goes on the board, and a regression test closes it.                 |
| `review-handoff` | `beta` | Review a handoff's change cold, with the handoff as the spec. The spec and standards axes stay apart, a defect needs a proving run, and the verdict becomes a handoff release. |

Full per-skill detail (prerequisites, verification harness, status meanings) lives in the
[skills catalog](../README.md).

## Authoring conventions

See [../README.md](../README.md) for the catalog's authoring section and [../../AGENTS.md](../../AGENTS.md)
for the full skill-authoring rules (frontmatter, naming, house rules). Folders stay
unprefixed; the `x442-` prefix lives in each skill's frontmatter `name`.
