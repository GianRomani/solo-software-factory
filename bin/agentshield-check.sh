#!/usr/bin/env bash
set -euo pipefail

# Local pre-flight AgentShield runner (pinned npm release, no full ECC install).
# Audits AGENTS.md, CLAUDE.md, .agents/, hooks, skills, and MCP configs.

AGENTSHIELD_VERSION="${AGENTSHIELD_VERSION:-1.6.0}"
TARGET_PATH="${1:-.}"
shift $(( $# >= 1 ? 1 : 0 ))

# Append common macOS Node/fnm/Homebrew fallback locations without shadowing active PATH managers
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$HOME/.local/share/fnm/aliases/default/bin:$HOME/.nvm/versions/node/current/bin"

if ! command -v npx >/dev/null 2>&1; then
  echo "Error: 'npx' (Node.js) not found in PATH." >&2
  echo "Install Node.js (e.g., 'fnm use --lts' or 'brew install node') and re-run." >&2
  exit 127
fi

echo "Running AgentShield (ecc-agentshield@${AGENTSHIELD_VERSION}) on: ${TARGET_PATH}"
exec npx --yes "ecc-agentshield@${AGENTSHIELD_VERSION}" scan \
  --path "$TARGET_PATH" \
  --min-severity "${AGENTSHIELD_MIN_SEVERITY:-high}" \
  "$@"
