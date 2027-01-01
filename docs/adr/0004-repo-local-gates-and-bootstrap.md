# 0004 — Repo-Local Project Gates & Trust Boundary

- **Status:** Accepted
- **Date:** 2027-01-01

## Context
Generic stack gates (linters, SAST, SCA, built-in `HIGH_RISK_PATTERNS`) cannot know every repository's domain invariants — such as crown-jewel modules (`billing.py`, `scoring.py`) or semantic prose rules (e.g., undefined domain jargon or monolithic notes in doc-heavy repos). Hardcoding domain-specific rules into `solo-software-factory` violates Negative Space Architecture (ADR-0001), while relying on prose prompts alone decays under context pressure.

## Decision
1. **Three-tier repo-local gate contract:**
   - **Deterministic project gates** remain plain scripts or integrity tests wired into the repo's `Makefile` (`make check` / `make test`), automatically enforced by CI and `worktree-loop.py`.
   - **Repo-local risk rules** live in optional `.agents/risk-rules.json` (`high_risk_patterns` list of `{pattern, reason}` objects) extending `HIGH_RISK_PATTERNS` in `bin/critic-review.py`.
   - **Repo-local semantic rubrics** live in optional `.agents/critic-rubric.md` (capped at 4,000 chars, or overridden locally via `--rubric`) appended to `critic-review.py`'s system prompt as supplemental checks that cannot weaken the core 4 audit surfaces.
2. **Fail-closed trust boundary:**
   - Add `.agents/` to `PROTECTED_PATH_PREFIXES` in `bin/critic-review.py` and `PROTECTED_WORKTREE_PREFIXES` in `bin/worktree-loop.py`.
   - When reviewing diffs against a base ref or `HEAD`, `critic-review.py` loads `.agents/risk-rules.json` and `.agents/critic-rubric.md` strictly from the trusted base commit (`git show <trust_ref>:.agents/...`) so a PR cannot weaken or prompt-inject its own critic gates.
   - Invalid JSON, invalid regexes, unknown keys, or oversized `.agents/` files fail closed (exit `1`) rather than silently skipping checks.
3. **Interactive Bootstrap (`skills/design-gates/SKILL.md`):** Provide a human-approved skill that inspects a repo and developer requirements to propose 3–5 concrete gates routed to Deterministic → Risk → Semantic, expanding the bundled skill library from 8 to 9.

## Consequences
- **Positive:** Any repository (software or docs/knowledge) can enforce domain-specific invariants through the exact same `critic-review.py` and `worktree-loop.py` loop without forking the factory or adding dependencies.
- **Trade-offs / Risks:** Newly added `.agents/` files take effect on the base branch after merge (use `--rubric <path>` to test a draft rubric locally before merging).
- **How to reverse / delete:** Delete `.agents/` from target repos, remove the `.agents/` loader from `bin/critic-review.py`, and remove `skills/design-gates/`.
