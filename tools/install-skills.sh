#!/usr/bin/env bash
# Copy skills from this repository into a Claude Code skills folder.
#   tools/install-skills.sh [--target DIR] [--dry-run] [name ...]
# DIR defaults to ${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}. Without names every folder under skills/ is installed.
# An existing DIR/<name> is first moved to DIR/.trash/<name>-<YYYYmmdd-HHMMSS>/ so nothing is lost.
# __pycache__ and *.pyc are not copied. After the copy the result is checked with diff -r.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/skills"
TARGET="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}"
DRY=0
NAMES=()
while [ $# -gt 0 ]; do
  case "$1" in
    --target)
      [ $# -ge 2 ] || { echo "error: --target needs a folder" >&2; exit 2; }
      TARGET="$2"; shift 2 ;;
    --target=*) TARGET="${1#--target=}"; shift ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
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
for name in "${NAMES[@]}"; do
  src="$SRC/$name"
  dst="$TARGET/$name"
  if [ -e "$dst" ]; then
    bak="$TARGET/.trash/$name-$STAMP"
    n=1
    while [ -e "$bak" ]; do
      n=$((n + 1))
      bak="$TARGET/.trash/$name-$STAMP-$n"
    done
    if [ "$DRY" -eq 1 ]; then
      echo "would move  $dst -> $bak"
    else
      mkdir -p "$TARGET/.trash"
      mv "$dst" "$bak"
      echo "moved  $dst -> $bak"
    fi
  fi
  if [ "$DRY" -eq 1 ]; then
    echo "would copy  $src -> $dst"
    continue
  fi
  mkdir -p "$dst"
  (cd "$src" && tar -cf - --exclude=__pycache__ --exclude='*.pyc' .) | (cd "$dst" && tar -xf -)
  if ! diff -r -x __pycache__ -x '*.pyc' "$src" "$dst" >/dev/null; then
    echo "error: the copy of $name does not match the source" >&2
    exit 1
  fi
  echo "installed  $name -> $dst"
done
