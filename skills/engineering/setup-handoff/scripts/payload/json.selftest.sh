#!/usr/bin/env bash
# `--json` on `list`, `show` and `search`: the shape another program reads a board by.
# Not run on its own — handoff.selftest.sh sources it, so it uses that suite's frozen payload
# ($SRC), its helpers (mkboard, hb, mkshared_grouped, chk, chk_contains) and its counters.
# Run: bash handoff.selftest.sh
[ -n "${SRC:-}" ] && declare -F mkboard > /dev/null || {
  echo "json.selftest.sh is sourced by handoff.selftest.sh — run that instead." >&2
  exit 2
}

JS="$(mkboard)"
JSB="$JS/.agents/handoff"
js_run() { (cd "$JS" && ./.agents/handoff/handoff "$@" 2> /dev/null); } # stdout only
js_get() {                                                              # json python-expression over d (the document) and h (its handoffs by id) -> compact JSON
  printf '%s' "$1" | python3 -I -c 'import json, sys
d = json.loads(sys.stdin.buffer.read().decode("utf-8"))
h = {x["id"]: x for x in d.get("handoffs", [])}
out = eval(sys.argv[1])
sys.stdout.buffer.write((out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)).encode("utf-8"))' "$2" 2> /dev/null
}
JS_KEYS="archived audience blocked_on children delegated_to environment external_ref group id lease month open_calls path repos restricted review reviewer severity status title type updated verified_at"

printf '\nlist --json\n'
chk "an empty board" '{"schema": 1, "handoffs": []}' "$(js_get "$(js_run list --json)" d)"
hb "$JS" new js-free --title 'A "quoted" \ title — dash' --severity high --audience acme-api > /dev/null
hb "$JS" new js-held --title "Held" > /dev/null
hb "$JS" claim js-held "working" > /dev/null
hb "$JS" new js-stale --title "Stale" > /dev/null
hb "$JS" claim js-stale "crashed" > /dev/null
sed 's/^expires=.*/expires=1/' "$JSB/.locks/js-stale-handoff/owner" > "$SRC/js-owner"
cat "$SRC/js-owner" > "$JSB/.locks/js-stale-handoff/owner"
hb "$JS" new js-done --title "Closed" > /dev/null
hb "$JS" release js-done --status done --verified-by "file.sh:1 — seen" > /dev/null
hb "$JS" new js-suite --orchestrator --title "Suite" --children js-done,js-free > /dev/null
hb "$JS" new js-note --standalone --title "Note" > /dev/null
hb "$JS" new js-secret --title "Restricted lychee" --sensitivity restricted > /dev/null
hb "$JS" new js-review --title "Review" > /dev/null
hb "$JS" release js-review --for-review --reviewer alice "built" > /dev/null
awk '/^repos:/ { print "repos: [acme-api, \"acme-lib\"]"; next }
  /^external_ref:/ { next }
  /^title:/ { print; print "external_ref: ABC-1"; next }
  { print }' "$JSB/js-review-handoff.md" > "$SRC/js-doc"
printf '\n## Open calls\n\n- Which key — the first — low\n' >> "$SRC/js-doc"
cat "$SRC/js-doc" > "$JSB/js-review-handoff.md"
JL="$(js_run list --json)"
chk "every entry has the documented keys" "$JS_KEYS" "$(js_get "$JL" '" ".join(sorted(set.intersection(*[set(x) for x in h.values()])))')"
chk "and no other key" "$JS_KEYS" "$(js_get "$JL" '" ".join(sorted(set.union(*[set(x) for x in h.values()])))')"
chk "live handoffs of every type are listed, closed ones are not" \
  "js-free js-held js-note js-review js-secret js-stale js-suite" \
  "$(js_get "$JL" '" ".join(sorted(k[:-8] for k in h))')"
chk "a title survives as it was written" 'A "quoted" \ title — dash' "$(js_get "$JL" 'h["js-free-handoff"]["title"]')"
chk "the plain fields" '["open", "acme-api", "high", "coordination", "dev", false, null, null]' \
  "$(js_get "$JL" '[h["js-free-handoff"][k] for k in ("status", "audience", "severity", "type", "environment", "archived", "month", "group")]')"
chk "a free handoff has no lease" "null" "$(js_get "$JL" 'h["js-free-handoff"]["lease"]')"
chk "a held one names its state" "held" "$(js_get "$JL" 'h["js-held-handoff"]["lease"]["state"]')"
chk "the deadline is a number in the future" "true" \
  "$(js_get "$JL" 'type(h["js-held-handoff"]["lease"]["expires"]) is int and h["js-held-handoff"]["lease"]["expires"] > 1700000000')"
chk "an expired one says so" "expired" "$(js_get "$JL" 'h["js-stale-handoff"]["lease"]["state"]')"
chk "a bundle counts its children" '{"done": 1, "total": 2}' "$(js_get "$JL" 'h["js-suite-handoff"]["children"]')"
chk "another type has no children" "null" "$(js_get "$JL" 'h["js-free-handoff"]["children"]')"
chk "an empty repos is an empty list" "[]" "$(js_get "$JL" 'h["js-free-handoff"]["repos"]')"
chk "repos is a list of names" '["acme-api", "acme-lib"]' "$(js_get "$JL" 'h["js-review-handoff"]["repos"]')"
chk "a review and its reviewer" '["pending", "alice", 1]' \
  "$(js_get "$JL" '[h["js-review-handoff"][k] for k in ("review", "reviewer", "open_calls")]')"
