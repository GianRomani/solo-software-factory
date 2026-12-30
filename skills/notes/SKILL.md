---
name: notes
description: Create, list, or search local developer notebook files in .notes/ — decisions, reviews, and knowledge notes — following the workspace's local-only .notes/ structure.
---

# Notes Skill

Create, find, or list local developer notebook files in `.notes/`.

## Usage

- Create a new note in `.notes/<subfolder>/`
- List existing notes in `.notes/`
- Search `.notes/` by keyword

## Structure

Matches the standard local-only `.notes/` layout:

| Category | Subfolder | Purpose |
|----------|-----------|---------|
| `decision` | `decisions/` | Architecture Decision Records (ADRs), design choices, trade-off analyses |
| `review` | `reviews/` | PR review drafts, code and architecture review notes |
| `knowledge` | `knowledge/` | General codebase, domain, or setup knowledge |

*(Preserve any existing workspace-specific subfolders without altering them.)*

## Initialization & Git Safety

Before creating a note in a project that does not yet have `.notes/`:
1. Create `.notes/decisions/`, `.notes/reviews/`, `.notes/knowledge/`, and a basic `.notes/README.md`.
2. Check `.gitignore` and append `.notes/` if it is not already listed.

## Creating a Note

1. **Validate category** — must be `decision`, `review`, or `knowledge` (or an existing workspace-specific subfolder if explicitly requested). Ask if unclear.
2. **Build the file path**:
   - Date: today's date in `YYYY-MM-DD` format (unless the workspace uses un-dated filenames in that subfolder, in which case match the existing convention)
   - Topic: kebab-case or snake_case matching the subfolder's existing files
   - Path: `.notes/<subfolder>/YYYY-MM-DD--<topic>.md`
3. **Create the file** with a minimal structure appropriate to the category:
   - `decision`: Context, Options, Trade-offs, Decision / Recommendation
   - `review`: Summary, Findings, Verdict
   - `knowledge`: Overview, Key Details, References
4. **Report** — return the clickable file path so the user can open it directly.

## Listing & Finding Notes

- **List**: Display the directory tree of `.notes/` (excluding `.DS_Store`) grouped by subfolder.
- **Find**: Search `.notes/` recursively for the query string (filenames and content) and report matching files with line numbers.

## Rules

- Never create a note outside `.notes/`.
- Never commit `.notes/` files to Git.
- If a file with the same name already exists, ask before overwriting.
