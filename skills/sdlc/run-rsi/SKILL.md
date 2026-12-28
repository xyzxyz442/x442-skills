---
name: x442-run-rsi
description: Alias of x442-run-afk for a run that is a retro and its fixes. The owner types it.
disable-model-invocation: true
---

# x442-run-rsi

RSI is recursive self-improvement. The run scores the last fixes, picks new ones and builds them.

1. Load [`x442-run-afk`](../run-afk/SKILL.md) and follow its rules. Each of them applies here.
2. Prepare a run with `--retro` and no handoff id.
3. Print its `run --retro` command. The owner types it.

This skill has [`disable-model-invocation`](https://code.claude.com/docs/en/skills#control-who-invokes-a-skill),
so only a person can start it.
