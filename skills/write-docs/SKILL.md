---
name: write-docs
description: Write or update documentation — design specs, docstrings, user guides, or doc audits — keeping docs in sync with the codebase.
---

# Documentation Workflow

Write or update documentation for the target described by the user.

## Step 1 — Identify the Target

Determine what needs documenting:
- **Design spec** (`docs/specs/`) — a new module, decision, or architecture change
- **API docstrings** — public functions/classes missing or with stale Google-style docstrings
- **User guide** (`docs/guides/`) — how-to content for engineers adopting the SDK
- **Audit** — scan for stale references, broken paths, or missing docs across a module

If the target is ambiguous, ask before proceeding.

## Step 2 — Read Before Writing

- Read the relevant source files and any existing docs
- For specs: read `docs/specs/architecture.md` and `docs/specs/decisions.md` to align with committed decisions
- For docstrings: read the module's public interface (`__init__.py`) to understand the API surface
- For guides: read the corresponding spec first — guides explain how to use what the spec defines

Never write documentation for code you haven't read.

## Step 3 — Write

### Design Specs (`docs/specs/`)
Use this structure:
```
# Title

> **Status**: draft | design review | approved | superseded
> **Decisions**: list D-numbers this implements or proposes
> **Prerequisites**: links to related specs

## 1. Executive Summary
One paragraph — what this is and why it exists.

## 2. Problem Statement
What hurts today without this.

## 3. Design
The actual spec. Use tables for comparison, code blocks for API examples.

## 4. Open Questions
Unresolved items with owner and deadline.
```

### Google-Style Docstrings (Python)
```python
def function(param: Type) -> ReturnType:
    """One-sentence summary.

    Longer description if the behavior is non-obvious.

    Args:
        param: Description. Include units or constraints if relevant.

    Returns:
        Description of return value.

    Raises:
        ExceptionType: When and why this is raised.

    Example:
        >>> result = function(value)
    """
```

Rules:
- One sentence summary on the first line, no period at end of Args/Returns lines
- Include `Example:` for public APIs with more than two parameters
- Never restate the function signature — add context

### User Guides (`docs/guides/`)
- Lead with a working code snippet, not background
- Structure: Quick Start → Core Concepts → Advanced → Reference
- Link to the corresponding spec for authoritative detail
- Keep examples runnable (use the project's actual API)

## Step 4 — Validate

- Check that all file paths, class names, and function references in the doc exist in the codebase
- For specs: confirm D-numbers cited in frontmatter are defined in `docs/specs/decisions.md`
- For docstrings: confirm parameter names match the actual signature
- Flag anything that requires domain knowledge you don't have with a `TODO(author):` comment

### Dead Reference Check

For every doc touched, scan for:
- **File paths** — verify each referenced path exists (`Glob` or `Read`)
- **Module/class/function names** — grep for the symbol; if absent, it was renamed or deleted
- **Cross-doc links** — verify `[text](../path/to/doc.md)` targets exist on disk
- **D-number references** — confirm the decision number exists in `decisions.md`
- **Example imports** — verify `from <package>.x import Y` resolves to a real symbol in `__init__.py`

When a dead reference is found:
1. If the replacement is obvious (symbol was renamed, file was moved), update the reference
2. If the intent is unclear, replace with a `TODO(author): <original reference> no longer exists — verify replacement` comment
3. Never silently delete a reference — always leave a trace

## Step 5 — Report

List what was written or changed, and flag any TODOs left for the human.

## Anti-Goals

- Do not invent behavior — if unsure what a function does, say so
- Do not overwrite hand-written docs without flagging the diff
- Do not create new doc files for trivial one-liners
- Do not document private helpers unless they are non-obvious
- Do not add Phase 3 content to specs unless explicitly requested (Phase 3 is not in scope yet)
