---
name: to-tickets
description: >-
  Break a spec, ADR, or agreed plan into ordered, single-session vertical
  tracer-bullet tickets in GitHub Issues (or any issue tracker) with explicit
  dependencies and executable acceptance checks.
---

# To-Tickets (Vertical Tracer-Bullet Slicing)

Convert a frozen spec or ADR into small, independently verifiable issues that a fresh agent session can execute end-to-end.

## Slicing Principles

1. **Vertical tracer bullets, not horizontal layers:** Each ticket cuts a thin complete path (e.g., schema -> core logic -> CLI/API surface -> test) verifiable on its own. Avoid "build all models" followed by "build all endpoints".
2. **Single context-window sizing:** Every ticket should be completable and reviewable in one focused session (~1–5 files, clear seam). Split anything larger.
3. **Explicit blocking edges:** State which issue IDs block which (`Blocked by: #12`) so work can be parallelized safely across `git worktree`s.
4. **Executable acceptance checks:** Every ticket ends with 1–3 concrete runnable commands (not prose like "works properly").

## Ticket Template

```markdown
## Goal
<1 sentence observable outcome>

## Scope & Seams
- Touch: <expected files/modules>
- Out of scope: <explicit fence>

## Dependencies
- Blocked by: <none | issue IDs>

## Acceptance Checks
- [ ] `<focused test command>`
- [ ] `make check && make test`
```

## Tracker Rules
- Check existing issues (including closed) before creating duplicates.
- Link committed `docs/adr/NNNN-<slug>.md` paths when applicable; never link local gitignored `.notes/` paths in GitHub Issues or PRs.
- Preview the proposed slice list (title, dependency edges, and verification seam) and get confirmation before bulk-creating issues.
