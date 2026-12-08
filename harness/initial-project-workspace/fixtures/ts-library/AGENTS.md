# AGENTS.md

Single source of truth for AI assistants working in `@acme/toolkit-example`.

This is a published TypeScript library: the public surface is whatever `src/index.ts`
re-exports. Keep that barrel accurate — anything not exported there is private.

## Build and test

- `yarn build` — `tsc -b tsconfig.build.json`; emits `dist/` with `.d.ts` declarations.
- `yarn test:cov` — Jest with coverage. This library enforces full branch coverage.
- `yarn release` — `release-it`, conventional commits.

<!-- governance:begin initial-project 1 -->

## Working rules

### Coding — Karpathy guidelines

Bias toward caution over speed. For trivial tasks, use judgment.

1. **Think before coding.** State your assumptions. If several readings exist, present them. If something is unclear, stop and ask.
2. **Simplicity first.** Write the minimum code that solves the problem. Add no feature, abstraction, or flexibility that nobody asked for.
3. **Surgical changes.** Touch only what the request needs. Match the existing style. Remove only the orphans that your own change created.
4. **Goal-driven execution.** Turn the task into a check that can fail. Make a short plan with one verify step for each item. Loop until the check passes.

Full text and the success criteria: `.agents/governance/karpathy-guidelines.md`.

### Writing — 80% ASD-STE100

1. Use at most 25 words in a sentence, and at most 20 in an ordered-list step.
2. Write one idea in each sentence.
3. Use one term for one concept. Do not swap in a synonym.
4. Use the active voice and simple tenses.
5. Use plain words. Do not use phrasal verbs or idioms.
6. Keep articles, connectors, and needed qualifiers.
7. Leave code, identifiers, and quoted errors as they are.

Full text: `.agents/governance/writing-rules.md`.

### Principles — read on demand

Each file sits under `.agents/governance/principles/`.

| Principle                          | Read when                                          | File                                  |
| ---------------------------------- | -------------------------------------------------- | ------------------------------------- |
| `laziness-protocol`                | You refactor, size a diff, or want to add a layer. | `laziness-protocol.md`                |
| `subtract-before-you-add`          | You plan an addition, a refactor, or a rewrite.    | `subtract-before-you-add.md`          |
| `test-behavior-not-implementation` | You write, change, or keep a test.                 | `test-behavior-not-implementation.md` |
| `prove-it-works`                   | You are about to say that a task is done.          | `prove-it-works.md`                   |

Name a principle only if you read its file in this session, and say which decision it changed.

<!-- governance:end -->

## Commit conventions

Follow the commit guidelines (`commit-guidelines`): Conventional Commits
`type(scope): subject`, lowercase imperative subject, no trailing period. The enforced
ruleset is `commitlint.config.mjs`.
