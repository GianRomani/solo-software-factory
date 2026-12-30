#!/usr/bin/env bash
set -euo pipefail

# 1-command installer for solo-software-factory.
# Symlinks executable bin/* into ~/.local/bin (configurable) and skills/* into your agent's skills dir.

SOURCE="${BASH_SOURCE[0]}"
while [ -L "$SOURCE" ]; do
  DIR="$(cd -P "$(dirname "$SOURCE")" && pwd)"
  SOURCE="$(readlink "$SOURCE")"
  [[ "$SOURCE" != /* ]] && SOURCE="$DIR/$SOURCE"
done
REPO_DIR="$(cd -P "$(dirname "$SOURCE")" && pwd)"
BIN_DIR="${HOME}/.local/bin"
SKILLS_DIRS=()
DRY_RUN=0
UNINSTALL=0

usage() {
  cat << 'EOF'
Usage: ./install.sh [options]

Options:
  --bin-dir <dir>       Directory to symlink CLI tools into (default: ~/.local/bin)
  --skills-dir <dir>    Agent skills directory to symlink skills into (repeatable).
                        Defaults to auto-detecting ~/.claude/skills, ~/.gemini/config/skills,
                        or falling back to ~/.agents/skills.
  --dry-run             Preview changes without modifying files
  --uninstall           Remove symlinks pointing into this repository
  -h, --help            Show this help
EOF
}

require_arg() {
  if [ "$2" -lt 2 ] || [ -z "${3:-}" ] || [[ "${3:-}" == -* ]]; then
    echo "Error: $1 requires a non-empty value." >&2
    usage >&2
    exit 1
  fi
}

while [ $# -gt 0 ]; do
  case "$1" in
    --bin-dir)
      require_arg "$1" "$#" "${2:-}"
      BIN_DIR="$2"
      shift 2
      ;;
    --skills-dir)
      require_arg "$1" "$#" "${2:-}"
      SKILLS_DIRS+=("$2")
      shift 2
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --uninstall)
      UNINSTALL=1
      shift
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

if [ "${#SKILLS_DIRS[@]}" -eq 0 ]; then
  [ -d "${HOME}/.claude" ] && SKILLS_DIRS+=("${HOME}/.claude/skills")
  [ -d "${HOME}/.gemini/config" ] && SKILLS_DIRS+=("${HOME}/.gemini/config/skills")
  if [ "${#SKILLS_DIRS[@]}" -eq 0 ]; then
    SKILLS_DIRS+=("${HOME}/.agents/skills")
  fi
fi

if [ "$UNINSTALL" -eq 1 ]; then
  echo "Removing symlinks pointing to $REPO_DIR ..."
  for target in "$BIN_DIR" "${SKILLS_DIRS[@]}"; do
    [ -d "$target" ] || continue
    for link in "$target"/*; do
      [ -L "$link" ] || continue
      dest="$(readlink "$link")"
      case "$dest" in
        "$REPO_DIR"/*)
          echo "  [remove] $link"
          [ "$DRY_RUN" -eq 0 ] && rm "$link"
          ;;
      esac
    done
  done
  echo "Uninstall complete."
  exit 0
fi

echo "Installing CLI tools into: $BIN_DIR"
[ "$DRY_RUN" -eq 0 ] && mkdir -p "$BIN_DIR"
for tool in "$REPO_DIR"/bin/*; do
  if [ ! -f "$tool" ] || [ ! -x "$tool" ]; then
    continue
  fi
  name="$(basename "$tool")"
  dest="$BIN_DIR/$name"
  if [ -L "$dest" ]; then
    current="$(readlink "$dest")"
    if [ "$current" = "$tool" ]; then
      continue
    fi
    case "$current" in
      "$REPO_DIR"/*)
        echo "  [update] $name -> $tool"
        [ "$DRY_RUN" -eq 0 ] && ln -sfn "$tool" "$dest"
        ;;
      *)
        echo "  [skip]   $dest is a symlink to another location ($current)"
        ;;
    esac
  elif [ -e "$dest" ]; then
    echo "  [skip]   $dest exists and is not a symlink"
  else
    echo "  [link]   $name -> $tool"
    [ "$DRY_RUN" -eq 0 ] && ln -s "$tool" "$dest"
  fi
done

SYNC_ARGS=()
for sdir in "${SKILLS_DIRS[@]}"; do
  SYNC_ARGS+=(--target "$sdir")
done
[ "$DRY_RUN" -eq 1 ] && SYNC_ARGS+=(--dry-run)
"$REPO_DIR/bin/sync-skills.sh" "${SYNC_ARGS[@]}"

echo ""
echo "Done! Make sure '$BIN_DIR' is on your PATH, e.g.:"
echo "  export PATH=\"$BIN_DIR:\$PATH\""
echo ""
echo "Quick start:"
echo "  setup-project.py --new my-app --stack python --with-agentshield --with-holdout"
