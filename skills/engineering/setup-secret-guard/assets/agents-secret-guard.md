<!-- secret-guard:begin (managed by setup-secret-guard — do not edit between markers) -->

## Secrets and credentials (redacted, not forbidden)

Credential **values** must never reach the transcript. A tool result enters it before any hook can
act, and nothing can redact it afterwards, so these rules are absolute. Credential files stay
usable: a redacting viewer replaces each value with a stable fingerprint such as
`<redacted len=25 sha256:585c2252>`. The same secret gives the same tag in two files.

On Claude Code a hook routes `cat`, `head`, `tail`, `less` and cluster reads (`kubectl get -o
yaml`, `helm get`, `argocd app get`) through the viewer, and it explains each refusal. Other tools
get deny and ask rules where they can. Where a tool cannot intercept, these rules hold only
because you follow them. Filter through the viewer, by its full path:

```bash
~/.claude/bin/redact-view .env | grep TOKEN
```

- **Read a credential file with `cat`, not the Read tool.** The Read tool cannot redact, so it
  prompts.
- **Call the tools by full path.** They are not on `PATH` on purpose, and a bare `redact-view`
  fails with `command not found`. `--yaml -` reads a pipe; `--all` redacts every scalar.
- **Never route around the guard.** No copy to an unwatched path, no `base64`, `openssl`, `xxd`,
  `strings`, `source`, `tee` or `pbcopy`, no read through an interpreter, no rename.
- **A process that consumes a secret needs no read from you.** `npm run deploy` and
  `kubectl --kubeconfig=...` read the file themselves.
- **If a task genuinely needs a plaintext secret, stop and say so.** That is the user's call.
- **Record a credential's NAME, never its value**, in every file, commit message and handoff doc.
- A read inside an embedded shell (`docker exec`, `ssh`, `kubectl exec`, `bash -c`, a heredoc)
  cannot be redacted, so it is asked. Prefer reading on the host.
- `~/.claude/bin/secret-scan FILE` exits 0 when content holds a credential, and names the rule,
  never the value. Run it before you write or send content you did not author.

<!-- secret-guard:end -->
