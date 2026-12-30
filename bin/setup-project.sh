#!/usr/bin/env bash
set -euo pipefail

# Golden-Path Project Starter & Standardizer (Solo Software Factory)
# Supports scaffolding new projects (--new) and non-destructive retrofits (--retrofit).

RED='\033[0;31m'
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m'

# Resolve through symlinks (works when symlinked into ~/.local/bin)
SOURCE="${BASH_SOURCE[0]}"
while [ -L "$SOURCE" ]; do
  DIR="$(cd -P "$(dirname "$SOURCE")" && pwd)"
  SOURCE="$(readlink "$SOURCE")"
  [[ "$SOURCE" != /* ]] && SOURCE="$DIR/$SOURCE"
done
SCRIPT_DIR="$(cd -P "$(dirname "$SOURCE")" && pwd)"
TEMPLATE_DIR="$(cd "$SCRIPT_DIR/../templates/project-starter" && pwd)"
DEFAULT_PROJECTS_ROOT="${PROJECTS_ROOT:-$HOME/projects}"
DEFAULT_TEAM_ID="${LINEAR_TEAM_ID:-}"

MODE=""
PROJECT_NAME=""
TARGET_DIR=""
STACK=""
WITH_AGENTSHIELD=0
WITH_HOLDOUT=0
WITH_LINEAR=0
DRY_RUN=0
FORCE=0
UPDATE_CI=0
INSTALL_PRECOMMIT=1

usage() {
  cat << 'EOF'
Usage:
  setup-project.sh --new <project-name> [--stack python|ts-web|universal] [--dir <path>] [options]
  setup-project.sh --retrofit <path>    [--stack python|ts-web|universal] [options]
  setup-project.sh [path]               (interactive retrofit mode)

Options:
  --stack <type>          python | ts-web | universal
  --dir <path>            Explicit target directory (overrides $PROJECTS_ROOT/<name> for --new)
  --with-agentshield      Append optional AgentShield security audit job to CI workflow
  --with-holdout          Append base-branch-pinned Holdout E2E job to CI workflow (Python/Universal)
  --with-linear           Generate Dependabot-to-Linear sync workflow (uses LINEAR_TEAM_ID or AGENTS.md)
  --update-ci             Overwrite existing CI, pre-commit, dependabot, and PR template files on --retrofit
  --dry-run               Print planned operations without modifying any files
  --force                 Overwrite all managed files including AGENTS.md, Makefile, .agents/skills.json, .gitignore
  --no-pre-commit-install Skip running 'pre-commit install'
  -h, --help              Show this help
EOF
}

log_action() {
  local tag="$1"
  local msg="$2"
  if [ "$DRY_RUN" -eq 1 ]; then
    echo -e "${YELLOW}[dry-run:$tag]${NC} $msg"
  else
    echo -e "${GREEN}[$tag]${NC} $msg"
  fi
}

log_skip() {
  echo -e "${BLUE}[skip]${NC} $1"
}

write_from_template() {
  local src="$1"
  local dest="$2"
  local overwrite="$3"

  if [ -f "$dest" ] && [ "$overwrite" -eq 0 ] && [ "$FORCE" -eq 0 ]; then
    log_skip "$dest (already exists; pass --force to overwrite)"
    return 0
  fi

  log_action "write" "$dest <- $(basename "$src")"
  if [ "$DRY_RUN" -eq 0 ]; then
    mkdir -p "$(dirname "$dest")"
    cp "$src" "$dest"
  fi
}

render_template() {
  local src="$1"
  local dest="$2"
  local overwrite="$3"
  local proj_name="$4"
  local stack_label="$5"
  local team_id="$6"
  local project_id="$7"

  if [ -f "$dest" ] && [ "$overwrite" -eq 0 ] && [ "$FORCE" -eq 0 ]; then
    log_skip "$dest (already exists; pass --force to overwrite)"
    return 0
  fi

  log_action "render" "$dest <- $(basename "$src")"
  if [ "$DRY_RUN" -eq 0 ]; then
    mkdir -p "$(dirname "$dest")"
    python3 - "$src" "$dest" "$proj_name" "$stack_label" "$team_id" "$project_id" << 'PYEOF'
import sys
from pathlib import Path

src, dest, proj_name, stack_label, team_id, project_id = sys.argv[1:7]
text = Path(src).read_text(encoding="utf-8")
replacements = {
    "__PROJECT_NAME__": proj_name,
    "__STACK_LABEL__": stack_label,
    "__TEAM_ID__": team_id,
    "__PROJECT_ID__": project_id,
}
for k, v in replacements.items():
    text = text.replace(k, v)
Path(dest).write_text(text, encoding="utf-8")
PYEOF
  fi
}

ensure_dir() {
  local dir="$1"
  if [ ! -d "$dir" ]; then
    log_action "mkdir" "$dir"
    if [ "$DRY_RUN" -eq 0 ]; then
      mkdir -p "$dir"
    fi
  fi
}

extract_linear_id() {
  local key="$1"
  local file="$2"
  if [ ! -f "$file" ]; then
    return 0
  fi
  grep -i "${key}:.*\`[^\`]\+\`" "$file" | head -n 1 | sed -E 's/.*`([^`]+)`.*/\1/' || true
}

POSITIONAL=()
while [ $# -gt 0 ]; do
  case "$1" in
    --new)
      MODE="new"
      PROJECT_NAME="${2:-}"
      shift 2
      ;;
    --retrofit)
      MODE="retrofit"
      TARGET_DIR="${2:-}"
      shift 2
      ;;
    --dir)
      TARGET_DIR="${2:-}"
      shift 2
      ;;
    --stack)
      STACK="${2:-}"
      shift 2
      ;;
    --with-agentshield)
      WITH_AGENTSHIELD=1
      shift
      ;;
    --with-holdout)
      WITH_HOLDOUT=1
      shift
      ;;
    --with-linear)
      WITH_LINEAR=1
      shift
      ;;
    --update-ci)
      UPDATE_CI=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --force)
      FORCE=1
      shift
      ;;
    --no-pre-commit-install)
      INSTALL_PRECOMMIT=0
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    -*)
      echo -e "${RED}Unknown option: $1${NC}" >&2
      usage >&2
      exit 1
      ;;
    *)
      POSITIONAL+=("$1")
      shift
      ;;
  esac
