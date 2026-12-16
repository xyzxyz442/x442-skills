#!/usr/bin/env bash
# install-governance.sh — install the governance payload into a target repo.
#
#   install-governance.sh TARGET_REPO [--dry-run] [--replace-old-section]
#
# Copies assets/governance/* (except agents-block.md) to TARGET_REPO/.agents/governance/, keeping
# the principles/ subfolder, and writes .agents/governance/.version from payload.version. Then it
# splices assets/governance/agents-block.md into TARGET_REPO/AGENTS.md, creating the file when it
# is missing. Idempotent: a second run writes nothing.
#
# Exit codes: 0 done, 1 failure, 2 usage error, TARGET_REPO is not a git work tree, or a symlink
# stands where the installer would write (.agents/governance, a file in it, or AGENTS.md), 3
# AGENTS.md has an unmarked "## Coding guidelines" section and --replace-old-section was not given.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$(cd "$HERE/.." && pwd)"
PAYLOAD="$SKILL_DIR/assets/governance"
STAMP="$HERE/payload.version"

DRY=0
REPLACE=0
TARGET=""
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY=1 ;;
    --replace-old-section) REPLACE=1 ;;
    -h | --help)
      awk 'NR > 1 { if (/^#/) print; else exit }' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    -*)
      echo "install-governance: unknown option: $arg" >&2
      exit 2
      ;;
    *)
      if [ -n "$TARGET" ]; then
        echo "install-governance: one TARGET_REPO only" >&2
        exit 2
      fi
      TARGET="$arg"
      ;;
  esac
done

if [ -z "$TARGET" ]; then
  echo "usage: install-governance.sh TARGET_REPO [--dry-run] [--replace-old-section]" >&2
  exit 2
fi
if ! git -C "$TARGET" rev-parse --is-inside-work-tree > /dev/null 2>&1; then
  echo "install-governance: $TARGET is not a git work tree" >&2
  exit 2
fi
TARGET="$(cd "$TARGET" && pwd)"

for need in "$PAYLOAD/agents-block.md" "$STAMP"; do
  if [ ! -f "$need" ]; then
    echo "install-governance: payload file missing: $need" >&2
    exit 1
  fi
done

DEST="$TARGET/.agents/governance"
AGENTS="$TARGET/AGENTS.md"
rel_list="$(cd "$PAYLOAD" && find . -type f ! -path ./agents-block.md | LC_ALL=C sort)"

# A symlink where the installer writes would send the write somewhere else. Refuse before any write.
refuse_symlink() { # PATH
  if [ -L "$1" ]; then
    echo "install-governance: $1 is a symlink — replace it with a real file or folder first" >&2
    exit 2
  fi
}
refuse_symlink "$TARGET/.agents"
refuse_symlink "$DEST"
refuse_symlink "$DEST/principles"
refuse_symlink "$DEST/.version"
refuse_symlink "$AGENTS"
while IFS= read -r rel; do
  [ -n "$rel" ] || continue
  refuse_symlink "$DEST/${rel#./}"
done << EOF_LIST
$rel_list
EOF_LIST

# An old unmarked "## Coding guidelines" section stops the install before any file is written,
# unless --replace-old-section was given. A refusal leaves the target untouched.
if [ "$REPLACE" -eq 0 ] && [ -f "$AGENTS" ]; then
  python3 -I "$HERE/splice-governance-block.py" --file "$AGENTS" --block "$PAYLOAD/agents-block.md" --dry-run > /dev/null
  [ "$?" -ne 3 ] || exit 3
fi

# put SRC DST LABEL : copy SRC to DST when the bytes differ.
put() {
  if [ -f "$2" ] && cmp -s "$1" "$2"; then
    echo "  = $3"
    return 0
  fi
  if [ "$DRY" -eq 1 ]; then
    echo "  would: write $3 (--dry-run)"
    return 0
  fi
  mkdir -p "$(dirname "$2")" && cp "$1" "$2" || return 1
  echo "  + $3"
}

rc=0
while IFS= read -r rel; do
  [ -n "$rel" ] || continue
  rel="${rel#./}"
  put "$PAYLOAD/$rel" "$DEST/$rel" ".agents/governance/$rel" || rc=1
done << EOF_LIST
$rel_list
EOF_LIST
put "$STAMP" "$DEST/.version" ".agents/governance/.version" || rc=1
if [ "$rc" -ne 0 ]; then
  echo "install-governance: could not write the payload under $DEST" >&2
  exit 1
fi

# AGENTS.md: a missing file starts as "# AGENTS.md" and a blank line.
SPLICE_FILE="$AGENTS"
SCRATCH=""
if [ ! -f "$AGENTS" ]; then
  if [ "$DRY" -eq 1 ]; then
    # The splice reads a scratch copy, so the diff shows the file as it would be created.
    SCRATCH="$(mktemp)"
    printf '# AGENTS.md\n\n' > "$SCRATCH"
    SPLICE_FILE="$SCRATCH"
    echo "  would: create AGENTS.md (--dry-run)"
  else
    printf '# AGENTS.md\n\n' > "$AGENTS"
    echo "  + AGENTS.md created"
  fi
fi

args=(--file "$SPLICE_FILE" --block "$PAYLOAD/agents-block.md")
[ "$DRY" -eq 1 ] && args+=(--dry-run)
[ "$REPLACE" -eq 1 ] && args+=(--replace-old-section)
python3 -I "$HERE/splice-governance-block.py" "${args[@]}"
rc=$?
[ -z "$SCRATCH" ] || rm -f "$SCRATCH"
exit "$rc"
