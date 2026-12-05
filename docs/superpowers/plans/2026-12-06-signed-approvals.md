# Signed Approvals Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `handoff approve` and `handoff verify-approval` to the setup-handoff payload, and show the result in `list` and the session banner, as ADR 0031 decides.

**Architecture:** `approve` writes a signed `## Approval` section into the doc under the caller's lease and commits it like `checkpoint`. `verify-approval` rebuilds the signed message from that section, runs `ssh-keygen -Y verify` against the board's `signers` file, re-hashes the approved sections, then decodes the SSHSIG blob in `python3` to require a hardware key with the user-presence bit. Everything lives in the existing `handoff` CLI and `hooks.sh`. There are no new payload files.

**Tech Stack:** bash (3.2 and 5.x), awk, OpenSSH `ssh-keygen -Y sign|verify` (8.2 or later), `python3` (optional), `shasum -a 256`.

**Spec:** `docs/adr/0031-an-approval-is-signed-by-a-hardware-key-and-gates-nothing.md`. Glossary: `CONTEXT.md` (**Approval**, **Signer**).

## Global Constraints

- Paths: CLI `skills/engineering/setup-handoff/scripts/payload/handoff`, hooks `.../payload/hooks.sh`, version stamp `skills/engineering/setup-handoff/scripts/payload.version` (now `84`).
- `payload.version` goes from `84` to `85` in the **first** commit that touches the payload. Pre-commit refuses a payload edit without it. Run `scripts/sync-fixture-boards.sh` in that commit too, so `--check` stays green.
- No schema change: `SCHEMA_VERSION=4` stays. No new frontmatter field.
- Namespace: `handoff-approval`. Signer file: `$DIR/signers` (board root, `allowed_signers` format, principal = tracker handle).
- Approved sections, in this order: `Context`, `Where`, `Verify`, `Decisions`.
- Hardware key types: `sk-ssh-ed25519@openssh.com`, `sk-ecdsa-sha2-nistp256@openssh.com`. Presence bit: `0x01` in the signature's flags byte.
- The signer's handle is `${HANDOFF_HANDLE:-$HC_HANDLE}`. Validate it with `validate_reviewer` (ADR 0016: refused, never folded).
- The signing key comes from git: `gpg.format` must be `ssh`, and `user.signingkey` is a key path or a `key::<public key>` literal.
- `python3` stays optional. If it is missing, verification reports unverified with a cause and never crashes.
- Bash 3.2-safe: no associative arrays, no `${x,,}`, no `mapfile`.
- Deletion: only `rm -f` of a `mktemp` file the function created (ADR 0028).
- Glossary words: **approval**, **signer**. Never write "approver" in output, docs or tests.
- New selftest cases go in a new `payload/approval.selftest.sh`, sourced from `handoff.selftest.sh` beside `release.selftest.sh`. The main suite is at Prettier's memory limit.
- Close is not gated: no `release` path may read the approval.

## Review Focus

1. **A note with a newline, colon or secret.** Expect: newlines fold to spaces, a colon is kept, a secret is refused by `scan_secrets`, and the doc is unchanged. Test: Task 1, "note handling".
2. **Approving twice.** Expect: one `## Approval` section, the second replaces the first, and Activity has two lines. Test: Task 1, "re-approve replaces".
3. **An approval section copied into another doc with the same ask.** Expect: verification fails with "approval is for <other-id>". Test: Task 2, "copied approval".
4. **An approved doc that is archived after a `done` release.** Expect: `verify-approval` still finds it, because `doc_of` searches the archive. Test: Task 2, "archived doc".
5. **`python3` or a recent `ssh-keygen` is missing on the reading machine.** Expect: "unverified" with a named cause, exit 1, no stack trace. This is not covered by a test, because stripping `python3` from `PATH` without breaking the harness is fragile. The Task 2 reviewer checks the `command -v` guards by reading the code.

---

### Task 1: `handoff approve`

**Files:**

