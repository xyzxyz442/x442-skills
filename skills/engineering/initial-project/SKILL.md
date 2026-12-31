---
name: x442-initial-project
description: Use when initializing or setting up a project's AI assistant configuration ("init this project", "set up Claude/Copilot here") — puts shared coding guidelines in AGENTS.md, detects the AI tools in use, and wires each chosen tool to load it.
---

# initial-project

Initialize a project's AI assistant configuration around a single shared `AGENTS.md`.

Common, cross-tool context lives in `AGENTS.md`, the source of truth every tool loads. That
context is the governance block (coding and writing rules) and the commit conventions. Each
tool's own file holds only its special overrides. It loads `AGENTS.md` by that tool's own
mechanism (import, native read, or settings — see the table). The shared text is never copied
into a tool file.

This skill installs the governance block in `AGENTS.md`. It detects which AI coding tools the
project uses and asks which ones to set up. Then it wires each chosen tool to load `AGENTS.md`.

## When to use

Use when the user asks to initialize, bootstrap, or set up AI/assistant configuration for a
project. Also use it to make the shared coding and writing rules apply automatically. Run from
the target project's root.

## Prerequisites & platform support

The skill's own steps are agent-driven — the assistant edits files with its own tools, so the
host needs little beyond a shell at the project root. The dependencies below are for the bundled
verifier and the JSON-safe Copilot merge.

- **Runtime:** `bash`, `git` (soft — the verifier falls back to `$PWD` when the path is not a git
  repo), `grep`, and `python3` (hard — used to parse and validate `.vscode/settings.json` for the
  Copilot check). No `node`, `npm`, or `jq`.
- **Platform:** macOS and Linux are first-class. **Windows is supported via WSL only** — the
  verifier is bash + `python3` with no PowerShell/cmd path. On bare Windows Python, ensure a
  `python3` alias exists (Windows often ships `python` only).
- **Line endings:** the Copilot `.vscode/settings.json` merge always writes LF + a final newline,
  so it stays CRLF-safe by construction.
- **Undo guidance uses `trash`**, which is macOS/Homebrew-oriented. On Linux, substitute
  `trash-cli` (`trash-put`) or `gio trash`. Never `rm -rf`.

## Shared vs special

- **Shared, cross-tool context → `AGENTS.md`.** Read by every tool. The governance block and
  the commit conventions go here, once.
- **Tool-specific overrides → that tool's file.** Each tool file loads `AGENTS.md` (by import,
  native read, or settings, per the table) and adds only what is unique to that tool. Never
  duplicate the shared guidelines into a tool file.

## Supported tools

