#!/usr/bin/env python3
# steer.py — tool-neutral decision core for the two pre-tool hooks, and the one definition of the
# cross-repo scope and the search tier.
#
#   grep_steer(command)   graph-first grep/find decision
#   read_nudge(target)    "prefer the graph over reading source" hint
#   steer.py --scope      one "alias<TAB>path<TAB>stale" line per readable sibling (cross-repo-scope.sh)
#   steer.py --tier       "keyword" | "local <model>" | "custom <label>"   (embed-provider.sh --tier)
#
# Both functions return the neutral shape that emit.py maps to each tool's hook JSON, or None:
#   {"context": ...}                              -> inject advice, allow the command
#   {"decision": "deny", "reason": .., "context": ..} -> block the command, answer inline
#
# Runs before every search and read, so: standard library only, Python 3.9 or later (macOS ships
# 3.9 as /usr/bin/python3), no process starts, and heavy modules are imported where they are used.
import json
import os
import sys

CRG = ".code-review-graph/graph.db"
GFY = "graphify-out/graph.json"
MERGED = "graphify-out/merged-graph.json"

SEARCH = ("grep", " rg ", "ripgrep", " find ", " fd ", " ack ", " ag ")
SEARCH_BINS = {"grep", "egrep", "fgrep", "rg", "ripgrep", "ag", "ack", "fd", "find"}
# The graph cannot index these, so a search that names one is never intercepted.
NON_CODE = (
    ".md .json .yml .yaml .log .jsonl .txt .csv .lock "
    "node_modules /.git/ /dist/ /build/ /.next/ /__pycache__/"
).split()
SOURCE = (
    ".py .js .ts .tsx .jsx .go .rs .java .rb .c .h .cpp .hpp .cc .cs .kt .swift .php .scala "
    ".lua .sh"
).split()


# ---- the graphs this repo may read -------------------------------------------------------------


def repo_root():
    """What `git rev-parse --show-toplevel` answers for a checkout or a worktree, or None."""
    d = os.path.realpath(os.getcwd())
    while not os.path.exists(os.path.join(d, ".git")):
        d, child = os.path.dirname(d), d
        if d == child:
            return None
    return d


def scope():
    """(alias, path, stale) of each in-scope sibling whose graph can answer; [] when there is none.

    The source is the ledger that register-cross-repo-graph writes. It is already absolute, so a
    hook never resolves the .graph-repos.json cascade. Two rules this must not get wrong:

    - The ledger ACCUMULATES. An alias that left the scope stays in crg_registered until --prune,
      so filter by in_scope_aliases, or the hook reads a repo the AGENTS.md fence has dropped.
    - Skip a sibling with no graph.db. It cannot answer, and the AGENTS.md block leaves it out too.

    A ledger of the wrong shape costs the siblings only: the local graph still answers.
    """
    root = repo_root()
    if not root:
        return []
    ledger_path = os.path.join(root, ".code-review-graph", "cross-repo-state.json")
    try:
        with open(ledger_path, encoding="utf-8") as f:
            ledger = json.load(f)
        allowed = set(ledger.get("in_scope_aliases") or [])
        siblings = [
            (repo["alias"], repo["path"], os.path.join(repo["path"], CRG))
            for repo in ledger.get("crg_registered") or []
            if repo.get("alias") and repo["alias"] in allowed and repo.get("path")
        ]
    except (OSError, ValueError, TypeError, AttributeError):
        return []
    found = []
    for alias, path, db in siblings:
        if not os.path.exists(db):
            continue
        # Stale means that a commit landed after the graph was built, so an answer may be wrong.
        # When we cannot tell, call it fresh: silence must never turn into a block.
        try:
            head = os.path.getmtime(os.path.join(path, ".git", "HEAD"))
            stale = head > os.path.getmtime(db)
        except OSError:
            stale = False
        found.append((alias, path, stale))
    return found


def aimed_at(tokens, siblings):
    """(alias, stale) of the sibling that a token points INTO, or ("", False)."""
    for tok in tokens:
        p = os.path.realpath(os.path.join(os.getcwd(), os.path.expanduser(tok)))
        for alias, path, stale in siblings:
            root = os.path.realpath(path)
            if p == root or p.startswith(root + os.sep):
                return alias, stale
    return "", False


