---
name: to-tickets
description: >-
  Break a spec, ADR, or agreed plan into ordered, context-window-sized vertical
  tracer-bullet tickets in Linear or GitHub Issues with explicit dependencies and
  executable acceptance checks.
---

# To-Tickets (Vertical Tracer-Bullet Slicing)

Convert a frozen spec into small, independently verifiable tickets that a fresh agent session can execute end-to-end.

## Slicing Principles

1. **Vertical tracer bullets, not horizontal layers:** Each ticket cuts a thin complete path (e.g., data/schema -> core logic -> CLI/UI surface -> test) that can be verified on its own. Avoid "build all DB models" followed by "build all endpoints".
2. **Single context-window sizing:** Every ticket should be completable and reviewable in one focused session (~1–5 files, clear seam). Split anything larger.
3. **Explicit blocking edges:** State which ticket IDs block which (`Blocked by: #12`) so work can be parallelized safely across `git worktree`s.
4. **Executable acceptance checks:** Every ticket ends with 1–3 concrete runnable commands (not prose like "works properly").

## Ticket Template

```markdown
## Goal
<1 sentence observable outcome>

## Scope & Seams
- Touch: <expected files/modules>
- Out of scope: <explicit fence>

## Dependencies
- Blocked by: <none | ticket IDs>

## Acceptance Checks
- [ ] `<focused test command>`
- [ ] `make check && make test`
```

## Tracker Rules
- **Linear / GitHub Issues:** Check existing issues (including archived/closed) before creating duplicates. Assign to the repository owner by default, attach the target project/milestone, and link the source ADR/NLSpec path.
- **Preview first:** Show the proposed slice list (title, dependency edges, and verification seam) and get quick confirmation before bulk-creating tickets.
