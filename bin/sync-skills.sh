#!/usr/bin/env bash
set -euo pipefail

# Idempotently symlink all portable skills from skills/ into one or more agent skill directories.
# Works with Antigravity (~/.gemini/config/skills), Claude Code (~/.claude/skills),
# generic ~/.agents/skills, or any custom directory passed via --target or SF_SKILLS_TARGETS.

SOURCE="${BASH_SOURCE[0]}"
while [ -L "$SOURCE" ]; do
  DIR="$(cd -P "$(dirname "$SOURCE")" && pwd)"
  SOURCE="$(readlink "$SOURCE")"
  [[ "$SOURCE" != /* ]] && SOURCE="$DIR/$SOURCE"
done
SCRIPT_DIR="$(cd -P "$(dirname "$SOURCE")" && pwd)"
SKILLS_SRC="${SKILLS_SRC:-$(cd -P "$SCRIPT_DIR/../skills" && pwd)}"

DRY_RUN=0
TARGETS=()

usage() {
  echo "Usage: sync-skills.sh [--target <dir>]... [--dry-run]"
  echo "Defaults to SF_SKILLS_TARGETS (colon-separated) or ~/.agents/skills."
}

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --target)
      if [ $# -lt 2 ] || [ -z "${2:-}" ] || [[ "${2:-}" == -* ]]; then
        echo "Error: --target requires a non-empty directory." >&2
        usage >&2
        exit 1
      fi
      TARGETS+=("$2")
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

if [ "${#TARGETS[@]}" -eq 0 ]; then
  if [ -n "${SF_SKILLS_TARGETS:-}" ]; then
    IFS=':' read -r -a TARGETS <<< "$SF_SKILLS_TARGETS"
  else
    TARGETS=("${HOME}/.agents/skills")
  fi
fi

for target_dir in "${TARGETS[@]}"; do
  [ -n "$target_dir" ] || continue
  if [ "$DRY_RUN" -eq 0 ]; then
    mkdir -p "$target_dir"
  fi
  echo "Syncing skills: $SKILLS_SRC -> $target_dir"

  for entry in "$SKILLS_SRC"/*; do
    if [ ! -d "$entry" ] || [ ! -f "$entry/SKILL.md" ]; then
      continue
    fi
    name="$(basename "$entry")"
    dest="$target_dir/$name"

    if [ -L "$dest" ]; then
      current="$(readlink "$dest")"
      if [ "$current" = "$entry" ]; then
        continue
      fi
      case "$current" in
        "$SKILLS_SRC"/*)
          echo "  [update] $name -> $entry"
          [ "$DRY_RUN" -eq 0 ] && ln -sfn "$entry" "$dest"
          ;;
        *)
          echo "  [skip]   $dest is a symlink to another location ($current)"
          ;;
      esac
    elif [ -e "$dest" ]; then
      echo "  [skip]   $dest exists and is not a symlink (leaving untouched)"
    else
      echo "  [link]   $name -> $entry"
      [ "$DRY_RUN" -eq 0 ] && ln -s "$entry" "$dest"
    fi
  done

  if [ -d "$target_dir" ]; then
    for link in "$target_dir"/*; do
      [ -L "$link" ] || continue
      if [ ! -e "$link" ]; then
        echo "  [broken] $link -> $(readlink "$link")"
      fi
    done
  fi
done
