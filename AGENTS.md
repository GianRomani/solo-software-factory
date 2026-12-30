# AGENTS.md — solo-software-factory

Operational contract for coding agents working on this repository. Keep under 100 lines.

## Stack & Commands
- **Stack:** Stdlib-only Python 3.9+, Bash, YAML templates, harness-agnostic `SKILL.md` modules
- **Fast check (lint + syntax):** `make check`
- **Tests:** `make test`
- **PR risk & critic:** `bin/critic-review.py --base main --classify-only`

## Architecture & Decisions
- System map & trust boundaries: `docs/ARCHITECTURE.md`
- Durable architectural decisions: committed `docs/adr/` (update or add an ADR whenever a core boundary or invariant changes).
- Temporary specs & local scratch notes: gitignored `.notes/` (never link `.notes/` paths in GitHub PRs or issues).

## Invariants (Do Not Break)
1. **Zero third-party runtime dependencies** in `bin/*.py` (Python stdlib only — `Build to Delete`).
2. **Zero personal leaks:** Never commit machine-specific home paths, private repo names, Linear/org UUIDs, or tokens.
3. **40-char SHA pinning:** Every `uses:` in `.github/workflows/*.yml` and `templates/project-starter/ci.*.yml` must be pinned to a 40-character commit SHA.
4. **Harness-agnostic skills:** Every `skills/*/SKILL.md` frontmatter must contain only `name` and `description`, with no dead tool or slash-command references.
5. **Never weaken tests or assertions** to make CI green; run `make check && make test` before reporting completion.
6. Never commit `.notes/` (local-only developer notebook).
