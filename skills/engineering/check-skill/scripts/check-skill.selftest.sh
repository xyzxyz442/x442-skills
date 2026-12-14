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
# Each body line is a list item, so the lines are separate prose units and not one long sentence.
mk_skill() {
  mkdir -p "$1/skills/$2"
  {
    printf -- '---\nname: %s\ndescription: %s\n---\n' "$3" "$4"
    awk -v n="$5" 'BEGIN { for (i = 1; i <= n; i++) print "- body line " i }'
  } > "$1/skills/$2/SKILL.md"
}

# has TEXT NEEDLE : yes when TEXT contains NEEDLE. A helper, because a case statement inside a
# command substitution does not parse on bash 3.2.
has() {
  case "$1" in
    *"$2"*) echo yes ;;
    *) echo no ;;
  esac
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

# check DIR ARGS... : run the check. Mode --all reads what git tracks, and the cases plant their
# findings as new files, so in that mode add the untracked files first. A modified tracked file is
# not staged, and --staged and --range runs are left as they are.
check() {
  local d="$1" a all=yes
  shift
  for a in "$@"; do
    case "$a" in --staged | --range) all=no ;; esac
  done
  if [ "$all" = yes ]; then
    g "$d" ls-files -z --others --exclude-standard | (cd "$d" && xargs -0 git add --) > /dev/null 2>&1
  fi
  python3 -I "$CHECK" --root "$d" "$@"
}

# rc DIR ARGS... : the exit code of the check.
rc() {
  check "$@" > /dev/null 2>&1
  echo $?
}

# out DIR ARGS... : stdout and stderr of the check.
out() {
  check "$@" 2>&1
}

# jstat DIR PATH RULE ARGS... : the --json status of PATH and RULE, or "none".
jstat() {
  local d="$1" p="$2" r="$3"
  shift 3
  check "$d" --json "$@" 2> /dev/null | python3 -I -c '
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
  check "$d" --json "$@" 2> /dev/null | python3 -I -c '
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

# --all reads what git tracks. An untracked scratch file must not turn the check red, and must not
# enter the baseline on --all --update-baseline. CI checks a clean clone, so it never sees one.
# The check helper would add the file, so these runs call the checker directly.
R="$SCRATCH/untracked"
new_repo "$R"
mk_skill "$R" scratch no-prefix-name "Use when testing" 3
python3 -I "$CHECK" --root "$R" --all > /dev/null 2>&1
chk "an untracked file does not fail --all" 0 "$?"
python3 -I "$CHECK" --root "$R" --all --update-baseline > /dev/null 2>&1
chk "an untracked file stays out of the baseline" no \
  "$(has "$(cat "$R/.check-skill.json")" "skills/scratch/SKILL.md")"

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

# The order SKILL.md gives: write the config with the prefix, then write the first baseline.
R="$SCRATCH/adopt-order"
git init -q "$R"
mk_skill "$R" demo x442-demo "Use when testing" 3
printf '{"prefix": "x442-", "include": ["skills/**/*.md"]}\n' > "$R/.check-skill.json"
bc="$(rc "$R" --all --update-baseline)"
f1="$(python3 -I -c 'import json,sys; print(any("F1" in r for r in json.load(open(sys.argv[1]))["baseline"].values()))' "$R/.check-skill.json")"
chk "prefix first, then --update-baseline: no F1 in the baseline and --all passes" \
  "rc=0 f1=False all=0" "rc=$bc f1=$f1 all=$(rc "$R" --all)"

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
  *'baseline names the old path skills/demo/SKILL.md — run python3 -I '*'check-skill.py --staged --update-baseline and stage .check-skill.json'*) stale=yes ;;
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

echo "== W1 sentence length"

