# Declared change-evidence contract

Stage 3 Pass 3A validates a portable record of represented text-file changes. It binds each declared
final state to current repository bytes so a later fresh reviewer can inspect concrete evidence
without requiring Git.

## Invocation

Run from the project root, replacing `<shared-dir>` with the absolute shared-skill directory:

```text
python3 <shared-dir>/change_evidence.py \
  .spec/<change-name>.checks.json \
  <change-evidence.json>
```

The evidence file may be outside the repository. Every declared change path must remain inside it.
The validator creates no receipt or other project artifact.

## Input

The evidence file is UTF-8 JSON with exact fields:

```json
{
  "schema_version": 1,
  "changes": [
    {
      "id": "change-one",
      "path": "src/example.py",
      "operation": "modify",
      "before_text": "old text\n",
      "after_text": "new text\n"
    }
  ]
}
```

The changes array is non-empty. IDs are unique ASCII kebab-case strings. Paths are unique,
normalized, repository-relative strings using forward slashes.

Operations have these exact field rules:

- `add`: null `before_text` and string `after_text`;
- `modify`: distinct string values for both text fields;
- `delete`: string `before_text` and null `after_text`.

All declared text must encode as UTF-8. Added and modified after text must match the current regular
file byte for byte. A deleted path must have no filesystem entry. Directories, non-text files, and a
symlink at any path component invalidate the complete evidence set. A rename is one deletion and one
addition.

The specification, checks, and approval files paired with the supplied checks path cannot appear as
change records. Other `.spec` files are not rejected as a class.

## Validation order

1. Verify the existing Stage 1 approval bundle with public `verify_approval`.
2. Read the exact evidence bytes and compute their SHA-256 digest.
3. Validate the strict JSON schema and all records.
4. Verify every represented current state.
5. Emit a complete status-only result or reject the complete evidence set.

An invalid approval bundle returns `stage-1` before evidence is read. Invalid evidence returns
`regenerate-evidence`. Partial acceptance is not supported.

## Output

The JSON result contains exactly:

- `schema_version`;
- `evidence_path` and `evidence_sha256`;
- `checks_path`, `checks_sha256`, `spec_path`, and `spec_sha256`;
- `trust_basis`, always `trusted-declared-input`;
- `bundle_status` and `evidence_status`;
- status-only `changes` with ID, path, operation, and before-and-after digests;
- `routes` and `error`.

The result never repeats declared before or after text. Before and after digests cover the exact UTF-8
bytes of their corresponding text. A null text has a null digest. The CLI exits zero only when both
statuses are `consistent`; every invalid result exits nonzero.

## Trust boundary

A consistent result proves only that the approved bundle and declared evidence are mutually valid at
the time they are read. It also proves that each represented final state matches current repository
bytes.

It does not prove evidence provenance, declared before-state authenticity, operation history,
historical immutability, or completeness. Files omitted from the evidence remain outside coverage.
Pass 3A performs no scope judgment, adversarial review, weak-check probe, or necessity review.

## Deliberate limits

Version 1 supports regular UTF-8 text files on Python 3.8 or later. It has no binary, directory,
metadata-only, symlink, or distinct rename representation. Revisit this contract when a real change
needs one of those file classes.
