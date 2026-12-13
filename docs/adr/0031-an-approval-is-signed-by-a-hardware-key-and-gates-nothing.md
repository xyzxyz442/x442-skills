---
status: accepted
date: 2026-12-06
---

# An approval is signed by a hardware key, and it gates nothing

A team uses the board to carry decisions that an agent drafts and a person must approve, approve
with changes, or reject. Today the board can hold "approved by alice" only as text, and any session
can write that text, including the agent session that drafted the decision. The approval is a
claim, not a check.

We decided to add a **signed approval**: `handoff approve` writes an `## Approval` section and signs
it with the person's SSH hardware key, and `handoff verify-approval` checks the signature, the
signer, the user-presence flag and the approved content. The board shows a verified approval and an
unverified one differently, and refuses nothing. Close stays evidence-based (ADR 0015), the board
keeps no roles (ADR 0011), and `reviewer` stays a pointer (ADR 0016).

## Context

- **The earlier refusals were about the source of identity, not identity itself.** ADR 0015
  rejected a rule keyed on the session, because a session is not a person. ADR 0016 rejected a gate
  on `reviewer`, because a stale reviewer on a gate is a deadlock. The `handle` in
  `handoff.local.json` is per-machine and authorises nothing. A signature made with a person's own
  key is none of these. It is the same across sessions, a session without the key cannot make it,
  and the list of keys is a committed file that changes by review.
- **The agent runs on the signer's machine.** A key in an SSH agent that does not confirm each
  use can sign for the person without the person knowing. Only a presence factor closes that: a
  FIDO2 key that requires a touch to sign.
- **`ssh-keygen -Y verify` does not check presence.** The `allowed_signers` format accepts only
  `cert-authority`, `namespaces`, `valid-after` and `valid-before`. The verify path in `sshsig.c`
  and `ssh-keygen.c` logs the signature's flags and does not test them. The authenticator enforces
  touch at sign time, and only if the key was not made with `-O no-touch-required`. The person who
  reviews an enrolment sees the key type and cannot see that option. So a verifier that wants
  presence must read the flags itself.
- **A body section is not schema** (ADR 0012). Readers treat an absent optional section as empty,
  so a new `## Approval` section needs no migration. A new frontmatter field does (ADR 0003), and
  ADR 0023 records what a bump costs a board with many members: every machine with an older CLI
  refuses to write until it re-runs the installer.

## Decision

- **The signer file.** One committed file at the board root, in `allowed_signers` format. The
  principal is the person's tracker **handle**, the same identifier `reviewer` stores. Every key
  is restricted to the namespace `handoff-approval`. A change to the file is a reviewed commit,
  which is how a key is enrolled, rotated or removed. The file accepts hardware-key types only
  (`sk-ssh-ed25519@openssh.com`, `sk-ecdsa-sha2-nistp256@openssh.com`), and `repair-handoff` warns
  about any other type in it.
- **`handoff approve <id> --decision approve|approve-with-changes|reject [--note "..."]`.** It
  writes an `## Approval` section with the decision, the note, the signer's handle, the time, and a
  SHA-256 hash of the **approved sections**: `## Context`, `## Where`, `## Verify` and
  `## Decisions`, the sections that state the ask. It signs that section with
  `ssh-keygen -Y sign -n handoff-approval`, using the key git already uses for SSH commit signing
  (`user.signingkey` when `gpg.format` is `ssh`), and embeds the armored signature in the same
  section. With no such key configured, it refuses and leaves the doc unchanged. Before it asks
  for the touch, it prints the decision and the hash.
- **The signature lives inside the doc.** `archive`, `move` and `export` handle one file per
  handoff, and a separate signature file would be left behind by each of them.
- **One approval per doc.** A new `approve` replaces the section. Git history and the Activity log
  keep the earlier ones.
- **`handoff verify-approval <id>`** exits zero only when all of these hold:
  1. `ssh-keygen -Y verify` accepts the signature against the signer file, for the handle in the
     section and the namespace `handoff-approval`.
  2. The key is a hardware key, and the flags byte of its signature has bit `0x01` (user present)
     set. The CLI reads it by decoding the SSHSIG blob in `python3`, which the payload already
     uses.
  3. The approved sections hash to the value in the section. A change after approval fails with
     "changed since approval".

  Each failure names its cause: an unknown signer names the handle it expected, a missing flag says
  "no user presence".

- **`list` and the session banner show the result** as the decision and the handle followed by
  `(verified)` or `(unverified)`, for example `approval: reject by alice (verified)`. A fixed
  `approved` would misread a rejection. They verify only docs that carry an
  `## Approval` section.
- **It gates nothing.** No `release` path reads the approval. An unverified approval is shown, never
  refused at close. A tool that consumes the board and needs a verified approval runs
  `verify-approval` and decides for itself.
- **Any listed signer counts.** The doc does not name who must approve it. Whether the signer is the
  right person is a judgment for whoever reads the approval, the same as for `reviewer`.