# ws N : N words, "word word ...".
ws() { awk -v n="$1" 'BEGIN { for (i = 1; i <= n; i++) printf "%s%s", (i > 1 ? " " : ""), "word"; printf "\n" }'; }
# split_n TEXT : the number of sentences split_sentences finds in TEXT.
split_n() {
  python3 -I -c '
import importlib.util, sys
spec = importlib.util.spec_from_file_location("check_skill", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
sys.modules["check_skill"] = mod
spec.loader.exec_module(mod)
print(len(mod.split_sentences(sys.argv[2])))
' "$CHECK" "$1"
}

R="$SCRATCH/w1"
new_repo "$R"
printf '%s.\n' "$(ws 26)" | note "$R"
chk "W1 a 26-word sentence fails" "rc=1 W1=rose" "rc=$(rc "$R") W1=$(jstat "$R" "$NOTES" W1)"
msg="$(out "$R")"
has=no
case "$msg" in *'sentence of 26 words (limit 25)'*) has=yes ;; esac
chk "W1 the message gives the count and the limit" yes "$has"
printf '%s.\n' "$(ws 25)" | note "$R"
chk "W1 a 25-word sentence passes" "rc=0 W1=none" "rc=$(rc "$R") W1=$(jstat "$R" "$NOTES" W1)"
printf 'Intro line.\n\n%s.\n' "$(ws 26)" | note "$R"
line="$(check "$R" --json 2> /dev/null | python3 -I -c '
import json, sys
print(json.load(sys.stdin)["files"][sys.argv[1]]["W1"]["findings"][0]["line"])
' "$NOTES")"
chk "W1 the finding sits on the unit's first line" 3 "$line"
printf '%s. Next %s.\n' "$(ws 26)" "$(ws 25)" | note "$R"
chk "W1 one finding per long sentence" 2 "$(jcount "$R" "$NOTES" W1)"

echo "== W1 ordered steps and wrapped items"

printf '1. %s.\n' "$(ws 21)" | note "$R"
chk "W1 a 21-word ordered step fails" "rc=1 W1=rose" "rc=$(rc "$R") W1=$(jstat "$R" "$NOTES" W1)"
msg="$(out "$R")"
has=no
case "$msg" in *'sentence of 21 words (limit 20)'*) has=yes ;; esac
chk "W1 the ordered limit is 20" yes "$has"
printf '1. %s.\n' "$(ws 20)" | note "$R"
chk "W1 a 20-word ordered step passes" "rc=0" "rc=$(rc "$R")"
printf -- '- %s.\n' "$(ws 21)" | note "$R"
chk "W1 a 21-word bullet passes" "rc=0 W1=none" "rc=$(rc "$R") W1=$(jstat "$R" "$NOTES" W1)"
printf -- '- Alpha %s.\n  Beta %s\n  %s.\n' "$(ws 14)" "$(ws 6)" "$(ws 8)" | note "$R"
chk "W1 a bullet of two 15-word sentences wrapped over three lines passes" "rc=0 W1=none" \
  "rc=$(rc "$R") W1=$(jstat "$R" "$NOTES" W1)"
printf -- '- %s\n  %s.\n' "$(ws 13)" "$(ws 13)" | note "$R"
chk "W1 a bullet wrapped over two lines is one text, so 26 words fail" rose "$(jstat "$R" "$NOTES" W1)"
printf '%s\n%s.\n' "$(ws 13)" "$(ws 13)" | note "$R"
chk "W1 a paragraph wrapped over two lines is one text, so 26 words fail" rose "$(jstat "$R" "$NOTES" W1)"
printf '1. %s.\n2. %s.\n' "$(ws 19)" "$(ws 21)" | note "$R"
chk "W1 each ordered item is its own unit" "W1=1" "W1=$(jcount "$R" "$NOTES" W1)"
printf -- '- [ ] %s.\n' "$(ws 25)" | note "$R"
chk "W1 a task checkbox is not a word" "rc=0" "rc=$(rc "$R")"

echo "== W1 skips non-prose"

