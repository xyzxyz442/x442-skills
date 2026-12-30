#!/usr/bin/env bash
# py-tool.selftest.sh — behaviour of assets/py-tool.sh against a uv.lock, and the verifier check
# that catches an install whose py-tool.sh ignores the lock.
#
# Offline and LLM-free: no real uv or tool is run. Each run gets a PATH that holds only awk and,
# per case, a stub `uvx` or `uv` that records the arguments it was handed. Which runner is called,
# with which version, is the one thing py-tool.sh decides. Nothing installed on the machine can
# answer instead, so a run with neither stub proves py-tool.sh has no runner but uv.
#
# The defect this guards: a uv project that also lists ruff/black in a dependency group locks them
# in uv.lock. Renovate's lockfile maintenance moves uv.lock and nothing moves the py-tool.sh pins,
# so the hooks run one version and the .venv another. py-tool.sh now takes the version uv.lock
# locks, and keeps its own pin only as the fallback for a repo with no lock. Since payload 10 it runs
# tools through uv only: no pipx and no pip-built .venv.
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
LOG="$SCRATCH/runner.log"
export RUNNER_LOG="$LOG"
mkdir -p "$SCRATCH/uvx-bin" "$SCRATCH/uv-bin" "$SCRATCH/min-bin"
UVX_STUB="$SCRATCH/uvx-bin/uvx"
UV_STUB="$SCRATCH/uv-bin/uv"
AWK_LINK="$SCRATCH/min-bin/awk"
for stub in "$UVX_STUB" "$UV_STUB"; do
  printf '#!/bin/sh\nprintf "%%s %%s\\n" "${0##*/}" "$*" > "$RUNNER_LOG"\n' > "$stub"
  chmod +x "$stub"
done
ln -s "$(command -v awk)" "$AWK_LINK"
cleanup() {
  rm -f "$UVX_STUB" "$UV_STUB" "$AWK_LINK" "$LOG"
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

# run_in DIR BIN-DIR TOOL ARGS... -> what the runner was handed, or "none" when nothing ran.
run_in() {
  local dir="$1" bin="$2"
  shift 2
  : > "$LOG"
  (cd "$dir" && PATH="$bin:$SCRATCH/min-bin" "$BASH" "$PY_TOOL" "$@" > /dev/null 2>&1)
  if [ -s "$LOG" ]; then cat "$LOG"; else echo none; fi
}

echo "py-tool.sh with uv.lock locking the tool"
D="$(new_case)"
write_lock "$D"
chk "uvx runs the locked ruff" "uvx ruff@0.17.6 --version" "$(run_in "$D" "$SCRATCH/uvx-bin" ruff --version)"
chk "uvx runs the locked black" "uvx black@26.10.1 --check ." "$(run_in "$D" "$SCRATCH/uvx-bin" black --check .)"
chk "with only uv, uv tool run runs the locked ruff" "uv tool run ruff@0.17.6 --version" \
  "$(run_in "$D" "$SCRATCH/uv-bin" ruff --version)"
chk "sqlfluff not in the lock falls back to the pin" "uvx sqlfluff@$(pin_of SQLFLUFF_VERSION) --version" \
  "$(run_in "$D" "$SCRATCH/uvx-bin" sqlfluff --version)"
chk "a package the lock holds but py-tool.sh does not know runs nothing" none \
  "$(run_in "$D" "$SCRATCH/uvx-bin" click --version)"
(cd "$D" && PATH="$SCRATCH/uvx-bin:$SCRATCH/min-bin" "$BASH" "$PY_TOOL" click --version > /dev/null 2>&1)
chk "and it exits 1" 1 "$?"

echo "py-tool.sh with no uv on PATH"
mkdir -p "$D/.venv/bin"
VENV_RUFF="$D/.venv/bin/ruff"
printf '#!/bin/sh\nprintf "venv %%s\\n" "$*" > "$RUNNER_LOG"\n' > "$VENV_RUFF"
chmod +x "$VENV_RUFF"
chk "a .venv ruff is never used as a runner" none "$(run_in "$D" "$SCRATCH/no-such-bin" ruff --version)"
rm -f "$VENV_RUFF"
OUT="$(cd "$D" && PATH="$SCRATCH/min-bin" "$BASH" "$PY_TOOL" ruff --version 2>&1)"
chk "it exits 1" 1 "$?"
case "$OUT" in *astral.sh/uv/install.sh*) HINT=yes ;; *) HINT=no ;; esac
chk "and prints the uv install command" yes "$HINT"
case "$OUT" in *pipx* | *pip\ * | *virtualenv*) PIPHINT=yes ;; *) PIPHINT=no ;; esac
chk "and suggests no pip, pipx or virtualenv" no "$PIPHINT"
(cd "$D" && PATH="$SCRATCH/uvx-bin:$SCRATCH/min-bin" "$BASH" "$PY_TOOL" --spec ruff > /dev/null 2>&1)
chk "--spec, which only fed the pip .venv, is refused as an unknown option" 1 "$?"