- Modify: `skills/engineering/setup-handoff/scripts/payload/handoff`: new `cmd_approve`, new helpers, dispatch entry `approve)`, and the usage string in the final `*)` branch.
- Modify: `skills/engineering/setup-handoff/scripts/payload.version`: `84` → `85`.
- Create: `skills/engineering/setup-handoff/scripts/payload/approval.selftest.sh`.
- Modify: `skills/engineering/setup-handoff/scripts/payload/handoff.selftest.sh`: source `approval.selftest.sh` after `release.selftest.sh`. Copy nothing new into `$SRC`.
- Modify: the fixture boards, through `scripts/sync-fixture-boards.sh`.

**Interfaces:**

- Produces:
  - `approval_sections_hash <doc-path>` → prints a 64-char hex SHA-256 of, for each approved section in order, `"## <name>\n" + doc_section output + "\n"`.
  - `approval_message <id> <decision> <signer> <time> <hash> <note>` → prints the six signed lines (format below), each ending in `\n`.
  - `approval_signing_key` → prints a path that `ssh-keygen -Y sign -f` accepts, or returns 1 with no output. A `key::` value is written to a `mktemp` `.pub` file.
  - `cmd_approve <id> --decision approve|approve-with-changes|reject [--note TEXT]`.
- Section format, exact (Task 2 parses it):

  ````text
  ## Approval

  id: <id>
  decision: <decision>
  signer: <handle>
  time: <YYYY-MM-DDTHH:MM:SSZ, UTC>
  sections: sha256:<hex>
  note: <one line, may be empty>

  ```text
  -----BEGIN SSH SIGNATURE-----
  ...
  -----END SSH SIGNATURE-----
  ```
  ````

  The signed message is the six `key: value` lines exactly, with `sections: sha256:<hex>`. The section goes directly above `## Activity` and replaces any earlier `## Approval`.

- [ ] **Step 1: Write the failing tests in `approval.selftest.sh`.** Make a key with `ssh-keygen -t ed25519 -N '' -C alice -f "$AK"`. Write `alice namespaces="handoff-approval" <pubkey>` to `$BOARD/signers`. In the test repo, set `git config gpg.format ssh` and `git config user.signingkey "$AK"`. Export `HANDOFF_HANDLE=alice`. Then cover these cases:
  - "approve writes one signed section": `new ap-case`, `claim`, `approve ap-case --decision approve --note "ship it"`. Exit 0. The doc has exactly one `^## Approval$`, has `decision: approve` and `signer: alice`, and has `-----BEGIN SSH SIGNATURE-----`. `## Approval` comes before `## Activity`. Activity contains `approval (approve) signed by alice`.
  - "approve needs the lease": an unclaimed doc → non-zero, output contains `claim it first`, and the doc is byte-identical (`cmp`).
  - "approve with no signing key": `git config --unset user.signingkey` → non-zero, output contains `no signing key`, and the doc is unchanged.
  - "approve with a key not enrolled": a second key `bk` in git config with `HANDOFF_HANDLE=alice` → non-zero, output contains `not enrolled for 'alice'`, and the doc is unchanged.
  - "approve with no signers file": `signers` moved aside → non-zero, output contains `no signers file`, and the doc is unchanged.
  - "a bad decision is refused": `--decision yes` → non-zero, output contains `approve|approve-with-changes|reject`.
  - "note handling": `--note $'line one\nline: two'` → the doc has `note: line one line: two`. A note holding a fake AWS key `AKIAIOSFODNN7EXAMPLE` → non-zero, and the doc is unchanged.
  - "re-approve replaces": approve, then approve again with `--decision reject` → one `^## Approval$`, `decision: reject`, and two approval lines in Activity.
  - "close is not gated": `release ap-case --status done --verified-by "x"` succeeds on an approved doc.
