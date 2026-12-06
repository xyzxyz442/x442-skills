#!/usr/bin/env bash
# embed-provider.sh — resolve which code-review-graph embedding provider this repo should use.
#
# Embeddings are an OPT-IN tier. `semantic_search_nodes_tool` falls back to keyword search when
# the embeddings table is empty (see CRG embeddings.py::semantic_search), so a repo with no
# provider configured is a supported state, not a broken one. Calling `code-review-graph embed`
# without a provider is a hard error that the refresh hooks would swallow into /dev/null, so we
# resolve first and skip cleanly instead.
#
# Modes:
#   (no args)  print the provider name to stdout, or nothing at all. Always exits 0.
#   --run      resolve, and if a provider is configured, exec the embed with the repo's env.
#
# Never imports torch: the "already embedded?" check is a read-only sqlite query. CRG's own
# provider lookup imports sentence_transformers merely to test availability, which is the cost
# this script exists to avoid on every turn and every commit.
set -uo pipefail

CFG=".code-review-graph/embed.env"
DB=".code-review-graph/graph.db"

# Repo-local config, not shell config. A post-commit hook fired from a GUI git client inherits
# no shell rc, so CRG_OPENAI_* has to live with the repo or cloud vectors silently go stale.
# `set -a` exports what we source, so an exec'd `code-review-graph embed` inherits it.
load_env() {
  [ -f "$CFG" ] || return 0
  set -a
  # shellcheck disable=SC1090
  . "$CFG"
  set +a
}

# Provider recorded in the embeddings table, reduced to a bare name `--provider` accepts.
# The column stores an endpoint-aware identity ("local:all-MiniLM-L6-v2",
# "openai:qwen3-embedding@http://localhost:11434"), not a bare provider.
recorded_provider() {
  [ -f "$DB" ] || return 0
  python3 -I - "$DB" << 'PY' 2> /dev/null
import sqlite3, sys


# Open the graph for a STATUS PROBE, degrading only as far as necessary.
#
# Plain mode=ro is tried first and is what almost always answers. It is kept first because it is
# the only one that is correct on a WAL database: immutable=1 tells SQLite the file cannot change,
# so it ignores the -wal file entirely and reports whatever was last checkpointed — on a freshly
# built graph that can be zero rows, or no tables at all.
#
# immutable=1 is the fallback for the one case ro cannot serve: a database needing journal
# rollback. CRG writes graph.db in `delete` journal mode on some repos, and SQLite refuses a
# read-only connection against a hot journal (CANTOPEN) — the refresh is exactly such a writer and
# runs every turn and every commit. immutable skips locking and recovery, so the probe answers
# from the main file instead of failing into the caller's except and reporting "no vectors".
#
# The sqlite_master read forces the open/recovery path, so a failure surfaces here where it can be
# retried rather than at the first real query.
def probe_connect(path, timeout=2):
    for extra in ("", "&immutable=1"):
        try:
            c = sqlite3.connect("file:%s?mode=ro%s" % (path, extra), uri=True, timeout=timeout)
            c.execute("SELECT count(*) FROM sqlite_master").fetchone()
            return c
        except sqlite3.Error:
            continue
    raise sqlite3.OperationalError("graph db unreadable")


try:
    c = probe_connect(sys.argv[1])
    row = c.execute(
        "SELECT provider FROM embeddings GROUP BY provider ORDER BY count(*) DESC LIMIT 1"
    ).fetchone()
    print(row[0].split(":", 1)[0] if row and row[0] else "")
except Exception:
    pass
PY
}

