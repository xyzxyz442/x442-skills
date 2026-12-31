#!/usr/bin/env bash
# `handoff search`: literal words over live and closed handoffs, the filters, the order, the limit,
# and what a restricted handoff may show.
# Not run on its own — handoff.selftest.sh sources it, so it uses that suite's frozen payload
# ($SRC), its helpers (mkboard, hb, mkshared_grouped, chk, chk_contains) and its counters.
# Run: bash handoff.selftest.sh
[ -n "${SRC:-}" ] && declare -F mkboard > /dev/null || {
  echo "search.selftest.sh is sourced by handoff.selftest.sh — run that instead." >&2
  exit 2
}

se_doc() { # file title body [extra-frontmatter-line...]
  local f="$1" t="$2" b="$3"
  shift 3
  mkdir -p "$(dirname "$f")"
  {
    printf -- '---\nid: %s\ntitle: %s\nschema: %s\n' "$(basename "$f" .md)" "$t" "$CUR_SCHEMA"
    printf '%s\n' "$@"
    printf -- '---\n\n<!-- Never commit a passphrase. -->\n\n## Context\n\n%s\n' "$b"
  } > "$f"
}
SE="$(mkboard)"
SEB="$SE/.agents/handoff"
SEA="$SEB/archive"
se() { hb "$SE" search "$@"; }
se_ids() { se "$@" | sed -n 's/^\([a-z0-9/-]*-handoff\) .*/\1/p' | sed 's/-handoff$//' | paste -sd' ' -; }

printf '\nhandoff search finds literal words\n'
se_doc "$SEB/se-live-handoff.md" "Live tenant work" "The Tenant switch loses rbac state." "status: open" "audience: acme-api" "updated: 2026-12-28"
se_doc "$SEA/se-dec-handoff.md" "December gap" $'First line about RBAC.\nSecond line about the tenant.' "status: done" "audience: acme-api" "verified_at: 2026-12-10"
se_doc "$SEA/se-nov-handoff.md" "November gap" "Tenant and rbac again." "status: done" "audience: acme-web" "repos: [acme-api, acme-lib]" "verified_at: 2026-11-10"
se_doc "$SEA/se-dot-handoff.md" "Pattern text" $'Literal a.b* here.\nCosts $HOME and back\\slash, 100% [x]' "status: done" "verified_at: 2026-10-01"
se_doc "$SEA/se-axb-handoff.md" "Not the pattern" "axbbb only." "status: done" "verified_at: 2026-10-02"
se_doc "$SEB/se-wait-handoff.md" "Waiting" "Nothing." "status: blocked" "updated: 2026-12-01"
SE_ST="$(cd "$SE" && git status --porcelain && cat .agents/handoff/*.md .agents/handoff/archive/*.md | cksum)"

chk "words on different lines, any case, live first then newest" "se-live se-dec se-nov" "$(se_ids RBAC tenant)"
chk "every word must occur" "No handoff matches." "$(se rbac zebra)"
se rbac zebra > /dev/null
chk "no match exits 0" "0" "$?"
chk "a word is not a pattern" "se-dot" "$(se_ids 'a.b*')"
chk "shell and regex characters are text" "se-dot" "$(se_ids '$HOME' 'back\slash' '100%' '[x]')"
chk "a quoted phrase is one word" "se-dec" "$(se_ids 'line about the tenant')"
chk "a word that looks like a flag, after --" "No handoff matches." "$(se -- --limit)"
chk "the title counts" "se-dec" "$(se_ids december)"
chk "the id counts" "se-nov" "$(se_ids se-nov)"
chk "the suffix of the id does not count" "No handoff matches." "$(se handoff)"
chk "nor does a part of it" "No handoff matches." "$(se -- -hand)"
chk "a full id still finds its handoff" "se-nov" "$(se_ids se-nov-handoff)"
se_doc "$SEA/se-handoff-text-handoff.md" "In the id" "Nothing." "status: done" "verified_at: 2026-06-02"
se_doc "$SEA/se-said-handoff.md" "In the text" "The handoff was late." "status: done" "verified_at: 2026-06-01"
chk "the word handoff matches an id or a text that uses it" "se-handoff-text se-said" "$(se_ids handoff)"
mv "$SEA/se-handoff-text-handoff.md" "$SEA/se-said-handoff.md" "$SRC/lint/"
chk "a comment of the template does not match" "No handoff matches." "$(se passphrase)"
se_doc "$SEA/se-inline-handoff.md" "Inline" $'Write `<!--` to open a comment.\nThe needle is here.\n\n<!-- never closed: haystack\n\n## Next\n\nA thimble.' "status: done" "verified_at: 2026-06-01"
chk "a comment mark inside a line hides nothing" "se-inline" "$(se_ids needle)"
chk "a comment that never closes ends at the next heading" "se-inline" "$(se_ids thimble)"
chk "and its own text stays out" "No handoff matches." "$(se haystack)"
mv "$SEA/se-inline-handoff.md" "$SRC/lint/"
chk "a frontmatter key does not match" "No handoff matches." "$(se audience)"
chk_contains "a row names status, month and title" "$(se december | tr -s ' ')" "se-dec-handoff done 2026-12 December gap"
chk_contains "a live row says live" "$(se 'loses rbac' | tr -s ' ')" "se-live-handoff open live Live tenant work"
chk_contains "the second line is the first matching line" "$(se tenant --month 2026-12)" "    Second line about the tenant."

