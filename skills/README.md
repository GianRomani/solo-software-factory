# Portable Agent Skills Library

Harness-agnostic skills following the minimal `SKILL.md` standard (`name` and `description` YAML frontmatter only). Works with Claude Code, Antigravity, Codex, Pi, or any assistant reading `~/.agents/skills`, `~/.claude/skills`, or `~/.gemini/config/skills`.

## Catalog

### PR Factory & Software Factory Loops
- **`tdd/`** — Strict red-green-refactor loop at public seams (pairs with `design-tests`).
- **`to-spec/`** — Synthesize discussion into a 10-line NLSpec (escalates to `spec-gate` for high-risk contracts).
- **`to-tickets/`** — Slice a spec into vertical tracer-bullet Linear/GitHub tickets with blocking edges.
- **`cross-model-critic/`** — Deterministic PR risk tiering (`LOW`/`MEDIUM`/`HIGH`) + cross-model adversarial critic pass.
- **`writing-for-agents/`** — Author and prune concise `AGENTS.md`, `SKILL.md`, and specs.
- **`handoff/`** — Compact a long session into an artifact-linked handoff document in `$TMPDIR`.
- **`catch-up/`** — Progressive 3-level repository catch-up brief (30s status -> 3m architecture/ADRs -> interactive deep dive).
- **`retro/`** — Short post-session retrospective turning observed friction into deterministic checks or 1-line `AGENTS.md` guardrails.

### Review, Security & Verification
- **`ai-security-review/`** — Trust-map and sink-authority security review for LLM/AI systems.
- **`security-scan/`** — Manual AppSec & authorization/IDOR vulnerability scan.
- **`pr-review-deep/`** — Empirical PR review probing claims by running code before reporting.
- **`blindspot-pass/`** — Pre-implementation unknown-unknowns pass producing a hardened prompt.
- **`quiz-me-before-merge/`** — Pre-merge briefing and comprehension quiz for high-risk PRs.
- **`spec-gate/`** — Heavyweight pre-implementation specification and SHA-locked executable checks *(uses `shared/`)*.
- **`grounded-review/`** — Stage 3 grounded verification, claim audit, and adversarial review *(uses `shared/`)*.
- **`source-verifier/`** — Adversarial citation integrity, URL provenance, and unsupported-claim audit.

### Architecture, Planning, Testing & Docs
- **`architecture-reviewer/`** — Evaluate architectural decisions against reference patterns.
- **`compare-architectures/`** — Side-by-side decision table, trade-offs, and recommendation.
- **`knowledge-extractor/`** — Extract architectural patterns, stack, and integration points from a codebase.
- **`plan-writer/`** — Turn goals and ADRs into a clear technical plan.
- **`design-tests/`** — Structured test plan (goal, anti-goal, edge cases) before writing tests.
- **`explain-simply/`** — Plain-English explanations in `CONCEPT` or `CODEBASE` mode with `file:line` citations.
- **`write-docs/`** — Design specs, docstrings, user guides, and dead-reference audits.
- **`notes/`** — Create, list, and search local `.notes/` (`decisions/`, `reviews/`, `knowledge/`).

## Syncing Skills
Run `./install.sh` (or `bin/sync-skills.sh --target ~/.claude/skills --target ~/.gemini/config/skills`).