| Tool                | Detect marker(s)                              | Entry file                        | Loads AGENTS.md via                                                                                |
| ------------------- | --------------------------------------------- | --------------------------------- | -------------------------------------------------------------------------------------------------- |
| Claude Code         | `.claude/`, `CLAUDE.md`                       | `CLAUDE.md`                       | [`@AGENTS.md` import](https://docs.claude.com/en/docs/claude-code/memory)                          |
| Antigravity         | `ANTIGRAVITY.md`, `.antigravity/`             | `ANTIGRAVITY.md` (overrides only) | [reads `AGENTS.md` natively](https://antigravity.google/docs/home) (v1.20.3+) — no import line     |
| Gemini CLI (legacy) | `GEMINI.md`, `.gemini/`                       | `GEMINI.md`                       | [`@AGENTS.md` import](https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/gemini-md.md) |
| GitHub Copilot      | `.github/copilot-instructions.md`, `.github/` | `.github/copilot-instructions.md` | prose link to `../AGENTS.md` + `.vscode/settings.json` → `chat.agentFilesLocations`                |

## Steps

Run these in order from the target project root.

1. **Install the governance block.** Run [`scripts/install-governance.sh`](scripts/install-governance.sh)
   with the project root as its first argument. It copies the payload to `.agents/governance/`. It
   splices the block into `AGENTS.md`, and creates that file when it is missing. A second run
   changes nothing.
   - On exit 3, `AGENTS.md` has an old unmarked `## Coding guidelines` section. Run the script
     again with `--dry-run --replace-old-section`. This prints a diff and writes nothing. Show the
     diff to the person.
   - Run it with `--replace-old-section` only after the person says yes.
   - Tell the person to turn off the `andrej-karpathy-skills` plugin where the block is installed.
     The block carries the same rules, so they would load twice. Do not change their settings.
2. **Ensure the commit conventions in `AGENTS.md`.** Ensure it contains a `## Commit conventions`
   section carrying (or linking) [references/commit-guidelines.md](references/commit-guidelines.md):
   Conventional Commits `type(scope): subject`, with `commitlint.config.mjs` named as the enforced
   source of truth. This is the always-on guidance for _writing_ commits; the actual commitlint +
   husky enforcement (local-only — no CI workflow ships) is installed separately by
   [`setup-project-tooling`](../setup-project-tooling/SKILL.md).
   **Idempotency guard:** if a `## Commit conventions` section already exists, leave it.
3. **Detect.** Check each tool's marker(s) from the table. Record which tools are present.
   Detection is best-effort and only drives the pre-selection in the next step.
4. **Prompt the user to choose.** Present all four supported tools and let the user pick any
   subset (multi-select), pre-selecting the detected tools. In Claude Code, use the
   `AskUserQuestion` tool with `multiSelect: true`. Do nothing for tools the user does not pick.
5. **Wire each chosen tool** to load `AGENTS.md` (idempotent — skip a tool already wired):
   - **Claude Code / Gemini CLI** → ensure the entry file exists and carries an `@AGENTS.md`
     import line near the top (both honor `@path` Markdown imports — see the table's citations).
     Create the file (heading + `@AGENTS.md`) if absent; if it exists without the import, add it.
     Leave any existing tool-specific content alone.
   - **Antigravity** → Antigravity reads `AGENTS.md` natively at session start (v1.20.3+), so no
     import line is needed. Create `ANTIGRAVITY.md` only as a home for Antigravity-specific
     overrides; do not rely on an `@AGENTS.md` line to load the shared rules.
   - **GitHub Copilot** → ensure `.github/copilot-instructions.md` exists and points readers to
     `../AGENTS.md` (the file lives in `.github/`, so the relative link is `../AGENTS.md`), and
     ensure `.vscode/settings.json` lists the project root in `chat.agentFilesLocations`
     (`".": true`) using the merge-safe procedure below. In a knowledge vault, skip the settings file.
6. **Recheck and run the setup chain.** `AGENTS.md` now exists — the shared precondition for the
   four setup skills that chain after this one. Walk them **in the order below**, treating this
   run like a fresh project: for each, recheck its "already-wired" marker _now_ (do not assume a
   prior run's state). If the marker is present, report it and move on — no prompt (skill 4's home
   layer is the one exception, below). If it is
   absent, offer to run it (in Claude Code, `AskUserQuestion`, `multiSelect: false`, yes/no,
   default **yes**); on yes, invoke the skill and let its own verifier run; on no, name it as a
   recommended next step. Each chained skill is itself idempotent, so this is safe to repeat.

   **In a knowledge vault, run links 1 and 4 only.** A vault is a repo of notes with
   `.claude-obsidian.json` or `.obsidian/` at its root, and no project file of a language. It needs no
   code graph and no handoff board, so do not offer them. There, the marker of link 1 is
   `.tooling/commitlint.config.mjs`. [`setup-vault`](../setup-vault/SKILL.md) starts this skill for a
   vault, and its one yes covers these questions.

   | Order | Skill                                                        | Already-wired marker (recheck → skip if present)                | What running it wires                                    |
   | ----- | ------------------------------------------------------------ | --------------------------------------------------------------- | -------------------------------------------------------- |
   | 1     | [`setup-project-tooling`](../setup-project-tooling/SKILL.md) | `scripts/husky.sh` present                                      | commit enforcement, staged lint/format, editor + release |
   | 2     | [`setup-graph-hooks`](../setup-graph-hooks/SKILL.md)         | `<!-- graph-hooks:begin` in `AGENTS.md` **and** `.graph-hooks/` | self-updating code knowledge graph + routing             |
   | 3     | [`setup-handoff`](../setup-handoff/SKILL.md)                 | `<!-- handoff` block in `AGENTS.md` **and** `.agents/handoff/`  | lease-based cross-session/-repo handoff board            |
   | 4     | [`setup-secret-guard`](../setup-secret-guard/SKILL.md)       | `<!-- secret-guard:begin` block in `AGENTS.md` (repo half only) | secret rules in `AGENTS.md`; the home guard if absent    |

   Skill 1 installs the `commitlint.config.mjs` behind the commit conventions seeded in step 2.
   Its marker is the hook dispatcher it ships, not `.husky/` or a commitlint config: a repo wired
   by hand or by an older chain (a `prepare` script echoing hook bodies into `.husky/`) has both
   and still needs the skill, which migrates it to `install:dev`.
   Skill 4 is the one link with a per-machine half, so its marker decides only the repo half. The
   repo layer (`setup-secret-guard.sh "$REPO"`) writes the `AGENTS.md` block, which carries the
   secret rules to every assistant, including those with no hook; skip it when the marker is
   present. **Check the home layer every run, marker or not**: a teammate cloning an onboarded repo
   has the block but not the guard. If `~/.claude/bin/redact-view` is absent, the home layer, the
   guard itself, is not installed on this machine. Offer it in the same step, because the repo block
   alone enforces nothing. The home layer is a separate run with no path argument
   (`setup-secret-guard.sh`); add `--adopt` when guard files already exist on the machine, since
   the installer refuses to replace a diverged copy without it (see
   [Install](../setup-secret-guard/SKILL.md#install)). It backs up whatever it replaces.
   Skills chained _downstream_ of these are named as next steps, not walked here:
   [`register-cross-repo-graph`](../register-cross-repo-graph/SKILL.md) and
   [`repair-graph-hooks`](../repair-graph-hooks/SKILL.md) after graph-hooks;
   [`run-handoff`](../run-handoff/SKILL.md) after handoff.

## Merge-safe `.vscode/settings.json` (Copilot)

1. If the file is absent, create it with `{ "chat.agentFilesLocations": { ".": true } }`.
2. If present, parse as JSON (round-trip — never splice with `sed`). Add or update
   `chat.agentFilesLocations` to include `".": true`; preserve all other keys.
3. Write back with 2-space indentation, LF line endings, and a final newline.

## Verification

Run the bundled checker for a fast pass/fail over the post-conditions below:
[`scripts/verify-initial-project.sh`](scripts/verify-initial-project.sh) — `bash
scripts/verify-initial-project.sh [repo-root]` (read-only; defaults to the current repo; exits
non-zero on any failure). Then spot-check by hand:

1. **Shared:** `AGENTS.md` exists and holds one governance block (`governance:begin` to
   `governance:end`) and a `## Commit conventions` section citing `commit-guidelines.md` /
   `commitlint.config.mjs`. The verifier warns when the stamp is behind or the block was edited.
2. **Per chosen tool:** the entry file loads `AGENTS.md` — Claude/Gemini contain an `@AGENTS.md`
   line; Antigravity reads `AGENTS.md` natively (no line required); Copilot's file references
   `../AGENTS.md` and `.vscode/settings.json` lists the root in `chat.agentFilesLocations`.
3. **No duplication:** the governance block and guidelines text appear only in `AGENTS.md`, not
   copied into any tool file.
4. **End-to-end:** start a fresh session in a wired tool; `AGENTS.md` (and its guidelines) is in
   context.
5. **Idempotency:** re-running this skill is a no-op for every already-wired tool.

## Example

User: "init this project."

1. Run `install-governance.sh` to put the governance block in `AGENTS.md`. Ensure it has a
   `## Commit conventions` section (create the file, or append the section if missing).
2. Detect finds `.claude/` and `.github/`; Antigravity and Gemini are absent.
3. Ask which tools to wire, pre-selecting Claude Code and GitHub Copilot. User confirms both.
4. Ensure `CLAUDE.md` imports `@AGENTS.md`; ensure `.github/copilot-instructions.md` points to
   `../AGENTS.md` and `.vscode/settings.json` lists the root in `chat.agentFilesLocations`.
5. Report what changed and run the verification steps. To undo, remove the added lines and
   `trash` any file you created — never `rm -rf`.
6. Recheck the chain in order. `scripts/husky.sh` is absent → ask, on yes hand off to
   `setup-project-tooling`. No `<!-- graph-hooks:begin` in `AGENTS.md` → ask, hand off to
   `setup-graph-hooks`. No `.agents/handoff/` → ask, hand off to `setup-handoff`. No
   `<!-- secret-guard:begin` block in `AGENTS.md` → ask, hand off to `setup-secret-guard`. Any
   skill whose marker is already present is reported and skipped, not re-prompted, except that
   a missing `~/.claude/bin/redact-view` is still offered as the home-layer install.
