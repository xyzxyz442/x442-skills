#!/usr/bin/env bash
# check-skill.selftest.sh — every rule of check-skill.py is seen to fail on a planted finding.
#
# Offline and LLM-free. Each case builds a scratch git repo, plants one finding, runs check-skill.py
# against it, and asserts the exit code or the --json status. The scratch tree lives under mktemp -d
# and is left for the OS.
#
# Usage: bash check-skill.selftest.sh     exits non-zero on any failed assertion
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
CHECK="$HERE/check-skill.py"

# A hook (pre-commit) exports these, and they would point every scratch repo at the real one.
unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_PREFIX GIT_COMMON_DIR
# Keep the scratch repos off the developer's own git config.
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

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

# g DIR ARGS... : git in DIR with a fixed identity.
g() {
  local d="$1"
  shift
  git -C "$d" -c user.name=t -c user.email=t@t -c commit.gpgsign=false "$@"
}

# mk_skill DIR FOLDER NAME DESC NBODY : skills/FOLDER/SKILL.md with NBODY body lines.
mk_skill() {
  mkdir -p "$1/skills/$2"
  {
    printf -- '---\nname: %s\ndescription: %s\n---\n' "$3" "$4"
    awk -v n="$5" 'BEGIN { for (i = 1; i <= n; i++) print "body line " i }'
  } > "$1/skills/$2/SKILL.md"
}

# write_config DIR [BASELINE_JSON] [EXCLUDE_JSON]
write_config() {
  local b="${2:-}" e="${3:-}"
  [ -n "$b" ] || b='{}'
  [ -n "$e" ] || e='["**/assets/**"]'
  printf '{\n  "prefix": "x442-",\n  "description_max": 600,\n  "include": ["skills/**/*.md"],\n  "exclude": %s,\n  "baseline": %s\n}\n' \
    "$e" "$b" > "$1/.check-skill.json"
}

# new_repo DIR : a committed repo with one valid skill and an empty baseline.
new_repo() {
  git init -q "$1"
  mk_skill "$1" demo x442-demo "Use when testing" 3
  write_config "$1"
  g "$1" add -A
  g "$1" commit -q -m init
}

# rc DIR ARGS... : the exit code of the check.
rc() {
  local d="$1"
  shift
  python3 -I "$CHECK" --root "$d" "$@" > /dev/null 2>&1
  echo $?
}

# out DIR ARGS... : stdout and stderr of the check.
out() {
  local d="$1"
  shift
  python3 -I "$CHECK" --root "$d" "$@" 2>&1
}

# jstat DIR PATH RULE ARGS... : the --json status of PATH and RULE, or "none".
jstat() {
  local d="$1" p="$2" r="$3"
  shift 3
  python3 -I "$CHECK" --root "$d" --json "$@" 2> /dev/null | python3 -I -c '
import json, sys
try:
    data = json.load(sys.stdin)
    print(data["files"][sys.argv[1]][sys.argv[2]]["status"])
except Exception:
    print("none")
' "$p" "$r"
}

# jcount DIR PATH RULE ARGS... : the --json finding count of PATH and RULE, or "none".
jcount() {
  local d="$1" p="$2" r="$3"
  shift 3
  python3 -I "$CHECK" --root "$d" --json "$@" 2> /dev/null | python3 -I -c '
import json, sys
try:
    data = json.load(sys.stdin)
    print(data["files"][sys.argv[1]][sys.argv[2]]["count"])
except Exception:
    print("none")
' "$p" "$r"
}

SKILL=skills/demo/SKILL.md
LONG_DESC="$(printf 'x%.0s' $(seq 1 601))"
OK_DESC="$(printf 'x%.0s' $(seq 1 600))"

echo "== config and clean run"

R="$SCRATCH/clean"
new_repo "$R"
chk "clean repo passes" 0 "$(rc "$R")"
chk "clean repo passes with --all" 0 "$(rc "$R" --all)"

R="$SCRATCH/noconfig"
new_repo "$R"
mv "$R/.check-skill.json" "$R/.check-skill.json.off"
msg="$(out "$R")"
code="$(rc "$R")"
hint=no
case "$msg" in *--update-baseline*) hint=yes ;; esac
chk "no config is a usage error naming --update-baseline" "rc=2 hint=yes" "rc=$code hint=$hint"