R="$SCRATCH/w1skip"
new_repo "$R"
LONG30="$(ws 30)"
printf '| %s |\n' "$LONG30" | note "$R"
chk "W1 ignores a table row" "rc=0" "rc=$(rc "$R")"
printf '# %s\n' "$LONG30" | note "$R"
chk "W1 ignores a heading" "rc=0" "rc=$(rc "$R")"
printf '> %s.\n' "$LONG30" | note "$R"
chk "W1 ignores a block quote" "rc=0" "rc=$(rc "$R")"
printf '<!-- %s. -->\n' "$LONG30" | note "$R"
chk "W1 ignores a one-line HTML comment" "rc=0" "rc=$(rc "$R")"
printf '<!--\n%s.\n%s.\n-->\n' "$LONG30" "$LONG30" | note "$R"
chk "W1 ignores a multi-line HTML comment" "rc=0" "rc=$(rc "$R")"
printf '```\n%s.\n```\n' "$LONG30" | note "$R"
chk "W1 ignores a code block" "rc=0" "rc=$(rc "$R")"
printf -- '---\ntitle: %s\n---\nShort body.\n' "$LONG30" | note "$R"
chk "W1 ignores frontmatter" "rc=0" "rc=$(rc "$R")"
printf -- '---\nname: x442-demo\ndescription: %s\n---\n- body line\n' "$LONG30" > "$R/$SKILL"
chk "W1 ignores a SKILL.md description" "W1=none" "W1=$(jstat "$R" "$SKILL" W1)"
mk_skill "$R" demo x442-demo "Use when testing" 3
printf 'Use `%s` here.\n' "$LONG30" | note "$R"
chk "W1 counts inline code as one word" "rc=0" "rc=$(rc "$R")"
printf '# Other\n' > "$R/skills/demo/other.md"
printf 'See [%s](other.md) now.\n' "$(ws 24)" | note "$R"
chk "W1 counts a link as its text" "W1=rose" "W1=$(jstat "$R" "$NOTES" W1)"
printf '<!-- %s. -->\nShort.\n' "$LONG30" | note "$R"
chk "W1 text after a comment line is its own unit" "rc=0" "rc=$(rc "$R")"

echo "== W1 sentence splitting"

chk "split: e.g. is not a boundary" 1 "$(split_n 'Use e.g. this one.')"
chk "split: e.g. before a capital is not a boundary" 1 "$(split_n 'Use e.g. This one.')"
chk "split: i.e. is not a boundary" 1 "$(split_n 'See i.e. that.')"
chk "split: i.e. before a capital is not a boundary" 1 "$(split_n 'See i.e. That one.')"
chk "split: etc. before a capital is not a boundary" 1 "$(split_n 'Bring tea, etc. Then go.')"
chk "split: vs. before a capital is not a boundary" 1 "$(split_n 'Tea vs. Coffee is old.')"
chk "split: cf. before a capital is not a boundary" 1 "$(split_n 'Compare cf. Section two.')"
chk "split: a version number v0.15.50" 1 "$(split_n 'Pin v0.15.50 now.')"
chk "split: a version number 1.2.3" 1 "$(split_n 'Version 1.2.3 works.')"
chk "split: a URL" 1 "$(split_n 'Read https://example.com/a.b now.')"
chk "split: dots in inline code" 1 "$(split_n 'Run `a.b.c` here.')"
chk "split: a full stop before a capital is a boundary" 2 "$(split_n 'One two. Three four.')"
chk "split: a question mark and an exclamation mark are boundaries" 3 "$(split_n 'Is it so? Yes! Go on.')"
chk "split: a boundary before a quote, a star, a bracket or a backtick" 5 \
  "$(split_n 'One. "Two" three. *Four* five. (Six) seven. `eight` nine.')"
chk "split: a closing bold mark stays with its sentence" 2 "$(split_n '**Note.** Then more text.')"
chk "split: a lower-case word after a dot is not a boundary" 1 "$(split_n 'Done. then more.')"

