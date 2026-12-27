#!/usr/bin/env bash
# retro-evidence.selftest.sh — every rule of retro-evidence.py is seen to fail on a planted case.
#
# Offline and LLM-free. Each test builds a board section by hand in a scratch folder (and a scratch
# git repo where it needs commits), runs retro-evidence.py with --json, and asserts on the output.
# The scratch tree lives under mktemp -d and is left for the OS.
#
# Usage: bash retro-evidence.selftest.sh     exits non-zero on any failed test
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
EVID="$HERE/retro-evidence.py"

# A hook (pre-commit) exports these, and they would point every scratch repo at the real one.
unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_PREFIX GIT_COMMON_DIR
# Keep the scratch repos off the developer's own git config.
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

SCRATCH="$(mktemp -d)"
# The default audit folder lives under HOME. Point it at the scratch tree.
export HOME="$SCRATCH/home"
mkdir -p "$HOME"
NOAUDIT="$SCRATCH/no-audit"

PASS=0
FAIL=0
ok() { # name
  PASS=$((PASS + 1))
  printf 'ok %s\n' "$1"
}
bad() { # name why
  FAIL=$((FAIL + 1))
  printf 'FAIL %s: %s\n' "$1" "$2"
}
expect() { # name expected actual
  if [ "$2" = "$3" ]; then ok "$1"; else bad "$1" "expected [$2] got [$3]"; fi
}

# g DIR ARGS... : git in DIR with a fixed identity.
g() {
  local d="$1"
  shift
  git -C "$d" -c user.name=t -c user.email=t@t -c commit.gpgsign=false "$@"
}

# gc REPO DATE SUBJECT FILE... : write each FILE, then commit with a fixed committer date.
gc() {
  local repo="$1" date="$2" subject="$3" f
  shift 3
  for f in "$@"; do
    mkdir -p "$repo/$(dirname "$f")"
    printf '%s %s\n' "$subject" "$date" >> "$repo/$f"
    g "$repo" add -- "$f"
  done
  GIT_AUTHOR_DATE="${date}T12:00:00+0000" GIT_COMMITTER_DATE="${date}T12:00:00+0000" \
    g "$repo" commit -q -m "$subject"
}

# mkdoc FILE ID TITLE TYPE CREATED UPDATED CHILDREN : a handoff doc. The body comes from stdin.
mkdoc() {
  mkdir -p "$(dirname "$1")"
  {
    printf -- '---\nid: %s\ntitle: %s\ntype: %s\nstatus: open\ncreated: %s\nupdated: %s\n' \
      "$2" "$3" "$4" "$5" "$6"
    if [ -n "$7" ]; then printf 'children: %s\n' "$7"; fi
    printf -- '---\n\n'
    cat
  } > "$1"
}

# plain FILE ID : an open doc with nothing in it that counts as evidence.
plain() {
  mkdoc "$1" "$2" "Plain $2" coordination 2026-11-01 2026-11-01 "" << 'EOF'
## Current state

Work in progress.

## Ruled out

## Activity

- 2026-11-01 — open — created by dev-a (aaaaaaaa).
EOF
}

# A scratch repo with one old commit, so a test that needs no commits still has a readable repo.
BASEREPO="$SCRATCH/base"
mkdir -p "$BASEREPO"
git -C "$BASEREPO" init -q
gc "$BASEREPO" 2026-01-01 "chore: init" README.md

# ev SECTION ARGS... : run the script. AUDIT overrides the audit folder.
ev() {
  local sec="$1"
  shift
  python3 -I "$EVID" --section "$sec" --audit "${AUDIT:-$NOAUDIT}" "$@"
}
# evq SECTION ARGS... : as ev, with the quiet base repo.
evq() {
  local sec="$1"
  shift
  ev "$sec" --repo "$BASEREPO" "$@"
}

# pj FILE EXPR : print a Python expression over the parsed JSON, bound to d. The expressions are
# literals in this file, so eval runs no outside input.
pj() {
  python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print(eval(sys.argv[2]))' "$1" "$2" 2> /dev/null || printf '<error>'
}
KEYS='",".join(sorted(i["key"] for i in d["items"]))'

# ---------------------------------------------------------------- bad-args
T="$SCRATCH/badargs"
mkdir -p "$T/empty"
printf 'index\n' > "$T/empty/INDEX.md"
msg1="$(evq "$T/missing" 2>&1 > /dev/null)"
rc1=$?
msg2="$(evq "$T/empty" 2>&1 > /dev/null)"
rc2=$?
plain "$T/sec/p-handoff.md" p
evq "$T/sec" --since not-a-date > /dev/null 2>&1
rc3=$?
# The messages show that the script itself refused, and not that python3 could not find it.
expect bad-args "2 2 2 retro-evidence: no section folder|retro-evidence: no *-handoff.md" \
  "$rc1 $rc2 $rc3 $(printf '%s' "$msg1" | cut -c1-33)|$(printf '%s' "$msg2" | cut -c1-31)"

