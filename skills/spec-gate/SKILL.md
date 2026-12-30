---
name: spec-gate
description: "Run the spec gate before implementation. Use when the user asks to challenge a feature request, freeze scope, or produce executable acceptance checks. Excludes implementation and review."
---

# Spec gate

Turn a feature request into an agreed contract before implementation starts.

## Load the contract

Read `../shared/acceptance-checks.md` before doing any work. Resolve that path from this
skill directory. Store the absolute parent path as `<shared-dir>`. Stop if the contract or
validator is unavailable. An installed copy requires `spec-gate` and its sibling `shared` directory
under the same skills parent.

The gate fails when it produces prose criteria, zero checks, or an invalid checks file.

## 1. Investigate

Read the project instructions and any existing design document first. Then locate the code,
tests, configuration, and public interfaces the request would touch. Trace the affected flow and
callers before selecting the fixing layer. Minimality shortens the solution, never the
investigation.

Ground code claims with `file:line` citations. A nearby count or summary is insufficient.
Open the object whose state supports the claim.

Restate what will be built. Mark every inference as `[inferred]`. A shorter version of the
request does not count as a restatement.

Give one feasibility verdict:

- `as-described`: the code supports the request as stated.
- `with-changes`: the request works after a named change outside its stated assumptions.
- `not-as-described`: code evidence contradicts a stated assumption.

For a bug, first identify the fixing layer. Choose among a shared function, one caller, a system
boundary, a schema or database constraint, configuration, or a fixture. Do not freeze a local
symptom patch while sibling callers retain the defect.

Stop at the first adequate solution source:

1. no new implementation;
2. an existing repository mechanism;
3. the language or standard library;
4. a native platform, browser, framework, or database feature;
5. an already-installed dependency;
6. the minimum custom implementation.

The ladder is not an output section. Record rejected earlier sources only when choosing a new
dependency, public interface, configuration surface, or custom abstraction.

## 2. Build the decision ledger

Classify every implementation decision:

| Class | Meaning | Resolution |
|---|---|---|
| `from-code` | The codebase answers it | Cite `file:line` |
| `needs-human` | Intent or ownership decides it | Ask the human and block |
| `agent-choice` | Either answer preserves intent | Record the rationale |

Check ordinary, structured, excluded, boundary, and malformed input classes where they
change observable behaviour. If the request is silent, label the choice `needs-human`.
Skip classes with identical outcomes.

Ask direct questions for every `needs-human` item. Offer grounded options when the code
supports them. Never invent options to fill a quota.

When an `agent-choice` accepts a known limit, record its measurable ceiling and a concrete
`revisit when` trigger. Do not add this bookkeeping to ordinary choices.

Zero blocking questions is an observable exit condition. Confidence is not an exit
condition.

## 3. Draft the specification

Draft `.spec/<change-name>.md` with all six sections:

1. Restatement
2. Feasibility challenge
3. Decision ledger
4. Anti-goals
5. Scope fence
6. Acceptance checks

A section may say `none` only with a concrete reason.

The scope fence names:

- existing paths that implementation may edit
- new files that implementation may create
- dependencies it may add
- public interfaces it may change
- decisions reserved for the human

The specification, checks, and approval record stay outside the implementation scope.
Crossing any boundary stops implementation and asks the human.

The fence also carries four mechanical replan triggers:

- the same check fails twice without new evidence
- a requested change reaches outside the fence
- implementation would resolve a `needs-human` decision
- work continues without any acceptance check moving toward green

A trigger stops the work. Replanning starts from the whole agreed specification.

## 4. Draft executable checks

Draft `.spec/<change-name>.checks.json` from the shared contract. The JSON file is the sole
executable source.

The Markdown acceptance section contains only this pointer:

```text
Executable checks: `.spec/<change-name>.checks.json`
Contract: `acceptance-checks` schema version 1
```

Cover each observable goal and anti-goal with the smallest existing runnable test surface that
would fail when the behaviour breaks. Each check protects a distinct behaviour or failure mode,
not an implementation branch or fixture variation. Keep edge cases inside tests; never enumerate
methods or inline test logic in `argv`. Do not add a framework, fixture system, mock layer, or test
file only to populate the contract.

Tests may name paths inside the fence. Scope enforcement remains separate.

## 5. Run the critic

Use a fresh subagent with `references/critic.md`. Give it the original request, code
evidence, decision ledger, scope fence, and both draft files.

Run one fresh critic and apply one bounded revision. Blockers needing human intent stay
open. Warnings never expand the request. If fresh context is unavailable, keep the gate
open.

## 6. Validate and approve

Write the two draft files only after showing their paths and getting permission. Compute
`spec_sha256` from the final Markdown bytes.

Run:

```text
python3 <shared-dir>/acceptance_checks.py validate .spec/<change-name>.checks.json
```

Show the command and complete output. Validation failure keeps the gate open.

Ask the human to review the on-disk files. Create the approval record only after explicit
approval of those bytes:

```text
python3 <shared-dir>/acceptance_checks.py approve .spec/<change-name>.checks.json
python3 <shared-dir>/acceptance_checks.py verify .spec/<change-name>.checks.json
```

Show both commands and their complete output. Implementation may start only after `verify`
exits zero.

Never replace or delete an existing approval record. A changed contract needs the human to
reset and approve the complete three-file bundle.

## Output

End with:

- the feasibility verdict
- resolved and remaining `needs-human` decisions
- the three artifact paths
- validator and verification output
- critic status
- what remains unverified
