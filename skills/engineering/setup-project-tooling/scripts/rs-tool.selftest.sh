#!/usr/bin/env bash
# rs-tool.selftest.sh — behaviour of assets/rs-tool.sh, the Rust tool resolver.
#
# Offline and LLM-free: no real cargo, rustfmt or cargo-edit is run. Each case gets a PATH that
# holds only a few text utilities and, per case, stub `cargo`, `rustfmt` and `cargo-set-version`
# binaries that record the arguments they were handed. Which binary is called, with which
# arguments, is the one thing rs-tool.sh decides, so the stubs are the whole contract.
#
# Usage: bash rs-tool.selftest.sh     exits non-zero on any failed assertion
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
RS_TOOL="$HERE/../assets/rs-tool.sh"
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
export RUNNER_LOG="$LOG" RUNNER_ARGC="$ARGC"
mkdir -p "$SCRATCH/all-bin" "$SCRATCH/no-edit-bin" "$SCRATCH/no-cargo-bin" "$SCRATCH/min-bin"
MADE=()
make_stub() { # dir name
  printf '#!/bin/sh\nprintf "%%s %%s\\n" "${0##*/}" "$*" >> "$RUNNER_LOG"\nprintf "%%s\\n" "$#" > "$RUNNER_ARGC"\n' > "$1/$2"
  chmod +x "$1/$2"
  MADE+=("$1/$2")
}
for s in cargo rustfmt cargo-set-version; do make_stub "$SCRATCH/all-bin" "$s"; done
for s in cargo rustfmt; do make_stub "$SCRATCH/no-edit-bin" "$s"; done
make_stub "$SCRATCH/no-cargo-bin" rustfmt
for u in awk sed grep dirname find chmod; do
  ln -s "$(command -v "$u")" "$SCRATCH/min-bin/$u"
  MADE+=("$SCRATCH/min-bin/$u")
done
cleanup() {
  local f
  for f in "${MADE[@]}" "$LOG" "$ARGC"; do rm -f "$f"; done
  # Case directories are left for the OS to clear: they hold files the cases wrote (ADR 0028).
}
trap cleanup EXIT

new_case() { # [Cargo.toml body] -> prints a fresh case dir
  local d
  d="$(mktemp -d "$SCRATCH/case.XXXXXX")"
  printf '%s\n' "${1:-}" > "$d/Cargo.toml"
  echo "$d"
}

# run_in DIR BIN-DIR ARGS... -> the line the stub logged, or "none" when nothing ran.
run_in() {
  local dir="$1" bin="$2"
  shift 2
  : > "$LOG"
  (cd "$dir" && PATH="$bin:$SCRATCH/min-bin" "$BASH" "$RS_TOOL" "$@" > /dev/null 2>&1)
  if [ -s "$LOG" ]; then cat "$LOG"; else echo none; fi
}

# run_err DIR BIN-DIR ARGS... -> "<exit> <stderr>" on one line.
run_err() {
  local dir="$1" bin="$2" out rc
  shift 2
  out="$(cd "$dir" && PATH="$bin:$SCRATCH/min-bin" "$BASH" "$RS_TOOL" "$@" 2>&1 > /dev/null)"
  rc=$?
  printf '%s %s' "$rc" "$(printf '%s' "$out" | tr '\n' ' ')"
}

has() { # haystack needle -> yes/no
  case "$1" in *"$2"*) echo yes ;; *) echo no ;; esac
}

PKG2021='[package]
name = "acme-rs"
version = "0.1.0"
edition = "2021"'

echo "rs-tool.sh fmt"
D="$(new_case "$PKG2021")"
chk "rs fmt uses the package edition" "rustfmt --edition 2021 src/lib.rs src/main.rs" \
  "$(run_in "$D" "$SCRATCH/all-bin" fmt src/lib.rs src/main.rs)"
W="$(new_case '[workspace]
members = ["a"]

[workspace.package]
version = "0.1.0"
edition = "2024"')"
chk "rs fmt uses the workspace edition" "rustfmt --edition 2024 a/src/lib.rs" \
  "$(run_in "$W" "$SCRATCH/all-bin" fmt a/src/lib.rs)"
B="$(new_case '[workspace]
members = ["."]

[workspace.package]
edition = "2024"