chk "restricted is a flag" "[true, false]" "$(js_get "$JL" '[h["js-secret-handoff"]["restricted"], h["js-free-handoff"]["restricted"]]')"
printf -- '---\nid: js-cont-handoff\ntitle: Continued\nstatus: open\nsensitivity: normal\n  restricted\nschema: %s\n---\n\nmangosteen\n' "$CUR_SCHEMA" > "$JSB/js-cont-handoff.md"
chk "restricted is read as the CLI reads it, not by its first line" "true" "$(js_get "$(js_run list --json)" 'h["js-cont-handoff"]["restricted"]')"
chk "and its text is not in a search" '{"schema": 1, "total": 0, "handoffs": []}' "$(js_get "$(js_run search mangosteen --json)" d)"
mv "$JSB/js-cont-handoff.md" "$SRC/lint/"
printf -- '---\nid: js-split-handoff\ntitle: Split\037in two\nstatus: open\nseverity: high\nschema: %s\n---\n' "$CUR_SCHEMA" > "$JSB/js-split-handoff.md"
chk "a separator byte in a title moves no field" '["Split in two", "open", "high"]' "$(js_get "$(js_run list --json)" '[h["js-split-handoff"][k] for k in ("title", "status", "severity")]')"
mv "$JSB/js-split-handoff.md" "$SRC/lint/"
chk "the path is relative to the board" "js-free-handoff.md" "$(js_get "$JL" 'h["js-free-handoff"]["path"]')"
chk "--ref narrows it" '["js-review-handoff"]' "$(js_get "$(js_run list --json --ref ABC-1)" 'list(h)')"
chk_contains "--tracker is a separate read" "$(hb "$JS" list --json --tracker)" "separate reads"

printf '\nshow --json\n'
JD="$(js_run show js-done --json)"
chk "a closed handoff" "[1, true, \"$(date '+%Y-%m')\", \"done\", \"archive/js-done-handoff.md\"]" \
  "$(js_get "$JD" '[d["schema"]] + [d["handoff"][k] for k in ("archived", "month", "status", "path")]')"
chk "its evidence" "file.sh:1 — seen" "$(js_get "$JD" 'd["handoff"]["verified_by"]')"
chk "it has the keys of list, its evidence and its body" "$(printf '%s body verified_by' "$JS_KEYS" | tr ' ' '\n' | LC_ALL=C sort | paste -sd' ' -)" \
  "$(js_get "$JD" '" ".join(sorted(d["handoff"]))')"
chk "the body is the text after the frontmatter" "$(awk 'n > 1 { print } /^---$/ { n++ }' "$JSB/archive/js-done-handoff.md" | cksum)" \
  "$(js_get "$JD" 'd["handoff"]["body"]' | cksum)"
chk "a restricted handoff parses" "true" "$(js_get "$(js_run show js-secret --json)" 'd["handoff"]["restricted"]')"
chk_contains "and its banner is on stderr" "$( (cd "$JS" && ./.agents/handoff/handoff show js-secret --json 2>&1 > /dev/null) )" "RESTRICTED"
chk_contains "--section is a separate read" "$(hb "$JS" show js-done --json --section Verify)" "separate reads"
chk_contains "--path is a separate read" "$(hb "$JS" show js-done --json --path)" "separate reads"

printf '\nsearch --json\n'
JQ="$(js_run search --status open --json --limit 1)"
chk "total counts every match, the list keeps the limit" "[1, 7, 1]" "$(js_get "$JQ" '[d["schema"], d["total"], len(d["handoffs"])]')"
chk "the keys of a result" "archived group id match month path restricted status title" "$(js_get "$JQ" '" ".join(sorted(d["handoffs"][0]))')"
chk "a restricted hit shows no text" '[true, null]' "$(js_get "$(js_run search lychee --json)" '[h["js-secret-handoff"]["restricted"], h["js-secret-handoff"]["match"]]')"
chk "a hit shows its line" "- Which key — the first — low" "$(js_get "$(js_run search "which key" --json)" 'h["js-review-handoff"]["match"]')"
chk "a closed hit has its month" "$(date '+%Y-%m')" "$(js_get "$(js_run search closed --json)" 'h["js-done-handoff"]["month"]')"
chk "no match is an empty list" '{"schema": 1, "total": 0, "handoffs": []}' "$(js_get "$(js_run search zebra --json)" d)"

printf '\n--json on a grouped board, and without python3\n'
JG="$(mkshared_grouped)"
chk "with no section, every section" "alpha/a-more alpha/a-work beta/b-work" \
  "$(js_get "$("$JG/handoff" list --json 2> /dev/null)" '" ".join(sorted(x["group"] + "/" + x["id"][:-8] for x in d["handoffs"]))')"
HANDOFF_GROUP=beta "$JG/handoff" claim b-work "working" > /dev/null 2>&1
chk "a lease of another section is seen" "held" \
  "$(js_get "$("$JG/handoff" list --json 2> /dev/null)" 'h["b-work-handoff"]["lease"]["state"]')"
chk "a section lists itself" "alpha" "$(js_get "$(HANDOFF_GROUP=alpha "$JG/handoff" list --json 2> /dev/null)" '" ".join(sorted(set(x["group"] for x in d["handoffs"])))')"
JNP="$(mktemp -d)"
for t in awk basename bash cat cut date dirname env git grep head hostname id ls mkdir mktemp paste sed sort stat tail tr uname wc whoami; do
  p="$(command -v "$t")" && ln -s "$p" "$JNP/$t"
done
chk_contains "without python3, --json says what it needs" "$(cd "$JS" && PATH="$JNP" ./.agents/handoff/handoff list --json 2>&1)" "--json needs python3"
chk "and does not exit 0" "no" "$(cd "$JS" && PATH="$JNP" ./.agents/handoff/handoff list --json > /dev/null 2>&1 && echo yes || echo no)"
chk_contains "the text form still works" "$(cd "$JS" && PATH="$JNP" ./.agents/handoff/handoff list 2>&1)" "js-free-handoff"
