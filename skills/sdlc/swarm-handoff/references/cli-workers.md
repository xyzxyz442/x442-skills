# Cli workers

A cli worker is a separate agent process that `delegate-run` starts. It is harder to use for a whole
handoff than a native worker. Check it before you put it in the approval table.

## Is this agent eligible?

Print what the cascade gives the agent:

```bash
python3 -I .agents/bin/resolve-backends.py --scope "$PWD" | jq '.agents[] | select(.name=="AGENT") | {adapter, party, kinds, allow_tools, max_turns, timeout, context}'
```

The agent is eligible when all of these hold:

| Field         | Must be                                                                                   |
| ------------- | ----------------------------------------------------------------------------------------- |
| `adapter`     | `claude`. Only this adapter makes a worktree and also lets the worker run shell commands. |
| `kinds`       | has `feature` or `*`                                                                      |
| `allow_tools` | has `Read,Grep,Glob,Edit,Write`, the git commands below, and the command of each box      |
| `timeout`     | at least 180 seconds for each estimated call                                              |
| `max_turns`   | enough for the whole plan. The default is 25, which is too low for most plans.            |

The `copilot` adapter denies the shell, so its worker cannot commit or prove a box. The `codex` and
`gemini` adapters ignore `--worktree`, so their worker would write in your checkout.

The git commands are `Bash(git switch *),Bash(git add *),Bash(git commit *),Bash(git status *)`,
`Bash(git diff *),Bash(git log *)` and `Bash(git rev-list *)`. Add `Agent,Skill` for the
subagent-driven flow.

**The roster decides the tools and the turns.** `delegate-run` gives the worker the `allow_tools` and
the `max_turns` of the roster entry, and not the `--allow` and `--turns` of the call. So the person
approves the roster's list. When the list or a cap is too small, say so and propose a native worker.
The person can also change the entry with `x442-register-delegate-agents`. Do not edit it yourself.

## Dispatch

1. Write the task file `.agents/delegate/dispatch/ID.swarm.md`. Put the
   [worker prompt](worker-prompt.md) first and the full text of the brief below it. `delegate-run`
   checks only the text of the task file, so a path to the brief would skip the check.
2. Record the consent that the person gave in step 2 of the skill. One yes covers every worker in
   the table, so do not ask again. Pass the roster's list as `TOOLS`:

   ```bash
   .agents/bin/delegate-run --approve swarm-ID --class feature --agent AGENT --allow 'TOOLS'
   ```

3. Check the plan, because the task file only names it. The consent gate refuses
   this command without `--approved`:

   ```bash
   .agents/bin/delegate-run --check --approved swarm-ID --agent AGENT --task PLAN
   ```

4. Dispatch in a background shell. `SECONDS_CAP` is 180 for each estimated call. Never pass more
   than the `timeout` that the cascade printed, because `delegate-run` does not lower it for you:

   ```bash
   .agents/bin/delegate-run --task .agents/delegate/dispatch/ID.swarm.md --approved swarm-ID \
     --agent AGENT --allow 'TOOLS' --kind feature --worktree --timeout SECONDS_CAP
   ```

Always name `--agent`. Without it, a failover can move the work to an agent that nobody approved.

## Read the return

`delegate-run` prints one line of JSON. It says only if the process ended well. The result is the
filled brief in the worktree, as for a native worker.

| Status                          | Do this                                                            |
| ------------------------------- | ------------------------------------------------------------------ |
| `ok`                            | Go to step 4 of the skill.                                         |
| `timeout`, `error`, `malformed` | Look for the brief first. Without a usable one, use the retry.     |
| `question`                      | A missing return. Do not answer it. The retry starts fresh.        |
| `misrouted`                     | A refusal. It started no worker. Release the handoff as a GAP.     |
| `blocked` with a secret reason  | Stop. Tell the person which rule matched. Never read the raw file. |