# ---------------------------------------------------------------- empty
T="$SCRATCH/empty"
plain "$T/sec/p-handoff.md" p
evq "$T/sec" --since 2026-11-01 --json > "$T/out.json" 2> /dev/null
rc=$?
expect empty "0 0 0" "$rc $(pj "$T/out.json" 'len(d["items"])') $(pj "$T/out.json" 'len(d["skipped"])')"

# ---------------------------------------------------------------- kinds
T="$SCRATCH/kinds"
S="$T/sec"
mkdoc "$S/a-handoff.md" a "Doc A" coordination 2026-11-01 2026-11-20 "" << 'EOF'
## Current state

Open.

## Ruled out

- try the cache — it went stale — see the log
- try a lock — it deadlocked — see the trace

## Activity

- 2026-11-01 — open — created by dev-a (aaaaaaaa).
EOF
mkdoc "$S/b-handoff.md" b "Doc B" coordination 2026-11-01 2026-11-21 "" << 'EOF'
## Current state

Review verdict — fix — 2026-11-20
Review verdict — ship — 2026-11-10

## Activity

- 2026-11-01 — open — created by dev-a (aaaaaaaa).
EOF
mkdoc "$S/archive/c-handoff.md" c "Doc C" coordination 2026-11-01 2026-12-07 "" << 'EOF'
## Current state

Reopened.

## Activity

- 2026-11-02 — blocked — waiting on the vendor.
- 2026-12-07 — reopened from archive by dev-a (c2294303).
- 2026-12-13 — lease taken over from dev-a (7741941c) (expired 2026-12-13 19:07) by dev-b (5367fce0)
EOF
mkdoc "$S/d-handoff.md" d "Doc D" coordination 2026-11-01 2026-11-12 "" << 'EOF'
## Current state

Review verdict — ship — 2026-11-12

## Activity

- 2026-11-05 — open — handed back for review by dev-a (4de8818b), who did the work. First pass.
- 2026-11-12 — open — handed back for review by dev-a (4de8818b), who did the work. Second pass.
EOF
evq "$S" --since 2026-11-01 --json > "$T/out.json" 2> /dev/null
expect kinds "re-review:d,reopened:c:1,ruled-out:a:1,ruled-out:a:2,takeover:c:1,verdict:b:1" "$(pj "$T/out.json" "$KEYS")"
expect kinds-re-review-date "2026-11-12" "$(pj "$T/out.json" '[i["date"] for i in d["items"] if i["key"]=="re-review:d"][0]')"
expect kinds-ruled-out-date "2026-11-20" "$(pj "$T/out.json" '[i["date"] for i in d["items"] if i["key"]=="ruled-out:a:1"][0]')"

# ---------------------------------------------------------------- commits
T="$SCRATCH/commits"
R="$T/crepo"
mkdir -p "$R"
git -C "$R" init -q
gc "$R" 2026-10-20 "fix(bug): old" src/app/old.py
gc "$R" 2026-11-02 "fix(bug): a" src/app/x.py src/app/sub/y.py
gc "$R" 2026-11-03 'Revert "a"' notes.txt
gc "$R" 2026-11-04 "revert: b" docs/r.md
gc "$R" 2026-11-05 "feat: q" src/q.py
gc "$R" 2026-11-06 "fix: top" top.txt
gc "$R" 2026-11-07 "fix!: z" lib/a/b/c.py docs/n.md
BR="$(git -C "$R" rev-parse --abbrev-ref HEAD)"
g "$R" switch -q -c side
gc "$R" 2026-11-08 "chore: side" side.txt
g "$R" switch -q "$BR"
GIT_AUTHOR_DATE="2026-11-09T12:00:00+0000" GIT_COMMITTER_DATE="2026-11-09T12:00:00+0000" \
  g "$R" merge -q --no-ff -m "fix: merge side" side
plain "$T/sec/p-handoff.md" p
ev "$T/sec" --repo "$R" --since 2026-11-01 --json > "$T/out.json" 2> /dev/null
LINES='"\n".join(sorted(i["kind"]+"|"+i["text"] for i in d["items"]))'
want='fix|fix!: z | scope=- | folders=docs,lib/a
fix|fix(bug): a | scope=bug | folders=src/app
fix|fix: top | scope=- | folders=.
revert|Revert "a" | scope=- | folders=.
revert|revert: b | scope=- | folders=docs'
expect commits "$want" "$(pj "$T/out.json" "$LINES")"
SHA7="$(git -C "$R" log --format=%h --abbrev=7 --grep='^fix(bug): a' -1)"
expect commits-key "commit:crepo:$SHA7" "$(pj "$T/out.json" '[i["key"] for i in d["items"] if i["text"].startswith("fix(bug): a")][0]')"
expect commits-source "crepo" "$(pj "$T/out.json" '[i["source"] for i in d["items"]][0]')"