R="$SCRATCH/bootstrap"
new_repo "$R"
mv "$R/.check-skill.json" "$R/.check-skill.json.off"
mk_skill "$R" demo x442-demo "Use when testing" 501
bc="$(rc "$R" --all --update-baseline)"
has=no
[ -f "$R/.check-skill.json" ] && has=yes
chk "update-baseline writes a first config" "rc=0 file=yes" "rc=$bc file=$has"

echo "== frontmatter rules"

R="$SCRATCH/f1"
new_repo "$R"
mk_skill "$R" demo demo "Use when testing" 3
chk "F1 wrong name: exit 1" 1 "$(rc "$R")"
chk "F1 wrong name: rose on SKILL.md" rose "$(jstat "$R" "$SKILL" F1)"

R="$SCRATCH/f2"
new_repo "$R"
mk_skill "$R" demo x442-demo "Use when X: Y" 3
chk "F2 colon in value: exit 1" 1 "$(rc "$R")"
chk "F2 colon in value: F2 reported, F1 not" "F2=rose F1=none" \
  "F2=$(jstat "$R" "$SKILL" F2) F1=$(jstat "$R" "$SKILL" F1)"
msg="$(out "$R")"
named=no
case "$msg" in *'"description"'*) named=yes ;; esac
chk "F2 names the key" yes "$named"

R="$SCRATCH/f2block"
new_repo "$R"
printf -- '---\nname: x442-demo\ndescription: >-\n  Use when testing\n  a thing: with a colon\n---\nbody\n' > "$R/$SKILL"
chk "F2 colon on a continuation line" rose "$(jstat "$R" "$SKILL" F2)"

R="$SCRATCH/f3"
new_repo "$R"
mk_skill "$R" demo x442-demo "$LONG_DESC" 3
chk "F3 601 chars fails" rose "$(jstat "$R" "$SKILL" F3)"
mk_skill "$R" demo x442-demo "$OK_DESC" 3
chk "F3 600 chars passes" 0 "$(rc "$R")"

R="$SCRATCH/f3block"
new_repo "$R"
printf -- '---\nname: x442-demo\ndescription: >-\n  %s\n  %s\n---\nbody\n' "$(printf 'x%.0s' $(seq 1 300))" "$(printf 'y%.0s' $(seq 1 300))" > "$R/$SKILL"
chk "F3 joins a block scalar (601 chars with the joining space)" rose "$(jstat "$R" "$SKILL" F3)"

R="$SCRATCH/f3cap"
new_repo "$R"
write_config "$R"
sed 's/"description_max": 600/"description_max": 9999/' "$R/.check-skill.json" > "$R/cfg.tmp" && mv "$R/cfg.tmp" "$R/.check-skill.json"
mk_skill "$R" demo x442-demo "$(printf 'x%.0s' $(seq 1 1537))" 3
chk "F3 caps description_max at 1536" rose "$(jstat "$R" "$SKILL" F3)"

R="$SCRATCH/f4"
new_repo "$R"
mk_skill "$R" demo x442-demo "Use when testing" 501
chk "F4 501 body lines fails" rose "$(jstat "$R" "$SKILL" F4)"
mk_skill "$R" demo x442-demo "Use when testing" 500
chk "F4 500 body lines passes" 0 "$(rc "$R")"

echo "== the baseline ratchet"

R="$SCRATCH/base-allow"
new_repo "$R"
mk_skill "$R" demo x442-demo "Use when testing" 501
write_config "$R" '{"skills/demo/SKILL.md": {"F4": 1}}'
chk "baseline allows an old finding" 0 "$(rc "$R")"
chk "baseline allows: status ok" ok "$(jstat "$R" "$SKILL" F4)"

R="$SCRATCH/base-fell"
new_repo "$R"
mk_skill "$R" demo x442-demo "Use when testing" 500
write_config "$R" '{"skills/demo/SKILL.md": {"F4": 1}}'
chk "count below baseline fails" 1 "$(rc "$R")"
chk "count below baseline: status fell" fell "$(jstat "$R" "$SKILL" F4)"
msg="$(out "$R")"
low=no
case "$msg" in *'lower the baseline'*) low=yes ;; esac
chk "fell output says lower the baseline" yes "$low"