# Search tier the READ path (semantic_search_nodes_tool) will actually get, judged from the vectors
# ALREADY in the graph — independent of the write-side resolve() above. Prints one space-separated
# line consumers (grep-steer, session-context) render as a per-search marker:
#   keyword           no vectors — semantic_search falls back to name matching (the floor)
#   local  <model>    vectors from CRG's built-in sentence-transformers provider (read by default)
#   custom <label>    vectors from an external / OpenAI-compatible provider (ollama, hosted)
# The custom label names the well-known local server behind the endpoint's port ("ollama" for
# :11434, "lmstudio" for :1234), else the endpoint host, else the model — a hint for the agent, not
# something it must parse. Preference order at setup is custom > local > keyword (resolve() above
# already writes custom-first); this only reports what is live now.
recorded_tier() {
  [ -f "$DB" ] || {
    printf 'keyword\n'
    return 0
  }
  python3 -I - "$DB" << 'PY' 2> /dev/null || printf 'keyword\n'
import sqlite3, sys
from urllib.parse import urlparse


# See recorded_provider above: ro first (correct on WAL), immutable=1 only when a hot rollback
# journal makes a read-only open impossible.
def probe_connect(path, timeout=2):
    for extra in ("", "&immutable=1"):
        try:
            c = sqlite3.connect("file:%s?mode=ro%s" % (path, extra), uri=True, timeout=timeout)
            c.execute("SELECT count(*) FROM sqlite_master").fetchone()
            return c
        except sqlite3.Error:
            continue
    raise sqlite3.OperationalError("graph db unreadable")


try:
    c = probe_connect(sys.argv[1])
    row = c.execute(
        "SELECT provider, count(*) FROM embeddings GROUP BY provider "
        "ORDER BY count(*) DESC LIMIT 1"
    ).fetchone()
except Exception:
    row = None
if not row or not row[0] or not row[1]:
    print("keyword"); raise SystemExit
bare, _, detail = row[0].partition(":")   # "openai:qwen3-embedding@http://localhost:11434"
if bare == "local":
    print("local " + (detail or "-")); raise SystemExit
# The MODEL, never the vendor. A port number is not an identity: naming :1234 "lmstudio" is a
# guess printed as a fact, and it is wrong for everything else that binds the same port — while
# the model is recorded, is what actually determines retrieval quality, and is what an agent
# would want to know. Fall back to the endpoint host only when no model was recorded.
model, _, endpoint = detail.partition("@")
if model:
    label = model
elif endpoint:
    try:
        label = urlparse(endpoint).hostname or endpoint
    except ValueError:  # malformed port in the recorded endpoint
        label = endpoint
else:
    label = bare
print("custom " + label)
PY
}

resolve() {
  load_env

  # An EXPLICIT provider wins, whatever it names. We deliberately keep no list of valid names:
  # CRG owns that list (embeddings.py::_VALID_PROVIDERS) and grows it, and the copy that used to
  # live here had already fallen a release behind — a repo configured with a provider missing from
  # our copy resolved to nothing, this script exited 0, and the vectors rotted to keyword mode
  # without a word. Passing an unknown name through costs one failed embed; keeping a stale copy
  # costs silence. The name is REPORTED, not validated, in embed-health.sh, which runs at session
  # start where output is actually visible — unlike here, where the refresh hook sends stderr to
  # /dev/null.
  if [ -n "${CRG_EMBEDDING_PROVIDER:-}" ]; then
    printf '%s' "$CRG_EMBEDDING_PROVIDER"
    return 0
  fi

  # The OpenAI-compatible trio is the one thing we infer, and only because it mirrors CRG's own
  # no-provider default (embeddings.py::resolve) and because these three variables are config WE
  # wrote — setup-embeddings.sh is the only thing that puts them in embed.env.
  if [ -n "${CRG_OPENAI_BASE_URL:-}" ] && [ -n "${CRG_OPENAI_API_KEY:-}" ] && [ -n "${CRG_OPENAI_MODEL:-}" ]; then
    printf 'openai'
    return 0
  fi

  # NOTHING is inferred from a bare cloud API key. This used to read GOOGLE_API_KEY / MINIMAX_API_KEY
  # and select that provider, which was a consent defect, not a convenience: CRG requires EXPLICIT
  # opt-in for its cloud providers and emits a one-time egress warning before using one, and the
  # refresh hook runs this under `nohup ... > /dev/null 2>&1`, so that warning could never reach
  # anyone. A developer with GOOGLE_API_KEY exported for an unrelated service got their source
  # shipped to a cloud embedding API on every commit, billed to them, silently. Selecting a cloud
  # provider now requires saying so in CRG_EMBEDDING_PROVIDER.

  # Auto-keep-fresh: a repo embedded earlier keeps its vectors current with no config. Only
  # `local` qualifies — the cloud providers raise ValueError when their env vars are absent,
  # so a recorded `openai:` with no embed.env must skip rather than crash on every turn.
  [ "$(recorded_provider)" = "local" ] && printf 'local'
  return 0
}

# Read-path tier report needs no write-side resolve — it only inspects recorded vectors.
if [ "${1:-}" = "--tier" ]; then
  recorded_tier
  exit 0
fi

PROV="$(resolve)"

if [ "${1:-}" != "--run" ]; then
  [ -n "$PROV" ] && printf '%s\n' "$PROV"
  exit 0
fi

command -v code-review-graph > /dev/null 2>&1 || exit 0
[ -n "$PROV" ] || exit 0
load_env
exec code-review-graph embed --provider "$PROV"
