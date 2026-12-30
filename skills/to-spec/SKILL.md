---
name: to-spec
description: >-
  Synthesize agreed requirements into a concise 10-line specification (goal,
  non-goals, interface/data contract, invariants, executable DoD) before
  implementing changes touching more than 3 files.
---

# To-Spec (Lightweight 10-Line Spec)

Freeze decisions already made during discussion into a compact, agent-executable specification before writing code.

## When to Use
- Default upstream gate before any change touching >3 files, public interfaces, or persistent state.
- For durable architectural decisions that govern the repository long-term, record an ADR in committed `docs/adr/NNNN-<slug>.md` instead of (or in addition to) a feature spec.

## Protocol

1. **No unnecessary interviews:** Record decisions already agreed in the conversation. Only ask a clarifying question if an observable boundary or invariant is genuinely unresolved.
2. **Confirm seams first:** List the exact public boundaries (files, CLI flags, schemas, endpoints) and testing seams before writing the spec.
3. **Write the spec concisely** using this structure:
   - **Header:** Date, issue/PR reference (if any), target repo/branch.
   - **1. Goal & Non-Goals:** 1–2 sentences on the observable outcome + explicit out-of-scope list.
   - **2. Interface / Data Contract:** Language-neutral inputs, outputs, types, or state transitions at the public boundary.
   - **3. Invariants (Must Not Break):** Security boundaries, compatibility rules, or performance/diff budgets. State security/isolation invariants as properties enforced at the **final sink** (e.g., before file write, `exec`, or `git push`), not just early gates, and list every **sibling caller** sharing the same primitive.
   - **4. Executable Definition of Done:** Exact runnable commands (`make check`, focused test command, `critic-review.py`) — never vague prose criteria. Include at least one **non-default topology** case for CLI/git/template changes (e.g., subdirectory `cwd`, diverged base branch, non-`main` branch, symlink target, mixed staged/unstaged state, or every supported stack).
4. **Save location:** Write temporary feature specs to local gitignored `.notes/decisions/YYYY-MM-DD-<slug>.md` (or paste into the GitHub Issue / tracker description). Never link gitignored `.notes/` paths inside public GitHub PRs or issues.
5. **Next step:** Use `to-tickets` if the work spans multiple sessions, or start `tdd` in an isolated branch / `git worktree` if it fits in one session.
