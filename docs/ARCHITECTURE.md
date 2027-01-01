# Architecture — Solo Software Factory

## Purpose
`solo-software-factory` is a thin, dependency-free kit (**Build to Delete**) that wraps AI coding agents in deterministic verification, risk-proportional review, and bounded worktree loops — so a solo developer can safely delegate routine work while keeping tight human control over architecture and security boundaries.

## System Map

```mermaid
graph LR
    User[Developer / Agent] --> Setup[bin/setup-project.py]
    Setup --> Repo[Standardized Repo: CI + Pre-commit + docs/adr + AGENTS.md]
    User --> Loop[bin/worktree-loop.py]
    Loop --> WT[Isolated git worktree]
    WT --> Det[Deterministic Gate: make check && make test]
    Det -->|Fail| WT
    Det -->|Pass| Critic[bin/critic-review.py]
    Critic -->|BLOCK| WT
    Critic -->|PASS| PR[Verified Worktree / Draft PR]
    PR --> CI[GitHub Actions: Lint + SAST + SCA + Holdout E2E]
```

## Components & Responsibilities

| Component | Responsibility | Runtime Dependencies |
| --- | --- | --- |
| [`install.sh`](../install.sh) & [`bin/sync-skills.sh`](../bin/sync-skills.sh) | Idempotently symlink `bin/*` into `~/.local/bin` and `skills/*` into the active agent skills directory without clobbering user files or foreign symlinks. | POSIX/Bash |
| [`bin/setup-project.py`](../bin/setup-project.py) & [`templates/project-starter/`](../templates/project-starter/README.md) | Scaffold new repositories or non-destructively retrofit existing ones with SHA-pinned CI, pre-commit, Dependabot cooldown, `AGENTS.md`, `Makefile`, committed `docs/adr/` + `docs/ARCHITECTURE.md`, `.notes/`, and optional AgentShield / Holdout E2E. | Python 3.9+ stdlib |
| [`bin/critic-review.py`](../bin/critic-review.py) | Deterministically classify diffs into `LOW` / `MEDIUM` / `HIGH` risk with protected-path tripwires and optional repo-local `.agents/risk-rules.json` + `.agents/critic-rubric.md` (loaded from the trusted base ref), then invoke an alternate coding CLI in strict read-only mode (auto-adding a 4-point mini threat check on `HIGH`-risk diffs). | Python 3.9+ stdlib + `git` |
| [`bin/worktree-loop.py`](../bin/worktree-loop.py) & [`templates/fleet-chores/`](../templates/fleet-chores/README.md) | Execute bounded chores inside an isolated temporary `git worktree` with hard circuit breakers (iterations, wall-clock, per-turn timeout, diff size, `no_progress`, protected paths), gated by deterministic checks + critic before keeping/opening a Draft PR. | Python 3.9+ stdlib + `git` |
| [`bin/agentshield-check.sh`](../bin/agentshield-check.sh) | Run pinned `ecc-agentshield` against agent configs (`AGENTS.md`, skills, hooks, MCP configs). | Bash + `npx` |
| [`skills/`](../skills/README.md) | 9 harness-agnostic `SKILL.md` modules covering the factory workflow (`design-gates`, `to-spec`, `to-tickets`, `tdd`, `cross-model-critic`, `quiz-me-before-merge`, `catch-up`, `retro`, `writing-for-agents`). | Markdown only |

## Trust & Knowledge Boundaries
1. **Committed vs. local-only knowledge:**
   - **Committed `docs/adr/` and `docs/ARCHITECTURE.md`:** Durable architectural decisions and system boundaries tracked in Git, audited by `arch-drift-audit`, read by `catch-up`, and flagged `HIGH` risk by `critic-review.py`.
   - **Gitignored `.notes/`:** Ephemeral 10-line feature specs, session scratchpads, and local review logs. Never committed and never linked in GitHub PRs or issues.
2. **Untrusted agent execution:** Coding agents run inside isolated worktrees with sanitized environments, hard circuit breakers, and protected-path blocks (including renames); critic CLIs run strictly read-only (`--tools ""` / `--permission-mode plan` / `--sandbox read-only` / `--approval-mode plan`) inside an empty scratch directory and refuse to auto-PASS truncated diffs.
3. **Zero third-party Python dependencies:** Every script under `bin/` uses Python 3.9+ stdlib only so any component can be modified or deleted in minutes.

## Architectural Decision Records
See [`docs/adr/README.md`](adr/README.md) for the index of active ADRs.