done

if [ -z "$MODE" ]; then
  MODE="retrofit"
  TARGET_DIR="${POSITIONAL[0]:-.}"
fi

if [ "$MODE" = "new" ]; then
  if [ -z "$PROJECT_NAME" ]; then
    echo -e "${RED}Error: --new requires a <project-name>.${NC}" >&2
    exit 1
  fi
  if [ -z "$TARGET_DIR" ]; then
    TARGET_DIR="$DEFAULT_PROJECTS_ROOT/$PROJECT_NAME"
  fi
else
  if [ -z "$TARGET_DIR" ]; then
    TARGET_DIR="."
  fi
  if [ ! -d "$TARGET_DIR" ]; then
    echo -e "${RED}Error: target directory '$TARGET_DIR' does not exist.${NC}" >&2
    exit 1
  fi
  TARGET_DIR="$(cd "$TARGET_DIR" && pwd)"
  PROJECT_NAME="$(basename "$TARGET_DIR")"
fi

if [ -z "$STACK" ]; then
  echo -e "${BLUE}=== Golden-Path Project Standardizer ===${NC}"
  echo -e "Mode: ${YELLOW}$MODE${NC} | Target: ${YELLOW}$TARGET_DIR${NC}"
  echo ""
  echo "Select Project Stack:"
  echo "1) python    (uv, ruff, mypy, concise pytest, Semgrep, Trivy)"
  echo "2) ts-web    (Node 22, Biome, strict tsc, Prettier, Semgrep, Trivy)"
  echo "3) universal (Python + TypeScript/Web combined)"
  read -r -p "Enter choice [1-3]: " Choice
  case "$Choice" in
    1) STACK="python" ;;
    2) STACK="ts-web" ;;
    3) STACK="universal" ;;
    *)
      echo -e "${RED}Invalid choice.${NC}" >&2
      exit 1
      ;;
  esac
fi

case "$STACK" in
  python)    STACK_LABEL="Python (uv, ruff, mypy, pytest)" ;;
  ts-web)    STACK_LABEL="TypeScript / Web (Node 22, Biome, strict tsc)" ;;
  universal) STACK_LABEL="Universal (Python + TypeScript/Web)" ;;
  *)
    echo -e "${RED}Invalid --stack '$STACK'. Expected: python | ts-web | universal${NC}" >&2
    exit 1
    ;;
