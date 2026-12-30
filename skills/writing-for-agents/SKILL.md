---
name: writing-for-agents
description: >-
  Author or tighten agent-consumed markdown files (AGENTS.md, CLAUDE.md, SKILL.md,
  specs, and prompts) to maximize instruction reliability while minimizing token
  and cognitive load.
---

# Writing for Agents

Optimize documentation written for coding agents so instructions trigger reliably without bloating every session's context window.

## Core Principles

1. **Balance Context Load vs. Cognitive Load:**
   - *Context load* is paid on every turn for always-loaded files (`AGENTS.md`, `CLAUDE.md`). Keep `AGENTS.md` strictly **under 100 lines** (ideally <60).
   - *Cognitive load* is paid by the human maintaining the docs. Avoid scattering duplicate rules across five files.
2. **Pass the No-Op Test:** Delete any instruction the model already follows by default (e.g., "write clean code", "follow best practices", "handle errors gracefully"). Keep only repo-specific commands, non-obvious invariants, and failure-driven guardrails.
3. **Use Context Pointers, Not Inlined Manuals:** Replace long reference sections with conditional pointers:
   - Good: `Before editing SQL migrations, read docs/migrations.md.`
   - Bad: Pasting 200 lines of migration docs into `AGENTS.md`.
4. **Front-Load Trigger Words:** Put the action and trigger condition in the first line of `SKILL.md` descriptions and section bullets.
5. **Grow Reactively:** Add a rule to `AGENTS.md` only after observing a real, repeatable agent mistake. Periodically prune rules that are now enforced deterministically by linters or CI.

## Editing Checklist
- [ ] `SKILL.md` frontmatter contains only `name` and `description` (harness-agnostic).
- [ ] Commands are copy-pasteable with concise output flags.
- [ ] Structural formatting (headings, numbered invariants, tables) replaces dense prose paragraphs.
- [ ] No stale paths, duplicated rules, or machine-specific secrets/paths in committed files.
