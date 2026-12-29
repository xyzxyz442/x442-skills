# Plan — test the secret guard with generated commands that a real shell judges

Handoff: `secret-guard-shell-oracle-test-handoff`. Scope: the secret guard payload, its tests and
one harness case. `scripts/ci.sh` does not change.

## Goal

A generated test finds each read that the guard lets run raw. Bash judges each command. The two
quoted heredoc shapes that the guard lets run at the base commit now ask.

## Steps

1. Write `test-guard-shell-oracle.py`. It builds commands from reads, wrappers, prefixes and
   suffixes. It runs each command in bash in a temporary folder. It skips a command that does not
   print the synthetic value. Verify: run it against the base guard. It exits non-zero and lists
   the quoted heredoc shapes.
2. Run it against the guard from the parent of `da8aedd`. Verify: it exits non-zero and lists a
   read inside a double-quoted substitution.
3. Add the two shapes as named cases in `test-secret-file-guard.py`. Verify: both fail on the base
   guard.
4. Fix `secret-file-guard.py` so that both shapes ask. Bump `payload.version`. Verify: the new
   cases pass, and every existing case of `test-secret-file-guard.py` still passes.
5. Run the oracle test on the fixed guard. Verify: exit 0, more than 1000 commands judged.
6. Add one case to `harness/setup-secret-guard-workspace`: `grade.py` and `evals/evals.json`.
   Verify: the case is graded and not skipped, and it fails when the guard fix is reverted.
7. Run `scripts/ci.sh all`. Verify: every job passes.

## Out of scope

A shape that ADR 0026 puts out of scope is named in a short list in the test, with the reason. It
is not fixed. No rewrite of the shell masks.