esac

if [ "$WITH_HOLDOUT" -eq 1 ] && [ "$STACK" = "ts-web" ]; then
  echo -e "${RED}Error: --with-holdout currently supports --stack python or universal only.${NC}" >&2
  exit 1
fi

if [ ! -d "$TEMPLATE_DIR" ]; then
  echo -e "${RED}Template directory missing: $TEMPLATE_DIR${NC}" >&2
  exit 1
fi

echo -e "${BLUE}=== Golden-Path Project Standardizer ===${NC}"
echo -e "Mode: ${YELLOW}$MODE${NC} | Stack: ${YELLOW}$STACK${NC} | Target: ${YELLOW}$TARGET_DIR${NC}"
if [ "$DRY_RUN" -eq 1 ]; then
  echo -e "${YELLOW}Running in --dry-run mode (no files will be modified).${NC}"
fi

# 1. Create core directories
ensure_dir "$TARGET_DIR"
ensure_dir "$TARGET_DIR/.github/workflows"
ensure_dir "$TARGET_DIR/.agents"
ensure_dir "$TARGET_DIR/.notes/decisions"
ensure_dir "$TARGET_DIR/.notes/reviews"
ensure_dir "$TARGET_DIR/.notes/knowledge"

# 2. Resolve optional Linear IDs from AGENTS.md, CLAUDE.md, existing workflow, or LINEAR_TEAM_ID
TEAM_ID=""
PROJECT_ID=""
for candidate in "$TARGET_DIR/AGENTS.md" "$TARGET_DIR/.agents/AGENTS.md" "$TARGET_DIR/CLAUDE.md"; do
  if [ -z "$TEAM_ID" ]; then
    TEAM_ID="$(extract_linear_id "Team ID" "$candidate")"
  fi
  if [ -z "$PROJECT_ID" ]; then
    PROJECT_ID="$(extract_linear_id "Project ID" "$candidate")"
  fi
done

EXISTING_DEP_LINEAR="$TARGET_DIR/.github/workflows/dependabot-linear.yml"
if [ -f "$EXISTING_DEP_LINEAR" ]; then
  WITH_LINEAR=1
  if [ -z "$TEAM_ID" ]; then
    TEAM_ID="$(grep -Eo '(--arg team|TEAM_ID:) "[0-9a-f-]{36}"' "$EXISTING_DEP_LINEAR" | head -n 1 | grep -Eo '[0-9a-f-]{36}' || true)"
  fi
  if [ -z "$PROJECT_ID" ]; then
    PROJECT_ID="$(grep -Eo '(--arg project|PROJECT_ID:) "[0-9a-f-]{36}"' "$EXISTING_DEP_LINEAR" | head -n 1 | grep -Eo '[0-9a-f-]{36}' || true)"
  fi
fi

if [ -z "$TEAM_ID" ] || [ "$TEAM_ID" = "TEAM_UUID" ] || [ "$TEAM_ID" = "__TEAM_ID__" ]; then
  TEAM_ID="$DEFAULT_TEAM_ID"
fi

if [ "$PROJECT_ID" = "PROJECT_UUID" ] || [ "$PROJECT_ID" = "__PROJECT_ID__" ]; then
  PROJECT_ID=""
fi

# 3. Managed CI / Pre-commit / Dependabot / PR template files
CI_OVERWRITE=0
if [ "$MODE" = "new" ] || [ "$UPDATE_CI" -eq 1 ] || [ "$FORCE" -eq 1 ]; then
  CI_OVERWRITE=1
fi

write_from_template "$TEMPLATE_DIR/pre-commit.${STACK}.yaml" "$TARGET_DIR/.pre-commit-config.yaml" "$CI_OVERWRITE"
write_from_template "$TEMPLATE_DIR/dependabot.${STACK}.yml" "$TARGET_DIR/.github/dependabot.yml" "$CI_OVERWRITE"
write_from_template "$TEMPLATE_DIR/ci.${STACK}.yml" "$TARGET_DIR/.github/workflows/ci.yml" "$CI_OVERWRITE"

