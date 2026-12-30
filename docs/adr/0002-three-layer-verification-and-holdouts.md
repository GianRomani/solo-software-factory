# 0002 — Three-Layer Verification, Risk-Proportional Review & Holdout E2E

- **Status:** Accepted
- **Date:** 2026-12-30

## Context
Unchecked AI coding loops suffer from two opposite failure modes: reward hacking (weakening tests or CI to go green) and review fatigue (humans rubber-stamping high PR volume). Line-by-line review of every mechanical diff does not scale, while blind auto-merge on security or architectural changes destroys trust.

## Decision
Enforce three independent verification layers with human attention proportional to risk:
1. **Deterministic inner loop:** Fast lint, formatting, strict types, SAST (`Semgrep`), SCA + secret scanning (`Trivy`, `gitleaks`), and unit tests must pass first.
2. **Independent cross-model critic with deterministic risk tiering:** `critic-review.py` classifies diffs (including untracked files and renames) into `LOW` / `MEDIUM` / `HIGH` risk from touched paths and blast radius, enables a 4-point mini threat check on `HIGH`-risk diffs, invokes an alternate model CLI (`claude` / `codex` / `gemini`) in strict read-only mode inside an empty scratch directory, and refuses to auto-PASS truncated diffs.
3. **Protected-path & holdout isolation:** `worktree-loop.py` enforces hard iteration, time, diff-size, `no_progress`, and protected-path circuit breakers before keeping a worktree or opening a **Draft PR** (never auto-merge). Optional `holdout-e2e` jobs restore `tests/holdout/` fail-closed from the base branch and run `pytest` isolated (`--noconftest`, `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, immutable `tests/holdout/pytest.ini`).

## Consequences
- **Positive:** Routine `LOW`-risk chores require minimal supervision; `HIGH`-risk diffs (auth, persistence, infra, ADRs, workflows, holdouts) automatically escalate for focused human review and optional `quiz-me-before-merge`.
- **Trade-offs / Risks:** Same-repo holdouts remain readable by agents during development; private repositories without server-side branch rulesets still rely on human review of `.github/workflows/` diffs (or a private companion holdout repo).
- **How to reverse / delete:** Remove individual CI jobs or skip `--with-holdout`; each gate is decoupled.