R="$SCRATCH/base-update"
new_repo "$R"
mk_skill "$R" demo x442-demo "Use when testing" 500
mk_skill "$R" other demo "Use when testing" 3
mk_skill "$R" zeta demo "Use when testing" 3
write_config "$R" '{"skills/zeta/SKILL.md": {"F1": 1}, "skills/demo/SKILL.md": {"F4": 1}, "skills/other/SKILL.md": {"F1": 1}}'
chk "update-baseline exits 0" 0 "$(rc "$R" --all --update-baseline)"
shape="$(python3 -I -c '
import json, sys
d = json.load(open(sys.argv[1] + "/.check-skill.json"))
print(d["prefix"], d["description_max"], list(d["baseline"]), d["baseline"].get("skills/demo/SKILL.md", "no-entry"))
' "$R")"
chk "update-baseline drops the zeroed file, keeps the rest sorted" \
  "x442- 600 ['skills/other/SKILL.md', 'skills/zeta/SKILL.md'] no-entry" "$shape"
chk "after update-baseline the check passes and the file ends with a newline" "rc=0 last=10" \
  "rc=$(rc "$R") last=$(tail -c 1 "$R/.check-skill.json" | od -An -tu1 | tr -d ' ')"

echo "== file selection"

R="$SCRATCH/exclude"
new_repo "$R"
mk_skill "$R" demo/assets nope "Use when testing" 3
chk "excluded SKILL.md is not checked" 0 "$(rc "$R")"
write_config "$R" '{}' '["**/assets/**", "!skills/demo/assets/**"]'
chk "a ! entry takes it back in" 1 "$(rc "$R")"
chk "re-included SKILL.md reports F1" rose "$(jstat "$R" skills/demo/assets/SKILL.md F1)"

echo "== staged mode"

R="$SCRATCH/staged-index"
new_repo "$R"
mk_skill "$R" demo x442-demo "Use when testing" 4
g "$R" add -A
mk_skill "$R" demo broken "Use when testing" 4
chk "staged reads the index, not the working tree" 0 "$(rc "$R" --staged)"
chk "the working tree alone would fail" 1 "$(rc "$R" --all)"

R="$SCRATCH/staged-config"
new_repo "$R"
mk_skill "$R" demo x442-demo "Use when testing" 501
write_config "$R" '{"skills/demo/SKILL.md": {"F4": 1}}'
g "$R" add -A
write_config "$R" '{}'
chk "staged reads the staged .check-skill.json" 0 "$(rc "$R" --staged)"

R="$SCRATCH/staged-rename"
new_repo "$R"
mk_skill "$R" demo x442-demo "Use when testing" 501
write_config "$R" '{"skills/demo/SKILL.md": {"F4": 1}}'
g "$R" add -A
g "$R" commit -q -m long
mkdir -p "$R/skills/moved"
g "$R" mv skills/demo skills/moved/demo
msg="$(out "$R" --staged)"
stale=no
case "$msg" in
  *'baseline names the old path skills/demo/SKILL.md — run --update-baseline and stage .check-skill.json'*) stale=yes ;;
esac
chk "rename with a stale baseline entry: --staged exits 1 and names the old path" "rc=1 line=yes" \
  "rc=$(rc "$R" --staged) line=$stale"
chk "rename: --json lists the stale rename" "fail skills/demo/SKILL.md skills/moved/demo/SKILL.md" "$(
  python3 -I "$CHECK" --root "$R" --staged --json 2> /dev/null | python3 -I -c '
import json, sys
try:
    d = json.load(sys.stdin)
    s = d["stale_renames"][0]
    print(d["result"], s["old"], s["new"])
except Exception:
    print("none")
'
)"
chk "rename: the stale state shows no spurious rose on the new path" ok \
  "$(jstat "$R" skills/moved/demo/SKILL.md F4 --staged)"
chk "staged update-baseline after a rename exits 0" 0 "$(rc "$R" --staged --update-baseline)"
shape="$(python3 -I -c '
import json, sys
print(list(json.load(open(sys.argv[1] + "/.check-skill.json"))["baseline"]))
' "$R")"
chk "update-baseline moves the entry to the new path" "['skills/moved/demo/SKILL.md']" "$shape"
g "$R" add .check-skill.json
chk "after the update is staged, --staged exits 0" 0 "$(rc "$R" --staged)"
g "$R" commit -q -m move
chk "after the rename commit, --all exits 0" 0 "$(rc "$R" --all)"

