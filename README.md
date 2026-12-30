# Solo Software Factory

A thin, dependency-free **Software Factory starter kit** designed for solo developers working with AI coding agents on **GitHub Free**.

Built around **Build to Delete**: plain Python stdlib + Bash scripts, `git worktree`s, GitHub Actions, and harness-agnostic `SKILL.md` files—zero custom orchestration platforms, zero vendor lock-in, zero paid SaaS required.

```mermaid
graph LR
    Spec[10-Line NLSpec] --> WT[Isolated git worktree]
    WT --> Det[Deterministic CI: ruff/mypy/biome/pytest]
    Det -->|Fail| WT
    Det -->|Pass| Risk[PR Risk Tier + Cross-Model Critic]
    Risk -->|BLOCK| WT
    Risk -->|PASS| Hold[Main-Pinned Holdout E2E]
    Hold -->|Pass| Merge[Human Review & Merge]
```

## What You Get
1. **Golden-Path Project Starter (`bin/setup-project.sh` + `templates/project-starter/`)**
   - Scaffolds new repos (`--new`) or non-destructively retrofits existing ones (`--retrofit`) for **Python**, **TypeScript/Web**, or **Universal** stacks.
   - Bakes in 40-char SHA-pinned GitHub Actions CI (`actionlint`, Semgrep `p/default`, Trivy `vuln,misconfig,secret`, job-scoped least-privilege permissions), pre-commit (`gitleaks`, `typos`, `ruff-check`/`ruff-format`, `mypy`, `biome`, strict `tsc`), Dependabot 7-day cooldown + `[tool.uv] exclude-newer = "7 days"` slopsquatting guard, optional AgentShield (`--with-agentshield`), optional base-branch-pinned Holdout E2E (`--with-holdout`), concise `<60`-line `AGENTS.md`, `Makefile`, 10-line NLSpec template, and gitignored `.notes/`.
2. **PR Risk Classifier & Cross-Model Critic (`bin/critic-review.py`)**
   - Deterministically classifies diffs into **`LOW` / `MEDIUM` / `HIGH`** risk (flagging protected factory files, ADRs, DB/schema, auth/security, public APIs, infra, and large blast radii).
   - Auto-enables a 4-point **Mini Threat Check** on `HIGH`-risk PRs and invokes an alternate model CLI (`claude`, `codex`, `pi`, `gemini`) or direct provider API (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`) before human review.
3. **Bounded Fleet Worktree Loop (`bin/worktree-loop.py` + `templates/fleet-chores/`)**
   - Runs boring recurring chores (`dep-bump-fix`, `regression-test`, `dead-code-cleanup`, `doc-sync`, `arch-drift-audit`) in an isolated `$TMPDIR/sf-worktrees/` checkout with hard circuit breakers: max iterations, wall-clock & per-turn timeouts, max diff-lines (including nested untracked files), deterministic `no_progress` stop, and a protected-path tripwire blocking edits to `.github/workflows/` or `tests/holdout/`.
   - Never auto-merges; `--open-pr` strictly opens a **Draft PR** and only after both deterministic checks and critic pass.
4. **24 Portable, Harness-Agnostic Skills (`skills/`)**
   - Standard `SKILL.md` (`name` + `description` frontmatter only, plus `skills/shared/` helpers for `spec-gate`/`grounded-review`), including `to-spec`, `to-tickets`, `tdd`, `cross-model-critic`, `catch-up` (3-depth-level repo onboarding), `quiz-me-before-merge`, `writing-for-agents`, `handoff`, `retro`, `spec-gate`, `grounded-review`, `pr-review-deep`, and `source-verifier`.

## 60-Second Quickstart

### Prerequisites
- macOS or Linux with `git`, `python3` (3.9+), and `bash`
- Recommended: [`uv`](https://docs.astral.sh/uv/) (Python), [`gh`](https://cli.github.com/) (GitHub PRs), `pre-commit`, and any CLI coding agent (`claude`, `codex`, `pi`, `agy`)

### Install

```bash
git clone https://github.com/GianRomani/solo-software-factory.git
cd solo-software-factory
./install.sh
```

`install.sh` symlinks `bin/*` into `~/.local/bin` and `skills/*` into your coding agent's skills directory (auto-detecting `~/.claude/skills`, `~/.gemini/config/skills`, or `~/.agents/skills`; override with `--skills-dir <path>`). Preview first with `./install.sh --dry-run`.

## Day-to-Day Usage

### 1. Start a New Project or Retrofit an Existing Repo
```bash
# New project (defaults to ~/projects/<name>; override with PROJECTS_ROOT or --dir)
setup-project.sh --new my-app --stack python --with-agentshield --with-holdout

# Retrofit an existing repo safely (never overwrites existing CI, AGENTS.md, or .notes/)
setup-project.sh --retrofit /path/to/repo --stack python --dry-run
setup-project.sh --retrofit /path/to/repo --stack python
```

### 2. PR Factory Loop (Features & Bug Fixes)
1. **Upstream intent (>3 files):** Write a 10-line NLSpec (`to-spec` -> `.notes/decisions/`) and optionally slice vertically (`to-tickets`).
2. **Build in isolation:** Implement via `tdd` and run `make check && make test`.
3. **Classify risk & run critic:**
   ```bash
   critic-review.py --base main --classify-only
   critic-review.py --base main --avoid-vendor gemini --spec .notes/decisions/<spec>.md
   ```
4. **Human merge:** Skim `LOW`/`MEDIUM` PRs after green CI + critic; inspect `HIGH`-risk PRs closely and run `quiz-me-before-merge` when architecture or core logic changed.
5. **Catch up after weeks away:** Run the `catch-up` skill for a progressive 3-level brief (30s status -> 3m architecture & ADRs -> interactive deep dive).

### 3. Fleet Maintenance Chores
```bash
# Dry-run plan (zero git mutations)
worktree-loop.py --repo /path/to/repo --chore doc-sync --dry-run

# Run bounded doc-sync chore locally (inspect worktree before committing)
worktree-loop.py \
  --repo /path/to/repo \
  --chore doc-sync \
  --allow-empty-diff \
  --max-iterations 3 \
  --max-diff-lines 200
```

## Repository Structure

```text
solo-software-factory/
├── install.sh                       # 1-command symlink installer (--dry-run, --uninstall)
├── bin/                             # Thin, stdlib-only CLI scripts
│   ├── setup-project.sh             # Golden-Path scaffold & non-destructive retrofit
│   ├── critic-review.py             # PR risk classifier + cross-model adversarial critic
│   ├── worktree-loop.py             # Isolated git-worktree runner with circuit breakers
│   ├── sync-skills.sh               # Idempotent skill symlink synchronizer
│   └── agentshield-check.sh         # Pinned ecc-agentshield pre-flight config auditor
├── templates/
│   ├── project-starter/             # Python, TS/Web, Universal CI, holdouts, AGENTS.md
│   └── fleet-chores/                # 5 bounded maintenance chore prompts
├── skills/                          # 24 portable, harness-agnostic SKILL.md modules (+ shared/ helpers)
├── tests/                           # Unit, circuit-breaker, scaffold & leak-check tests
└── docs/
    └── LIMITATIONS_AND_ROADMAP.md   # Honest limitations & future improvement ideas
```

## Limitations & Roadmap
See [`docs/LIMITATIONS_AND_ROADMAP.md`](docs/LIMITATIONS_AND_ROADMAP.md) for current blind spots (path-only PR risk classification, GitHub Free vs. Pro branch protection trade-offs, companion holdout repos) and planned upgrades.

## License
MIT — see [`LICENSE`](LICENSE).