- [ ] **Step 2: Run and see them fail.** Run `bash skills/engineering/setup-handoff/scripts/payload/handoff.selftest.sh 2>&1 | tail -25`. Expected: the new cases FAIL with `usage: handoff`, because `approve` is not a command yet.
- [ ] **Step 3: Implement.** `cmd_approve` follows `cmd_checkpoint`'s shape: `resolve_id`, `doc_of`, `require_writable`, refuse standalone and orchestrator docs, `lease_is_mine` or die `... claim it first: handoff claim <id>`. Then, in this order, with the doc untouched until the last write:
  1. Validate the decision and the handle.
  2. Require `$DIR/signers`.
  3. Require `approval_signing_key`, else die `no signing key — set git gpg.format=ssh and user.signingkey`.
  4. Fold the note to one line and run `scan_secrets` on it.
  5. Compute the hash and the message.
  6. Print `About to sign: <decision> on <id>, sections sha256:<hex>` to stderr, then `ssh-keygen -Y sign -n handoff-approval -f <key>` on the message file.
  7. Self-check with `ssh-keygen -Y verify -f "$DIR/signers" -I <handle> -n handoff-approval -s <sig> < <msg>`. On failure, die `your signing key is not enrolled for '<handle>' in signers`.
  8. Splice the section with awk, reading the body through `getline` from a file, as `cmd_checkpoint` does.
  9. `set_field updated`, `log_activity "approval (<decision>) signed by <handle>"`, `release_commit_push "chore(other): approve <id> (<decision>)" "$f"`.

  Add `approve` to the dispatch and the usage string. Bump `payload.version` to `85`, then run `scripts/sync-fixture-boards.sh`.

- [ ] **Step 4: Run and see them pass.** Run the suite under both shells: `bash .../handoff.selftest.sh` and `/bin/bash .../handoff.selftest.sh`. Expected: `--- N passed, 0 failed ---` in both. Also run `scripts/sync-fixture-boards.sh --check` and `scripts/verify-payload-version.sh`. Both must pass.
- [ ] **Step 5: Commit.** Run `git add` on the payload, `payload.version` and the fixture boards, then commit with the message `feat(feature): add handoff approve to sign an approval`.

### Task 2: `handoff verify-approval`

**Files:**

- Modify: `.../payload/handoff`: new `cmd_verify_approval`, `approval_presence`, a dispatch entry `verify-approval)`, and the usage string.
- Modify: `.../payload/approval.selftest.sh`.

**Interfaces:**

- Consumes: `approval_sections_hash`, `approval_message`, and the section format from Task 1.
- Produces: `cmd_verify_approval <id>`. On stdout it prints exactly one line, `<id>: approval verified — <decision> by <signer>` (exit 0) or `<id>: approval unverified — <cause>` (exit 1). Usage errors go through `die`. It also produces `approval_presence <sig-file>`, which prints `plain`, `sk 0` or `sk 1` (the presence bit), or returns 1 if it cannot parse the blob.
- Checks, in order. The first failure wins, and its cause text is exact:
  1. `no approval section`
  2. `approval is for <other-id>, not <id>`
  3. `no signers file at <path>`
  4. `signature does not verify for signer '<h>' in signers`
  5. `changed since approval`
  6. `python3 not found — cannot read the presence flag`
  7. `not a hardware key`
  8. `no user presence`

  This order lets an ed25519 test key reach and test checks 1–5. A clean ed25519 approval stops at check 7.

- `approval_presence` algorithm: strip the armor and base64-decode. Read `byte[6] "SSHSIG"`, `uint32 version`, `string publickey`, `string namespace`, `string reserved`, `string hash_alg`, `string signature`. The first `string` inside `publickey` is the key type. If the type is not one of the two hardware types, print `plain`. Otherwise, parse `signature` as `string type, string sig, byte flags, uint32 counter`, and print `sk <flags & 1>`. Sources: `PROTOCOL.sshsig`, `PROTOCOL.u2f`.

- [ ] **Step 1: Write the failing tests.** Use the Task 1 setup.
  - "a clean ed25519 approval is unverified as plain": exit 1, and the output ends `not a hardware key`.
  - "a changed ask fails": after approval, append a line under `## Verify` with the existing `insert_into_verify` → `changed since approval`.
  - "an edit outside the ask does not void it": `checkpoint ap-case "new state"`, then verify → still `not a hardware key`, not `changed since approval`.
  - "an unlisted key fails and names the signer": rewrite the section's `signer:` line to `mallory` → `signature does not verify for signer 'mallory'`.
  - "copied approval": copy the `## Approval` section into a second doc with identical sections → `approval is for ap-case-handoff, not <second-id>`.
  - "no section": a fresh doc → `no approval section`.
  - "archived doc": approve, `release --status done`, then verify → the result is still produced (`not a hardware key`), not `no such handoff`.