R="$SCRATCH/range-rename"
new_repo "$R"
mk_skill "$R" demo x442-demo "Use when testing" 501
write_config "$R" '{"skills/demo/SKILL.md": {"F4": 1}}'
g "$R" add -A
g "$R" commit -q -m long
mkdir -p "$R/skills/moved"
g "$R" mv skills/demo skills/moved/demo
g "$R" commit -q -m move
chk "range: a rename with a stale baseline entry exits 1" 1 "$(rc "$R" --range HEAD~1..HEAD)"

R="$SCRATCH/staged-update"
new_repo "$R"
mk_skill "$R" other x442-other "Use when testing" 501
mk_skill "$R" demo x442-demo "Use when testing" 501
write_config "$R" '{"skills/other/SKILL.md": {"F4": 1}, "skills/demo/SKILL.md": {"F4": 1}}'
g "$R" add -A
g "$R" commit -q -m long
mk_skill "$R" demo x442-demo "Use when testing" 500
g "$R" add skills/demo/SKILL.md
chk "staged update-baseline exits 0" 0 "$(rc "$R" --staged --update-baseline)"
shape="$(python3 -I -c '
import json, sys
print(json.load(open(sys.argv[1] + "/.check-skill.json"))["baseline"])
' "$R")"
chk "staged update-baseline touches only the staged file" "{'skills/other/SKILL.md': {'F4': 1}}" "$shape"

echo "== range mode"

R="$SCRATCH/range"
new_repo "$R"
mk_skill "$R" demo broken "Use when testing" 3
g "$R" add -A
g "$R" commit -q -m break
chk "range checks the files the range changed" 1 "$(rc "$R" --range HEAD~1..HEAD)"
chk "range with no change in scope passes" 0 "$(rc "$R" --range HEAD..HEAD)"

echo "== deleted files"

R="$SCRATCH/deleted"
new_repo "$R"
mk_skill "$R" gone x442-gone "Use when testing" 501
write_config "$R" '{"skills/gone/SKILL.md": {"F4": 1}}'
g "$R" add -A
g "$R" commit -q -m long
chk "before the delete the check passes" 0 "$(rc "$R" --all)"
mv "$R/skills/gone/SKILL.md" "$SCRATCH/gone-SKILL.md"
chk "a deleted file with a baseline entry fails --all" 1 "$(rc "$R" --all)"
chk "a deleted file reports fell" fell "$(jstat "$R" skills/gone/SKILL.md F4 --all)"
chk "update-baseline exits 0" 0 "$(rc "$R" --all --update-baseline)"
gone="$(python3 -I -c '
import json, sys
print(json.load(open(sys.argv[1] + "/.check-skill.json"))["baseline"])
' "$R")"
chk "update-baseline drops the deleted file's entry" "{}" "$gone"

echo "== E1 emoji"

# The emoji is built from its bytes, so this file holds none.
EMO="$(printf '\342\234\205')"
NOTES=skills/demo/notes.md

# note DIR : replace the notes doc of DIR with stdin.
note() { cat > "$1/$NOTES"; }

R="$SCRATCH/e1"
new_repo "$R"
printf 'Done %s\n' "$EMO" | note "$R"
chk "E1 emoji in prose fails" "rc=1 E1=rose" "rc=$(rc "$R") E1=$(jstat "$R" "$NOTES" E1)"
printf 'Done `%s`\n' "$EMO" | note "$R"
chk "E1 emoji in inline code passes" "rc=0 E1=none" "rc=$(rc "$R") E1=$(jstat "$R" "$NOTES" E1)"
printf 'Text\n\n```\nDone %s\n```\n' "$EMO" | note "$R"
chk "E1 emoji in a code block passes" "rc=0 E1=none" "rc=$(rc "$R") E1=$(jstat "$R" "$NOTES" E1)"
printf '~~~\nDone %s\n~~~\n' "$EMO" | note "$R"
chk "E1 emoji in a tilde fence passes" "rc=0 E1=none" "rc=$(rc "$R") E1=$(jstat "$R" "$NOTES" E1)"
printf '````\n```\nDone %s\n````\n' "$EMO" | note "$R"
chk "E1 emoji in a four-backtick fence, past an inner three-backtick line, passes" "rc=0 E1=none" \
  "rc=$(rc "$R") E1=$(jstat "$R" "$NOTES" E1)"
