---
name: blindspot-pass
description: Before implementing in unfamiliar code, surface the unknown unknowns — hidden constraints, traps, and history — then output a hardened, constraint-laden prompt to drive the actual implementation. Use when starting work in a part of the codebase you don't know well, ahead of writing code.
---

# Blindspot Pass

Run **before** touching an unfamiliar part of the codebase. This does NOT implement anything.
Its two outputs are: (1) an explanation of the blind spots you didn't know you had, and (2) a
**hardened prompt** — a constraint-laden brief you (or the next agent) can use to do the work safely.

Adapted from the "Know your unknowns" blindspot-pass pattern. It is the *pre-implementation*
complement to `code-review` (which reviews a diff that already exists) and to review lens #11
in the project instructions ("read to break it") — applied to code you're about to change, not code you wrote.

## When to use

- You're adding to a module you've never touched (auth, billing, migrations, a vendored dep).
- The task looks like "a one-liner" but sits in load-bearing or security-adjacent code.
- You want to convert "I think I understand this" into an explicit, checkable brief before coding.

## Steps

### 1. Establish the goal
State, in one or two sentences, what the user is trying to build and where. If the target module,
files, or feature is ambiguous, ask before scanning — a blindspot pass on the wrong area is wasted.

### 2. Map the territory
Read the actual code, not assumptions:
- The target module and its entry points; trace how control/data flows in and out.
- Its callers and dependents (grep for imports/usages) — what breaks if behavior changes.
- Config, env vars, and feature flags that alter its behavior in prod vs. dev.

### 3. Read the history
The most expensive blind spots live in the past, not the present:
- `git log`/`git blame` on the target files — recent churn, reverts, "fix" commits.
- Linked ADRs/decisions (`docs/specs/decisions.md`) and any spec that governs this area
  (design-doc-first: the spec wins over the code if they disagree — flag the conflict).
- Reverted or abandoned PRs touching this code — a revert is a recorded landmine.

### 4. Enumerate the blind spots
For each unknown unknown found, produce one entry with:
- **What** — the hidden constraint, trap, or coupling (e.g. "SAML handler bypasses `authPipeline`").
- **Why it bites** — the concrete failure if you ignored it.
- **Evidence** — the file/line/commit/ADR that proves it (so the user can verify, not just trust).

Consciously cover these classes (fail-fast vs degrade per lens #12): concurrency & shared/hardcoded
state, config/flag drift between environments, missing-or-optional dependencies, idempotency &
retries, security/log-hygiene (what a log line reveals), and lifecycle/cleanup paths.

### 5. Emit the hardened prompt
Distill the findings into a **numbered, constraint-first prompt** the implementer can act on —
each constraint phrased as an instruction, not a warning:
- What to route through / base on, and what to explicitly NOT touch.
- What to read or walk through *before* writing code, and where to stop for review.
- Which flag/config/env state to build against, and what changes if it flips.
- A recommended work order, ending with "stop and show the plan before writing code."

### 6. Confirm scope
List what you did NOT examine (modules skipped, integrations you couldn't run, guesses you made).
Silence is not coverage — name the gaps so the user knows where confidence is lowest.

## Constraints
- Do NOT implement or edit code — the output is understanding + a prompt.
- Every blind spot must cite evidence; if you're inferring, say so and mark it a question to verify.
- Prefer allowlist-style constraints ("only mount inside X") over vague cautions ("be careful with X").
- Keep the hardened prompt copy-pasteable and self-contained — it should stand on its own.
