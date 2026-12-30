---
status: accepted
date: 2026-12-30
---

# The graph hooks run in one Python process

The graph hooks run on every tool call. Each call starts `python3` two to seven times from bash, and
those process starts are most of the cost. We decided on one Python process for the whole hook call,
behind the command string that is installed today. A second command string, started through `uv`,
serves a machine that has no bash. The rewrite uses only the standard library.

## Context

- The owner asked for a faster hook and for support of native Windows. The skill supports Windows
  through WSL only, because the hooks are bash and POSIX sh.
- A prototype ported the two `PreToolUse` kinds. It was compared with the bash cores on 734 inputs:
  search commands, reads, three tools, sibling repos, a stale sibling and a used hourly slot. The
  output was the same in all 734, on Python 3.15 and on Python 3.9.
- The times below are the median wall time for one hook call, in ms, from 15 interleaved rounds. The
  graph database was 200 MB and `graph.json` was 17 MB.

| Path                    | System | Today | One process, `hook.sh` string | One process, `uv` string | One process, `graph.json` skipped |
| ----------------------- | ------ | ----- | ----------------------------- | ------------------------ | --------------------------------- |
| `ls`, not a search      | macOS  | 99    | 34                            | 42                       | 34                                |
| read of a source file   | macOS  | 134   | 32                            | 39                       | 32                                |
| symbol grep with a deny | macOS  | 334   | 141                           | 147                      | 59                                |
| `ls`, not a search      | Linux  | 54    | 22                            | 48                       | 20                                |
| read of a source file   | Linux  | 56    | 16                            | 41                       | 17                                |
| symbol grep with a deny | Linux  | 268   | 151                           | 178                      | 47                                |

Linux was a Debian 12 container on the same machine. The first two rows never read `graph.json`, so
their last column differs from the third only by noise. `/usr/bin/time -p` over 20 calls on macOS
gave 84, 123 and 416 ms today, and 26, 26 and 138 ms for the prototype.

The shipped code was measured later in the same way on macOS, with the `graph.json` skip. It took 41,
47 and 71 ms, against 104, 143 and 328 ms for the bash cores in the same run.

### How each tool starts a hook

- **Claude Code** runs a handler once when more than one settings file defines the same handler. It
  uses Git Bash on Windows, or PowerShell when Git Bash is not installed
  (https://code.claude.com/docs/en/hooks).
- **Gemini CLI** removes duplicates by hook name and command string. It always uses PowerShell on
  Windows. Plain text with an exit code above 1 is a deny (`packages/core/src/hooks/types.ts` and
  `hookRunner.ts` in https://github.com/google-gemini/gemini-cli).
- **Copilot CLI** runs the `powershell` key on Windows. A `preToolUse` command that exits with any
  code other than 0 denies the tool call
  (https://docs.github.com/en/copilot/reference/hooks-configuration).

So a bare `uv run ...` is not safe. Where `uv` is missing, sh exits 127, and Copilot then denies every
tool call.

## Decision

- **One process.** `hook.py` reads the payload, decides and writes the answer in one process.
  `extract.py` and `emit.py` stay as they are, and `hook.py` imports them. The code runs on
  Python 3.9, which is the version that macOS developer tools ship as `/usr/bin/python3`.
- **The installed command string does not change** on macOS, on Linux and in Git Bash. `hook.sh`
  starts `python3 -I hook.py` for the two `PreToolUse` kinds. It hides an error and exits 0, so a
  missing `python3` cannot deny a tool call. No settings file changes, so a home install and a repo
  install still count as one handler.
- **One `uv` string serves a machine without bash.** The installer does not write it yet, because it
  has not run on Windows. It holds a short Python loader that finds
  `.graph-hooks/` from `CLAUDE_PROJECT_DIR`, then the git root, then the home folder. It has no `$`,
  backtick or inner double quote, and it ends in `; exit 0`. The same string ran in dash, bash and
  PowerShell 7.7. It exited 0 with `uv` missing, with the hook file missing and after a crash.
- **`|| true` is not the guard in that string.** PowerShell 5.1 does not accept `||`.
- **The Windows statement stays "WSL only" until the hooks run on a real Windows machine.** The test
  above used PowerShell on Linux. PowerShell 5.1 and Git Bash on Windows are not tested.

## Considered options

- **The `uv` string on every system.** Rejected. It is slower than the shim, by 6 to 8 ms on macOS and
  about 25 ms on Linux. It also needs `uv` on `PATH`. An app that macOS starts from the Dock may
  not have the Homebrew folder there. The guard then turns the hook off with no message.
- **A Rust binary.** Rejected. A binary could save at most about 30 ms on the two common
  paths. It needs a build for each platform on every release, and
  `code-review-graph` and `graphify` keep Python installed in any case.
- **Keep bash and start fewer processes.** Rejected. It keeps the WSL limit, and bash has no JSON or
  SQLite reader, so at least one Python start stays.

## Consequences

- `steer.py` writes no `__pycache__`, because the hook folder is committed in the user's repo. That
  costs about 5 ms for each call.
- `session-context.sh`, `embed-health.sh`, `embed-provider.sh` and `graph-refresh.sh` are bash and
  were not ported. A machine without bash gets the grep and read steers first. The session banner and
  the end-of-turn refresh need their own port.
- `embed-provider.sh` loads `embed.env` as shell code. A port must parse the file, and a value that
  uses shell syntax will then read differently.
- `uv` starts the Python of the repo's own `.venv` when there is one. That version then runs the hook.
  The comparison passed on 3.9. A version below 3.9 is not supported.
- **`graph.json` is read only when the code graph has no answer.** This is a separate change, accepted
  on the same day. It removes about 80 to 105 ms from a denied grep. The answer loses up to five
  `[graphify]` lines.
- The implementation is its own change, with a new `payload.version` and refreshed fixtures. It
  removes `grep-steer.sh` and `read-nudge.sh`. The shipped code gave the same output as those two on
  the 734 inputs before they were removed, and `test_hook.py` now holds the behavior.
