# Fleet Chore: Dependency Bump & Breaking API Fix

You are repairing a repository after a dependency update (e.g., Dependabot PR past its 7-day cooldown).

## Scope & Rules
1. Read `AGENTS.md` (and `CLAUDE.md` if present) first.
2. Run the repository's check and test commands to capture the exact deprecation warnings, type errors, or breaking API failures.
3. Update call sites and type annotations to match the upgraded library's documented API.
4. Keep changes strictly limited to compatibility fixes and tests covering the migrated call sites.
5. Do **not** pin/downgrade the upgraded dependency, suppress errors with `# type: ignore` / `# noqa` unless unavoidable, or weaken existing assertions.
6. Re-run the full deterministic check and test suite and verify zero regressions.
