# Go

Part of [setup-project-tooling](../SKILL.md). Read it when `go.mod` is at the repo root.

Apply when `go.mod` is at the repo root. A `go.work` beside it is supported. A repo with nested
modules and **no** root `go.mod` is out of scope: apply the common base and report it (the verifier
warns `go.root_module`).

- **Tool resolver** → copy [`assets/go-tool.sh`](../assets/go-tool.sh) to `scripts/go-tool.sh` and mark
  it executable. golangci-lint is the only Go tool: it lints (`run`) and formats (`fmt`).

  | Command                    | Runs                                                                                                                                      |
  | -------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
  | `fmt [--check] [PATHS...]` | `golangci-lint fmt [--diff] PATHS`, or the whole module without paths; `--diff` exits 1 when a file needs formatting                      |
  | `lint [--fix] [PATHS...]`  | with paths, `golangci-lint run --new-from-rev=HEAD [--fix]` on the files' package directories; without, `golangci-lint run [--fix] ./...` |

  It needs Go 1.24 or newer for `go tool`, and fails with the Go download page otherwise. It finds
  the linter with `GOWORK=off go tool -n -modfile=golangci-lint.mod golangci-lint`. The first call
  builds it (about 25 seconds, then cached) and prints the cached path. The linter then runs in the
  caller's environment, so a `go.work` still applies to the lint run. `GOWORK=off` is needed only
  for the resolve call, because a `go.work` file rejects `-modfile`.

- **Pinning** → golangci-lint is pinned with the `tool` directive in a dedicated `golangci-lint.mod`
  at the repo root, not in the application's `go.mod`. The golangci-lint maintainers advise this
  for `go tool` installs, so the linter's dependencies stay out of the application's module graph
  ([golangci-lint local install](https://golangci-lint.run/docs/welcome/install/local/)). This
  needs Go and the network at apply time; without Go, stop and report it. Run, from the repo root:

  ```bash
  GOWORK=off go mod init -modfile=golangci-lint.mod MODULE/tools
  GOWORK=off go mod edit -modfile=golangci-lint.mod -go=GOVERSION
  GOWORK=off go get -tool -modfile=golangci-lint.mod github.com/golangci/golangci-lint/v2/cmd/golangci-lint@v2.15.0
  ```

  `MODULE` is the module path in `go.mod`, and `GOVERSION` is its `go` line. Without the
  `go mod edit` step, `go mod init` writes the local Go version and forces it on every developer.
  golangci-lint's dependencies can raise the line (see [Prerequisites](../SKILL.md#prerequisites--platform-support)). Commit both
  `golangci-lint.mod` and `golangci-lint.sum`. The `toolchain` directive in `go.mod` belongs to the
  project; do not change it.

- **Config** → copy [`assets/golangci.yml`](../assets/golangci.yml) to `.golangci.yml` when the repo
  has no golangci-lint config (`.golangci.yml`, `.yaml`, `.toml` or `.json`). It enables the gofmt
  and goimports formatters only, which is what VS Code's Go extension applies on save. gofumpt stays
  off, because gopls does not apply it by default and the two would rewrite each other's output.
- **Existing golangci-lint setup → detect, then ask.** A config without `version: "2"` is a v1
  config, and the pinned v2 would fail every commit on it. Ask whether to run
  `golangci-lint migrate`; until it is migrated, do not wire the Go lint step, and report that. A
  pin elsewhere (a `tool` line in `go.mod`, a `tools.go`, a version in a `golangci-lint-action` CI
  step) is a second source. Ask whether to move it to `golangci-lint.mod`, and report a CI action
  version the user keeps.
- **lint + format scripts:**

  ```json
  {
    "scripts": {
      "lint": "scripts/go-tool.sh lint",
      "lint:fix": "scripts/go-tool.sh lint --fix",
      "format": "prettier --check . && scripts/go-tool.sh fmt --check",
      "format:fix": "prettier --write --list-different . && scripts/go-tool.sh fmt"
    }
  }
  ```

- **lint-staged** → merge [`assets/lintstaged/go.json`](../assets/lintstaged/go.json):
  `"*.go": ["scripts/go-tool.sh fmt", "scripts/go-tool.sh lint"]`. In the hook, lint reports only
  issues in changed lines (`--new-from-rev=HEAD`), so an old warning never blocks a commit. The
  `lint` script and CI run the full module.
- **editorconfig** → append [`assets/editorconfig/go`](../assets/editorconfig/go) (`*.go` → tabs).
- **vscode** → merge [`assets/vscode/go.json`](../assets/vscode/go.json): the `golang.go` formatter and
  organize imports on save. It sets no `go.lintTool`: that needs a golangci-lint binary on `PATH`,
  and this module runs golangci-lint through `go tool` only. The hook and CI own linting.
- **extensions** → `golang.go`.
- **gitignore** → add the toptal `go` template.
- **Bootstrap** → `initialize.sh` runs `go mod download` and builds golangci-lint once when
  `scripts/go-tool.sh` exists, so the first commit does not pay the build inside a git hook.
- **Release** → release-it, with no version hook: a Go module's version is its git tag only.