printf -- '- item\n\n  ```sh\n  echo %s\n  ```\n' "$EMO" | note "$R"
chk "E1 emoji in a fence indented under a list item passes" "rc=0 E1=none" \
  "rc=$(rc "$R") E1=$(jstat "$R" "$NOTES" E1)"
printf '```\ncode\n```\nDone %s\n' "$EMO" | note "$R"
chk "E1 emoji after a closed fence fails" rose "$(jstat "$R" "$NOTES" E1)"

echo "== L1 and L2 links"

R="$SCRATCH/l1"
new_repo "$R"
printf '[x](missing.md)\n' | note "$R"
chk "L1 missing file fails" "rc=1 L1=rose" "rc=$(rc "$R") L1=$(jstat "$R" "$NOTES" L1)"
printf '[x](https://example.com)\n\n[y](#top)\n\n# Top\n' | note "$R"
chk "L1 a URL and a heading anchor pass" "rc=0" "rc=$(rc "$R")"
printf '[x](SKILL.md) [y](./SKILL.md) [z](./) [w](SKILL.md#x)\n' | note "$R"
chk "L1 an existing file and an existing folder pass" "L1=none" "L1=$(jstat "$R" "$NOTES" L1)"
printf 'Use `[x](missing.md)` here.\n\n```\n[x](missing.md)\n```\n' | note "$R"
chk "L1 a link in inline code or a code block is not checked" "rc=0" "rc=$(rc "$R")"
printf '<!-- check-skill: allow L1 -->\n[x](missing.md)\n' | note "$R"
chk "L1 passes with the allow marker" "rc=0" "rc=$(rc "$R")"

R="$SCRATCH/l2"
new_repo "$R"
printf '## A b, c!\n\n## Dup\n\n## Dup\n\n<a id="z"></a>\n' > "$R/skills/demo/other.md"
printf '[x](other.md#nope)\n' | note "$R"
chk "L2 missing anchor fails" "rc=1 L2=rose L1=none" \
  "rc=$(rc "$R") L2=$(jstat "$R" "$NOTES" L2) L1=$(jstat "$R" "$NOTES" L1)"
printf '[x](other.md#a-b-c)\n' | note "$R"
chk "L2 a GitHub slug passes" "rc=0" "rc=$(rc "$R")"
printf '[x](other.md#dup) [y](other.md#dup-1)\n' | note "$R"
chk "L2 a duplicate heading resolves as name-1" "rc=0" "rc=$(rc "$R")"
printf '[x](other.md#dup-2)\n' | note "$R"
chk "L2 a second duplicate suffix is missing" rose "$(jstat "$R" "$NOTES" L2)"
printf '[x](other.md#z)\n' | note "$R"
chk "L2 an explicit a id resolves" "rc=0" "rc=$(rc "$R")"
printf '[x](#nope)\n\n# Real\n' | note "$R"
chk "L2 a missing anchor in the same file fails" rose "$(jstat "$R" "$NOTES" L2)"
printf '```\n# Hidden\n```\n\n[x](#hidden)\n' | note "$R"
chk "L2 a heading inside a code block does not count" rose "$(jstat "$R" "$NOTES" L2)"

R="$SCRATCH/l1staged"
new_repo "$R"
printf '[x](new.md)\n' | note "$R"
g "$R" add "$NOTES"
printf '# New\n' > "$R/skills/demo/new.md"
chk "L1 staged: a link to a file only in the working tree is missing" "rc=1 L1=rose" \
  "rc=$(rc "$R" --staged) L1=$(jstat "$R" "$NOTES" L1 --staged)"
g "$R" add skills/demo/new.md
chk "L1 staged: the link resolves once the file is staged" "rc=0" "rc=$(rc "$R" --staged)"

echo "== L3 skill names"

