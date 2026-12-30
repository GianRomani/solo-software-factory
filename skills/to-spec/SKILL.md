---
name: to-spec
description: >-
  Synthesize an agreed brainstorming or /grill-me conversation into a concise
  10-line NLSpec (goal, non-goals, interface/data contract, invariants, executable
  DoD) saved to .notes/decisions/ or a Linear issue. Use before implementing changes
  touching more than 3 files.
---

# To-Spec (Lightweight 10-Line NLSpec)

Freeze decisions already made during discussion into a compact, agent-executable Natural Language Specification (borrowing `strongdm/attractor` NLSpec discipline without enterprise bloat).

## Escalation Rule
- Use **this skill** as the default before any change touching >3 files.
- Escalate to **`spec-gate`** instead when the change touches authentication, billing, destructive data migrations, or public external APIs that need a SHA-locked `.spec/*.checks.json` contract.

## Protocol

1. **No new interviews:** Record decisions already agreed in the conversation. Only ask a clarifying question if an observable boundary or invariant is genuinely unresolved.
2. **Confirm seams first:** List the exact public boundaries (files, CLI flags, schemas, endpoints) and testing seams before writing the spec.
3. **Write the spec concisely** using this structure:
   - **Header:** Date, Linear issue ID (if any), target repo/branch.
   - **1. Goal & Non-Goals:** 1–2 sentences on the observable outcome + explicit out-of-scope list.
   - **2. Interface / Data Contract:** Language-neutral inputs, outputs, types, or state transitions at the public boundary.
   - **3. Invariants (Must Not Break):** Security boundaries, compatibility rules, or performance/token budgets.
   - **4. Executable Definition of Done:** Exact runnable commands (`make check`, focused test command, `make critic`)—never vague prose criteria.
4. **Save location:** Write to `.notes/decisions/NNN-<slug>.md` (or update the target Linear issue description per workspace rules). Never duplicate the full spec in both places—link one from the other.
5. **Next step:** Offer `/to-tickets` if the spec spans multiple context windows, or proceed to `tdd` in an isolated `git worktree` if it fits in one session.