# ---------------------------------------------------------------- marker-order
T="$SCRATCH/markerorder"
S="$T/sec"
for id in retro-2026-11-01 retro-2026-11-01-2 retro-2026-10-30; do
  mkdoc "$S/$id-handoff.md" "$id-handoff" "Retro $id" standalone 2026-11-01 2026-11-01 "" << 'EOF'
## Window

A window.

## Classes

No class — no item repeated.

## Watch
EOF
done
evq "$S" --today 2026-12-19 --json > "$T/out.json" 2> /dev/null
expect marker-order "retro-2026-11-01-2 marker 2026-11-01" "$(pj "$T/out.json" 'd["window"]["marker"]') $(pj "$T/out.json" 'd["window"]["rule"]') $(pj "$T/out.json" 'd["window"]["start"]')"
T="$SCRATCH/markerorder10"
S="$T/sec"
for id in retro-2026-11-01-2 retro-2026-11-01-10; do
  mkdoc "$S/$id-handoff.md" "$id-handoff" "Retro $id" standalone 2026-11-01 2026-11-01 "" << 'EOF'
## Window

A window.
EOF
done
evq "$S" --today 2026-12-19 --json > "$T/out.json" 2> /dev/null
expect marker-order-numeric "retro-2026-11-01-10" "$(pj "$T/out.json" 'd["window"]["marker"]')"

# ---------------------------------------------------------------- marker-lists
T="$SCRATCH/markerlists"
S="$T/sec"
mkdoc "$S/x-handoff.md" x "Doc X" coordination 2026-11-01 2026-11-20 "" << 'EOF'
## Ruled out

- first approach — failed — log one
- second approach — failed — log two
EOF
mkdoc "$S/y-handoff.md" y "Doc Y" coordination 2026-09-01 2026-10-01 "" << 'EOF'
## Ruled out

- old approach one — failed — log three
- old approach two — failed — log four
EOF
mkdoc "$S/retro-2026-11-10-handoff.md" retro-2026-11-10-handoff "Retro" standalone 2026-11-10 2026-11-10 "" << 'EOF'
## Window

From 2026-10-01, 4 items.

## Classes

- Stale caches — `ruled-out:x:1` — level 2 — proposal — not picked

## Watch

- `ruled-out:y:1` — a lone item.
- `ruled-out:y:2` — a lone item [expired].
EOF
evq "$S" --today 2026-12-19 --json > "$T/out.json" 2> /dev/null
expect marker-lists "ruled-out:x:2,ruled-out:y:1" "$(pj "$T/out.json" "$KEYS")"
expect marker-lists-flag "watch" "$(pj "$T/out.json" '",".join([f for i in d["items"] if i["key"]=="ruled-out:y:1" for f in i["flags"]])')"

# ---------------------------------------------------------------- verdict-order
# review-handoff writes the newest verdict first. N counts from the bottom, so an old key stays put.
T="$SCRATCH/verdictorder"
S="$T/sec"
mkdoc "$S/v-handoff.md" v "Doc V" coordination 2026-11-01 2026-11-20 "" << 'EOF'
## Current state

Review verdict — rework — 2026-11-20
Review verdict — ship — 2026-11-15
Review verdict — fix — 2026-11-10
EOF
evq "$S" --since 2026-11-01 --json > "$T/out.json" 2> /dev/null
expect verdict-order "verdict:v:1=2026-11-10,verdict:v:2=2026-11-20" "$(pj "$T/out.json" '",".join(sorted(i["key"]+"="+i["date"] for i in d["items"]))')"
mkdoc "$S/retro-2026-11-12-handoff.md" retro-2026-11-12-handoff "Retro" standalone 2026-11-12 2026-11-12 "" << 'EOF'
## Classes

- Missed edge — `verdict:v:1` — level 4 — proposal — not picked
EOF
evq "$S" --today 2026-12-19 --json > "$T/out2.json" 2> /dev/null
expect verdict-order-marker "verdict:v:2" "$(pj "$T/out2.json" "$KEYS")"

# ---------------------------------------------------------------- watch-token
# Only the [expired] token ends a carry. An item text that holds "(expired …)" still carries.
T="$SCRATCH/watchtoken"
S="$T/sec"
mkdoc "$S/z-handoff.md" z "Doc Z" coordination 2026-10-01 2026-10-09 "" << 'EOF'
## Activity

- 2026-10-09 — lease taken over from dev-a (7741941c) (expired 2026-10-09 19:07) by dev-b (5367fce0)
- 2026-10-09 — lease taken over from dev-b (5367fce0) (expired 2026-10-09 23:07) by dev-a (7741941c)
EOF
mkdoc "$S/retro-2026-11-10-handoff.md" retro-2026-11-10-handoff "Retro" standalone 2026-11-10 2026-11-10 "" << 'EOF'
## Watch

