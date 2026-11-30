#!/usr/bin/env bash
# go-tool.selftest.sh — behaviour of assets/go-tool.sh, the Go tool resolver.
#
# Offline and LLM-free: no real go or golangci-lint is run. A stub `go` answers `env GOVERSION`
# and `tool -n` (recording the GOWORK it saw and printing the path of a stub golangci-lint); the
# stub golangci-lint records its arguments, their count and the GOWORK it inherited. Which
# arguments reach the linter, and which call runs with GOWORK=off, is what go-tool.sh decides.
#
# Usage: bash go-tool.selftest.sh     exits non-zero on any failed assertion
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
GO_TOOL="$HERE/../assets/go-tool.sh"
INIT="$HERE/../assets/initialize.sh"
VERIFY="$HERE/verify-project-tooling.sh"

PASS=0
FAIL=0
chk() { # description expected actual
  if [ "$2" = "$3" ]; then
    PASS=$((PASS + 1))
    printf '  ok   %s\n' "$1"
  else
    FAIL=$((FAIL + 1))
    printf '  FAIL %s\n       expected: %s\n       actual:   %s\n' "$1" "$2" "$3"
  fi
}

SCRATCH="$(mktemp -d)"
LOG="$SCRATCH/runner.log"
ARGC="$SCRATCH/runner.argc"
ENVLOG="$SCRATCH/runner.env"
RESOLVE="$SCRATCH/resolve.log"
LINT_BIN="$SCRATCH/cache/golangci-lint"
export RUNNER_LOG="$LOG" RUNNER_ARGC="$ARGC" RUNNER_ENV="$ENVLOG" RESOLVE_LOG="$RESOLVE" STUB_LINT_BIN="$LINT_BIN"
mkdir -p "$SCRATCH/go-bin" "$SCRATCH/cache" "$SCRATCH/min-bin"
MADE=()
cat > "$SCRATCH/go-bin/go" << 'SH'
#!/bin/sh
case "$1 $2" in
  "env GOVERSION") echo "${STUB_GOVERSION:-go1.27.4}" ;;
  "tool -n")
    printf 'go-tool-n GOWORK=%s %s\n' "${GOWORK-unset}" "$*" > "$RESOLVE_LOG"
    echo "$STUB_LINT_BIN"
    ;;
  *) printf 'go %s\n' "$*" > "$RUNNER_LOG" ;;
esac
SH
cat > "$LINT_BIN" << 'SH'
#!/bin/sh
printf 'golangci-lint %s\n' "$*" > "$RUNNER_LOG"
printf '%s\n' "$#" > "$RUNNER_ARGC"
printf 'GOWORK=%s\n' "${GOWORK-unset}" > "$RUNNER_ENV"
SH
chmod +x "$SCRATCH/go-bin/go" "$LINT_BIN"
MADE+=("$SCRATCH/go-bin/go" "$LINT_BIN")
for u in awk sed grep dirname tr find chmod; do
  ln -s "$(command -v "$u")" "$SCRATCH/min-bin/$u"
  MADE+=("$SCRATCH/min-bin/$u")
done
cleanup() {
  local f
  for f in "${MADE[@]}" "$LOG" "$ARGC" "$ENVLOG" "$RESOLVE"; do rm -f "$f"; done
  # Case directories are left for the OS to clear: they hold files the cases wrote (ADR 0028).
}
trap cleanup EXIT

new_case() { # [no-modfile] -> prints a fresh case dir
  local d
  d="$(mktemp -d "$SCRATCH/case.XXXXXX")"
  printf 'module example.com/acme-go\n\ngo 1.24\n' > "$d/go.mod"
  if [ "${1:-}" != no-modfile ]; then
    printf 'module example.com/acme-go/tools\n\ngo 1.24\n\ntool github.com/golangci/golangci-lint/v2/cmd/golangci-lint\n' > "$d/golangci-lint.mod"
  fi
  echo "$d"
}

# run_in DIR BIN-DIR ARGS... -> what the linter was handed, or "none". GOWORK is cleared unless
# CASE_GOWORK is set, so the caller's own environment never leaks into a case.
run_in() {
  local dir="$1" bin="$2"
  shift 2
  : > "$LOG"
  : > "$RESOLVE"
  (
    cd "$dir" || exit 1
    unset GOWORK
    if [ -n "${CASE_GOWORK:-}" ]; then export GOWORK="$CASE_GOWORK"; fi
    PATH="$bin:$SCRATCH/min-bin" "$BASH" "$GO_TOOL" "$@" > /dev/null 2>&1
  )
  if [ -s "$LOG" ]; then cat "$LOG"; else echo none; fi
}