if [ "$WITH_AGENTSHIELD" -eq 1 ]; then
  if [ "$CI_OVERWRITE" -eq 1 ] || [ ! -f "$TARGET_DIR/.github/workflows/ci.yml" ]; then
    log_action "append" "$TARGET_DIR/.github/workflows/ci.yml += ci.agentshield-job.yml"
    if [ "$DRY_RUN" -eq 0 ]; then
      cat "$TEMPLATE_DIR/ci.agentshield-job.yml" >> "$TARGET_DIR/.github/workflows/ci.yml"
    fi
  elif ! grep -q "agentshield-audit:" "$TARGET_DIR/.github/workflows/ci.yml"; then
    log_action "append" "$TARGET_DIR/.github/workflows/ci.yml += ci.agentshield-job.yml"
    if [ "$DRY_RUN" -eq 0 ]; then
      cat "$TEMPLATE_DIR/ci.agentshield-job.yml" >> "$TARGET_DIR/.github/workflows/ci.yml"
    fi
  else
    log_skip "$TARGET_DIR/.github/workflows/ci.yml (agentshield-audit job already present)"
  fi
fi

if [ "$WITH_HOLDOUT" -eq 1 ]; then
  if [ "$CI_OVERWRITE" -eq 1 ] || [ ! -f "$TARGET_DIR/.github/workflows/ci.yml" ]; then
    log_action "append" "$TARGET_DIR/.github/workflows/ci.yml += ci.holdout-job.yml"
    if [ "$DRY_RUN" -eq 0 ]; then
      cat "$TEMPLATE_DIR/ci.holdout-job.yml" >> "$TARGET_DIR/.github/workflows/ci.yml"
    fi
  elif ! grep -q "holdout-e2e:" "$TARGET_DIR/.github/workflows/ci.yml"; then
    log_action "append" "$TARGET_DIR/.github/workflows/ci.yml += ci.holdout-job.yml"
    if [ "$DRY_RUN" -eq 0 ]; then
      cat "$TEMPLATE_DIR/ci.holdout-job.yml" >> "$TARGET_DIR/.github/workflows/ci.yml"
    fi
  else
    log_skip "$TARGET_DIR/.github/workflows/ci.yml (holdout-e2e job already present)"
  fi
fi

if [ "$WITH_LINEAR" -eq 1 ]; then
  render_template \
    "$TEMPLATE_DIR/dependabot-linear.yml.tmpl" \
    "$TARGET_DIR/.github/workflows/dependabot-linear.yml" \
    "$CI_OVERWRITE" \
    "$PROJECT_NAME" \
    "$STACK_LABEL" \
    "${TEAM_ID:-TEAM_UUID}" \
    "$PROJECT_ID"
fi

write_from_template "$TEMPLATE_DIR/pull_request_template.md" "$TARGET_DIR/.github/pull_request_template.md" "$CI_OVERWRITE"

# 4. Non-destructive repo contract, local skills manifest, Makefile, and .notes/
AGENTS_TEAM_ID="${TEAM_ID:-TEAM_UUID}"
AGENTS_PROJECT_ID="${PROJECT_ID:-PROJECT_UUID}"
render_template \
  "$TEMPLATE_DIR/AGENTS.md.tmpl" \
  "$TARGET_DIR/AGENTS.md" \
  0 \
  "$PROJECT_NAME" \
  "$STACK_LABEL" \
  "$AGENTS_TEAM_ID" \
  "$AGENTS_PROJECT_ID"

write_from_template "$TEMPLATE_DIR/agents-skills.json.tmpl" "$TARGET_DIR/.agents/skills.json" 0
write_from_template "$TEMPLATE_DIR/Makefile.${STACK}.tmpl" "$TARGET_DIR/Makefile" 0
write_from_template "$TEMPLATE_DIR/notes-readme.md" "$TARGET_DIR/.notes/README.md" 0
write_from_template "$TEMPLATE_DIR/nlspec-10line.md.tmpl" "$TARGET_DIR/.notes/decisions/_nlspec-template.md" 0

# 5. .gitignore safety check
GITIGNORE_FILE="$TARGET_DIR/.gitignore"
if [ ! -f "$GITIGNORE_FILE" ] || [ "$FORCE" -eq 1 ]; then
  write_from_template "$TEMPLATE_DIR/gitignore.tmpl" "$GITIGNORE_FILE" 1