R="$SCRATCH/l3"
new_repo "$R"
printf 'Run /x442-nope now.\n' | note "$R"
chk "L3 an unknown skill fails" "rc=1 L3=rose" "rc=$(rc "$R") L3=$(jstat "$R" "$NOTES" L3)"
printf 'Run /x442-demo now, or `/x442-demo`.\n' | note "$R"
chk "L3 a known skill passes" "rc=0" "rc=$(rc "$R")"
printf 'See https://github.com/acme/x442-x for more.\n' | note "$R"
chk "L3 a URL is not checked" "rc=0" "rc=$(rc "$R")"
printf 'Run `/x442-nope` now.\n' | note "$R"
chk "L3 an unknown skill in inline code fails" rose "$(jstat "$R" "$NOTES" L3)"
printf '```\n/x442-nope\n```\n' | note "$R"
chk "L3 an unknown skill in a code block is not checked" "rc=0" "rc=$(rc "$R")"

echo "== S1 destructive commands"

R="$SCRATCH/s1"
new_repo "$R"
printf '```sh\nrm -rf build\n```\n' | note "$R"
chk "S1 rm -rf in a code block fails" "rc=1 S1=rose" "rc=$(rc "$R") S1=$(jstat "$R" "$NOTES" S1)"
printf '```sh\nrm -rf build  # check-skill: allow S1\n```\n' | note "$R"
chk "S1 the same line with an allow marker passes" "rc=0" "rc=$(rc "$R")"
printf '```sh\n# check-skill: allow S1\nrm -rf build\n```\n' | note "$R"
chk "S1 an allow marker on the line before passes" "rc=0" "rc=$(rc "$R")"
printf '```sh\ngit push --force-with-lease\n```\n' | note "$R"
chk "S1 git push --force-with-lease passes" "rc=0" "rc=$(rc "$R")"
printf '```sh\ngit push --force origin main\n```\n' | note "$R"
chk "S1 git push --force fails" rose "$(jstat "$R" "$NOTES" S1)"
printf '```sh\ngit push -f\n```\n' | note "$R"
chk "S1 git push -f fails" rose "$(jstat "$R" "$NOTES" S1)"
printf '```sh\ngit reset --hard HEAD\n```\n' | note "$R"
chk "S1 git reset --hard fails" rose "$(jstat "$R" "$NOTES" S1)"
printf 'Never run rm -rf in prose.\n' | note "$R"
chk "S1 rm -rf in prose is not S1" "rc=0 S1=none" "rc=$(rc "$R") S1=$(jstat "$R" "$NOTES" S1)"
printf '```sh\ntrash build\n```\n' | note "$R"
chk "S1 trash passes" "rc=0" "rc=$(rc "$R")"

echo "== the allow marker"

R="$SCRATCH/allow"
new_repo "$R"
printf '<!-- check-skill: allow E1 -->\nDone %s\n' "$EMO" | note "$R"
chk "allow E1 before an emoji line passes" "rc=0 E1=none" "rc=$(rc "$R") E1=$(jstat "$R" "$NOTES" E1)"
printf 'Done %s <!-- check-skill: allow E1 -->\n' "$EMO" | note "$R"
chk "allow E1 on the same line passes" "rc=0" "rc=$(rc "$R")"
printf '<!-- check-skill: allow W1 -->\nDone %s\n' "$EMO" | note "$R"
chk "allow W1 does not allow E1" "rc=1 E1=rose" "rc=$(rc "$R") E1=$(jstat "$R" "$NOTES" E1)"
printf '<!-- check-skill: allow -->\nDone %s\n' "$EMO" | note "$R"
chk "a bare allow marker allows nothing" "rc=1 E1=rose" "rc=$(rc "$R") E1=$(jstat "$R" "$NOTES" E1)"
printf '<!-- check-skill: allow E1 -->\n\nDone %s\n' "$EMO" | note "$R"
chk "an allow marker two lines above allows nothing" rose "$(jstat "$R" "$NOTES" E1)"
printf '<!-- check-skill: allow E1 -->\n[x](missing.md) %s\n' "$EMO" | note "$R"
chk "an allow marker covers its one rule and no other" "E1=none L1=rose" \
  "E1=$(jstat "$R" "$NOTES" E1) L1=$(jstat "$R" "$NOTES" L1)"

R="$SCRATCH/allow-f2"
new_repo "$R"
printf -- '---\nname: x442-demo\n# check-skill: allow F2\ndescription: Use when X: Y\n---\nbody\n' > "$R/$SKILL"
chk "an allow marker applies to a frontmatter rule" "rc=0 F2=none" "rc=$(rc "$R") F2=$(jstat "$R" "$SKILL" F2)"

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
