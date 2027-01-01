# Solo Software Factory

A lightweight, dependency-free **Software Factory starter kit** for solo developers building and maintaining projects with AI coding agents.

Built on **Build to Delete**: plain Python stdlib + Bash scripts, `git worktree`s, GitHub Actions, and portable `SKILL.md` modules — no orchestration platform, no vendor lock-in, and no paid SaaS required (works out of the box on GitHub Free).

```mermaid
graph LR
    Spec[10-Line Spec] --> WT[Isolated Worktree]
    WT --> CI[Deterministic CI]
    CI -->|Fail| WT
    CI -->|Pass| Critic[Risk Tier + Cross-Model Critic]
    Critic -->|BLOCK| WT
    Critic -->|PASS| Holdout[Main-Pinned Holdout E2E]
    Holdout -->|Pass| Merge[Human Review & Merge]
```

## What You Get

| Component | What it does | Where |
| --- | --- | --- |
| **Golden-Path Project Starter** | Scaffolds new repos or safely retrofits existing ones (Python, TS/Web, Universal) with SHA-pinned CI, pre-commit, Dependabot cooldown, concise `AGENTS.md`, committed `docs/adr/` + `docs/ARCHITECTURE.md`, `Makefile`, optional AgentShield, and holdout E2E tests. | [`bin/setup-project.py`](bin/setup-project.py) & [`templates/project-starter/`](templates/project-starter/README.md) |
| **PR Risk Classifier & Critic** | Classifies diffs (including untracked files and renames) into `LOW` / `MEDIUM` / `HIGH` risk, triggers a 4-point mini threat check on high-risk PRs, and runs an adversarial read-only review via an alternate CLI (`claude`, `codex`, `gemini`, `agy`). | [`bin/critic-review.py`](bin/critic-review.py) |
| **Bounded Fleet Worktree Loop** | Runs recurring maintenance chores (`doc-sync`, `dep-bump-fix`, `dead-code-cleanup`, `regression-test`, `arch-drift-audit`) in an isolated worktree with hard iteration, time, diff-size, and protected-path circuit breakers. Draft PRs only. | [`bin/worktree-loop.py`](bin/worktree-loop.py) & [`templates/fleet-chores/`](templates/fleet-chores/README.md) |
| **9 Factory Agent Skills** | Lean, harness-agnostic `SKILL.md` workflows directly used in the factory loop (`design-gates`, `to-spec`, `to-tickets`, `tdd`, `cross-model-critic`, `quiz-me-before-merge`, `catch-up`, `retro`, `writing-for-agents`). | [`skills/`](skills/README.md) |

## 60-Second Quickstart

**Prerequisites:** macOS or Linux with `git`, `python3` (3.9+), and `bash` (recommended: [`uv`](https://docs.astral.sh/uv/), [`gh`](https://cli.github.com/), `pre-commit`, and any CLI coding agent such as `claude`, `codex`, `gemini`, or `agy`).

```bash
git clone https://github.com/GianRomani/solo-software-factory.git
cd solo-software-factory
./install.sh --dry-run   # preview symlinks first
./install.sh             # links bin/* -> ~/.local/bin and skills/* -> your agent's skills dir
```

`install.sh` auto-detects `~/.claude/skills`, `~/.gemini/config/skills`, or falls back to `~/.agents/skills` (override with `--skills-dir <path>` or remove everything cleanly with `./install.sh --uninstall`).

## Day-to-Day Usage

### 1. Scaffold or Retrofit a Project

```bash
# New project (defaults to ~/projects/<name>; override with PROJECTS_ROOT or --dir)
setup-project.py --new my-app --stack python --with-agentshield --with-holdout

# Non-destructive retrofit of an existing repo (never overwrites existing CI, AGENTS.md, docs/adr, or .notes/)
setup-project.py --retrofit /path/to/repo --stack python --dry-run
setup-project.py --retrofit /path/to/repo --stack python
```

### 2. Feature & Bug-Fix Loop

1. **Align intent (>3 files):** Draft a 10-line spec (`to-spec`) and optionally slice vertical tickets (`to-tickets`).
2. **Build & verify:** Implement with `tdd` and run `make check && make test`.
3. **Classify risk & run critic:**
   ```bash
   critic-review.py --base main --classify-only
   critic-review.py --base main --avoid-vendor gemini --spec .notes/decisions/<spec>.md
   ```
4. **Review proportionally:** Skim `LOW`/`MEDIUM` PRs after green CI + critic; inspect `HIGH`-risk PRs closely and run `quiz-me-before-merge` when core logic or architecture changes.
5. **Regain context later:** Run `catch-up` for a 3-level project brief (30s status → 3m architecture & ADRs → deep dive).

### 3. Bounded Fleet Chores

```bash
# Preview plan (zero git mutations)
worktree-loop.py --repo /path/to/repo --chore doc-sync --dry-run

# Run a bounded chore in an isolated worktree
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
├── templates/
│   ├── project-starter/             # Python, TS/Web, Universal CI, holdouts, AGENTS.md
│   └── fleet-chores/                # 5 bounded maintenance chore prompts
├── skills/                          # 9 factory SKILL.md workflows
├── tests/                           # Unit, circuit-breaker, scaffold & integrity tests
└── docs/
    ├── ARCHITECTURE.md              # Component map, trust boundaries & invariants
    ├── adr/                         # Committed Architecture Decision Records (0001–0004)
    └── LIMITATIONS_AND_ROADMAP.md   # Honest limitations & future ideas
```

## Architecture, ADRs & Roadmap

- Architecture map: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- Decisions: [`docs/adr/README.md`](docs/adr/README.md)
- Limitations & roadmap: [`docs/LIMITATIONS_AND_ROADMAP.md`](docs/LIMITATIONS_AND_ROADMAP.md)

## License

MIT — see [`LICENSE`](LICENSE).