R="$SCRATCH/w1split"
new_repo "$R"
base='Use e.g. Alpha, i.e. Beta, etc. Gamma vs. Delta cf. Epsilon with v0.15.50 now and 1.2.3 here via https://example.com/a.b Zeta or `a.b.c` Eta'
pad=$((26 - $(printf '%s' "$base" | wc -w)))
printf '%s %s.\n' "$base" "$(ws "$pad")" | note "$R"
chk "W1 the false-split fixture is exactly 26 words" 26 "$(printf '%s %s.' "$base" "$(ws "$pad")" | wc -w | tr -d ' ')"
chk "W1 no false split: the 26-word sentence stays one finding" "W1=1" "W1=$(jcount "$R" "$NOTES" W1)"

echo "== W1 and W2 allow markers"

R="$SCRATCH/w1allow"
new_repo "$R"
printf '<!-- check-skill: allow W1 -->\n%s.\n' "$(ws 26)" | note "$R"
chk "W1 an allow marker on the line before the unit passes" "rc=0" "rc=$(rc "$R")"
printf '%s. <!-- check-skill: allow W1 -->\n' "$(ws 25)" | note "$R"
chk "W1 the marker text is not counted as words" "rc=0 W1=none" "rc=$(rc "$R") W1=$(jstat "$R" "$NOTES" W1)"
printf '%s. <!-- check-skill: allow W1 -->\n' "$(ws 26)" | note "$R"
chk "W1 an allow marker on the unit's first line passes" "rc=0" "rc=$(rc "$R")"
printf '<!-- check-skill: allow W2 -->\n%s.\n' "$(ws 26)" | note "$R"
chk "W1 an allow W2 marker does not allow W1" rose "$(jstat "$R" "$NOTES" W1)"
printf '<!-- check-skill: allow W2 -->\nPlease utilize it.\n' | note "$R"
chk "W2 an allow marker passes" "rc=0" "rc=$(rc "$R")"

echo "== W2 banned words"

R="$SCRATCH/w2"
new_repo "$R"
printf 'Please utilize the tool.\n' | note "$R"
chk "W2 utilize fails" "rc=1 W2=rose" "rc=$(rc "$R") W2=$(jstat "$R" "$NOTES" W2)"
msg="$(out "$R")"
has=no
case "$msg" in *'utilize → use'*) has=yes ;; esac
chk "W2 the message gives utilize → use" yes "$has"
printf 'Utilize the tool.\n' | note "$R"
chk "W2 a capital Utilize fails" rose "$(jstat "$R" "$NOTES" W2)"
printf 'We utilized the tool and it utilizes more.\n' | note "$R"
chk "W2 utilized and utilizes fail, one finding each" "W2=2" "W2=$(jcount "$R" "$NOTES" W2)"
printf 'Please use `utilize` in code.\n' | note "$R"
chk "W2 the word in inline code passes" "rc=0 W2=none" "rc=$(rc "$R") W2=$(jstat "$R" "$NOTES" W2)"
printf '```\nutilize the tool\n```\n' | note "$R"
chk "W2 the word in a code block passes" "rc=0" "rc=$(rc "$R")"
printf 'Do this in order to ship.\n' | note "$R"
chk "W2 the phrase in order to fails" "rc=1 W2=rose" "rc=$(rc "$R") W2=$(jstat "$R" "$NOTES" W2)"
msg="$(out "$R")"
has=no
case "$msg" in *'in order to → to'*) has=yes ;; esac
chk "W2 the phrase message gives in order to → to" yes "$has"
printf 'Do this in\norder to ship.\n' | note "$R"
chk "W2 a phrase wrapped over two lines fails" rose "$(jstat "$R" "$NOTES" W2)"
printf 'A utilization report and a leverager.\n' | note "$R"
chk "W2 matches whole words only" "rc=0" "rc=$(rc "$R")"
printf '# Utilize it\n\n| utilize |\n|---|\n\n> utilize it\n' | note "$R"
chk "W2 ignores a heading, a table and a block quote" "rc=0" "rc=$(rc "$R")"
printf '# Other\n' > "$R/skills/demo/other.md"
printf 'See [utilize it](other.md) now.\n' | note "$R"
chk "W2 checks link text" rose "$(jstat "$R" "$NOTES" W2)"
printf 'See [it](https://example.com/utilize) now.\n' | note "$R"
chk "W2 does not check a link target" "rc=0" "rc=$(rc "$R")"
printf 'Prior to that, a number of seamless, robust steps facilitate it and we commence, then leverage it.\n' | note "$R"
chk "W2 the rest of the seed list is found" "W2=7" "W2=$(jcount "$R" "$NOTES" W2)"
printf 'We are leveraging it, utilizing it and facilitating it.\n' | note "$R"
chk "W2 an ing ending fails, with the e dropped" "W2=3" "W2=$(jcount "$R" "$NOTES" W2)"
printf 'The cache serves as a proxy.\n' | note "$R"
chk "W2 an unslop entry fails (serves as)" "rc=1 W2=rose" "rc=$(rc "$R") W2=$(jstat "$R" "$NOTES" W2)"
msg="$(out "$R")"
has=no
case "$msg" in *'serves as → is'*) has=yes ;; esac
chk "W2 the unslop message gives serves as → is" yes "$has"
printf -- '- Utilize it.\n- Fine.\n' | note "$R"
chk "W2 checks list items" rose "$(jstat "$R" "$NOTES" W2)"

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

