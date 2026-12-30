---
name: design-tests
description: Plan tests before writing them — read docs and code, map responsibilities, define goal/anti-goal/edge cases, produce a structured test plan.
---

# Design Unit Tests

Produce a **test plan** for the specified module or feature. This does NOT write test code — it outputs a structured plan.

## Steps

### 1. Read Project Documentation
Read relevant docs (README, architecture docs, ADRs, inline module docstrings) to understand the **intended behavior** of the code under test.

### 2. Read the Source Code
Read the implementation (or the interface if code doesn't exist yet). Compare what the code actually does against what the docs say it should do.

> When docs and code disagree, note the discrepancy — it is itself a test-worthy finding.

### 3. Map the Unit's Responsibilities
For each function or method under test, identify:
- **Inputs**: parameters, configuration, environment variables
- **Outputs**: return values, raised exceptions, side effects
- **Dependencies**: other functions/classes it calls (these will be mocked)
- **Invariants**: things that must always be true before and after the call

### 4. Define Goal Tests (Happy Path)
List test cases that verify the unit **does what it should**:
- Valid inputs → expected outputs
- Each return type / output shape
- Boundary values (0, 1, max, empty)
- All meaningful input combinations (use parametrize where appropriate)

### 5. Define Anti-Goal Tests (Failure Path)
List test cases that verify the unit **does NOT do what it shouldn't**:
- Invalid inputs → specific, clear error (not silent failure)
- No mutation of input data
- No unexpected side effects
- No security issues (injection, path traversal, etc.)

### 6. Define Edge Case Tests
- Empty inputs, None values
- Extremely large inputs
- Concurrent or repeated calls (if applicable)
- Unicode, special characters, format variations

### 7. Produce the Test Plan
Output a structured plan with:
- **Module under test**: file path and function/class names
- **Doc discrepancies**: any docs-vs-code conflicts found
- **Test cases**: grouped by goal / anti-goal / edge case, each with:
  - Test name (`test_<what>_<condition>_<expected>`)
  - Input description
  - Expected outcome
  - Mocks or fixtures needed
- **Coverage estimate**: which code paths are covered, which are not
- **Recommended fixtures**: shared setup to avoid duplication

## Constraints
- Do NOT write test code — output is a plan, not implementation
- Do NOT trust docs blindly — always verify against source code
- Keep each test case focused on one behavior
- Flag untestable code (tight coupling, hidden dependencies) as a refactoring suggestion