- `takeover:z:1` — Doc Z — lease taken over from dev-a (7741941c) (expired 2026-10-09 19:07)
- `takeover:z:2` — a lone item [expired].
EOF
evq "$S" --today 2026-12-19 --json > "$T/out.json" 2> /dev/null
expect watch-token "takeover:z:1" "$(pj "$T/out.json" "$KEYS")"

# ---------------------------------------------------------------- quoted
# A YAML writer may quote frontmatter values. The marker is still found.
T="$SCRATCH/quoted"
S="$T/sec"
mkdir -p "$S"
printf -- '---\nid: "retro-2026-11-10-handoff"\ntitle: "Retro"\ntype: "standalone"\ncreated: "2026-11-10"\n---\n\n## Window\n\nA window.\n' \
  > "$S/retro-2026-11-10-handoff.md"
plain "$S/p-handoff.md" p
evq "$S" --today 2026-12-19 --json > "$T/out.json" 2> /dev/null
expect quoted "retro-2026-11-10 marker" "$(pj "$T/out.json" 'd["window"]["marker"]') $(pj "$T/out.json" 'd["window"]["rule"]')"

# ---------------------------------------------------------------- window-edge
T="$SCRATCH/windowedge"
S="$T/sec"
mkdoc "$S/e-handoff.md" e "Doc E" coordination 2026-11-01 2026-11-12 "" << 'EOF'
## Activity

- 2026-11-09 — lease taken over from dev-a (7741941c) (expired 2026-11-09 19:07) by dev-b (5367fce0)
- 2026-11-10 — reopened from archive by dev-a (c2294303).
EOF
mkdoc "$S/retro-2026-11-10-handoff.md" retro-2026-11-10-handoff "Retro" standalone 2026-11-10 2026-11-10 "" << 'EOF'
## Window

A window.
EOF
evq "$S" --today 2026-12-19 --json > "$T/out.json" 2> /dev/null
expect window-edge "reopened:e:1 marker-day" "$(pj "$T/out.json" "$KEYS") $(pj "$T/out.json" '",".join(d["items"][0]["flags"])')"
evq "$S" --since 2026-11-10 --json > "$T/out2.json" 2> /dev/null
expect window-edge-since "reopened:e:1 <none>" "$(pj "$T/out2.json" "$KEYS") $(pj "$T/out2.json" '",".join(d["items"][0]["flags"]) or "<none>"')"

# ---------------------------------------------------------------- default
T="$SCRATCH/default"
S="$T/sec"
mkdoc "$S/f-handoff.md" f "Doc F" coordination 2026-11-01 2026-11-20 "" << 'EOF'
## Activity

- 2026-11-18 — lease taken over from dev-a (7741941c) (expired 2026-11-18 19:07) by dev-b (5367fce0)
- 2026-11-19 — reopened from archive by dev-a (c2294303).
EOF
evq "$S" --today 2026-12-19 --json > "$T/out.json" 2> /dev/null
expect default "2026-11-19 default reopened:f:1" "$(pj "$T/out.json" 'd["window"]["start"]') $(pj "$T/out.json" 'd["window"]["rule"]') $(pj "$T/out.json" "$KEYS")"
expect default-marker-null "None" "$(pj "$T/out.json" 'd["window"]["marker"]')"

# ---------------------------------------------------------------- since
T="$SCRATCH/since"
S="$T/sec"
mkdoc "$S/retro-2026-11-10-handoff.md" retro-2026-11-10-handoff "Retro" standalone 2026-11-10 2026-11-10 "" << 'EOF'
## Window

A window.
EOF
mkdoc "$S/g-handoff.md" g "Doc G" coordination 2026-11-01 2026-11-12 "" << 'EOF'
## Activity

- 2026-11-05 — reopened from archive by dev-a (c2294303).
EOF
evq "$S" --since 2026-11-01 --today 2026-12-19 --json > "$T/out.json" 2> /dev/null
expect since "2026-11-01 since reopened:g:1" "$(pj "$T/out.json" 'd["window"]["start"]') $(pj "$T/out.json" 'd["window"]["rule"]') $(pj "$T/out.json" "$KEYS")"

# ---------------------------------------------------------------- bundle
T="$SCRATCH/bundle"
S="$T/sec"
for id in a c; do
  mkdoc "$S/$id-handoff.md" $id "Doc $id" coordination 2026-11-01 2026-11-20 "" << 'EOF'
## Ruled out

- an approach — failed — a log
EOF
done
mkdoc "$S/bun-handoff.md" bun "Bundle" bundle 2026-11-01 2026-11-20 "[a, other/b]" << 'EOF'
## Ruled out

