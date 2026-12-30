# Fleet Chore: Documentation & AGENTS.md Sync

Reconcile repository documentation (`README.md`, `CLAUDE.md`, `AGENTS.md`) against the current codebase interfaces.

## Scope & Rules
1. Inspect actual entrypoints (CLI commands/flags, `Makefile` targets, `pyproject.toml`/`package.json` scripts, and public config keys) directly from source files.
2. Fix stale commands, renamed flags, outdated file paths, or missing new commands in `README.md`, `CLAUDE.md`, and `AGENTS.md`.
3. Keep `AGENTS.md` strictly **under 100 lines** (pointer-driven, zero boilerplate prose).
4. Do **not** modify production code, tests, CI workflows, or gitignored `.notes/` files during a doc-sync chore.
5. Run the repository's deterministic check and test commands to verify docs and formatting stay clean.