# run_err DIR BIN-DIR ARGS... -> "<exit> <stderr>" on one line.
run_err() {
  local dir="$1" bin="$2" out rc
  shift 2
  out="$(cd "$dir" && unset GOWORK && PATH="$bin:$SCRATCH/min-bin" "$BASH" "$GO_TOOL" "$@" 2>&1 > /dev/null)"
  rc=$?
  printf '%s %s' "$rc" "$(printf '%s' "$out" | tr '\n' ' ')"
}

has() { # haystack needle -> yes/no
  case "$1" in *"$2"*) echo yes ;; *) echo no ;; esac
}

GB="$SCRATCH/go-bin"
D="$(new_case)"

echo "go-tool.sh fmt"
chk "go fmt files" "golangci-lint fmt pkg/a/a.go main.go" "$(run_in "$D" "$GB" fmt pkg/a/a.go main.go)"
chk "go fmt whole module" "golangci-lint fmt" "$(run_in "$D" "$GB" fmt)"
chk "go fmt check" "golangci-lint fmt --diff x.go" "$(run_in "$D" "$GB" fmt --check x.go)"

echo "go-tool.sh lint"
chk "go lint maps files to packages" "golangci-lint run --new-from-rev=HEAD ./pkg/a ./cmd/x" \
  "$(run_in "$D" "$GB" lint pkg/a/a.go pkg/a/b.go cmd/x/m.go)"
chk "go lint maps a root file to ." "golangci-lint run --new-from-rev=HEAD ." "$(run_in "$D" "$GB" lint main.go)"
run_in "$D" "$GB" lint "my dir/a.go" > /dev/null
chk "go lint maps a spaced path to one package" "3 golangci-lint run --new-from-rev=HEAD ./my dir" \
  "$(cat "$ARGC") $(cat "$LOG")"
chk "go lint keeps an absolute package path" "golangci-lint run --new-from-rev=HEAD $D/pkg/a ." \
  "$(run_in "$D" "$GB" lint "$D/pkg/a/a.go" main.go)"
chk "go lint whole module" "golangci-lint run ./..." "$(run_in "$D" "$GB" lint)"
chk "go lint fix files" "golangci-lint run --new-from-rev=HEAD --fix ." "$(run_in "$D" "$GB" lint --fix x.go)"
chk "go lint fix whole module" "golangci-lint run --fix ./..." "$(run_in "$D" "$GB" lint --fix)"
R="$(run_err "$D" "$GB" lint --fixx x.go)"
chk "go lint rejects an unknown flag" 1 "${R%% *}"
R="$(run_err "$D" "$GB" fmt --chek x.go)"
chk "go fmt rejects an unknown flag" 1 "${R%% *}"

echo "go-tool.sh GOWORK"
run_in "$D" "$GB" lint > /dev/null
chk "go resolve runs with GOWORK=off" yes "$(has "$(cat "$RESOLVE")" "go-tool-n GOWORK=off tool -n -modfile=golangci-lint.mod golangci-lint")"
chk "go lint does not inherit GOWORK=off" "GOWORK=unset" "$(cat "$ENVLOG")"
CASE_GOWORK=/w/go.work run_in "$D" "$GB" lint > /dev/null
chk "go lint keeps the caller's GOWORK" "GOWORK=/w/go.work" "$(cat "$ENVLOG")"

echo "go-tool.sh preconditions and the rest of the interface"
R="$(run_err "$(new_case no-modfile)" "$GB" lint)"
chk "go no modfile exits 1" 1 "${R%% *}"
chk "and names golangci-lint.mod and setup-project-tooling" yes \
  "$([ "$(has "$R" golangci-lint.mod)" = yes ] && has "$R" setup-project-tooling || echo no)"
R="$(run_err "$D" "$SCRATCH/no-such-bin" lint)"
chk "go no go exits 1" 1 "${R%% *}"
chk "and prints the Go download page" yes "$(has "$R" "https://go.dev/dl/")"
R="$(STUB_GOVERSION=go1.23.5 run_err "$D" "$GB" lint)"
chk "go too old exits 1" 1 "${R%% *}"
chk "and names Go 1.24" yes "$(has "$R" "Go 1.24")"
chk "go 1.24.0 is accepted" "golangci-lint run ./..." "$(STUB_GOVERSION=go1.24.0 run_in "$D" "$GB" lint)"
chk "go tools list" "golangci-lint" "$(cd "$D" && PATH="$GB:$SCRATCH/min-bin" "$BASH" "$GO_TOOL" --tools 2> /dev/null)"
R="$(run_err "$D" "$GB" nope)"
chk "go unknown tool exits 1" 1 "${R%% *}"
chk "and says unknown tool" yes "$(has "$R" "unknown tool")"