def connect(path):
    """Read-only connection, or None when the graph cannot be read.

    Plain mode=ro comes first: it is the only variant that is correct on a WAL graph, because
    immutable=1 ignores the -wal file. immutable=1 is the fallback for a hot rollback journal,
    where a read-only open fails. The refresh is such a writer and runs on every turn.
    """
    import sqlite3

    for extra in ("", "&immutable=1"):
        try:
            c = sqlite3.connect(f"file:{path}?mode=ro{extra}", uri=True, timeout=3)
            c.execute("SELECT count(*) FROM sqlite_master").fetchone()
            return c
        except sqlite3.Error:
            continue
    return None


def tier(c):
    """(kind, label) of the vectors already in the graph: what the READ path will get.

    kind is keyword (no vectors), local (CRG's built-in provider) or custom (an external one). The
    label is the recorded MODEL, never a vendor guessed from a port: another server can bind the
    same port. The endpoint host is the fallback when no model was recorded.
    """
    row = None
    if c is not None:
        try:
            row = c.execute(
                "SELECT provider, count(*) FROM embeddings GROUP BY provider "
                "ORDER BY count(*) DESC LIMIT 1"
            ).fetchone()
        except Exception:
            row = None
    if not row or not row[0] or not row[1]:
        return "keyword", ""
    # "openai:qwen3-embedding@http://localhost:11434"
    bare, _, detail = row[0].partition(":")
    if bare == "local":
        return "local", detail or "-"
    model, _, endpoint = detail.partition("@")
    if model or not endpoint:
        return "custom", model or bare
    from urllib.parse import urlparse

    try:
        return "custom", urlparse(endpoint).hostname or endpoint
    except ValueError:  # malformed port in the recorded endpoint
        return "custom", endpoint


def query_crg(c, pattern, tag="crg"):
    """Definitions by name (FTS5, then LIKE) and their call sites, as display lines."""
    if c is None:
        return []
    try:
        try:
            rows = c.execute(
                "SELECT n.kind,n.name,n.file_path,n.line_start "
                "FROM nodes_fts f JOIN nodes n ON n.id=f.rowid "
                "WHERE nodes_fts MATCH ? LIMIT 5",
                (pattern,),
            ).fetchall()
        except Exception:
            rows = []
        if not rows:
            rows = c.execute(
                "SELECT kind,name,file_path,line_start FROM nodes WHERE name LIKE ? LIMIT 5",
                (f"%{pattern}%",),
            ).fetchall()
        # An answer that REPLACES a grep must be as complete as the grep: a rename also needs the
        # call sites. target_qualified is "<file>::<symbol>", so anchor on "::<symbol>" first
        # ('::total' does not match 'subtotal'), then fall back to a substring.
        edges = (
            "SELECT kind,source_qualified,file_path,line FROM edges "
            "WHERE kind IN ('CALLS','IMPORTS_FROM') AND "
        )
        try:
            callers = c.execute(
                edges + "(target_qualified = ? OR target_qualified LIKE ?) LIMIT 10",
                (pattern, f"%::{pattern}"),
            ).fetchall()
            if not callers:
                callers = c.execute(
                    edges + "target_qualified LIKE ? LIMIT 10", (f"%{pattern}%",)
                ).fetchall()
        except Exception:
            callers = []
    except Exception:
        return []
    return [f"[{tag}] {k}  {n}  -> {p}:{ln}" for k, n, p, ln in rows] + [
        f"[{tag}] CALLER  {s} ({k})  -> {p}:{ln}" for k, s, p, ln in callers
    ]


def query_gfy(pattern):
    """Up to five graphify nodes whose label or id contains the pattern, as display lines."""
    needle, found = pattern.lower(), []
    try:
        with open(GFY, encoding="utf-8") as f:
            nodes = json.load(f).get("nodes", [])
        for n in nodes:
            label = str(n.get("label", ""))
            if needle in label.lower() or needle in str(n.get("id", "")).lower():
                where = n.get("source_location", "") or n.get("line", "")
                found.append(
                    f"[graphify] {n.get('file_type', 'node')}  {label}  "
                    f"-> {n.get('source_file', '')}:{where}"
                )
                if len(found) == 5:
                    break
    except Exception:
        return found
    return found


# ---- grep steer --------------------------------------------------------------------------------


