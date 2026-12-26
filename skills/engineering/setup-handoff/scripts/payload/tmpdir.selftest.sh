#!/usr/bin/env bash
# Temp-file placement cases for the shipped payload scripts.
# Not run on its own — handoff.selftest.sh sources it, so it uses that suite's frozen payload
# ($SRC), its helpers (chk, chk_contains) and its pass/fail counters.
# Run: bash handoff.selftest.sh
#
# WHY: on macOS, `/usr/bin/mktemp` with no template ignores $TMPDIR and writes to the per-user
# system temp folder. An agent whose shell sandbox allows only $TMPDIR can then claim a handoff but
# not release it. A call with a template under $TMPDIR works on macOS and on Linux, so the rule is
# that no shipped script calls `mktemp` without one.
[ -n "${SRC:-}" ] && declare -F chk > /dev/null || {
  echo "tmpdir.selftest.sh is sourced by handoff.selftest.sh — run that instead." >&2
  exit 2
}

printf '\nno shipped script calls mktemp without a template ($TMPDIR on macOS)\n'

# Prints "file:line: text" for each code line that names mktemp and has no XXXX template. A comment
# line is skipped. A longer name (mktemp_tmpdir) and a word in a quoted message are not calls.
bare_mktemp() { # file...
  awk '{
    line = $0
    sub(/^[ \t]+/, "", line)
    if (line ~ /^#/) next
    if (line ~ /(^|[ \t;|&(`])mktemp([ \t);|&`]|$)/ && line !~ /XXXX/) print FILENAME ":" FNR ": " $0
  }' "$@"
}

# The scan must be able to fail before its verdicts mean anything: a pattern that matches nothing
# would pass on the old code too.
TDP="$(mktemp -d "${TMPDIR:-/tmp}/tmpdir-selftest.XXXXXX")"
printf '%s\n' 't="$(mktemp)" || die' > "$TDP/bare.sh"
printf '%s\n' 'd="$(mktemp -d)"' > "$TDP/bare-d.sh"
printf '%s\n' 't="$(mktemp "$d/handoff.XXXXXX")" || die' > "$TDP/templated.sh"
printf '%s\n' '# a comment that names mktemp' 't="$(mktemp_tmpdir)" || die "mktemp failed"' > "$TDP/other.sh"
chk "the scan flags a bare mktemp" "1" "$(bare_mktemp "$TDP/bare.sh" | wc -l | tr -d ' ')"
chk "the scan flags a bare mktemp -d" "1" "$(bare_mktemp "$TDP/bare-d.sh" | wc -l | tr -d ' ')"
chk "the scan passes a mktemp with a template" "0" "$(bare_mktemp "$TDP/templated.sh" | wc -l | tr -d ' ')"
chk "the scan skips a comment, a longer name and a quoted message" "0" "$(bare_mktemp "$TDP/other.sh" | wc -l | tr -d ' ')"
rm -f "$TDP/bare.sh" "$TDP/bare-d.sh" "$TDP/templated.sh" "$TDP/other.sh"
rmdir "$TDP"

for tf in handoff hooks.sh tracker-github.sh; do
  BARE="$(bare_mktemp "$SRC/$tf")"
  chk "$tf has no mktemp call without a template" "0" "$(printf '%s' "$BARE" | grep -c .)"
  # Name the first offenders, so a red run says where to look.
  [ -z "$BARE" ] || printf '%s\n' "$BARE" | head -3 | sed "s|^$SRC/|    |"
  # The scan is only a guard if the file still calls mktemp somewhere.
  chk "$tf still calls mktemp, so the scan has something to read" "yes" \
    "$([ "$(grep -c '^[^#]*mktemp' "$SRC/$tf")" -ge 1 ] && echo yes || echo no)"
done
