---
name: quiz-me-before-merge
description: >-
  Before merging a high-risk or architectural change, explain the diff back to
  the user (context, intuition, what changed) and quiz them on the load-bearing
  decisions before they merge.
---

# Quiz Me Before I Merge

Ensure the **human owner** actually understands a `HIGH`-risk or architecture-changing diff before merging it to `main`. It complements, not duplicates:
- Deterministic CI (`make check && make test`) confirms the code passes automated checks.
- `cross-model-critic` audits the diff for bugs, security regressions, and spec drift.
- This skill tests whether *you* can explain the load-bearing behavior before owning it on `main`.

## Steps

### 1. Load the diff
Ask which scope to review if unclear (working tree, current branch, or `main...HEAD`). Read the actual diff plus enough surrounding code to understand each change in context.

### 2. Brief the change
Walk the user through it in story order (not file order):
- **Context** — what problem this change solves and why now.
- **Intuition** — the key idea behind the approach; why this vs. alternatives.
- **What changed** — concrete edits grouped by intent, calling out load-bearing lines.
- **Ripples** — affected callers, config, trust boundaries, or residual risks.

### 3. Build the quiz
Generate 3–6 questions weighted toward where a misunderstanding would be expensive:
- "What breaks if this line is removed / this flag flips?"
- "Why this approach instead of <the obvious alternative>?"
- "Which existing callers or gates are affected, and how?"
- "What edge case does this change intentionally NOT handle?"
- "Where would a bug in this diff most likely hide?"

Prefer checkable questions grounded in the diff. Avoid trivia and pure recall.

### 4. Administer it
Ask questions **one at a time**, waiting for the user's answer before revealing anything.

### 5. Grade and gate
For each answer: mark correct / partial / incorrect, give the grounded answer with a `file:line` reference, and explain any gap. End with a verdict:
- **Pass** — all load-bearing questions answered correctly -> clear to merge.
- **Not yet** — list exactly what to re-read (with `file:line` pointers) and offer a re-quiz.

## Constraints
- Do NOT merge, push, or commit — the gate is advisory; the user acts.
- Grade against the actual code, not your own brief — if the code contradicts Step 2, report a finding.
- Keep it proportional: a small focused diff gets 2–3 questions, not 6.
