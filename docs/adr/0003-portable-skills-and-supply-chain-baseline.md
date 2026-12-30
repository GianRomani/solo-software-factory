# 0003 — Harness-Agnostic Skills & Supply-Chain Security Baseline

- **Status:** Accepted
- **Date:** 2026-12-30

## Context
Coding harnesses (Claude Code, Antigravity, Codex, etc.) use incompatible proprietary frontmatter fields and slash commands. Meanwhile, AI agents accelerate dependency installation and CI edits, increasing exposure to compromised GitHub Actions and freshly published typosquatted packages ("slopsquatting").

## Decision
1. **Harness-agnostic `SKILL.md` contract:** Every skill in `skills/*/SKILL.md` uses strictly `name` and `description` YAML frontmatter, avoids harness-specific tool names or slash commands, and is synced via symlinks (`install.sh` / `sync-skills.sh`) without overwriting foreign user symlinks.
2. **Committed ADRs vs. local `.notes/`:** Durable architectural decisions belong in committed `docs/adr/`; temporary specs and scratch notes belong in gitignored `.notes/` and must never be linked in GitHub PRs or issues.
3. **Supply-chain baseline across repo & templates:**
   - Every GitHub Action `uses:` is pinned to a 40-character commit SHA, enforced by automated tests in `tests/test_setup_project.py`. *(Syncing template SHAs and enforcing exact parity with `.github/workflows/ci.yml` is tracked in follow-up PR B.)*
   - Workflow top-level `permissions:` stay read-only (`contents: read`), scoping `security-events: write` strictly to SARIF upload jobs.
   - Dependabot enforces a 7-day update cooldown (`cooldown: default-days: 7`), paired with `[tool.uv] exclude-newer = "7 days"` for newly added Python packages.

## Consequences
- **Positive:** Skills work unchanged across multiple coding agents; CI and starter templates cannot silently drift on action SHAs or permissions.
- **Trade-offs / Risks:** Newly released packages (<7 days old) require an explicit override if needed immediately; 40-char SHA bumps rely on Dependabot PRs.
- **How to reverse / delete:** Edit `dependabot.yml` / `pyproject.toml` or unlink skills via `./install.sh --uninstall`.