[dependencies]
x = { version = "1", edition = "2018" }

[package]
name = "acme-rs"
edition = "2021"')"
chk "rs fmt prefers the package edition" "rustfmt --edition 2021 x.rs" \
  "$(run_in "$B" "$SCRATCH/all-bin" fmt x.rs)"
N="$(new_case '[package]
name = "acme-rs"
version = "0.1.0"')"
chk "rs fmt defaults to 2015" "rustfmt --edition 2015 x.rs" "$(run_in "$N" "$SCRATCH/all-bin" fmt x.rs)"
# A root [package] with no edition does not inherit [workspace.package] without an explicit
# edition.workspace = true: cargo builds it as 2015, so it must be formatted as 2015.
R="$(new_case '[workspace]
members = ["."]

[workspace.package]
edition = "2024"

[package]
name = "acme-rs"')"
chk "rs fmt does not inherit the workspace edition implicitly" "rustfmt --edition 2015 x.rs" \
  "$(run_in "$R" "$SCRATCH/all-bin" fmt x.rs)"
V="$(new_case '[workspace]
members = ["a", "b", "c"]')"
mkdir -p "$V/a/src" "$V/b/src" "$V/c/src"
printf '[package]\nname = "a"\nedition = "2021"\n' > "$V/a/Cargo.toml"
printf '[package]\nname = "b"\nedition = "2018"\n' > "$V/b/Cargo.toml"
printf '[package]\nname = "c"\nedition.workspace = true\n' > "$V/c/Cargo.toml"
chk "rs fmt uses a member's own edition" "rustfmt --edition 2021 a/src/lib.rs" "$(run_in "$V" "$SCRATCH/all-bin" fmt a/src/lib.rs)"
chk "rs fmt groups files by edition" "rustfmt --edition 2021 a/src/lib.rs a/src/x.rs|rustfmt --edition 2018 b/src/lib.rs" \
  "$(run_in "$V" "$SCRATCH/all-bin" fmt a/src/lib.rs b/src/lib.rs a/src/x.rs | tr '\n' '|' | sed 's/|$//')"
chk "rs fmt resolves an absolute path" "rustfmt --edition 2018 $V/b/src/lib.rs" "$(run_in "$V" "$SCRATCH/all-bin" fmt "$V/b/src/lib.rs")"
mkdir -p "$W/c/src"
printf '[package]\nname = "c"\nedition.workspace = true\n' > "$W/c/Cargo.toml"
chk "rs fmt follows edition.workspace" "rustfmt --edition 2024 c/src/lib.rs" "$(run_in "$W" "$SCRATCH/all-bin" fmt c/src/lib.rs)"
printf '[package]\nname = "c"\nedition = { workspace = true }\n' > "$W/c/Cargo.toml"
chk "rs fmt follows an inline-table workspace edition" "rustfmt --edition 2024 c/src/lib.rs" "$(run_in "$W" "$SCRATCH/all-bin" fmt c/src/lib.rs)"
L="$(new_case "[package] # the main crate
name = 'acme-rs'
edition = '2018'")"
chk "rs fmt reads a literal-string edition under a commented header" "rustfmt --edition 2018 x.rs" "$(run_in "$L" "$SCRATCH/all-bin" fmt x.rs)"
R="$(run_err "$D" "$SCRATCH/all-bin" fmt --chek x.rs)"
chk "rs fmt rejects an unknown flag" 1 "${R%% *}"
R="$(run_err "$D" "$SCRATCH/all-bin" clippy --stict)"
chk "rs clippy rejects an unknown flag" 1 "${R%% *}"
run_in "$D" "$SCRATCH/all-bin" fmt "src/my mod.rs" > /dev/null
chk "rs fmt keeps a spaced path whole" 3 "$(cat "$ARGC")"
chk "rs fmt whole workspace" "cargo fmt --all" "$(run_in "$D" "$SCRATCH/all-bin" fmt)"
chk "rs fmt check whole workspace" "cargo fmt --all -- --check" "$(run_in "$D" "$SCRATCH/all-bin" fmt --check)"
chk "rs fmt check files" "rustfmt --edition 2021 --check x.rs" "$(run_in "$D" "$SCRATCH/all-bin" fmt --check x.rs)"

