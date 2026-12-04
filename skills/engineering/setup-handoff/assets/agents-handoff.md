<!-- handoff:begin (managed by setup-handoff — do not edit between markers) -->

## Handoff Coordination

This repo coordinates cross-session / cross-repo work through a lease-based **handoff board**
in `PLACEHOLDER_HANDOFF_DIR/`. **Claim before you work. Release when you stop.**

Before starting any tracked work, check the board and claim your unit. `claim` fails if someone
holds a live lease — pick another handoff or tell the user who holds it. Do **not** edit a handoff
doc you do not hold the lease for (the hooks block it).

```text
PLACEHOLDER_HANDOFF_DIR/handoff list
PLACEHOLDER_HANDOFF_DIR/handoff claim HANDOFF_ID "what you're doing"
```

If `PLACEHOLDER_HANDOFF_DIR/` does not exist, the team board is not cloned on this machine: clone
the team board repository there. Do not run setup-handoff and do not create the folder by hand — a
new local board has no remote, so nobody else sees its leases.

File a new handoff when your work hands off to another session/repo, or when you find work you
will not finish here (SEVERITY is low, medium, or high):

```text
PLACEHOLDER_HANDOFF_DIR/handoff new HANDOFF_ID --title "..." --severity SEVERITY
```

Carrying your own work into your next session is not a handoff. Solo session continuity — notes to
yourself, a to-do list, where you left off — stays off the board, in whatever notes or session tool
you already use. The board is for work another session, agent, or repo has to pick up.

Titles must not contain `:` — a colon breaks the doc's YAML frontmatter in markdown previews. Use
an em dash instead (`Handoff — auth suite`); the tool folds any colon you pass to `—` anyway, in
`--title`, `--note`, `--audience`, `--severity`, and `--blocked-on`.

Handoffs have a **type**. The default is `coordination` (the claim/release work item above). A
`standalone` handoff is a self-contained reference/knowledge doc (porting guide, eval report,
compaction brief) — it needs **no claim**, is freely editable, and is listed apart. Create one with
`--standalone`, or bring an existing file onto the board with `import`:

```text
PLACEHOLDER_HANDOFF_DIR/handoff new HANDOFF_ID --standalone --title "..."
PLACEHOLDER_HANDOFF_DIR/handoff import ./FILE.md --standalone
```

Handoff docs are **committed to the repo and its git history** — never paste keys, secrets,
passwords, or PII into one. Redact them; if the next agent needs a credential, prompt the user and
supply it via a safe channel (env var, secret-manager reference, or out-of-band), recording only
its name in the doc.

Release when you stop, with an honest status. `done` means **verified against the live code**,
not "the doc says resolved" — it requires `--verified-by`. `blocked` requires `--blocked-on`
(another handoff id, or "external: ..."). `INDEX.md` is generated; never hand-edit it.

```text
PLACEHOLDER_HANDOFF_DIR/handoff release HANDOFF_ID --status open
PLACEHOLDER_HANDOFF_DIR/handoff release HANDOFF_ID --status blocked --blocked-on OTHER_ID
PLACEHOLDER_HANDOFF_DIR/handoff release HANDOFF_ID --status done --verified-by "how you verified live code"
```

Sending work to someone with no board access — a contractor, another team, an AI tool without this
protocol — goes through `export`/`import --result`, not a pasted doc:

```text
PLACEHOLDER_HANDOFF_DIR/handoff export HANDOFF_ID --to WHO
PLACEHOLDER_HANDOFF_DIR/handoff import --result PLACEHOLDER_HANDOFF_DIR/briefs/HANDOFF_ID.brief.md
```

`export` claims the id and renders a self-contained brief to `PLACEHOLDER_HANDOFF_DIR/briefs/` —
commit it so the executor can pull it. `import --result` splices their reported result onto the
doc but **never sets `status`** — `done` stays your call, made after you reproduce their evidence
yourself, the same as any other release.

Full protocol: [PLACEHOLDER_HANDOFF_DIR/README.md](PLACEHOLDER_HANDOFF_DIR/README.md).

<!-- handoff:end -->
