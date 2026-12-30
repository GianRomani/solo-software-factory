# Fleet Chore: Regression Test Synthesis & Minimal Fix

Turn the supplied bug report or failing stack trace into a permanent regression test and the smallest safe fix.

## Scope & Rules
1. Read `AGENTS.md` and locate the public seam closest to the reported defect.
2. **Red first:** Add a minimal, deterministic regression test under `tests/` that reproduces the failure before changing production code. Confirm it fails for the reported reason.
3. **Green:** Apply the smallest fix at the right layer (never a local symptom patch if sibling callers share the defect).
4. **No test weakening:** Never delete, skip, or loosen existing assertions.
5. Keep the diff focused strictly on the bug fix and its regression test.
6. Run the full deterministic check and test suite before finishing.