- [ ] **Step 2: Run and see them fail.** Run the suite. Expected: the new cases FAIL with `usage: handoff`.
- [ ] **Step 3: Implement** `cmd_verify_approval` and `approval_presence`. Rebuild the message from the section's six lines with `approval_message`, so the bytes match what was signed. Embed the Python as a heredoc that only reads the file passed as `argv[1]`.
- [ ] **Step 4: Run and see them pass** under bash 5 and `/bin/bash`, plus `sync-fixture-boards.sh --check` and `verify-payload-version.sh`. This is the same payload version: Task 1 already bumped it on this branch.
- [ ] **Step 5: Commit** with the message `feat(feature): add handoff verify-approval with a presence check`.

### Task 3: Show approvals in `list` and the session banner

**Files:**

- Modify: `.../payload/handoff`, in `cmd_list`: the marker block next to `⇤ review` (about line 3344).
- Modify: `.../payload/hooks.sh`: the banner block next to `AWAITING REVIEW` (about line 670).
- Modify: `.../payload/approval.selftest.sh`.

**Interfaces:**

- Consumes: `cmd_verify_approval`'s one-line output and exit code. `list` calls it in a subshell, `( cmd_verify_approval <id> )`, so a `die` cannot end the listing. `hooks.sh` calls the CLI path that `handoff_cli_resolve "$DIR"` prints, and only when `CLI_OK=1`.
- Produces: the list marker `  approval: <decision> by <signer> (verified)` or `(unverified)`, and the banner tag `[APPROVAL: <decision> by <signer> (verified)]` or `(unverified)`. Both appear only for docs that have a `## Approval` section. When the CLI does not resolve, the banner says `(unverified)`.

- [ ] **Step 1: Write the failing tests.**
  - The approved `ap-case` row in `hb "$R" list | grep '^ap-case-handoff '` contains `approval: approve by alice (unverified)`.
  - A doc with no approval has no `approval:` in its row.
  - The banner: run `hooks.sh --kind sessionstart --tool claude` the way the existing banner tests do, and check that the output contains `APPROVAL: approve by alice (unverified)`.
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.** Gate both callers on `grep -q '^## Approval$'` first, so a board with no approvals runs no extra process. Read the decision and signer from the section lines.
- [ ] **Step 4: Run and see them pass** under both shells.
- [ ] **Step 5: Commit** with the message `feat(feature): show approval status in list and the session banner`.

### Task 4: Hardware-key fixtures and presence tests

This task needs the owner. A FIDO2 signature cannot be made without an authenticator, and the CLI must not have a test bypass for the presence check.

**Files:**

- Create: `harness/lib/approval-fixtures/make-fixtures.sh`
- Create: `harness/lib/approval-fixtures/signers`, `touch.md`, `notouch.md` (generated once, then committed)
- Modify: `.../payload/handoff.selftest.sh`: copy `harness/lib/approval-fixtures/` into `$SRC`, the same way it copies `fake-tracker.sh`.
- Modify: `.../payload/approval.selftest.sh`

**Interfaces:**

- Consumes: `cmd_approve` and `cmd_verify_approval`.
- Produces: two signed docs, with the ids `fixture-touch-handoff` and `fixture-notouch-handoff`, and a `signers` file for the principals `fixture-touch` and `fixture-notouch`.

- [ ] **Step 1: Write the generator.** The owner runs `make-fixtures.sh` once. It does these steps:
  1. Make two non-resident throwaway keys in a `mktemp -d` directory: `ssh-keygen -t ed25519-sk -N ''`, and the same with `-O no-touch-required`.
  2. Build a temporary board.
  3. For each key: create the doc, claim it, set the git signing config and `HANDOFF_HANDLE`, then run `approve --decision approve --note fixture`.
  4. Copy the two docs and the `signers` file into the fixture directory.

  It leaves the temporary directory for the OS, because `harness/` is outside the ADR 0028 exception.

