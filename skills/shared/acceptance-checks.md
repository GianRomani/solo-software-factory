# Acceptance-check contract

Stage 1 writes the contract. Stage 3 validates and executes it. Both stages use this file as
the source of truth.

## Files

One agreed change has three files:

- `.spec/<change-name>.md` contains the human-readable specification.
- `.spec/<change-name>.checks.json` contains the executable contract.
- `.spec/<change-name>.approved.json` freezes the approved checks bytes.

The JSON file is the only executable source. The Markdown acceptance section points to it
and carries no duplicate commands or requirements.

## Schema version 1

```json
{
  "schema_version": 1,
  "spec_path": ".spec/reject-empty-payload.md",
  "spec_sha256": "<lowercase SHA-256 of the exact spec bytes>",
  "checks": [
    {
      "id": "rejects-empty-payload",
      "requirement": "An empty payload returns HTTP 422.",
      "cwd": ".",
      "argv": [
        "python3",
        "-m",
        "unittest",
        "tests.test_api.ApiTestCase.test_empty_payload"
      ],
      "timeout_seconds": 60,
      "expect": {
        "exit_code": 0
      }
    }
  ]
}
```

Every object has exactly the fields shown. Unknown fields fail validation. Missing fields
fail validation.

`schema_version` is the integer `1`. Boolean values fail. `checks` is a non-empty array.

Each `id` is unique within the file. It uses lowercase words, digits, and hyphens. Stage 3
uses this ID in its result.

Each `requirement` states one atomic behaviour. It names the claim a passing check can
support.

`cwd` is a normalized path relative to the repository root. It must resolve inside the
repository. An in-repository symlink that resolves outside fails validation.

`argv` is a non-empty array of non-empty strings. The runner passes it directly to a process
without a shell. Pipes, redirection, variable expansion, and chained commands are absent.
Complex assertions belong in project tests.

`timeout_seconds` is a positive integer. Boolean values fail.

`expect` is exactly `{"exit_code": 0}`. A test for rejected input asserts the rejection and
then exits zero. A raw failing command can pass for the wrong reason.

## Binding and approval

`spec_path` is `.spec/<change-name>.md`. Its change name matches the checks filename.

`spec_sha256` covers the exact UTF-8 bytes of the Markdown file. No whitespace or line-ending
normalization happens.

Approval creates `.spec/<change-name>.approved.json`:

```json
{
  "schema_version": 1,
  "checks_path": ".spec/reject-empty-payload.checks.json",
  "checks_sha256": "<lowercase SHA-256 of the exact checks JSON bytes>"
}
```

After approval, the scope fence excludes the specification, checks, and approval record.
Crossing that boundary stops implementation and asks the human.

Stage 3 validates in this order:

1. The approval record has the exact schema.
2. `checks_sha256` matches the raw checks JSON bytes.
3. The checks JSON has the exact contract schema.
4. `spec_sha256` matches the raw specification bytes.

Any failure makes the run invalid. Stage 3 executes zero commands.

## Stage 3 execution and receipts

The `run` action verifies the current bundle before starting a check. It treats the bundle as
trusted local input. Matching hashes prove that the three files are mutually consistent when the
runner reads them. They do not prove who approved the files or whether all three were replaced
together.

For a consistent bundle, the runner executes every check sequentially with:

- the exact `argv` array, never a shell;
- the validated repository-relative `cwd`;
- no standard input;
- child output discarded instead of copied into the receipt;
- the declared timeout and process-tree cleanup.

Approved commands run with the caller's normal local authority. Approval is not a sandbox. The
runner continues after a failure so one receipt covers the complete approved checklist.

The status-only receipt has this shape:

```json
{
  "schema_version": 1,
  "checks_path": ".spec/reject-empty-payload.checks.json",
  "checks_sha256": "<current checks digest or null>",
  "spec_path": ".spec/reject-empty-payload.md",
  "spec_sha256": "<current spec digest or null>",
  "trust_basis": "trusted-local-input",
  "bundle_status": "consistent",
  "overall_status": "passed",
  "checks": [
    {
      "id": "rejects-empty-payload",
      "requirement": "An empty payload returns HTTP 422.",
      "outcome": "passed",
      "exit_code": 0,
      "duration_seconds": 0.125
    }
  ],
  "error": null
}
```

Each executed check receives one outcome:

- `passed`: the process started and exited `0` before its timeout;
- `failed`: the process started and exited with another code;
- `not-runnable`: the executable was unavailable;
- `timed-out`: the process exceeded `timeout_seconds` and its process tree was stopped.

`overall_status` is `passed` only when every check passes. Any other executed outcome makes it
`unverified`. An inconsistent bundle produces `bundle_status: invalid`, `overall_status: invalid`,
an empty `checks` array, and starts no command.

The CLI prints the receipt to stdout and creates no receipt file. It exits `0` only for overall
`passed`; it exits `1` for `unverified` or `invalid`.

## Failure routing

- A failed behaviour returns to Stage 2 for a fix inside the approved scope.
- An invalid contract returns to Stage 1 for repair and approval.
- A missing executable or timeout is diagnosed before product code changes.
- A fix requiring new scope or intent returns to Stage 1.

After a correction, Stage 3 reruns every approved check.

## Validator

Resolve the shared directory from the invoking skill path. Run these commands from the
repository root, replacing `<shared-dir>` with its absolute path:

```text
python3 <shared-dir>/acceptance_checks.py validate .spec/<change-name>.checks.json
python3 <shared-dir>/acceptance_checks.py approve .spec/<change-name>.checks.json
python3 <shared-dir>/acceptance_checks.py verify .spec/<change-name>.checks.json
python3 <shared-dir>/acceptance_checks.py run .spec/<change-name>.checks.json
```

`approve` refuses to replace an existing approval record. Reapproval requires a human-owned
reset of the three-file bundle.

## Deliberate omissions

Version 1 has no output matching, retries, setup steps, dependencies, or nonzero success
codes. Project tests own those behaviours. This keeps the shared runner smaller than a test
framework.