echo "rs-tool.sh clippy"
chk "rs clippy drops paths" "cargo clippy --workspace --all-targets" \
  "$(run_in "$D" "$SCRATCH/all-bin" clippy src/lib.rs)"
chk "rs clippy strict" "cargo clippy --workspace --all-targets -- -D warnings" \
  "$(run_in "$D" "$SCRATCH/all-bin" clippy --strict)"
chk "rs clippy fix" "cargo clippy --workspace --all-targets --fix --allow-dirty --allow-staged" \
  "$(run_in "$D" "$SCRATCH/all-bin" clippy --fix)"

echo "rs-tool.sh set-version"
chk "rs set-version" "cargo set-version --workspace 1.2.3" "$(run_in "$D" "$SCRATCH/all-bin" set-version 1.2.3)"
R="$(run_err "$D" "$SCRATCH/no-edit-bin" set-version 1.2.3)"
chk "rs set-version without cargo-edit exits 1" 1 "${R%% *}"
chk "and prints the cargo-edit install command" yes "$(has "$R" "cargo install --locked cargo-edit@0.13.14")"

echo "rs-tool.sh without cargo, and the rest of the interface"
R="$(run_err "$D" "$SCRATCH/no-cargo-bin" clippy)"
chk "rs no cargo exits 1" 1 "${R%% *}"
chk "and prints the rustup install command" yes "$(has "$R" "https://sh.rustup.rs")"
chk "rs tools list" "rustfmt clippy cargo-set-version" \
  "$(cd "$D" && PATH="$SCRATCH/all-bin:$SCRATCH/min-bin" "$BASH" "$RS_TOOL" --tools 2> /dev/null)"
R="$(run_err "$D" "$SCRATCH/all-bin" nope)"
chk "rs unknown tool exits 1" 1 "${R%% *}"
chk "and says unknown tool" yes "$(has "$R" "unknown tool")"

echo "initialize.sh with the Rust module"
RUSTUP_STATE="$SCRATCH/rustup.installed"
export RUSTUP_STATE
mkdir -p "$SCRATCH/rustup-bin"
cat > "$SCRATCH/rustup-bin/rustup" << 'SH'
#!/bin/sh
case "$1" in
  toolchain)
    printf 'rustup %s\n' "$*" > "$RUNNER_LOG"
    : > "$RUSTUP_STATE"
    ;;
  which) [ -f "$RUSTUP_STATE" ] ;;
esac
SH
chmod +x "$SCRATCH/rustup-bin/rustup"
MADE+=("$SCRATCH/rustup-bin/rustup" "$RUSTUP_STATE")
init_case() { # [unwired] -> prints a scratch repo with Cargo.toml (+ a non-executable rs-tool.sh)
  local d
  d="$(new_case "$PKG2021")"
  printf '[toolchain]\nchannel = "1.100.1"\ncomponents = ["rustfmt", "clippy"]\n' > "$d/rust-toolchain.toml"
  if [ "${1:-}" != unwired ]; then
    mkdir -p "$d/scripts"
    cp "$RS_TOOL" "$d/scripts/rs-tool.sh"
    chmod -x "$d/scripts/rs-tool.sh"
  fi
  echo "$d"
}
I="$(init_case)"
: > "$LOG"
(cd "$I" && PATH="$SCRATCH/rustup-bin:$SCRATCH/min-bin" "$BASH" "$INIT" full > /dev/null 2>&1)
chk "init rust installs the pinned toolchain" "rustup toolchain install" "$(cat "$LOG")"
chk "init rust restores +x" yes "$([ -x "$I/scripts/rs-tool.sh" ] && echo yes || echo no)"
R="$(cd "$I" && PATH="$SCRATCH/min-bin" "$BASH" "$INIT" full 2>&1 > /dev/null)"
chk "init rust without rustup exits non-zero" yes "$([ $? -ne 0 ] && echo yes || echo no)"
chk "and prints the rustup install command" yes "$(has "$R" "https://sh.rustup.rs")"
U="$(init_case unwired)"
: > "$LOG"
(cd "$U" && PATH="$SCRATCH/rustup-bin:$SCRATCH/min-bin" "$BASH" "$INIT" full > /dev/null 2>&1)
chk "init rust skips an unwired repo (exit 0)" 0 "$?"
chk "and calls no rustup" "" "$(cat "$LOG")"

