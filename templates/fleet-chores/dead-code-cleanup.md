# Fleet Chore: Dead Code & Stale Config Cleanup

Remove clearly unused code, unreachable branches, or obsolete flags/config keys without altering observable behavior.

## Scope & Rules
1. Read `AGENTS.md` and inspect static analysis output (`ruff`, `mypy`, `tsc`, or `biome`) plus codebase-wide symbol search before deleting anything.
2. Delete ONLY symbols, imports, helpers, or config entries verified to have zero live callers, CLI entrypoints, dynamic/template references, or test dependencies.
3. Never delete public APIs, CLI subcommands, or migration/compatibility hooks unless explicitly named in Additional Task Context.
4. Keep the change small and atomic (one logical cleanup slice; stay well below the diff-line ceiling).
5. Run the full deterministic check and test suite and confirm zero behavioral changes.
