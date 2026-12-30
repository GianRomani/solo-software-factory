#!/usr/bin/env bash
set -euo pipefail

# Local pre-flight AgentShield runner (pinned npm release, no full ECC install).
# Audits AGENTS.md, CLAUDE.md, .agents/, hooks, skills, and MCP configs.

usage() {
  cat << 'EOF'
Usage: agentshield-check.sh [target-path] [extra-agentshield-args...]

Runs pinned ecc-agentshield against agent config files (default path: .).
Environment:
  AGENTSHIELD_VERSION       Pinned npm version (default: 1.6.0)
  AGENTSHIELD_MIN_SEVERITY  Minimum severity threshold (default: high)
EOF
}

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
  usage
  exit 0
fi

AGENTSHIELD_VERSION="${AGENTSHIELD_VERSION:-1.6.0}"
PATH_ARGS=()
if [ $# -ge 1 ] && [[ "$1" != -* ]]; then
  PATH_ARGS=(--path "$1")
  shift
else
  has_path_flag=0
  for arg in "$@"; do
    case "$arg" in
      --path|--path=*) has_path_flag=1 ;;
    esac
  done
  if [ "$has_path_flag" -eq 0 ]; then
    PATH_ARGS=(--path ".")
  fi
fi

# Append common macOS Node/fnm/Homebrew fallback locations without shadowing active PATH managers
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$HOME/.local/share/fnm/aliases/default/bin"

if ! command -v npx >/dev/null 2>&1; then
  echo "Error: 'npx' (Node.js) not found in PATH." >&2
  echo "Install Node.js (e.g., 'fnm use --lts' or 'brew install node') and re-run." >&2
  exit 127
fi

echo "Running AgentShield (ecc-agentshield@${AGENTSHIELD_VERSION}) ..."
exec env npm_config_ignore_scripts=true npx --yes "ecc-agentshield@${AGENTSHIELD_VERSION}" scan \
  ${PATH_ARGS[@]+"${PATH_ARGS[@]}"} \
  --min-severity "${AGENTSHIELD_MIN_SEVERITY:-high}" \
  "$@"
