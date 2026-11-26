#!/usr/bin/env bash
# py-tool.selftest.sh — behaviour of assets/py-tool.sh against a uv.lock, and the verifier check
# that catches an install whose py-tool.sh ignores the lock.
#
# Offline and LLM-free: no real uv, pipx or tool is run. A stub `uvx` on PATH records the argument
# it was handed, which is the one thing py-tool.sh decides.
#
# The defect this guards: a uv project that also lists ruff/black in a dependency group locks them
# in uv.lock. Renovate's lockfile maintenance moves uv.lock and nothing moves the py-tool.sh pins,
# so the hooks run one version and the .venv another. py-tool.sh now takes the version uv.lock
# locks, and keeps its own pin only as the fallback for a repo with no lock.
#
# Usage: bash py-tool.selftest.sh     exits non-zero on any failed assertion
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PY_TOOL="$HERE/../assets/py-tool.sh"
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
LOG="$SCRATCH/uvx.log"
STUB="$SCRATCH/uvx"
cat > "$STUB" << 'SH'
#!/usr/bin/env bash
printf '%s\n' "$1" > "$UVX_LOG"
SH
chmod +x "$STUB"
export UVX_LOG="$LOG"
cleanup() {
  rm -f "$STUB" "$LOG"
  # Each case directory is left for the OS to clear: it holds files the case wrote, not ones this
  # script can name one by one (ADR 0028).
}
trap cleanup EXIT

pin_of() { sed -n "s/^$1=\"\(.*\)\"$/\1/p" "$PY_TOOL"; }
RUFF_PIN="$(pin_of RUFF_VERSION)"
BLACK_PIN="$(pin_of BLACK_VERSION)"

# A uv.lock in the shape uv writes: one [[package]] table per package, name then version.
write_lock() { # dir
  cat > "$1/uv.lock" << 'TOML'
version = 1
revision = 3
requires-python = ">=3.12"

[[package]]
name = "black"
version = "26.10.1"
source = { registry = "https://pypi.org/simple" }
dependencies = [
    { name = "click" },
]

[[package]]
name = "click"
version = "8.3.0"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "demo"
version = "0.1.0"
source = { editable = "." }

[package.dev-dependencies]
lint = [
    { name = "black" },
    { name = "ruff" },
]

[package.metadata.requires-dev]
lint = [
    { name = "black", specifier = ">=26.10.1" },
    { name = "ruff", specifier = ">=0.17.6" },
]

[[package]]
name = "ruff"
version = "0.17.6"
source = { registry = "https://pypi.org/simple" }
TOML
}

new_case() { # -> prints a fresh case dir
  mktemp -d "$SCRATCH/case.XXXXXX"
}

echo "py-tool.sh with uv.lock locking the tool"
D="$(new_case)"
write_lock "$D"
chk "--spec ruff follows uv.lock" "ruff==0.17.6" "$(cd "$D" && bash "$PY_TOOL" --spec ruff)"
chk "--spec black follows uv.lock" "black==26.10.1" "$(cd "$D" && bash "$PY_TOOL" --spec black)"
(cd "$D" && PATH="$SCRATCH:$PATH" bash "$PY_TOOL" ruff --version)
chk "uvx runs the locked ruff" "ruff@0.17.6" "$(cat "$LOG" 2> /dev/null)"
# The other runners take the same resolved version. PATH holds only awk (all py-tool.sh needs
# besides builtins) plus, for the first case, a stub pipx, so no uv or pipx installed on the machine
# can answer: the pipx branch runs, then with no pipx the .venv branch runs.
mkdir -p "$SCRATCH/pipx-only" "$SCRATCH/min-bin" "$D/.venv/bin"
ln -s "$(command -v awk)" "$SCRATCH/min-bin/awk"
printf '#!/bin/sh\nprintf "%%s\\n" "$*" > "$UVX_LOG"\n' > "$SCRATCH/pipx-only/pipx"
chmod +x "$SCRATCH/pipx-only/pipx"
(cd "$D" && PATH="$SCRATCH/pipx-only:$SCRATCH/min-bin" "$BASH" "$PY_TOOL" ruff --version)
chk "pipx runs the locked ruff" "run --spec ruff==0.17.6 ruff --version" "$(cat "$LOG" 2> /dev/null)"
printf '#!/bin/sh\nprintf "venv %%s\\n" "$*" > "$UVX_LOG"\n' > "$D/.venv/bin/ruff"
chmod +x "$D/.venv/bin/ruff"
(cd "$D" && PATH="$SCRATCH/min-bin" "$BASH" "$PY_TOOL" ruff --version)
chk "with no uv and no pipx the .venv ruff runs" "venv --version" "$(cat "$LOG" 2> /dev/null)"
rm -f "$SCRATCH/pipx-only/pipx" "$SCRATCH/min-bin/awk" "$D/.venv/bin/ruff"
chk "sqlfluff not in the lock falls back to the pin" \
  "sqlfluff==$(pin_of SQLFLUFF_VERSION)" "$(cd "$D" && bash "$PY_TOOL" --spec sqlfluff)"