- a bundle approach — failed — a log
EOF
evq "$S" --since 2026-11-01 --bundle bun --json > "$T/out.json" 2> /dev/null
expect bundle 'ruled-out:a:1,ruled-out:bun:1 bun ["other/b"]' "$(pj "$T/out.json" "$KEYS") $(pj "$T/out.json" 'd["window"]["bundle"]') $(pj "$T/out.json" '__import__("json").dumps(d["skipped"])')"

# ---------------------------------------------------------------- audit
T="$SCRATCH/audit"
S="$T/sec"
plain "$S/p-handoff.md" p
mkdir -p "$T/aud/2026-11-10" "$T/aud/2026-10-01"
printf 'new\n' > "$T/aud/2026-11-10/diff.md"
printf 'old\n' > "$T/aud/2026-10-01/diff.md"
AUDIT="$T/aud" evq "$S" --since 2026-11-01 --json > "$T/out.json" 2> /dev/null
expect audit "audit:2026-11-10 $T/aud/2026-11-10/diff.md" "$(pj "$T/out.json" "$KEYS") $(pj "$T/out.json" 'd["items"][0]["text"]')"

# ---------------------------------------------------------------- repo-edges
# An explicit repo with no commits has no evidence. A folder that is not a repo is refused.
T="$SCRATCH/repoedges"
plain "$T/sec/p-handoff.md" p
mkdir -p "$T/emptyrepo" "$T/notrepo"
git -C "$T/emptyrepo" init -q
ev "$T/sec" --repo "$T/emptyrepo" --since 2026-11-01 --json > "$T/out.json" 2> /dev/null
rc1=$?
msg="$(ev "$T/sec" --repo "$T/notrepo" --since 2026-11-01 --json 2>&1 > /dev/null)"
rc2=$?
expect repo-edges "0 0 2 retro-evidence: cannot read git history" \
  "$rc1 $(pj "$T/out.json" 'len(d["items"])') $rc2 $(printf '%s' "$msg" | cut -c1-39)"

# ---------------------------------------------------------------- bundle-unknown
msg="$(evq "$SCRATCH/bundle/sec" --since 2026-11-01 --bundle nope 2>&1 > /dev/null)"
rc=$?
expect bundle-unknown "2 retro-evidence: no bundle nope" "$rc $(printf '%s' "$msg" | cut -c1-30)"

# ---------------------------------------------------------------- marker-archive
T="$SCRATCH/markerarchive"
S="$T/sec"
plain "$S/p-handoff.md" p
mkdoc "$S/archive/retro-2026-11-10-handoff.md" retro-2026-11-10-handoff "Retro" standalone 2026-11-10 2026-11-10 "" << 'EOF'
## Window

A window.
EOF
evq "$S" --today 2026-12-19 --json > "$T/out.json" 2> /dev/null
expect marker-archive "retro-2026-11-10 marker" "$(pj "$T/out.json" 'd["window"]["marker"]') $(pj "$T/out.json" 'd["window"]["rule"]')"

# ---------------------------------------------------------------- commit-window
# A commit one day before the start is out. A commit cited under Watch carries, whatever its age.
T="$SCRATCH/commitwindow"
R="$T/wrepo"
mkdir -p "$R"
git -C "$R" init -q
gc "$R" 2026-09-01 "fix(bug): ancient" a/old.py
gc "$R" 2026-10-31 "fix(bug): day before" a/edge.py
gc "$R" 2026-11-01 "fix(bug): on the day" a/day.py
OLD="$(git -C "$R" log --format=%h --abbrev=7 --grep='ancient' -1)"
EDGE="$(git -C "$R" log --format=%h --abbrev=7 --grep='day before' -1)"
DAY="$(git -C "$R" log --format=%h --abbrev=7 --grep='on the day' -1)"
plain "$T/sec/p-handoff.md" p
{
  printf -- '---\nid: retro-2026-11-01-handoff\ntitle: Retro\ntype: standalone\ncreated: 2026-11-01\n---\n\n'
  printf '## Watch\n\n- `commit:wrepo:%s` — a lone fix.\n' "$OLD"
} > "$T/sec/retro-2026-11-01-handoff.md"
ev "$T/sec" --repo "$R" --today 2026-12-19 --json > "$T/out.json" 2> /dev/null
FLAGS='{i["key"]: ",".join(i["flags"]) for i in d["items"]}'
expect commit-window "2 watch marker-day" \
  "$(pj "$T/out.json" 'len(d["items"])') $(pj "$T/out.json" "$FLAGS.get(\"commit:wrepo:$OLD\")") $(pj "$T/out.json" "$FLAGS.get(\"commit:wrepo:$DAY\")")"
case "$(pj "$T/out.json" "$KEYS")" in
  *"$EDGE"*) bad commit-window-edge "the day-before commit is in" ;;
  *) ok commit-window-edge ;;
esac

# ---------------------------------------------------------------- repo-name
# A record must be able to cite the key of each commit, whatever the name of the repo folder is.
T="$SCRATCH/reponame"
plain "$T/sec/p-handoff.md" p
for name in "my repo" .dotrepo; do
  mkdir -p "$T/$name"
  git -C "$T/$name" init -q
  gc "$T/$name" 2026-11-05 "fix(bug): a" a.py