- [ ] **Step 2: The owner runs it** with a FIDO2 key plugged in. The touch key asks for one touch.
- [ ] **Step 3: Write the tests.** Copy each fixture doc and the `signers` file onto a test board, then check:
  - `verify-approval fixture-touch` exits 0, with `approval verified — approve by fixture-touch`.
  - `verify-approval fixture-notouch` exits 1, with `no user presence`.
  - After one edit under `## Decisions` in the touch doc → `changed since approval`.
- [ ] **Step 4: Falsify.** Flip the presence test: temporarily change `approval_presence` to print `sk 1` for every key. Run the suite and confirm that the `no user presence` case FAILS. Revert the change, run the suite again, and confirm that it passes. Do not commit the flipped code.
- [ ] **Step 5: Commit** with the message `test(test): add hardware-key approval fixtures and presence cases`.

### Task 5: Verifier check for the signers file, and docs

**Files:**

- Modify: `skills/engineering/setup-handoff/scripts/verify-setup-handoff.sh`: a board-level check near `board.config.present` (about line 197).
- Modify: `skills/engineering/setup-handoff/scripts/setup-handoff.selftest.sh`: one case for each verifier outcome.
- Modify: `skills/engineering/run-handoff/SKILL.md`: a new `## Approval` section after `## 5. Release with an honest status`.
- Modify: `skills/engineering/repair-handoff/SKILL.md`: one line under its verifier-warnings guidance for `board.signers.*`.
- Modify: `.../payload/README.md`: add `approve` and `verify-approval` to the command list.

**Interfaces:**

- Produces these verifier ids:
  - `board.signers.absent` (ok, informational): `no signers file — approvals on this board are all unverified`.
  - `board.signers.keytype` (warn): `signers line N uses <type>, not a hardware key — its approvals can never verify`.
  - `board.signers.namespace` (warn): `signers line N lacks namespaces="handoff-approval"`.

- [ ] **Step 1: Write the failing selftest cases.** Cover three boards: one with no `signers`, one with an ed25519 line, and one with a hardware-key line that has the namespace. The verifier output contains the matching id, with no warn for the good line.
- [ ] **Step 2: Run and see them fail.** Run `bash skills/engineering/setup-handoff/scripts/setup-handoff.selftest.sh 2>&1 | tail`.
- [ ] **Step 3: Implement** the check. Skip blank and `#` lines. The key type is the first field after the options field.
- [ ] **Step 4: Write the docs.** The run-handoff section covers:
  - when to ask a person to approve
  - that an agent must not run `approve` itself
  - that a touch it did not expect means the person must refuse it
  - that `verify-approval` is how a consumer checks
  - that an unverified approval is shown, never refused

  It uses the glossary terms and links ADR 0031. Run `pnpm exec prettier --check` on each changed markdown file.

- [ ] **Step 5: Run the gates.** Run `pnpm run ci`. It must pass. Run `pnpm run ci:linux` with `DOCKER_HOST` set to the Docker daemon socket. It must pass. Check that `ssh-keygen` exists in the Linux CI image. If it does not, add the OpenSSH client package where `scripts/ci.sh` installs dependencies, and say so in the commit.
- [ ] **Step 6: Commit** with the message `feat(feature): check the signers file and document approvals`.

## Out of scope (follow-up handoffs)

- **The agent advice hook** (ADR 0031, "The agent hook is advice"). `hooks.sh` has no Bash `PreToolUse` kind today. It handles only `sessionstart`, `pretool-edit`, `posttool-edit` and `stop`. Adding one touches `merge-hooks.py` for three tools, the verifier, legacy-ownership detection and every fixture board. File it as its own handoff after this branch merges.
- **The acme-team-skills port**, as a separate PR after x442-skills main, per the handoff.