echo "initialize.sh with the Go module"
init_case() { # [unwired] -> prints a scratch repo with go.mod (+ a non-executable go-tool.sh)
  local d
  d="$(new_case)"
  if [ "${1:-}" != unwired ]; then
    mkdir -p "$d/scripts"
    cp "$GO_TOOL" "$d/scripts/go-tool.sh"
    chmod -x "$d/scripts/go-tool.sh"
  fi
  echo "$d"
}
I="$(init_case)"
: > "$LOG"
: > "$RESOLVE"
(cd "$I" && unset GOWORK && PATH="$GB:$SCRATCH/min-bin" "$BASH" "$INIT" full > /dev/null 2>&1)
chk "init go downloads the module" "go mod download" "$(cat "$LOG")"
chk "and builds the linter with GOWORK=off" yes "$(has "$(cat "$RESOLVE")" "go-tool-n GOWORK=off tool -n -modfile=golangci-lint.mod golangci-lint")"
chk "init go restores +x" yes "$([ -x "$I/scripts/go-tool.sh" ] && echo yes || echo no)"
R="$(cd "$I" && PATH="$SCRATCH/min-bin" "$BASH" "$INIT" full 2>&1 > /dev/null)"
chk "init go without go exits non-zero" yes "$([ $? -ne 0 ] && echo yes || echo no)"
chk "and prints the Go download page" yes "$(has "$R" "https://go.dev/dl/")"
U="$(init_case unwired)"
: > "$LOG"
: > "$RESOLVE"
(cd "$U" && PATH="$GB:$SCRATCH/min-bin" "$BASH" "$INIT" full > /dev/null 2>&1)
chk "init go skips an unwired repo (exit 0)" 0 "$?"
chk "and calls no go" "" "$(cat "$LOG")$(cat "$RESOLVE")"

verify_level() { # dir id -> level of that finding, or "absent"
  (cd "$1" && bash "$VERIFY" --json 2> /dev/null) | python3 -c '
import json, sys
want = sys.argv[1]
doc = json.load(sys.stdin)
levels = [f["level"] for f in doc.get("findings", []) if f.get("id") == want]
print(levels[0] if levels else "absent")' "$2"
}

echo "verify-project-tooling.sh Go checks"
go_repo() { # [unwired] -> a git repo wired with the Go module
  local d
  d="$(new_case)"
  git -C "$d" init -q
  : > "$d/golangci-lint.sum"
  printf 'version: "2"\nformatters:\n  enable:\n    - gofmt\n    - goimports\n' > "$d/.golangci.yml"
  printf '{\n  "*.go": ["scripts/go-tool.sh fmt", "scripts/go-tool.sh lint"]\n}\n' > "$d/.lintstagedrc.json"
  if [ "${1:-}" != unwired ]; then
    mkdir -p "$d/scripts"
    cp "$GO_TOOL" "$d/scripts/go-tool.sh"
    chmod +x "$d/scripts/go-tool.sh"
  fi
  echo "$d"
}
V="$(go_repo)"
for id in go.module go.tool_pinned go.config go.lintstaged; do
  chk "verify passes a pinned go module: $id" pass "$(verify_level "$V" "$id")"
done
V="$(go_repo)"
printf 'linters:\n  enable:\n    - errcheck\n' > "$V/.golangci.yml"
chk "verify warns a v1 golangci config" warn "$(verify_level "$V" go.config_v1)"
V="$(go_repo)"
printf 'module example.com/acme-go/tools\n\ngo 1.24\n' > "$V/golangci-lint.mod"
chk "verify fails a missing tool line" fail "$(verify_level "$V" go.tool_pinned)"
V="$(go_repo)"
printf 'module example.com/acme-go/tools\n\ngo 1.24\n\ntool (\n\tgithub.com/golangci/golangci-lint/v2/cmd/golangci-lint\n\tgolang.org/x/tools/cmd/stringer\n)\n' > "$V/golangci-lint.mod"
chk "verify accepts a tool block" pass "$(verify_level "$V" go.tool_pinned)"
V="$(mktemp -d "$SCRATCH/case.XXXXXX")"
git -C "$V" init -q
mkdir -p "$V/svc/a"
printf 'module example.com/acme-a\n\ngo 1.24\n' > "$V/svc/a/go.mod"
chk "verify warns nested go modules" warn "$(verify_level "$V" go.root_module)"
V="$(go_repo unwired)"
chk "verify warns an unwired go repo" warn "$(verify_level "$V" go.module)"
chk "and skips the rest of the Go checks" absent "$(verify_level "$V" go.tool_pinned)"

echo "the shipped asset"
chk "go the go-tool.sh asset is executable" yes "$([ -x "$GO_TOOL" ] && echo yes || echo no)"

echo
echo "go-tool.selftest: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
