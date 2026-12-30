---
name: compare-architectures
description: "Compare two architectural approaches, designs, frameworks, libraries, or implementation strategies side by side and produce a decision table with scored dimensions, trade-offs, and a recommendation. Use when weighing two options against each other, deciding which approach to pick, choosing between X and Y, or asked which is better for this project."
---

# Compare Architectures

Compare two architectural approaches and generate a decision table with trade-offs.

## Usage

```
/compare-architectures <approach-a> <approach-b> [--context <file>]
```

## Arguments

- `approach-a` — First approach (file path to doc, knowledge doc, or brief description)
- `approach-b` — Second approach (file path to doc, knowledge doc, or brief description)
- `--context` — Optional context file with requirements or constraints

## Steps

1. **Load both approaches** — Read the referenced documents or descriptions
2. **Identify comparison dimensions**:
   - Complexity (implementation effort, learning curve)
   - Flexibility (extensibility, adaptability to change)
   - Alignment (with existing architectural decisions, team conventions)
   - Maturity (production-proven vs. experimental)
   - Adoption cost (migration effort, breaking changes)
   - Operational overhead (deployment, monitoring, debugging)
3. **Score each dimension** — Rate as Strong/Adequate/Weak with brief justification
4. **Identify trade-offs** — What you gain and lose with each approach
5. **Generate recommendation** — Which approach fits better given the context, or when to use each

## Output

A markdown decision table:

```markdown
# Comparison: [Approach A] vs. [Approach B]

## Context
What decision this comparison informs.

## Decision Table
| Dimension | Approach A | Approach B | Winner |
|-----------|-----------|-----------|--------|
| Complexity | ... | ... | A/B/Tie |

## Trade-offs
- Approach A gains X but loses Y
- Approach B gains Y but loses X

## Recommendation
Which approach and why, or when to use each.
```

## Example

```
/compare-architectures docs/decisions.md other-project/docs/adrs/ --context docs/GOALS.md
```