done
ev "$T/sec" --repo "$T/my repo" --repo "$T/.dotrepo" --since 2026-11-01 --json > "$T/out.json" 2> /dev/null
expect repo-name "commit:dotrepo,commit:my-repo" "$(pj "$T/out.json" '",".join(sorted(i["key"].rsplit(":", 1)[0] for i in d["items"]))')"

# ---------------------------------------------------------------- no-date
# A doc with no updated or created date cannot be placed in the window. Say so, do not drop it silently.
T="$SCRATCH/nodate"
S="$T/sec"
mkdir -p "$S"
printf -- '---\nid: n\ntitle: Doc N\ntype: coordination\n---\n\n## Ruled out\n\n- an approach — failed — a log\n' > "$S/n-handoff.md"
msg="$(evq "$S" --since 2026-11-01 --json 2>&1 > "$T/out.json")"
expect no-date "0 retro-evidence: n has no updated or created date" \
  "$(pj "$T/out.json" 'len(d["items"])') $(printf '%s' "$msg" | cut -c1-48)"

# ---------------------------------------------------------------- robust
# Bad bytes in a doc do not crash the run. An audit folder named like a date but not one is ignored.
# The output is in date order.
T="$SCRATCH/robust"
S="$T/sec"
mkdoc "$S/r-handoff.md" r "Doc R" coordination 2026-11-01 2026-11-20 "" << 'EOF'
## Activity

- 2026-11-15 — reopened from archive by dev-a (c2294303).
- 2026-11-05 — lease taken over from dev-a (7741941c) (expired 2026-11-05 19:07) by dev-b (5367fce0)
EOF
printf '\n- bad byte \377 here\n' >> "$S/r-handoff.md"
mkdir -p "$T/aud/2026-13-45" "$T/aud/2026-11-02"
printf 'x\n' > "$T/aud/2026-13-45/diff.md"
printf 'x\n' > "$T/aud/2026-11-02/diff.md"
AUDIT="$T/aud" evq "$S" --since 2026-11-01 --json > "$T/out.json" 2> "$T/err.txt"
rc=$?
expect robust "0 audit:2026-11-02,takeover:r:1,reopened:r:1" \
  "$rc $(pj "$T/out.json" '",".join(i["key"] for i in d["items"])')"

# ---------------------------------------------------------------- predictions
# A retro record holds the predictions of its picks, and a later record scores them.
# fixdoc FILE ID TYPE STATUS VERIFIED : a doc that a prediction names as its fix.
fixdoc() {
  mkdir -p "$(dirname "$1")"
  {
    printf -- '---\nid: %s-handoff\ntitle: Fix %s\ntype: %s\nstatus: %s\ncreated: 2026-10-01\n' "$2" "$2" "$3" "$4"
    if [ -n "$5" ]; then printf 'verified_at: %s\n' "$5"; fi
    printf -- 'updated: 2026-10-01\n---\n\n## Current state\n\nA fix.\n'
  } > "$1"
}
# record SECTION ID : a retro record. The body comes from stdin.
record() {
  mkdoc "$1/$2-handoff.md" "$2-handoff" "Retro $2" standalone "$(printf '%s' "$2" | cut -c7-16)" \
    "$(printf '%s' "$2" | cut -c7-16)" ""
}
evp() { # SECTION ARGS... : as evq, on the day that the prediction tests use
  local sec="$1"
  shift
  evq "$sec" --today 2026-12-05 "$@"
}
# preds FILE FIELD : one field of each open prediction, in order
preds() { pj "$1" '",".join(str(p["'"$2"'"]) for p in d["predictions"])'; }

T="$SCRATCH/pred"
S="$T/sec"
fixdoc "$S/archive/fix-a-handoff.md" fix-a coordination done 2026-10-02
fixdoc "$S/archive/fix-b-handoff.md" fix-b coordination done 2026-12-01
fixdoc "$S/fix-c-handoff.md" fix-c coordination open ""
record "$S" retro-2026-10-01 << 'EOF'
## Window

A window.

## Predictions

