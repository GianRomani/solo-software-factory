---
name: retro
description: >-
  Run a brief post-session retrospective after completing a feature or PR to turn
  observed agent friction or mistakes into deterministic checks, concise AGENTS.md
  guardrails, or skill updates.
---

# Retro (Reactive Harness Loop)

Close the delivery loop by feeding real session friction back into deterministic gates and lean agent contracts—never speculative rules.

## Protocol

Inspect the completed diff, test failures, and review/critic findings from the session, then answer four short questions:

1. **Where did the loop stall or backtrack?** (e.g., missing test fixture, ambiguous spec seam, slow/noisy test output, wrong API assumption.)
2. **Can a deterministic gate prevent it?** Prefer a linter rule, typecheck setting, pre-commit hook, or test fixture over prose instructions.
3. **Does `AGENTS.md` need a 1-line guardrail?** Only if the failure is repo-specific, repeatable, and cannot be enforced deterministically. Check that `AGENTS.md` stays <100 lines; prune any obsolete line at the same time.
4. **Does a shared skill need tuning?** Note any trigger misfire or missing step in your skills library.

## Output Format
Produce a concise 5–10 line summary with concrete proposed edits (exact diff or 1-line `AGENTS.md` bullet). Apply edits only after confirmation (or log to `.notes/reviews/YYYY-MM-DD-retro-<slug>.md` when closing a larger milestone).
