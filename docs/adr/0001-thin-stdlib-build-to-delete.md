# 0001 — Thin Stdlib Scripts Over Custom Orchestration (Build to Delete)

- **Status:** Accepted
- **Date:** 2026-12-30

## Context
AI coding agents and CLI harnesses evolve rapidly. Heavy orchestration frameworks, custom state machines, and vendored multi-provider SDKs accumulate maintenance debt faster than the model limitations they work around.

## Decision
1. Implement all core factory CLIs (`setup-project.py`, `critic-review.py`, `worktree-loop.py`) using **Python 3.9+ stdlib only** (zero third-party runtime packages) alongside minimal POSIX/Bash wrappers (`install.sh`, `sync-skills.sh`, `agentshield-check.sh`).
2. Rely on standard primitives (`git worktree`, `Makefile`, GitHub Actions, local CLI coding agents) instead of building a bespoke orchestration server or custom HTTP REST clients per LLM vendor.
3. Keep the bundled skills library strictly limited to the **9 skills directly used in the factory loop** (Negative Space Architecture — exclude general-purpose or team/enterprise workflows; see ADR-0004 for `design-gates`).

## Consequences
- **Positive:** Zero `pip`/`npm` install step for the factory itself; any script can be read end-to-end by one developer in minutes and deleted when native harness features supersede it.
- **Trade-offs / Risks:** No built-in multi-repo daemon, web UI, or direct REST API fallback without a local coding CLI.
- **How to reverse / delete:** Delete individual scripts under `bin/` or run `./install.sh --uninstall`.