def words(cmd):
    """What shlex.split returns, but only up to a quote that never closes.

    A valid command can hold one, such as the apostrophe in a trailing comment. The words before it
    are still read correctly.
    """
    import shlex

    lexer = shlex.shlex(cmd, posix=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    found = []
    try:
        for word in lexer:
            found.append(word)
    except ValueError:
        pass
    return found


def search_term(parts):
    """The first word after the search command that is not a flag, a path or very short."""
    start = next(
        (i for i, p in enumerate(parts) if p.rsplit("/", 1)[-1] in SEARCH_BINS), None
    )
    if start is None:
        return ""
    for p in parts[start + 1 :]:
        if not p.startswith("-") and len(p) > 2 and "/" not in p:
            return p[:60].rstrip("\n")
    return ""


def first_this_hour():
    """Take this repo's one allowance for the hour. True when nobody took it yet.

    $GRAPH_STEER_CACHE moves the slot directory, so that a verifier can fire the real hook without
    spending the operator's allowance: without it, a check denied the user's next real grep.
    """
    import hashlib
    import time

    # The logical directory, as the shell reports it, so the slot is the same through a symlink.
    cwd = os.environ.get("PWD") or ""
    try:
        if not os.path.samefile(cwd, "."):
            cwd = os.getcwd()
    except OSError:
        cwd = os.getcwd()
    # The key only names a file. hook.py's callers and the graders derive the same name.
    key = hashlib.md5(os.fsencode(cwd), usedforsecurity=False).hexdigest()[:8]
    cache = os.environ.get("GRAPH_STEER_CACHE") or os.path.join(
        os.path.expanduser("~"), ".cache", "graph-steer-hook"
    )
    hour = time.strftime("%Y%m%d%H")
    slot = os.path.join(cache, f"first-{key}-{hour}")
    try:
        os.makedirs(cache, exist_ok=True)
        with open(slot, "x", encoding="utf-8"):
            pass
    except OSError:  # the slot is taken, or the cache cannot be written
        return not os.path.exists(slot)
    # Sweep the slots of earlier hours, or the directory grows without bound. This comes after the
    # slot exists: a parallel call may remove a file first, and that must not cost the slot.
    try:
        for name in os.listdir(cache):
            if name.startswith("first-") and not name.endswith(f"-{hour}"):
                os.remove(os.path.join(cache, name))
    except OSError:
        pass
    return True


def deny(text):
    return {"decision": "deny", "reason": text, "context": text}


def grep_steer(cmd):
    """Decision ladder, first match wins:

    1. Not a search command (grep/rg/find/fd/ack/ag)   -> pass silently
    2. Command contains --graph-tried                  -> pass silently (explicit override)
    3. Target is non-code (.md/.json/.yml/.log/...)    -> pass silently
    4. No graph at all (local, or an in-scope sibling) -> pass silently
    5. A graph can answer, one allowance per repo per hour:
         a. first grep + hit  -> inject the answer, ALLOW (one-shot lesson)
         b. first grep + miss -> ALLOW, suggest the right tool for next time
         c. later grep + hit  -> DENY with the answer inline (kills the retry loop)
         d. later grep + miss -> pass silently

    The local graph AND every in-scope sibling are searched. Without the siblings, a grep into
    another checkout missed the local graph, and a miss reads as "the graph cannot help".
    """
    if not any(s in f" {cmd} " for s in SEARCH):
        return None
    if "--graph-tried" in cmd or any(s in cmd for s in NON_CODE):
        return None
    have_crg, have_gfy = os.path.isfile(CRG), os.path.isfile(GFY)
    siblings = scope()
    if not (have_crg or have_gfy or siblings):
        return None

    parts = words(cmd)
    pattern = search_term(parts)
    if not pattern:
        return None

    crg = connect(CRG) if have_crg else None
    local = query_crg(crg, pattern)
    # Parsing graph.json is most of a denied call (about 80 ms at 17 MB), so read it only when the
    # code graph has no answer.
    if have_gfy and not local:
        local = query_gfy(pattern)
    target, stale = "", False
    from_siblings = []
    if siblings:
        target, stale = aimed_at((t for t in parts if t[:1] != "-"), siblings)
        for alias, path, _ in siblings:
            from_siblings += query_crg(connect(os.path.join(path, CRG)), pattern, alias)

    # Every answer here is a NAME match, so it is labelled keyword. When the graph also carries
    # vectors, name the richer tier instead of posing as the ceiling.
    kind, label = tier(crg)
    nudge = ""
    if kind != "keyword":
        pin = ', provider="openai", model="..."' if kind == "custom" else ""
        nudge = (
            f"Vector tier available: {kind} ({label}). For meaning-based lookup, "
            f"semantic_search_nodes_tool(query='{pattern}'{pin}) beats this name match.\n"
        )

    note = ""
    if target and stale:
        note = (
            f"WARNING: the '{target}' graph predates its latest commit — it may be missing or "
            "misreporting recent changes (e.g. a renamed symbol). Refresh in that repo first: "
            "code-review-graph update. Not blocking this grep — a stale graph must inform, "
            "never block.\n"
        )

    tools = []
    if target or from_siblings:
        tools.append(f"cross_repo_search_tool(query='{pattern}')")
        if os.path.isfile(MERGED):
            tools.append(f"graphify query '{pattern}' --graph {MERGED}")
    if not target:
        if have_crg:
            tools.append(f"semantic_search_nodes_tool(query='{pattern}')")
        if have_gfy:
            tools.append(f"graphify query '{pattern}' --graph {GFY}")
    hint = " or ".join(tools)

    if first_this_hour():
        answer = "\n".join(local + from_siblings)
        if answer:
            return {
                "context": f"{note}Knowledge graph pre-answer for '{pattern}' [search tier: "
                f"keyword]:\n{answer}\n\n{nudge}If that's enough, skip the grep. Allowing this "
                "one (one-shot). Repeat code-symbol greps get denied when the graph can answer. "
                "Bypass anytime: append --graph-tried."
            }
        return {
            "context": f"No graph hit for '{pattern}' [search tier: keyword] — grep proceeding "
            f"(one-shot). {nudge}Next time try: {hint}. Append --graph-tried to bypass "
            "permanently."
        }

    # Deny only on the answer the agent was reaching for. A command that points INTO a sibling is
    # denied by that sibling alone, never by local hits. A STALE sibling informs and never blocks:
    # its graph can name a symbol that a rename has deleted.
    if target and from_siblings and not stale:
        answer = "\n".join(from_siblings)
        # Across the boundary the only exposed tool matches names, so an answer without call sites
        # is not a usage list and must not claim that the question is settled.
        if " CALLER  " in answer:
            return deny(
                f"The '{target}' graph already has this [search tier: keyword] — definition and "
                f"its call sites below, no grep/retry needed:\n\n{answer}\n\nUse: {hint}. "
                "Append --graph-tried to override."
            )
        return {
            "context": f"The '{target}' graph has a definition match for '{pattern}' [search "
            "tier: keyword] but no indexed call sites — this is not a full usage list, so the "
            f"grep is not redundant:\n\n{answer}\n\nUse: {hint} to widen, or append "
            "--graph-tried to grep anyway."
        }
    if local and not target:
        answer = "\n".join(local)
        return deny(
            "The knowledge graph already has this [search tier: keyword] — no grep/retry "
            f"needed:\n\n{answer}\n\n{nudge}Use: {hint}. Append --graph-tried to override."
        )
    # A sibling matched a broad local grep, or the sibling the command points into is stale. The
    # agent may want the local call sites, so advise.
    if from_siblings:
        answer = "\n".join(from_siblings)
        return {
            "context": f"{note}An in-scope sibling repo's graph has '{pattern}' [search tier: "
            f"keyword]:\n\n{answer}\n\nUse: {hint}."
        }
    return None


# ---- read nudge --------------------------------------------------------------------------------


def read_nudge(target):
    """Advice when the target is a SOURCE file and a graph exists. It never blocks a read."""
    t = target.lower().replace("\\", "/")
    if "graphify-out/" in t or ".code-review-graph/" in t:
        return None
    if not any(ext in t for ext in SOURCE):
        return None
    # Reading INTO a sibling: the single-repo tools cannot answer, so name the one that can.
    alias, stale = aimed_at(target.split(), scope())
    if alias:
        hint = (
            f"cross_repo_search_tool (the '{alias}' repo's own graph — this repo's tools do not "
            "span it)"
        )
        if stale:
            hint += (
                "; NOTE: that graph predates its latest commit — refresh it in that repo "
                "(code-review-graph update) before trusting the result"
            )
    else:
        tools = []
        if os.path.isfile(CRG):
            tools.append(
                "semantic_search_nodes_tool / query_graph_tool / get_impact_radius_tool"
            )
        if os.path.isfile(GFY):
            tools.append(f"graphify query/explain/path --graph {GFY}")
        if not tools:
            return None
        hint = " or ".join(tools)
    return {
        "context": f"For codebase questions prefer {hint} over reading source files one by one. "
        "Read raw files to modify or debug specific code."
    }


if __name__ == "__main__":
    if "--scope" in sys.argv:
        for name, where, old in scope():
            print(f"{name}\t{where}\t{int(old)}")
    elif "--tier" in sys.argv:
        print(" ".join(tier(connect(CRG) if os.path.isfile(CRG) else None)).strip())