echo "py-tool.sh with no uv.lock"
D="$(new_case)"
chk "uvx runs the pinned ruff" "uvx ruff@$RUFF_PIN --version" "$(run_in "$D" "$SCRATCH/uvx-bin" ruff --version)"
chk "uvx runs the pinned black" "uvx black@$BLACK_PIN --version" "$(run_in "$D" "$SCRATCH/uvx-bin" black --version)"

echo "py-tool.sh with a uv.lock that does not lock the tool"
D="$(new_case)"
printf 'version = 1\n\n[[package]]\nname = "demo"\nversion = "0.1.0"\n' > "$D/uv.lock"
chk "uvx runs the pinned ruff" "uvx ruff@$RUFF_PIN --version" "$(run_in "$D" "$SCRATCH/uvx-bin" ruff --version)"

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

# The uv migration advisories. A Python project still managed by pip, pip-tools, Pipenv or Poetry,
# and a CI workflow that installs Python tools with pip or pipx, each draw a warning that points at
# the skill's migration prompt. Both are advisory: the level is warn, never fail.
verify_message() { # dir id -> the message of that finding, or "absent"
  (cd "$1" && bash "$VERIFY" --json 2> /dev/null) | python3 -c '
import json, sys
want = sys.argv[1]
doc = json.load(sys.stdin)
msgs = [f["message"] for f in doc.get("findings", []) if f.get("id") == want]
print(msgs[0] if msgs else "absent")' "$2"
}
git_case() { # -> prints a fresh git repo
  local d
  d="$(new_case)"
  git -C "$d" init -q
  echo "$d"
}

echo "verify-project-tooling.sh — uv migration"
D="$(git_case)"
printf 'requests==2.32.3\n' > "$D/requirements.txt"
printf 'import requests\n' > "$D/app.py"
chk "a requirements.txt project with no uv.lock warns" warn "$(verify_level "$D" python.uv_project)"
case "$(verify_message "$D" python.uv_project)" in *requirements.txt*) NAMED=yes ;; *) NAMED=no ;; esac
chk "and the warning names what it found" yes "$NAMED"
D="$(git_case)"
printf '[tool.poetry]\nname = "demo"\n' > "$D/pyproject.toml"
chk "a Poetry project warns" warn "$(verify_level "$D" python.uv_project)"
D="$(git_case)"
printf '[packages]\nrequests = "*"\n' > "$D/Pipfile"
chk "a Pipenv project warns" warn "$(verify_level "$D" python.uv_project)"
D="$(git_case)"
printf '[project]\nname = "demo"\nversion = "0.1.0"\n' > "$D/pyproject.toml"
printf 'version = 1\n' > "$D/uv.lock"
printf 'requests==2.32.3\n' > "$D/requirements.txt"
chk "a uv project with an exported requirements.txt passes" pass "$(verify_level "$D" python.uv_project)"
D="$(git_case)"
chk "a repo with no Python stays silent" absent "$(verify_level "$D" python.uv_project)"
D2="$(git_case)"
printf '[flake8]\nmax-line-length = 100\n' > "$D2/setup.cfg"
printf 'ruff==0.15.0\n' > "$D2/requirements-docs.txt"
chk "setup.cfg and requirements in a repo with no Python stay silent" absent "$(verify_level "$D2" python.uv_project)"
printf 'print(1)\n' > "$D2/tool.py"
chk "the same files beside Python code warn" warn "$(verify_level "$D2" python.uv_project)"
D2="$(git_case)"
printf '[project]\nname = "demo"\n\n[tool.pdm]\n' > "$D2/pyproject.toml"
printf 'requests==2.32.3\n' > "$D2/requirements.txt"
chk "a PDM project is left alone" absent "$(verify_level "$D2" python.uv_project)"
D2="$(git_case)"
mkdir -p "$D2/scripts"
printf '#!/usr/bin/env bash\nexec pipx run --spec "$tool==$version" "$tool" "$@"\n' > "$D2/scripts/py-tool.sh"
chk "a py-tool.sh that still runs pipx warns" warn "$(verify_level "$D2" python.uv_runner)"
cp "$PY_TOOL" "$D2/scripts/py-tool.sh"
chk "the current py-tool.sh passes" pass "$(verify_level "$D2" python.uv_runner)"

