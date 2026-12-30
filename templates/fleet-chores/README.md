# Fleet Maintenance Chores

Focused, bounded maintenance prompts executed via `bin/worktree-loop.py` inside isolated `git worktree`s with hard circuit breakers (`Build to Delete`).

## Available Chores
- **`dep-bump-fix`** — Fix breaking API or type/test regressions after a dependency upgrade (e.g., Dependabot PR past its 7-day cooldown).
- **`regression-test`** — Reproduce a bug report or failing trace with a failing-first regression test, then apply the minimal fix.
- **`dead-code-cleanup`** — Remove verified unused imports, unreachable helpers, or stale config/feature flags without changing behavior.
- **`doc-sync`** — Reconcile `README.md` and `docs/` against actual CLI commands, flags, and public interfaces (reports drift in protected `AGENTS.md`/`CLAUDE.md` without editing them by default).
- **`arch-drift-audit`** — Compare actual modules, dependencies, and interfaces against `docs/ARCHITECTURE.md`, `docs/adr/`, and `AGENTS.md` invariants.

## Example Usage

```bash
# Dry-run plan (zero git mutations)
worktree-loop.py --repo /path/to/my-repo --chore doc-sync --dry-run

# Run a bounded doc-sync chore locally (keeps passing worktree for diff review)
worktree-loop.py \
  --repo /path/to/my-repo \
  --chore doc-sync \
  --allow-empty-diff \
  --max-iterations 3 \
  --max-diff-lines 200 \
  --receipt /path/to/my-repo/.notes/reviews/fleet-doc-sync.json

# Turn a bug report into a regression test + Draft PR (requires both checks & critic PASS)
worktree-loop.py \
  --repo /path/to/my-repo \
  --chore regression-test \
  --context "Prefix lookup fails when ID contains uppercase hex characters." \
  --open-pr
```