echo "== the update command in messages (A1)"

R="$SCRATCH/a1-fell"
new_repo "$R"
mk_skill "$R" demo x442-demo "Use when testing" 500
write_config "$R" '{"skills/demo/SKILL.md": {"F4": 1}}'
msg="$(out "$R")"
full=no
case "$msg" in *'run python3 -I '*'check-skill.py --all --update-baseline and stage .check-skill.json'*) full=yes ;; esac
chk "fell message prints the full command for --all mode" yes "$full"
mk_skill "$R" demo x442-demo "Use when testing" 500
g "$R" add -A
msg="$(out "$R" --staged)"
full=no
case "$msg" in *'run python3 -I '*'check-skill.py --staged --update-baseline and stage'*) full=yes ;; esac
# The staged run sees no change (nothing staged), so use a staged fall instead.
mk_skill "$R" demo x442-demo "Use when testing" 3
g "$R" add -A
msg="$(out "$R" --staged)"
case "$msg" in *'run python3 -I '*'check-skill.py --staged --update-baseline and stage'*) full=yes ;; esac
chk "fell message prints the full command for --staged mode" yes "$full"

R="$SCRATCH/a1-rise"
new_repo "$R"
mk_skill "$R" demo x442-demo "Use when testing" 501
msg="$(out "$R" --all --update-baseline)"
rise=no
case "$msg" in *'accepted rise: skills/demo/SKILL.md F4 0 -> 1'*) rise=yes ;; esac
chk "update-baseline prints each accepted rise" "rc=0 rise=yes" "rc=$(rc "$R" --all --update-baseline) rise=$rise"
mk_skill "$R" demo x442-demo "Use when testing" 3
msg="$(out "$R" --all --update-baseline)"
quiet=yes
case "$msg" in *'accepted rise'*) quiet=no ;; esac
chk "update-baseline prints no rise line for a fall" yes "$quiet"

echo "== the rename or delete note (A2)"

NOTE_TEXT='a rename or delete can break links in other files'
R="$SCRATCH/a2-rename"
new_repo "$R"
mkdir -p "$R/skills/moved"
g "$R" mv skills/demo skills/moved/demo
msg="$(out "$R" --staged)"
got=no
case "$msg" in *"$NOTE_TEXT"*'re-checked the links in every file'*) got=yes ;; esac
chk "a staged rename prints the note and exits 0" "rc=0 note=yes" "rc=$(rc "$R" --staged) note=$got"
# --update-baseline does not re-check the links, so its note sends the reader to --all.
msg="$(out "$R" --staged --update-baseline)"
got=no
case "$msg" in *"$NOTE_TEXT"*'run --all before you push'*) got=yes ;; esac
chk "a staged rename with --update-baseline prints the --all note" yes "$got"

