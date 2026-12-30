---
name: tdd
description: >-
  Drive feature implementation and bug fixes with strict red-green-refactor TDD at
  public seams. Use during coding/builder loops after planning tests with design-tests
  or agreeing on a spec.
---

# TDD (Red-Green-Refactor)

Implement behavior incrementally by proving each requirement fails before writing production code. Pairs with `design-tests` (which plans the test matrix upfront).

## Rules

1. **Test public seams, not private internals:** Assert observable behavior through public functions, CLI entrypoints, HTTP handlers, or state transitions. Avoid mocking internals unless crossing an external I/O boundary.
2. **One behavior per cycle:** Write one minimal failing test at a time; never dump a batch of speculative tests upfront.
3. **Never weaken assertions:** If a test fails unexpectedly, fix the implementation or escalate a spec conflict—never loosen assertions or skip tests to turn CI green.
4. **Concise test output:** Prefer compact flags (`pytest -q --tb=short --no-header`, `vitest run --reporter=dot`) to keep tool output lean.

## Loop

For each planned behavior or edge case:
1. **RED:** Write the smallest failing test for the target seam. Run the focused test command and confirm it fails for the expected reason (not a syntax/import error).
2. **GREEN:** Write the minimum production code needed to make that test pass. Re-run the focused test and confirm green.
3. **REFACTOR:** Clean up duplication, naming, or types while keeping all tests green. Do not add new behavior during refactor.
4. **GATE:** After the final slice, run the full repository check and test commands (`make check && make test`) and report exact commands and outcomes.

## Anti-Patterns to Reject
- Tautological tests that mirror implementation lines or mock the unit under test.
- Writing implementation first and backfilling tests afterward.
- Expanding scope mid-cycle without updating the spec or asking the user.
