# Fleet Chore: Architecture & Spec Drift Audit

Audit whether the codebase has drifted from its documented vision, ADRs, `AGENTS.md` invariants, or module boundaries.

## Scope & Rules
1. Read `AGENTS.md`, `README.md`, `docs/ARCHITECTURE.md` (if present), and all files under `docs/adr/`.
2. Inspect actual directory structure, entrypoints, dependencies (`pyproject.toml` / `package.json`), and public interfaces directly from source files.
3. Identify concrete drift only (cite exact `file:line`):
   - Broken or unenforced invariants from `AGENTS.md`
   - Implemented features or dependencies missing from `docs/ARCHITECTURE.md` / `docs/adr/`
   - Dead/superseded ADRs or stale architectural boundaries
   - Overgrown `AGENTS.md` (>100 lines) needing pruning
4. Update `docs/ARCHITECTURE.md` or add a concise drift summary note under `docs/adr/` ONLY where factual drift is verified; do **not** refactor production code during an audit chore.
5. Run the repository's deterministic check and test commands before finishing.
