# Fleet Chore: Documentation Sync

Reconcile repository documentation (`README.md`, `docs/`) against the current codebase interfaces.

## Scope & Rules
1. Inspect actual entrypoints (CLI commands/flags, `Makefile` targets, `pyproject.toml`/`package.json` scripts, and public config keys) directly from source files.
2. Fix stale commands, renamed flags, outdated file paths, or missing new commands in `README.md` and `docs/`.
3. Do **not** edit protected governance files (`AGENTS.md`, `CLAUDE.md`) unless `--allow-protected-paths` was explicitly enabled — instead report any stale lines found there in your summary.
4. Do **not** modify production code, tests, CI workflows, or gitignored `.notes/` files during a doc-sync chore.
5. Run the repository's deterministic check and test commands to verify docs and formatting stay clean.
