#!/usr/bin/env bash
# setup-embeddings.selftest.sh — the local provider of setup-embeddings.sh accepts only uv's
# code-review-graph, and says why when it refuses.
#
# Offline and LLM-free: nothing is installed and no model is downloaded. Each case runs the script
# in a scratch git repo with a PATH of stubs: `uv` answers `uv tool dir [--bin]` with scratch
# directories and records any `uv tool install`, uv's tool interpreter answers the
# sentence-transformers probe, and one or two `code-review-graph` stubs stand in for uv's copy and
# a pip or pipx copy. The hooks exec whichever code-review-graph comes first on PATH, so that order
# is the whole contract.
#
# Usage: bash setup-embeddings.selftest.sh     exits non-zero on any failed assertion
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SETUP="$HERE/setup-embeddings.sh"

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
STUBS="$SCRATCH/stubs"       # uv
UVTOOLS="$SCRATCH/uv-tools"  # uv tool dir
UVBIN="$SCRATCH/uv-bin"      # uv tool dir --bin: uv's code-review-graph
SHADOW="$SCRATCH/shadow-bin" # a pip or pipx code-review-graph
INSTALL_LOG="$SCRATCH/uv-install.log"
mkdir -p "$STUBS" "$UVTOOLS/code-review-graph/bin" "$UVBIN" "$SHADOW"
export UVTOOLS UVBIN INSTALL_LOG

cat > "$STUBS/uv" << 'SH'
#!/bin/sh
case "$*" in
  "tool dir --bin") echo "$UVBIN" ;;
  "tool dir") echo "$UVTOOLS" ;;
  "tool install"*) echo "$*" >> "$INSTALL_LOG" ;;
esac
exit 0
SH
printf '#!/bin/sh\nexit 0\n' > "$UVBIN/code-review-graph"
printf '#!/bin/sh\nexit 0\n' > "$SHADOW/code-review-graph"
chmod +x "$STUBS/uv" "$UVBIN/code-review-graph" "$SHADOW/code-review-graph"

has_st() { # yes|no — whether uv's tool interpreter can import sentence_transformers
  if [ "$1" = yes ]; then code=0; else code=1; fi
  printf '#!/bin/sh\nexit %s\n' "$code" > "$UVTOOLS/code-review-graph/bin/python"
  chmod +x "$UVTOOLS/code-review-graph/bin/python"
}

new_repo() { # -> a scratch git repo whose first embed is a stub that succeeds
  local r
  r="$(mktemp -d "$SCRATCH/repo.XXXXXX")"
  git -C "$r" init -q
  mkdir -p "$r/.graph-hooks/core"
  printf '#!/bin/sh\nexit 0\n' > "$r/.graph-hooks/core/embed-provider.sh"
  echo "$r"
}

run_local() { # repo path [extra flags] -> prints the exit code; output in $repo/out.txt
  local repo="$1" path="$2"
  shift 2
  (cd "$repo" && PATH="$path" bash "$SETUP" --provider local "$@" < /dev/null > out.txt 2>&1)
  echo $?
}

run_list() { # repo path -> stdout in $repo/out.txt, stderr in $repo/err.txt
  (cd "$1" && PATH="$2" bash "$SETUP" --list < /dev/null > out.txt 2> err.txt)
}

says() { # file text -> yes|no
  if grep -qF -- "$2" "$1"; then echo yes; else echo no; fi
}

SYS="/usr/bin:/bin"

echo "a pip or pipx copy ahead of uv's on PATH"
has_st yes
R="$(new_repo)"
chk "refuses when uv's copy already has sentence-transformers" 1 \
  "$(run_local "$R" "$STUBS:$SHADOW:$UVBIN:$SYS")"
chk "and writes no embed.env" no "$([ -e "$R/.code-review-graph/embed.env" ] && echo yes || echo no)"
chk "and names the shadowing copy" yes \
  "$(grep -q "$SHADOW/code-review-graph" "$R/out.txt" && echo yes || echo no)"

has_st no
: > "$INSTALL_LOG"
R="$(new_repo)"
chk "refuses before the install prompt" 1 "$(run_local "$R" "$STUBS:$SHADOW:$UVBIN:$SYS" --yes)"
chk "and never runs uv tool install" 0 "$(wc -l < "$INSTALL_LOG" | tr -d ' ')"

echo "uv's copy first on PATH"
has_st yes
R="$(new_repo)"
chk "proceeds with the local provider" 0 "$(run_local "$R" "$STUBS:$UVBIN:$SHADOW:$SYS")"
chk "and writes embed.env" yes "$([ -f "$R/.code-review-graph/embed.env" ] && echo yes || echo no)"

chk "and --list prints no note about a pip or pipx copy" no \
  "$(run_list "$R" "$STUBS:$UVBIN:$SHADOW:$SYS" && says "$R/err.txt" "pipx")"

echo "uv's bin folder not on PATH"
has_st no
: > "$INSTALL_LOG"
R="$(new_repo)"
chk "stops after the install" 1 "$(run_local "$R" "$STUBS:$SYS" --yes)"
chk "and the install did run" 1 "$(wc -l < "$INSTALL_LOG" | tr -d ' ')"
chk "and names the folder to add to PATH" yes "$(says "$R/out.txt" "export PATH=\"$UVBIN:")"
chk "and does not say that nothing changed" no "$(says "$R/out.txt" "Nothing changed")"
chk "and does not blame a pip or pipx copy" no "$(says "$R/out.txt" "pip")"
chk "and writes no embed.env" no "$([ -e "$R/.code-review-graph/embed.env" ] && echo yes || echo no)"

echo "an install that leaves sentence-transformers missing"
has_st no
R="$(new_repo)"
chk "stops after the install" 1 "$(run_local "$R" "$STUBS:$UVBIN:$SYS" --yes)"
chk "and does not say that nothing changed" no "$(says "$R/out.txt" "Nothing changed")"

echo "a pip or pipx copy that already has sentence-transformers"
# The Python beside the copy finds the package, as in a pipx environment. uv's does not.
has_st no
printf '#!/bin/sh\nexit 0\n' > "$SHADOW/python"
chmod +x "$SHADOW/python"
: > "$INSTALL_LOG"
R="$(new_repo)"
chk "is refused" 1 "$(run_local "$R" "$STUBS:$SHADOW:$SYS" --yes)"
chk "and nothing is installed" 0 "$(wc -l < "$INSTALL_LOG" | tr -d ' ')"
chk "and the message says that only uv is supported" yes "$(says "$R/out.txt" "Only uv's install")"
run_list "$R" "$STUBS:$SHADOW:$SYS"
chk "and --list reports the package as missing" yes "$(says "$R/out.txt" "sentence_transformers=no")"
chk "and --list says on stderr that only uv is supported" yes "$(says "$R/err.txt" "Only uv's install")"

echo
echo "setup-embeddings.selftest: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
