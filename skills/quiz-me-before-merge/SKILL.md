---
name: quiz-me-before-merge
description: Before merging a change, explain the diff back to you (context, intuition, what changed) and then quiz you on it — you must answer correctly before you merge. Tests YOUR understanding of the change, not just that the code works. Use pre-push / pre-merge, alongside /verify.
---

# Quiz Me Before I Merge

Make sure the *author* understands the change before it merges. This produces a short briefing on
the diff, then a **quiz the user must pass** — surfacing the parts they'd wave through without
really understanding.

Adapted from the "Know your unknowns" quiz-me-before-merge pattern. It complements, not duplicates:
- `/verify` confirms the code *behaves* correctly (runs it).
- `hunk-review` / `code-review` inspect the code *quality*.
- This skill tests whether *you* can explain what happened before you own it on `main`.

## Steps

### 1. Load the diff
Ask the user which scope if unclear (uncommitted working tree, whole branch, or `origin/main...HEAD`
— mirror the pre-push review convention in the global instructions). Then read the actual diff plus
enough surrounding code to understand each change in context.

### 2. Brief the change
Walk the user through it in story order (not file order):
- **Context** — what problem this change solves and why now.
- **Intuition** — the key idea behind the approach; why it was done this way vs. alternatives.
- **What was done** — the concrete changes, grouped by intent, with the load-bearing lines called out.
- **Ripples** — what else this touches: callers, config, migrations, behavior changes, risk areas.

### 3. Build the quiz
Generate 4–7 questions targeting understanding, weighted toward where a misunderstanding would be
expensive. Good question types:
- "What breaks if this line is removed / this flag flips?"
- "Why this approach instead of <the obvious alternative>?"
- "Which existing callers are affected, and how?"
- "What's the one edge case this change does NOT handle?"
- "Where would a bug in this diff most likely hide?"

Prefer questions with a checkable answer grounded in the diff. Avoid trivia and pure recall.

### 4. Administer it
Ask the questions **one at a time**, waiting for the user's answer before revealing anything.
Do not lead with the answer.

### 5. Grade and gate
For each answer: mark correct / partial / incorrect, give the grounded correct answer with a
file:line reference, and explain any gap. Then a verdict:
- **Pass** — all load-bearing questions answered correctly → clear to merge.
- **Not yet** — list exactly what to re-read (with pointers) before trying again. Offer a re-quiz.

## Constraints
- Do NOT merge, push, or commit — the gate is advisory; the user acts.
- Grade against the diff and code, not against your own brief — if the code contradicts your step-2
  explanation, that's a finding, not a wrong answer.
- One question at a time; never reveal answers before the user responds.
- Keep it proportional — a two-line fix gets two questions, not seven.