- **The agent hook is advice.** A cooperative `PreToolUse` rule asks before an agent session runs
  `handoff approve` on Claude Code, Copilot and Antigravity
  ([ADR 0032](0032-antigravity-replaces-gemini-cli-as-the-third-tool.md)). Gemini CLI documents no
  ask decision, so there the touch is the only prompt. Its code accepts an undocumented "ask" (0.72
  and later), and this design does not rely on it. The touch is the control, and the hook is only a prompt.
- **No schema bump.** The doc gains an optional section and no frontmatter field. Migration has
  nothing to do.

## Considered options

- **Presence stated, not checked.** Enrol only hardware keys and trust that touch was required.
  Rejected: nobody can see `-O no-touch-required` on an enrolled key, so the check would be
  self-reported again.
- **Certificates with the `verify-required` critical option.** Upstream checks this one. Rejected:
  it needs a CA key, a person to hold it and an issuing step, which is a role in all but name
  (ADR 0011). It also asks for a PIN, which is more than this threat needs.
- **An `approver:` field naming who must approve, and schema 5.** Rejected for now. With close not
  gated, the field changes only a label, and it costs every member a reinstall (ADR 0023). It also
  takes a word the glossary keeps out of use for **Reviewer**. If a consumer needs "this person
  only", it compares the signer itself.
- **A sidecar signature file beside the doc.** Rejected: every path that moves a doc moves one file.
- **A pull-request approval on the code host.** Rejected as the approval record: the agent on the
  person's machine holds that person's token and can approve as them, and it needs the
  network and a pull request for each decision. It stays the right gate for merging the change that
  a decision produces.
- **Refuse a close by anyone but the signer.** Rejected by ADRs 0015 and 0016, for the reasons
  they give, and this ADR does not reopen it.
- **Change nothing.** This was the fallback. The approval then stays self-reported.

## Consequences

- **A touch proves presence, not attention.** An agent can start an approval signature when the
  person expects a touch for something else, such as a signed commit. The namespace stops a
  signature being reused across purposes, not this deception. Printing the decision and the hash
  before the touch is the only mitigation, and it is outside the board's control.
- **A verified approval is only as trustworthy as the signers file it was checked against.**
  `verify-approval` reads the file on disk. A session that can write it can enrol a key of its own,
  and nothing in a signature tells a hardware key from a software one that sets the presence bit;
  the test fixtures are made exactly that way. The control is the review the file gets on the
  board's remote, such as branch protection or a code owner. A consumer that must not trust the
  local checkout checks against the signers file from that protected branch.
- **Verified means "this signer signed this ask", not "this is the signer's latest word".** The
  signed `time` is never compared with anything. An earlier approval taken from git history and
  put back over a later reject still verifies, because the ask did not change. Closing that needs a
  counter or a ledger, which this design does not have.
- A person without a hardware key can still approve. The approval shows as unverified, which is
  what every approval is today. Nobody is locked out.
- `verify-approval` depends on OpenSSH 8.2 or later on the reading machine, for security-key
  signatures. An older `ssh-keygen` reports every approval as unverified.
- The approved sections are fixed. Edits to Current state, Ruled out, Suggested skills or Activity
  after approval do not void it. An edit to the ask does, which is the intent.
- The board gains a committed file that names people by handle. On a board marked
  `share: public` (ADR 0013), that file is public, the same as any other committed file.

## Sources

- `docs/adr/0003-schema-versioning-and-migration.md` — a new field is a schema bump.
- `docs/adr/0011-boards-have-no-roles-and-trackers-attach-per-board.md` — no roles.
- `docs/adr/0012-context-returns-after-compaction-and-ruled-out-is-not-schema.md` — an optional
  body section is not schema.
- `docs/adr/0015-the-review-gate-is-about-evidence-not-identity.md` — close checks evidence.
- `docs/adr/0016-a-reviewer-is-a-pointer-not-a-gate.md` — `reviewer` is a pointer, a handle is
  validated, the gate refused in advance.
- `docs/adr/0023-who-does-the-work-is-told-through-the-tracker-and-the-board-names-only-the-reviewer.md`
  — the cost of a schema bump on a board with many members.
- `man ssh-keygen`, sections ALLOWED SIGNERS and `-Y verify` (OpenSSH 10.5p1).
- https://github.com/openssh/openssh-portable/blob/master/PROTOCOL.sshsig — the SSHSIG blob.
- https://github.com/openssh/openssh-portable/blob/master/PROTOCOL.u2f — the security-key signature
  carries a flags byte and a counter.
- https://github.com/openssh/openssh-portable/blob/master/sk-api.h — `SSH_SK_USER_PRESENCE_REQD`
  is `0x01`.
- https://github.com/openssh/openssh-portable/blob/master/sshsig.c — `allowed_signers` options and
  no presence check on verify.