mkdir -p "$D/.github/workflows"
WF="$D/.github/workflows/ci.yml"
printf 'jobs:\n  t:\n    steps:\n      - uses: actions/setup-python@v5\n      - run: pip install -r requirements.txt\n' > "$WF"
chk "a workflow that installs with pip warns" warn "$(verify_level "$D" ci.python_uv)"
printf 'jobs:\n  t:\n    steps:\n      - run: pipx run ruff check .\n' > "$WF"
chk "a workflow that runs pipx warns" warn "$(verify_level "$D" ci.python_uv)"
printf 'jobs:\n  t:\n    steps:\n      - uses: astral-sh/setup-uv@v6\n      - run: uv sync --locked\n' > "$WF"
chk "a workflow on setup-uv passes" pass "$(verify_level "$D" ci.python_uv)"
printf 'jobs:\n  t:\n    steps:\n      - run: npm ci\n' > "$WF"
chk "a workflow with no Python stays silent" absent "$(verify_level "$D" ci.python_uv)"
printf 'jobs:\n  t:\n    steps:\n      - run: uv pip install -r requirements.txt\n' > "$WF"
chk "uv pip install is uv, not pip" absent "$(verify_level "$D" ci.python_uv)"
printf 'jobs:\n  t:\n    steps:\n      # no pip install here\n      - run: npm ci\n' > "$WF"
chk "a pip install in a comment is ignored" absent "$(verify_level "$D" ci.python_uv)"
printf 'jobs:\n  t:\n    steps:\n      - uses: astral-sh/setup-uv@v6\n      - run: pip install ruff\n' > "$WF"
chk "a pip install beside setup-uv still warns" warn "$(verify_level "$D" ci.python_uv)"
printf 'jobs:\n  t:\n    steps:\n      - uses: actions/setup-python@v5\n      - uses: astral-sh/setup-uv@v6\n      - run: uv sync --locked\n' > "$WF"
chk "setup-python beside setup-uv passes" pass "$(verify_level "$D" ci.python_uv)"
printf 'jobs:\n  t:\n    steps:\n      - run: poetry install\n' > "$WF"
chk "a poetry install in CI warns" warn "$(verify_level "$D" ci.python_uv)"
printf 'jobs:\n  t:\n    steps:\n      - run: pipenv install --dev\n' > "$WF"
chk "a pipenv install in CI warns" warn "$(verify_level "$D" ci.python_uv)"
# A workflow that no pipe can hold: through a pipe into `grep -q` the verifier loses each match.
FILLER="$(awk 'BEGIN { for (i = 0; i < 24000; i++) print "      - run: npm ci" }')"
printf 'jobs:\n  t:\n    steps:\n      - uses: astral-sh/setup-uv@v6\n%s\n' "$FILLER" > "$WF"
chk "setup-uv is found in a large workflow" pass "$(verify_level "$D" ci.python_uv)"
printf 'jobs:\n  t:\n    steps:\n      - run: pip install ruff\n%s\n' "$FILLER" > "$WF"
chk "a pip install is found in a large workflow" warn "$(verify_level "$D" ci.python_uv)"
printf 'jobs:\n  t:\n    steps:\n      - uses: actions/setup-python@v5\n%s\n' "$FILLER" > "$WF"
chk "setup-python is found in a large workflow" warn "$(verify_level "$D" ci.python_uv)"
rm -f "$WF"

echo
echo "py-tool selftest: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
