---
name: catch-up
description: >-
  Give a progressive 3-level project catch-up brief (30s status & features -> 3m
  architecture & ADRs -> interactive subsystem deep dive) so the user can regain
  full awareness of a repository after time away without reading every commit.
---

# Catch-Up (Progressive 3-Level Brief)

Rebuild accurate mental models of a repository at the exact depth the user needs. Ground every claim in actual repo files and git history (`file:line` for Level 3).

## Inputs to Inspect First (Read-Only)
1. `AGENTS.md`, `README.md`, `CLAUDE.md` (if present)
2. `docs/ARCHITECTURE.md` and `docs/adr/` filenames/titles (if present)
3. Recent commits: `git log -n 15 --oneline` (or `--since="<window>"` if user specifies a timeframe)
4. Active Linear/issue state (if tracker is configured)

## Output Structure

Deliver **Level 1** and **Level 2** concisely by default, then offer a numbered **Level 3** menu:

### Level 1 — 30-Second Status & Features
- **What it does today:** 2–3 sentences describing live user-facing capabilities.
- **Recent changes:** 3–5 bullets grouping what landed recently (skip noise/formatting commits).
- **Commands & health:** Core run/check/test commands and any known open issues or queued work.

### Level 2 — 3-Minute Architecture & Decisions
- **System map:** Compact component list or 5–8 node Mermaid diagram (`graph LR`) showing how inputs flow to storage/outputs.
- **Key decisions & invariants:** Tight table of active ADRs / `AGENTS.md` invariants (*Decision -> Why it exists*).
- **Watchouts:** Any fragile boundaries, tech debt, or drift spotted.

### Level 3 — Interactive Deep-Dive Menu (On Demand)
List 3–5 concrete subsystems (e.g., *"1. Scoring & feedback loop"*, *"2. Collectors & auto-discovery"*, *"3. Holdout CI & security gates"*) and ask which one the user wants walked through with `file:line` citations (handing off to `explain-simply` in `CODEBASE` mode when selected).