- prediction:retro-2026-10-01:1 — by 2026-10-31 — fix fix-a — level check — keys verdict:a:1, commit:demo:abc1234 — Stale cache — no stale cache
- prediction:retro-2026-10-01:2 — by 2026-10-31 — fix fix-b — level hook — keys verdict:b:1, verdict:c:1 — Bad path — no bad path
- prediction:retro-2026-10-01:3 — by 2026-10-31 — fix fix-c-handoff — level test — keys verdict:d:1, verdict:e:1 — Open fix — nothing yet
- prediction:retro-2026-10-01:4 — by 2026-10-31 — fix fix-gone — level text — keys verdict:f:1, verdict:g:1 — Gone fix — nothing yet
EOF
evp "$S" --json > "$T/out.json" 2> "$T/err.txt"
expect pred-words "held,too early,not merged,not merged" "$(preds "$T/out.json" word)"
expect pred-status "done,done,open,missing" "$(preds "$T/out.json" fix_status)"
expect pred-due "2026-11-01,2026-12-31,None,None" "$(preds "$T/out.json" due)"
expect pred-shape "{'id': 'prediction:retro-2026-10-01:1', 'record': 'retro-2026-10-01', 'by': '2026-10-31', 'fix': 'fix-a', 'fix_status': 'done', 'fix_done': '2026-10-02', 'due': '2026-11-01', 'level': 'check', 'keys': ['verdict:a:1', 'commit:demo:abc1234'], 'class': 'Stale cache', 'what': 'no stale cache', 'word': 'held'}" \
  "$(pj "$T/out.json" 'd["predictions"][0]')"
# The day the time is over counts as held. The day before does not.
evq "$S" --today 2026-10-31 --json > "$T/before.json" 2> /dev/null
evq "$S" --today 2026-11-01 --json > "$T/onday.json" 2> /dev/null
expect pred-due-edge "too early held" \
  "$(pj "$T/before.json" 'd["predictions"][0]["word"]') $(pj "$T/onday.json" 'd["predictions"][0]["word"]')"

# ---------------------------------------------------------------- pred-md
evp "$S" > "$T/out.md" 2> /dev/null
expect pred-md "open prediction prediction:retro-2026-10-01:1  held  Stale cache" "$(grep -- ':1  ' "$T/out.md")"

# ---------------------------------------------------------------- pred-closed
record "$S" retro-2026-11-15 << 'EOF'
## Window

A window.

## Scores

- prediction:retro-2026-10-01:1 — held — the time is over
- prediction:retro-2026-10-01:2 — failed — verdict:z:1 the same mistake
- prediction:retro-2026-10-01:3 — too early — the time is not over
EOF
evp "$S" --json > "$T/closed.json" 2> /dev/null
expect pred-closed "prediction:retro-2026-10-01:3,prediction:retro-2026-10-01:4" "$(preds "$T/closed.json" id)"

# ---------------------------------------------------------------- pred-returned, pred-not-again
# The marker cites both keys as a handled class. They come back only when the fix never landed.
T="$SCRATCH/predreturned"
for state in open done; do
  S="$T/$state"
  for id in m n; do
    mkdoc "$S/$id-handoff.md" $id "Doc $id" coordination 2026-09-01 2026-09-10 "" << 'EOF'
## Ruled out

- an approach — failed — a log
EOF
  done
  fixdoc "$S/fix-m-handoff.md" fix-m coordination $state ""
  record "$S" retro-2026-10-01 << 'EOF'
## Classes

- Class M — level check — afk, build fix-m — keys ruled-out:m:1, ruled-out:n:1 — a proposal

## Predictions

- prediction:retro-2026-10-01:1 — by 2026-10-31 — fix fix-m — level check — keys ruled-out:m:1, ruled-out:n:1 — Class M — no more
EOF
  evp "$S" --json > "$T/$state.json" 2> /dev/null
done
expect pred-returned "ruled-out:m:1,ruled-out:n:1 returned|returned" \
  "$(pj "$T/open.json" "$KEYS") $(pj "$T/open.json" '"|".join(",".join(i["flags"]) for i in d["items"])')"
expect pred-not-again "1 " "$(pj "$T/done.json" 'len(d["predictions"])') $(pj "$T/done.json" "$KEYS")"

# A returned commit comes back too, although it is older than the window.
T="$SCRATCH/predcommit"
R="$T/prepo"
mkdir -p "$R"
git -C "$R" init -q
gc "$R" 2026-09-01 "fix(bug): cited" a/one.py
gc "$R" 2026-09-02 "fix(bug): not cited" a/two.py
CITED="$(git -C "$R" log --format=%h --abbrev=7 --grep='bug): cited' -1)"
record "$T/sec" retro-2026-10-01 << EOF
## Classes

- Class P — level check — afk, build fix-p — keys commit:prepo:$CITED, verdict:b:1 — a proposal

## Predictions

- prediction:retro-2026-10-01:1 — by 2026-10-31 — fix fix-p — level check — keys commit:prepo:$CITED, verdict:b:1 — Class P — no more
EOF
ev "$T/sec" --repo "$R" --today 2026-12-05 --json > "$T/out.json" 2> /dev/null
expect pred-returned-commit "commit:prepo:$CITED" "$(pj "$T/out.json" "$KEYS")"

# ---------------------------------------------------------------- pred-type
# A retired fix is a standalone doc, and it can say done. It is not finished work.
T="$SCRATCH/predtype"
S="$T/sec"
fixdoc "$S/archive/fix-s-handoff.md" fix-s standalone "done" 2026-10-02
record "$S" retro-2026-10-01 << 'EOF'
## Predictions

