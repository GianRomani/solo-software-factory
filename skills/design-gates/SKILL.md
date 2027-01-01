---
name: design-gates
description: >-
  Bootstrap high-signal, project-specific quality and security gates for a repository
  from its codebase, architecture docs, and developer requirements. Routes each gate
  to deterministic checks (make check/test), repo-local risk rules (.agents/risk-rules.json),
  or semantic critic rubrics (.agents/critic-rubric.md) with human approval before writing.
---

# Design Gates (Project Gate Bootstrap)

Turn a repository's real invariants and the developer's domain requirements into a small, durable set of project-specific gates — without bloating CI or inventing speculative rules.

## Inputs
1. **Repository context:** Read `README.md`, `AGENTS.md`, `docs/ARCHITECTURE.md`, `docs/adr/`, `Makefile`, existing tests/linters, and folder layout.
2. **Developer requirements (optional):** Any project-specific failure modes or invariants the developer names (e.g., *"no unexplained domain jargon"*, *"one concept per note"*, *"all SQL queries parameterized"*, *"billing changes require high-risk review"*).

## Routing Hierarchy (Cheapest Reliable Layer First)
Route every proposed gate to the lowest-cost layer that can enforce it reliably:

1. **Deterministic gate (preferred):** Fast stdlib script, linter rule, or integrity test wired into `make check` / `make test`.
   - Use for structural, syntactic, link, threshold, import, or schema invariants.
   - **Requirement:** Every new deterministic gate MUST ship with at least one **pass fixture** and one **fail fixture** proving it catches the exact failure mode without false positives.
2. **Risk-tier gate (`.agents/risk-rules.json`):** Repo-specific `high_risk_patterns` regexes that promote crown-jewel paths (e.g., billing, scoring, core content templates) to `HIGH` risk in `critic-review.py`.
   - Schema:
     ```json
     {
       "high_risk_patterns": [
         {"pattern": "(^|/)billing/", "reason": "billing/payments module"}
       ]
     }
     ```
3. **Semantic gate (`.agents/critic-rubric.md`):** Short, diff-verifiable bullet checklist (well under 4,000 chars) appended to `critic-review.py` for invariants that a script cannot check cleanly (e.g., unexplained domain terms, monolithic multi-concept prose, missing error-boundary rationale).
   - Every bullet must be **observable from a git diff** and specify whether violations are a `BLOCK` or a `Warning`.

## Guardrails
- **Cap at 3–5 high-signal gates per bootstrap pass.** Never generate a laundry list of speculative rules that cause alert fatigue.
- **No duplicate checks.** Do not recreate rules already enforced by `ruff`, `mypy`, `biome`, `tsc`, `semgrep`, `trivy`, or `gitleaks`.
- **Respect the `.agents/` trust boundary.** `.agents/` is a protected governance directory read from the trusted base branch by `critic-review.py` and blocked in unattended `worktree-loop.py` runs.
- **Human approval required before writing.** Present the proposed gate table first, wait for confirmation (or pruning), and only then write files and run `make check && make test`.

## Output Format (Proposal Phase)
Present a concise table before editing any files:

| # | Invariant / Failure Mode | Layer | Artifact | Verification Fixture |
| --- | --- | --- | --- | --- |
| 1 | ... | Deterministic / Risk / Semantic | `tests/...` or `.agents/...` | pass + fail case |

After confirmation, implement the approved gates, run `make check && make test` plus `critic-review.py --base main --classify-only`, and report the exact results.