elif ! grep -qxF ".notes/" "$GITIGNORE_FILE" && ! grep -qxF ".notes" "$GITIGNORE_FILE"; then
  log_action "append" "Add '.notes/' to $GITIGNORE_FILE"
  if [ "$DRY_RUN" -eq 0 ]; then
    printf "\n# Local developer notebook (never commit)\n.notes/\n" >> "$GITIGNORE_FILE"
  fi
else
  log_skip "$GITIGNORE_FILE (.notes/ already ignored)"
fi

# 6. Stack starter files for --new mode only
if [ "$MODE" = "new" ]; then
  ensure_dir "$TARGET_DIR/src"
  ensure_dir "$TARGET_DIR/tests"

  if [ "$STACK" = "python" ] || [ "$STACK" = "universal" ]; then
    render_template \
      "$TEMPLATE_DIR/pyproject.starter.toml" \
      "$TARGET_DIR/pyproject.toml" \
      0 \
      "$PROJECT_NAME" \
      "$STACK_LABEL" \
      "$AGENTS_TEAM_ID" \
      "$AGENTS_PROJECT_ID"

    if [ ! -f "$TARGET_DIR/src/app.py" ]; then
      log_action "write" "$TARGET_DIR/src/app.py (starter smoke module)"
      if [ "$DRY_RUN" -eq 0 ]; then
        printf 'def health() -> str:\n    return "ok"\n' > "$TARGET_DIR/src/app.py"
      fi
    fi

    if [ ! -f "$TARGET_DIR/tests/test_smoke.py" ]; then
      log_action "write" "$TARGET_DIR/tests/test_smoke.py (starter smoke test)"
      if [ "$DRY_RUN" -eq 0 ]; then
        printf 'def test_smoke() -> None:\n    assert True\n' > "$TARGET_DIR/tests/test_smoke.py"
      fi
    fi

    if [ "$WITH_HOLDOUT" -eq 1 ]; then
      ensure_dir "$TARGET_DIR/tests/holdout"
      if [ ! -f "$TARGET_DIR/tests/holdout/pytest.ini" ]; then
        log_action "write" "$TARGET_DIR/tests/holdout/pytest.ini"
        if [ "$DRY_RUN" -eq 0 ]; then
          printf '[pytest]\naddopts = -q --tb=short --no-header\n' > "$TARGET_DIR/tests/holdout/pytest.ini"
        fi
      fi
      if [ ! -f "$TARGET_DIR/tests/holdout/test_holdout_smoke.py" ]; then
        log_action "write" "$TARGET_DIR/tests/holdout/test_holdout_smoke.py"
        if [ "$DRY_RUN" -eq 0 ]; then
          printf 'def test_holdout_bootstrap() -> None:\n    assert True\n' > "$TARGET_DIR/tests/holdout/test_holdout_smoke.py"
        fi
      fi
    fi
  fi

  if [ "$STACK" = "ts-web" ] || [ "$STACK" = "universal" ]; then
    write_from_template "$TEMPLATE_DIR/tsconfig.strict.json" "$TARGET_DIR/tsconfig.json" 0
  fi
fi

# 7. Git init & pre-commit registration
if [ ! -d "$TARGET_DIR/.git" ]; then
  log_action "git" "Initialize git repository in $TARGET_DIR"
  if [ "$DRY_RUN" -eq 0 ]; then
    git -C "$TARGET_DIR" init -b main >/dev/null 2>&1 || git -C "$TARGET_DIR" init >/dev/null
  fi
fi

if [ "$INSTALL_PRECOMMIT" -eq 1 ]; then
  if command -v pre-commit >/dev/null 2>&1; then
    log_action "pre-commit" "Install hooks in $TARGET_DIR"
    if [ "$DRY_RUN" -eq 0 ]; then
      (cd "$TARGET_DIR" && pre-commit install >/dev/null)
    fi
  else
    echo -e "${YELLOW}[warn]${NC} 'pre-commit' not found in PATH; skipping hook registration."
  fi
fi

echo -e "${GREEN}=== Done ($MODE / $STACK) ===${NC}"
