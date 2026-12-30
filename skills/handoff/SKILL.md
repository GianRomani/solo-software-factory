---
name: handoff
description: >-
  Compact an active or long conversation into a concise, artifact-linked handoff
  document in $TMPDIR so a fresh agent session can resume work cleanly without
  context bloat.
---

# Handoff

Produce a compact resume packet when switching sessions, compacting context, or handing a branch from Builder to Reviewer/Critic.

## Rules

1. **Reference, don't duplicate:** Point to existing file paths, ADRs, Linear IDs, branches, and commits instead of copying their contents.
2. **Ground status in commands:** Distinguish clearly between checks actually run and checks not yet run. Never claim something passed without citing the command.
3. **Keep it under ~45 lines:** A handoff that reads like a transcript defeats the purpose.

## Output Location
Write to `${TMPDIR:-/tmp}/handoff-<repo>-<YYYYMMDD-HHMM>.md` (or `.notes/reviews/` only if the user explicitly wants it kept in the repo notebook), and print the exact path + a 3-line summary.

## Template

```markdown
# Handoff: <repo> — <task / Linear ID>
- **Branch / Worktree:** `<branch>` (`<path>`)
- **Spec / ADR:** `<path or Linear URL>`

## Completed
- <concrete change + file path>

## Verified vs. Unverified
- Verified: `<command>` -> <result>
- Not yet run: `<command>`

## Open Decisions / Blockers
- <item or "None">

## Exact Next Step
1. Load skill(s): `<e.g., tdd, cross-model-critic>`
2. Run/do: <first concrete action for the next session>
```