verify_level() { # dir id -> level of that finding, or "absent"
  (cd "$1" && bash "$VERIFY" --json 2> /dev/null) | python3 -c '
import json, sys
want = sys.argv[1]
doc = json.load(sys.stdin)
levels = [f["level"] for f in doc.get("findings", []) if f.get("id") == want]
print(levels[0] if levels else "absent")' "$2"
}

echo "verify-project-tooling.sh Rust checks"
rust_repo() { # TOOLCHAIN-FILE CHANNEL COMPONENTS [unwired] -> a git repo wired with the Rust module
  local d
  d="$(new_case "$PKG2021")"
  git -C "$d" init -q
  printf '[toolchain]\nchannel = "%s"\ncomponents = %s\n' "$2" "$3" > "$d/$1"
  printf '{\n  "*.{json,yml,yaml,md}": "prettier --write",\n  "*.rs": ["scripts/rs-tool.sh fmt", "scripts/rs-tool.sh clippy"]\n}\n' > "$d/.lintstagedrc.json"
  printf 'target/\n' > "$d/.gitignore"
  if [ "${4:-}" != unwired ]; then
    mkdir -p "$d/scripts"
    cp "$RS_TOOL" "$d/scripts/rs-tool.sh"
    chmod +x "$d/scripts/rs-tool.sh"
  fi
  echo "$d"
}
BOTH='["rustfmt", "clippy"]'
V="$(rust_repo rust-toolchain.toml 1.100.1 "$BOTH")"
for id in rust.module rust.toolchain_pinned rust.components rust.lintstaged rust.cargo_lock_tracked; do
  chk "verify passes a pinned rust module: $id" pass "$(verify_level "$V" "$id")"
done
chk "verify passes a dated nightly" pass "$(verify_level "$(rust_repo rust-toolchain.toml nightly-2026-11-01 "$BOTH")" rust.toolchain_pinned)"
chk "verify warns on a floating channel" warn "$(verify_level "$(rust_repo rust-toolchain.toml stable "$BOTH")" rust.toolchain_pinned)"
chk "verify accepts the legacy toolchain file" pass "$(verify_level "$(rust_repo rust-toolchain 1.100.1 "$BOTH")" rust.toolchain_pinned)"
chk "verify accepts single-quoted components" pass "$(verify_level "$(rust_repo rust-toolchain.toml 1.100.1 "['rustfmt', 'clippy']")" rust.components)"
chk "verify accepts a channel with a host triple" pass "$(verify_level "$(rust_repo rust-toolchain.toml 1.100.1-aarch64-apple-darwin "$BOTH")" rust.toolchain_pinned)"
V="$(rust_repo rust-toolchain 1.100.1 "$BOTH")"
printf '1.100.1\n' > "$V/rust-toolchain"
chk "verify accepts a plain legacy toolchain file" pass "$(verify_level "$V" rust.toolchain_pinned)"
chk "and warns that it cannot list components" warn "$(verify_level "$V" rust.components)"
chk "verify fails a missing component" fail "$(verify_level "$(rust_repo rust-toolchain.toml 1.100.1 '["rustfmt"]')" rust.components)"
V="$(rust_repo rust-toolchain.toml 1.100.1 "$BOTH")"
printf 'Cargo.lock\n' >> "$V/.gitignore"
chk "verify fails an ignored Cargo.lock" fail "$(verify_level "$V" rust.cargo_lock_tracked)"
V="$(rust_repo rust-toolchain.toml 1.100.1 "$BOTH")"
mv "$V/.lintstagedrc.json" "$V/.lintstagedrc.yaml"
chk "verify warns, not fails, when the lint-staged config is not JSON" warn "$(verify_level "$V" rust.lintstaged)"
V="$(rust_repo rust-toolchain.toml 1.100.1 "$BOTH" unwired)"
chk "verify warns an unwired rust repo" warn "$(verify_level "$V" rust.module)"
chk "and skips the rest of the Rust checks" absent "$(verify_level "$V" rust.toolchain_pinned)"

echo "the shipped asset"
chk "rs the rs-tool.sh asset is executable" yes "$([ -x "$RS_TOOL" ] && echo yes || echo no)"

echo
echo "rs-tool.selftest: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