- prediction:retro-2026-10-01:1 — by 2026-10-31 — fix fix-s — level check — keys verdict:a:1, verdict:b:1 — Class S — no more
EOF
evp "$S" --json > "$T/out.json" 2> /dev/null
expect pred-type "missing not merged" "$(preds "$T/out.json" fix_status) $(preds "$T/out.json" word)"

# A moved fix leaves an archived pointer that says done, with a moved_to field. It is not finished here.
T="$SCRATCH/predmoved"
S="$T/sec"
mkdir -p "$S/archive"
printf -- '---\nid: fix-v-handoff\ntitle: Fix v\ntype: coordination\nstatus: done\nupdated: 2026-10-02\nmoved_to: another board — fix-v-handoff\n---\n\nMoved.\n' \
  > "$S/archive/fix-v-handoff.md"
record "$S" retro-2026-10-01 << 'EOF'
## Predictions

- prediction:retro-2026-10-01:1 — by 2026-10-31 — fix fix-v — level check — keys verdict:a:1, verdict:b:1 — Class V — no more
EOF
evp "$S" --json > "$T/out.json" 2> /dev/null
expect pred-moved "missing not merged" "$(preds "$T/out.json" fix_status) $(preds "$T/out.json" word)"

# ---------------------------------------------------------------- pred-same-day
T="$SCRATCH/predsameday"
S="$T/sec"
for id in retro-2026-10-01-2 retro-2026-10-01; do
  record "$S" $id << EOF
## Predictions

- prediction:$id:1 — by 2026-10-31 — fix fix-x — level check — keys verdict:a:1, verdict:b:1 — Class — no more
EOF
done
evp "$S" --json > "$T/out.json" 2> /dev/null
expect pred-same-day "prediction:retro-2026-10-01:1,prediction:retro-2026-10-01-2:1" "$(preds "$T/out.json" id)"

# ---------------------------------------------------------------- pred-broken
# A line that a person broke is named, and the good line still counts.
T="$SCRATCH/predbroken"
S="$T/sec"
record "$S" retro-2026-10-01 << 'EOF'
## Predictions

- prediction:retro-2026-10-01:1 — fix fix-x — level check — keys verdict:a:1, verdict:b:1 — Class — no more
- prediction:retro-2026-10-01:2 — by 2026-10-31 — fix fix-x — level check — keys verdict:a:1, verdict:b:1 — Class — no more
EOF
msg="$(evp "$S" --json 2>&1 > "$T/out.json")"
rc=$?
expect pred-broken "0 prediction:retro-2026-10-01:2 retro-evidence: retro-2026-10-01 has a prediction line that does not parse; it is left out" \
  "$rc $(preds "$T/out.json" id) $msg"

# ---------------------------------------------------------------- pred-none
T="$SCRATCH/prednone"
S="$T/sec"
record "$S" retro-2026-10-01 << 'EOF'
## Window

A window.

## Classes

No class — no item repeated.

## Watch

## Filed

## Applied
EOF
evp "$S" --json > "$T/out.json" 2> /dev/null
evp "$S" > "$T/out.md" 2> /dev/null
expect pred-none "[] 0" "$(pj "$T/out.json" 'd["predictions"]') $(grep -ci prediction "$T/out.md")"

# ---------------------------------------------------------------- exclude
T="$SCRATCH/exclude"
S="$T/sec"
for id in a b; do
  mkdoc "$S/$id-handoff.md" $id "Doc $id" coordination 2026-11-01 2026-11-20 "" << 'EOF'
## Ruled out

- an approach — failed — a log
EOF
done
evp "$S" --exclude a-handoff --json > "$T/out.json" 2> /dev/null
evp "$S" --exclude a --exclude b --json > "$T/both.json" 2> /dev/null
expect exclude "ruled-out:b:1 0" "$(pj "$T/out.json" "$KEYS") $(pj "$T/both.json" 'len(d["items"])')"

# ---------------------------------------------------------------- markdown
evq "$SCRATCH/kinds/sec" --since 2026-11-01 > "$SCRATCH/kinds/out.md" 2> /dev/null
miss="$(python3 -I -c '
import sys
s = open(sys.argv[1]).read()
keys = "ruled-out:a:1 ruled-out:a:2 verdict:b:1 reopened:c:1 takeover:c:1 re-review:d".split()
print(",".join(k for k in keys if k not in s))' "$SCRATCH/kinds/out.md")"
expect markdown "" "$miss"

# ---------------------------------------------------------------- test_retro_record.py
# CI calls this file only, so the tests of the AFK answer run from here.
if out="$(python3 -I "$HERE/test_retro_record.py" 2>&1)"; then
  ok test_retro_record.py
else
  bad test_retro_record.py "the unittest failed"
  printf '%s\n' "$out"
fi

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