R="$SCRATCH/a2-delete"
new_repo "$R"
g "$R" rm -q skills/demo/SKILL.md
msg="$(out "$R" --staged)"
got=no
case "$msg" in *"$NOTE_TEXT"*) got=yes ;; esac
chk "a staged delete prints the note" yes "$got"

R="$SCRATCH/a2-range"
new_repo "$R"
g "$R" rm -q skills/demo/SKILL.md
g "$R" commit -q -m del
msg="$(out "$R" --range HEAD~1..HEAD)"
got=no
case "$msg" in *"$NOTE_TEXT"*) got=yes ;; esac
chk "a ranged delete prints the note" yes "$got"

R="$SCRATCH/a2-none"
new_repo "$R"
mk_skill "$R" demo x442-demo "Use when testing" 4
g "$R" add -A
msg="$(out "$R" --staged)"
got=no
case "$msg" in *"$NOTE_TEXT"*) got=yes ;; esac
chk "a plain edit prints no note" no "$got"

# A rename or delete re-checks the links (L1-L3) of every in-scope file, not only the staged ones.
# GUIDE links to the demo skill and holds one long sentence, which its baseline allows.
GUIDE=skills/other/guide.md
mk_linked_repo() { # DIR : a committed repo where GUIDE links to skills/demo/SKILL.md
  new_repo "$1"
  mkdir -p "$1/skills/other"
  printf '[demo](../demo/SKILL.md)\n\n%s.\n' "$(ws 26)" > "$1/$GUIDE"
  write_config "$1" '{"skills/other/guide.md": {"W1": 1}}'
  g "$1" add -A
  g "$1" commit -q -m guide
}

R="$SCRATCH/a2-cross-rename"
mk_linked_repo "$R"
mkdir -p "$R/skills/moved"
g "$R" mv skills/demo skills/moved/demo
chk "a staged rename fails on a link it broke in an unstaged file" "rc=1 L1=rose" \
  "rc=$(rc "$R" --staged) L1=$(jstat "$R" "$GUIDE" L1 --staged)"
chk "a link-only re-check does not report a rule it did not run as fell" none \
  "$(jstat "$R" "$GUIDE" W1 --staged)"
rc "$R" --staged --update-baseline > /dev/null
chk "staged update-baseline leaves the re-checked file's entry alone" '{"W1": 1}' "$(
  python3 -I -c 'import json, sys; print(json.dumps(json.load(open(sys.argv[1]))["baseline"]["skills/other/guide.md"]))' \
    "$R/.check-skill.json"
)"

R="$SCRATCH/a2-cross-range"
mk_linked_repo "$R"
g "$R" rm -q skills/demo/SKILL.md
g "$R" commit -q -m del
chk "a ranged delete fails on a link it broke in a file the range did not change" 1 \
  "$(rc "$R" --range HEAD~1..HEAD)"

R="$SCRATCH/a2-cross-intact"
mk_linked_repo "$R"
mk_skill "$R" spare x442-spare "Use when testing" 3
g "$R" add -A
g "$R" commit -q -m spare
g "$R" rm -q skills/spare/SKILL.md
chk "a delete that breaks no link passes" 0 "$(rc "$R" --staged)"

echo "== a finding on a changed line is marked"