(cd "$D" && bash "$PY_TOOL" --spec click > /dev/null 2>&1)
chk "--spec on a package the lock holds but py-tool.sh does not know fails" 1 "$?"

echo "py-tool.sh with no uv.lock"
D="$(new_case)"
chk "--spec ruff uses the asset pin" "ruff==$RUFF_PIN" "$(cd "$D" && bash "$PY_TOOL" --spec ruff)"
chk "--spec black uses the asset pin" "black==$BLACK_PIN" "$(cd "$D" && bash "$PY_TOOL" --spec black)"
: > "$LOG"
(cd "$D" && PATH="$SCRATCH:$PATH" bash "$PY_TOOL" ruff --version)
chk "uvx runs the pinned ruff" "ruff@$RUFF_PIN" "$(cat "$LOG" 2> /dev/null)"

echo "py-tool.sh with a uv.lock that does not lock the tool"
D="$(new_case)"
printf 'version = 1\n\n[[package]]\nname = "demo"\nversion = "0.1.0"\n' > "$D/uv.lock"
chk "--spec ruff uses the asset pin" "ruff==$RUFF_PIN" "$(cd "$D" && bash "$PY_TOOL" --spec ruff)"

# The verifier: a repo whose uv.lock locks a lint tool must carry a py-tool.sh that follows it.
verify_level() { # dir id -> level of that finding, or "absent"
  (cd "$1" && bash "$VERIFY" --json 2> /dev/null) | python3 -c '
import json, sys
want = sys.argv[1]
doc = json.load(sys.stdin)
levels = [f["level"] for f in doc.get("findings", []) if f.get("id") == want]
print(levels[0] if levels else "absent")' "$2"
}
repo_with() { # py-tool-source -> prints a git repo with uv.lock and scripts/py-tool.sh
  local d
  d="$(new_case)"
  git -C "$d" init -q
  mkdir -p "$d/scripts"
  cp "$1" "$d/scripts/py-tool.sh"
  write_lock "$d"
  echo "$d"
}

echo "verify-project-tooling.sh"
D="$(repo_with "$PY_TOOL")"
chk "current py-tool.sh with a locking uv.lock passes" pass "$(verify_level "$D" python.lint_pins_follow_lock)"
# The shape shipped up to payload 8: pins only, nothing that reads uv.lock.
OLD="$SCRATCH/py-tool.old.sh"
printf '#!/usr/bin/env bash\nRUFF_VERSION="%s"\nBLACK_VERSION="%s"\n' "$RUFF_PIN" "$BLACK_PIN" > "$OLD"
D="$(repo_with "$OLD")"
chk "a py-tool.sh that ignores uv.lock fails" fail "$(verify_level "$D" python.lint_pins_follow_lock)"
D="$(new_case)"
git -C "$D" init -q
mkdir -p "$D/scripts"
cp "$OLD" "$D/scripts/py-tool.sh"
chk "no uv.lock — the check stays silent" absent "$(verify_level "$D" python.lint_pins_follow_lock)"
rm -f "$OLD"

echo
echo "py-tool selftest: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
