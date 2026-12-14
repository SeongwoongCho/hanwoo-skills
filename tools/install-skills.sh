#!/usr/bin/env bash
# Copy skills from this repository into a Claude Code skills folder.
#   tools/install-skills.sh [--target DIR] [--backups DIR] [--dry-run] [name ...]
# DIR defaults to ${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}. Without names every folder under skills/ is installed.
# An existing DIR/<name> is first moved to <backups>/<name>-<YYYYmmdd-HHMMSS>/ so nothing is lost. The backups folder
# defaults to .backups/ at the top of this repository (git-ignored); --backups DIR chooses another one.
# __pycache__ and *.pyc are not copied. After the copy the result is checked with diff -r.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/skills"
TARGET="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}"
BACKUPS="$ROOT/.backups"
DRY=0
NAMES=()
while [ $# -gt 0 ]; do
  case "$1" in
    --target)
      [ $# -ge 2 ] || { echo "error: --target needs a folder" >&2; exit 2; }
      TARGET="$2"; shift 2 ;;
    --backups)
      [ $# -ge 2 ] || { echo "error: --backups needs a folder" >&2; exit 2; }
      BACKUPS="$2"; shift 2 ;;
    --backups=*) BACKUPS="${1#--backups=}"; shift ;;
    --target=*) TARGET="${1#--target=}"; shift ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*) echo "error: unknown option $1" >&2; exit 2 ;;
    *) NAMES+=("$1"); shift ;;
  esac
done
if [ ${#NAMES[@]} -eq 0 ]; then
  for d in "$SRC"/*/; do
    [ -d "$d" ] && NAMES+=("$(basename "$d")")
  done
fi
[ ${#NAMES[@]} -gt 0 ] || { echo "error: no skills found under $SRC" >&2; exit 2; }
for name in "${NAMES[@]}"; do
  case "$name" in
    */*|.*|"") echo "error: bad skill name: $name" >&2; exit 2 ;;
  esac
  [ -d "$SRC/$name" ] || { echo "error: no such skill in this repository: $name" >&2; exit 2; }
done
STAMP="$(date +%Y%m%d-%H%M%S)"
STAGE=""
cleanup() { [ -n "$STAGE" ] && rm -rf "$STAGE"; return 0; }
trap cleanup EXIT
fail() { echo "error: $*" >&2; exit 1; }
for name in "${NAMES[@]}"; do
  src="$SRC/$name"
  dst="$TARGET/$name"
  bak=""
  if [ -e "$dst" ]; then
    bak="$BACKUPS/$name-$STAMP"
    n=1
    while [ -e "$bak" ]; do
      n=$((n + 1))
      bak="$BACKUPS/$name-$STAMP-$n"
    done
    if [ "$DRY" -eq 1 ]; then
      echo "would move  $dst -> $bak"
    fi
  fi
  if [ "$DRY" -eq 1 ]; then
    echo "would copy  $src -> $dst"
    continue
  fi
  # Copy into a staging folder next to the target first; the live install is touched only after the copy checked out.
  mkdir -p "$TARGET"
  STAGE="$(mktemp -d "$TARGET/.staging-$name-XXXXXX")"
  if ! { (cd "$src" && tar -cf - --exclude=__pycache__ --exclude='*.pyc' .) | (cd "$STAGE" && tar -xf -); }; then
    fail "copying $name failed; nothing was changed in $dst"
  fi
  if ! diff -r -x __pycache__ -x '*.pyc' "$src" "$STAGE" >/dev/null; then
    fail "the copy of $name does not match the source; nothing was changed in $dst"
  fi
  chmod 755 "$STAGE"
  if [ -n "$bak" ]; then
    mkdir -p "$BACKUPS" 2>/dev/null || fail "cannot create the backup folder $BACKUPS; nothing was changed in $dst"
    mv "$dst" "$bak" 2>/dev/null || fail "cannot move $dst to $bak; nothing was changed in $dst"
    echo "moved  $dst -> $bak"
  fi
  if ! mv "$STAGE" "$dst"; then
    if [ -n "$bak" ]; then
      if mv "$bak" "$dst"; then
        fail "could not put the new $name in place; the previous install was put back"
      fi
      fail "could not put the new $name in place and could not restore it. The previous copy is in $bak; restore it with: mv \"$bak\" \"$dst\""
    fi
    fail "could not put the new $name in place"
  fi
  STAGE=""
  echo "installed  $name -> $dst"
done