# A file with two baselined W1 findings gets a third. The output lists all three, and only the
# finding on the line the diff changed carries the mark.
MARK='(changed line)'
R="$SCRATCH/mark"
new_repo "$R"
printf '%s.\n\n%s.\n' "$(ws 26)" "$(ws 27)" | note "$R"
write_config "$R" '{"skills/demo/notes.md": {"W1": 2}}'
g "$R" add -A
g "$R" commit -q -m two
printf '%s.\n\n%s.\n\n%s.\n' "$(ws 26)" "$(ws 27)" "$(ws 28)" | note "$R"
msg="$(out "$R")"
chk "--all marks the finding on the changed line" yes "$(has "$msg" "$NOTES:5 W1 sentence of 28 words (limit 25) $MARK")"
chk "--all leaves the unchanged findings unmarked" "no no" \
  "$(has "$msg" "$NOTES:1 W1 sentence of 26 words (limit 25) $MARK") $(has "$msg" "$NOTES:3 W1 sentence of 27 words (limit 25) $MARK")"
g "$R" add -A
msg="$(out "$R" --staged)"
chk "--staged marks the finding on the changed line" "yes no" \
  "$(has "$msg" "$NOTES:5 W1 sentence of 28 words (limit 25) $MARK") $(has "$msg" "$NOTES:1 W1 sentence of 26 words (limit 25) $MARK")"
g "$R" commit -q -m three
msg="$(out "$R" --range HEAD~1..HEAD)"
chk "--range marks the finding on the changed line" "yes no" \
  "$(has "$msg" "$NOTES:5 W1 sentence of 28 words (limit 25) $MARK") $(has "$msg" "$NOTES:3 W1 sentence of 27 words (limit 25) $MARK")"
msg="$(out "$R" --all-findings)"
chk "a rule that did not rise is not marked" no "$(has "$msg" "$MARK")"

# A staged rename with one added sentence: the diff pairs the old path with the new one, so only
# the added line is marked, not every line of a file that would otherwise look new.
R="$SCRATCH/mark-rename"
new_repo "$R"
printf '%s.\n\n%s.\n' "$(ws 26)" "$(ws 27)" | note "$R"
write_config "$R" '{"skills/moved/notes.md": {"W1": 2}}'
g "$R" add -A
g "$R" commit -q -m two
mkdir -p "$R/skills/moved"
g "$R" mv "$NOTES" skills/moved/notes.md
printf '%s.\n\n%s.\n\n%s.\n' "$(ws 26)" "$(ws 27)" "$(ws 28)" > "$R/skills/moved/notes.md"
g "$R" add -A
msg="$(out "$R" --staged)"
chk "after a staged rename only the changed line is marked" "yes no" \
  "$(has "$msg" "skills/moved/notes.md:5 W1 sentence of 28 words (limit 25) $MARK") $(has "$msg" "skills/moved/notes.md:1 W1 sentence of 26 words (limit 25) $MARK")"

# An added line "++ b/one" shows as "+++ b/one" in the diff, the shape of a file header. Inside a hunk it is content, not
# a file header, so a later hunk of the same file is still marked.
R="$SCRATCH/mark-plusplus"
new_repo "$R"
printf 'one\n\ntwo\n\nthree\n' | note "$R"
g "$R" add -A
g "$R" commit -q -m short
printf '++ b/one\n\ntwo\n\nthree\n\n%s.\n' "$(ws 26)" | note "$R"
chk "a content line that starts with ++ does not end the marks" yes \
  "$(has "$(out "$R")" "$NOTES:7 W1 sentence of 26 words (limit 25) $MARK")"

echo "== the root (B1)"

NOGIT="$SCRATCH/not-a-repo"
mkdir -p "$NOGIT"
msg="$(out "$NOGIT")"
chk "a --root that is not a git work tree exits 2 with a message" "rc=2 msg=yes" \
  "rc=$(rc "$NOGIT") msg=$(has "$msg" 'not a git work tree')"

R="$SCRATCH/b1-sub"
new_repo "$R"
mkdir -p "$R/skills/demo/deep"
chk "a --root that names a subfolder resolves to the git top level" "rc=0 F4=none" \
  "rc=$(rc "$R/skills/demo/deep") F4=$(jstat "$R/skills/demo/deep" "$SKILL" F4)"
mk_skill "$R" demo x442-demo "Use when testing" 501
chk "a --root subfolder finds the same findings as the top level" "rc=1 F4=rose" \
  "rc=$(rc "$R/skills/demo/deep") F4=$(jstat "$R/skills/demo/deep" "$SKILL" F4)"