printf '\nhandoff search filters\n'
chk "--month reads closed handoffs only" "se-dec" "$(se_ids tenant --month 2026-12)"
chk_contains "--month 2026-13 is refused" "$(se x --month 2026-13)" "YYYY-MM"
chk_contains "--month dec is refused" "$(se x --month dec)" "YYYY-MM"
chk "--repo matches the audience or repos" "se-live se-dec se-nov" "$(se_ids --repo acme-api)"
chk "--repo matches an entry of repos" "se-nov" "$(se_ids --repo acme-lib)"
chk "--repo needs the whole name" "No handoff matches." "$(se --repo acme)"
chk "--status alone is enough" "se-wait" "$(se_ids --status blocked)"
chk_contains "no word and no filter is refused" "$(se)" "usage: handoff search"
chk_contains "an unknown flag is refused" "$(se x --bogus)" "unknown flag: --bogus"
chk "a refused search does not exit 0" "no" "$(cd "$SE" && ./.agents/handoff/handoff search > /dev/null 2>&1 && echo yes || echo no)"

printf '\na bundle child is searched under the month that lists it\n'
se_doc "$SEA/se-kid-handoff.md" "Kid" "mango" "type: coordination" "status: done" "verified_at: 2026-08-10"
se_doc "$SEA/se-suite-handoff.md" "Suite" "none" "type: orchestrator" "status: done" "children: [se-kid]" "verified_at: 2026-09-10"
chk "--month agrees with the month index" "se-kid" "$(se_ids mango --month 2026-09)"
mv "$SEA/se-kid-handoff.md" "$SEA/se-suite-handoff.md" "$SRC/lint/"

chk "a search writes nothing" "$SE_ST" "$(cd "$SE" && git status --porcelain && cat .agents/handoff/*.md .agents/handoff/archive/*.md | cksum)"

