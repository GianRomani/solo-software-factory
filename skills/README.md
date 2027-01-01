# Factory Agent Skills Library

9 harness-agnostic skills following the minimal `SKILL.md` standard (`name` and `description` YAML frontmatter only). Works with Claude Code, Antigravity, Codex, or any assistant reading `~/.agents/skills`, `~/.claude/skills`, or `~/.gemini/config/skills`.

## Catalog

| Skill | Stage | Purpose |
| --- | --- | --- |
| [`design-gates/`](design-gates/SKILL.md) | Repo bootstrap | Design 3–5 project-specific gates (deterministic `make check` scripts, `.agents/risk-rules.json`, `.agents/critic-rubric.md`) from repo invariants and developer requirements. |
| [`to-spec/`](to-spec/SKILL.md) | Upstream intent | Freeze decisions into a concise 10-line spec before touching >3 files. |
| [`to-tickets/`](to-tickets/SKILL.md) | Planning | Slice a spec or ADR into vertical, single-session issues with runnable acceptance checks. |
| [`tdd/`](tdd/SKILL.md) | Implementation | Strict red-green-refactor inner loop at public seams. |
| [`cross-model-critic/`](cross-model-critic/SKILL.md) | Pre-review gate | Deterministic `LOW`/`MEDIUM`/`HIGH` PR risk tiering + read-only cross-model adversarial review. |
| [`quiz-me-before-merge/`](quiz-me-before-merge/SKILL.md) | Human ownership | Pre-merge briefing and comprehension quiz for `HIGH`-risk or architectural diffs. |
| [`catch-up/`](catch-up/SKILL.md) | Context recovery | Progressive 3-level repo brief (30s status → 3m architecture & ADRs → deep dive). |
| [`retro/`](retro/SKILL.md) | Continuous hardening | Turn observed agent mistakes into deterministic gates or 1-line `AGENTS.md` guardrails. |
| [`writing-for-agents/`](writing-for-agents/SKILL.md) | Harness hygiene | Author and prune concise `<100`-line `AGENTS.md` contracts and `SKILL.md` files. |

## Syncing Skills
Run `./install.sh` (or `bin/sync-skills.sh --target ~/.claude/skills --target ~/.gemini/config/skills`).