R="$SCRATCH/b1-nogit"
new_repo "$R"
PYBIN="$(command -v python3)"
msg="$(PATH=/nonexistent "$PYBIN" -I "$CHECK" --root "$R" 2>&1)"
code=$?
chk "a missing git binary exits 2 with a message and no traceback" "rc=2 msg=yes tb=no" \
  "rc=$code msg=$(has "$msg" 'git was not found') tb=$(has "$msg" Traceback)"

echo "== literal pathspecs (B3)"

R="$SCRATCH/b3-glob"
new_repo "$R"
printf '# Real\n' > "$R/skills/demo/real.md"
printf '# Star\n' > "$R/skills/demo/lit*.md"
printf '[a](re*.md) [b](lit*.md)\n' | note "$R"
g "$R" add -A
g "$R" commit -q -m glob
chk "all: a glob character names no file but itself" "L1=rose count=1" \
  "L1=$(jstat "$R" "$NOTES" L1 --all) count=$(jcount "$R" "$NOTES" L1 --all)"
printf '[a](re*.md) [b](lit*.md) more\n' | note "$R"
g "$R" add -A
chk "staged: the same target set gives the same L1 count" "1" "$(jcount "$R" "$NOTES" L1 --staged)"
printf '\n' >> "$R/$NOTES"
g "$R" commit -q -am more
chk "range: the same target set gives the same L1 count" "1" "$(jcount "$R" "$NOTES" L1 --range HEAD~1..HEAD)"

echo "== verify-check-skill.sh"

VERIFY="$HERE/verify-check-skill.sh"

# vjson DIR ID : the level of the finding with that ID in the verifier's --json, or "none".
vjson() {
  bash "$VERIFY" "$1" --json 2> /dev/null | python3 -I -c '
import json, sys
try:
    levels = [f["level"] for f in json.load(sys.stdin)["findings"] if f["id"] == sys.argv[1]]
    print(",".join(levels) if levels else "none")
except Exception:
    print("none")
' "$2"
}

R="$SCRATCH/verify-clean"
new_repo "$R"
bash "$VERIFY" "$R" > "$SCRATCH/verify-clean.out" 2>&1
vrc=$?
summary="$(grep '^Summary:' "$SCRATCH/verify-clean.out")"
chk "verify passes a clean repo" "rc=0 Summary: 2 passed, 1 warnings, 0 failed" "rc=$vrc $summary"
# The repo has no hook, and a missing hook is a warning, not a failure.
chk "verify warns when no hook calls the check" "pass warn" \
  "$(vjson "$R" config.present) $(vjson "$R" hook.wired)"
mkdir -p "$R/scripts"
printf '#!/usr/bin/env bash\npython3 -I check-skill.py --staged\n' > "$R/scripts/husky-pre-commit.local.sh"
chk "verify finds the hook in the local pre-commit script" pass "$(vjson "$R" hook.wired)"

R="$SCRATCH/verify-f2"
new_repo "$R"
printf -- '---\nname: x442-demo\ndescription: Use when X: Y\n---\nbody\n' > "$R/$SKILL"
bash "$VERIFY" "$R" > "$SCRATCH/verify-f2.out" 2>&1
vrc=$?
named=no
grep -q '^  \[FAIL\].*F2' "$SCRATCH/verify-f2.out" && named=yes
chk "verify fails a planted F2" "rc=1 named=yes check.clean=fail" "rc=$vrc named=$named check.clean=$(vjson "$R" check.clean)"

R="$SCRATCH/verify-noconfig"
new_repo "$R"
mv "$R/.check-skill.json" "$R/.check-skill.json.off"
bash "$VERIFY" "$R" > /dev/null 2>&1
vrc=$?
chk "verify fails with no config" "fail rc=1" "$(vjson "$R" config.present) rc=$vrc"

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