printf '\nhandoff search limits\n'
for i in $(seq 10 34); do se_doc "$SEA/se-many$i-handoff.md" "Many $i" "papaya" "status: done" "verified_at: 2026-07-$i"; done
chk "20 results by default" "20" "$(se papaya | grep -c '^se-many')"
chk "the last line counts the rest" "5 more — narrow the words or use --limit N" "$(se papaya | tail -1)"
chk "--limit 2" "2" "$(se papaya --limit 2 | grep -c '^se-many')"
chk "no rest line when all are shown" "0" "$(se papaya --limit 25 | grep -c ' more — ')"
chk_contains "--limit 0 is refused" "$(se x --limit 0)" "--limit"
chk_contains "--limit x is refused" "$(se x --limit x)" "--limit"
chk_contains "a --limit that no shell can compare is refused" "$(se papaya --limit 99999999999999999999)" "--limit takes a number"
se_doc "$SEA/se-long-handoff.md" "Long" "guava $(printf 'é%.0s' $(seq 1 400))" "status: done" "verified_at: 2026-07-01"
SE_LEN="$(se guava | sed -n '/^    /s/^    //p' | python3 -I -c 'import sys; print(len(sys.stdin.buffer.read().decode("utf-8", "replace").rstrip("\n")))')"
# A C locale counts bytes, so the lower bound allows for two bytes in each character.
chk "a long line is cut at 160 characters" "yes" "$([ "$SE_LEN" -le 160 ] && [ "$SE_LEN" -gt 70 ] && echo yes || echo no)"
# Two lines of which one has its cut inside a character, whatever the length of the word before it.
se_doc "$SEA/se-cut1-handoff.md" "Cut" "lemon $(printf 'é%.0s' $(seq 1 400))" "status: done" "verified_at: 2026-07-01"
se_doc "$SEA/se-cut2-handoff.md" "Cut" "lemons $(printf 'é%.0s' $(seq 1 400))" "status: done" "verified_at: 2026-07-01"
se_cut() { # locale -> the length of each line in characters, or "broken"
  LC_ALL="$1" se lemon | python3 -I -c 'import sys
try: print(*sorted(len(l.strip()) for l in sys.stdin.buffer.read().decode("utf-8").split("\n") if l[:4] == "    "))
except UnicodeDecodeError: print("broken")'
}
# 160 bytes hold 83 characters of each line. The character at the cut may be dropped.
SE_C="$(se_cut C)"
chk "in a C locale the cut never ends inside a character" "yes" \
  "$([[ "$SE_C" =~ ^8[0-9]\ 8[0-9]$ ]] && echo yes || echo "$SE_C")"
SE_U="$(locale -a 2> /dev/null | grep -iE '^(C|en_US)\.utf-?8$' | head -1)"
[ -z "$SE_U" ] || chk "in a UTF-8 locale the cut keeps 160 characters" "160 160" "$(se_cut "$SE_U")"

printf '\nhandoff search and restricted handoffs\n'
se_doc "$SEA/se-hide-handoff.md" "Rotation lychee" "The durian detail." "status: done" "sensitivity: restricted" "verified_at: 2026-07-01"
se_doc "$SEA/se-typo-handoff.md" "Typing error" "Another durian detail." "status: done" "sensitivity: Restrictd" "verified_at: 2026-07-01"
se_doc "$SEA/se-two-handoff.md" "Two lines" "A third durian detail." "status: done" "sensitivity: normal" ' Sensitivity : restricted' "verified_at: 2026-07-01"
se_doc "$SEA/se-more-handoff.md" "Continued" "A fourth durian detail." "status: done" $'sensitivity: normal\n  restricted' "verified_at: 2026-07-01"
se_doc "$SEA/se-blank-handoff.md" "Blank first" "A fifth durian detail." "status: done" "sensitivity: restricted" "verified_at: 2026-07-01"
{
  echo
  cat "$SEA/se-blank-handoff.md"
} > "$SRC/se-blank" && cat "$SRC/se-blank" > "$SEA/se-blank-handoff.md"
se_doc "$SEA/se-ok-handoff.md" "Open one" "An open durian detail." "status: done" "sensitivity: normal" "verified_at: 2026-07-01"
# The rows are split at U+001F, so one in a title could name another doc as the one to check.
se_doc "$SEA/se-split-handoff.md" "Split"$'\037'"1"$'\037'"$SEB/se-live-handoff.md" "A sixth durian detail." "status: done" "sensitivity: restricted" "verified_at: 2026-12-02"
chk "the text of a restricted handoff does not match, whatever the spelling" "se-ok" "$(se_ids durian)"
chk "its title does, with no line of text" "se-hide 0" "$(se_ids lychee) $(se lychee | grep -c '^    ')"
chk_contains "and it is marked" "$(se lychee)" "[restricted]"

printf '\nhandoff search on a grouped board\n'
SG="$(mkshared_grouped)"
chk "a section searches itself" "a-work-handoff" "$(HANDOFF_GROUP=alpha "$SG/handoff" search work 2>&1 | sed -n 's/^\([^ ]*work-handoff\) .*/\1/p' | paste -sd' ' -)"
chk "with no section, every section, each id with its group" "alpha/a-work-handoff beta/b-work-handoff" \
  "$("$SG/handoff" search work 2>&1 | sed -n 's/^\([^ ]*work-handoff\) .*/\1/p' | sort | paste -sd' ' -)"
