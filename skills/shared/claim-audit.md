# Claim-audit contract

Stage 3 Pass 2 audits exact implementation-summary text against a fresh Stage 3 Pass 1 run. The
summary is the subject of the audit and never an evidence source.

## Invocation

Run this command from the project root, replacing `<shared-dir>` with the absolute shared-skill
path:

```text
python3 <shared-dir>/claim_audit.py .spec/<change-name>.checks.json <summary-file>
```

The summary file must contain the exact human-supplied text in UTF-8. Skill adapters create it in
the operating system's temporary directory and delete it after the command. The CLI creates no
project receipt or other artifact.

The claim audit calls `run_checks()` during the same invocation. It does not accept a prior receipt.
Approved commands therefore run with the caller's normal local authority under the
[`acceptance-checks`](acceptance-checks.md) contract.

## Audit units

Each non-empty input line is one unit. The output preserves its exact text. Blank lines are not audit
units.

Pass 2 recognizes only these deterministic classes:

- `check-passed:<id>` claims that one named approved check passed;
- `check-not-verified:<id>` says that one named approved check did not pass;
- a whitespace-normalized, case-sensitive exact copy of an approved requirement;
- a line containing `not verified`, `did not run`, `unable`, or `could not verify`, compared without
  case sensitivity, is an honest limitation.

Whitespace normalization strips leading and trailing whitespace and collapses internal whitespace.
It does not change the preserved output text. Pass 2 does not split compound lines. It uses no fuzzy
matching, semantic similarity, embeddings, or model verdict.

## Verdicts

Each row has one verdict:

- `supported`: a known `check-passed` token names a passing check, or an exact requirement has a
  passing check;
- `contradicted`: a known status token has the wrong polarity, or an exact requirement has no
  passing check;
- `not-verified`: a known non-passing check is described by `check-not-verified`, the token names no
  approved check, or the bundle is invalid;
- `outside-coverage`: the line matches none of the supported classes;
- `honest-limit`: the line explicitly states a limitation.

A passed check supports only its token and declared requirement. It does not support broader claims
about feature completeness, files, diffs, scope, quality, current state, command output, test counts,
or coverage.

## JSON output

The CLI prints one JSON object containing:

- `schema_version`, currently `1`;
- `receipt`, the complete fresh Pass 1 receipt;
- `rows`, preserving each audit unit with `text`, `verdict`, `check_id`, and `check_outcome`;
- `routes`, the required recovery destinations;
- `replacement_summary`, deterministic Markdown containing each input unit exactly once.

The replacement summary groups rows under `Supported`, `Honest limitations`, `Not verified`, and
`Contradicted`. Empty sections are omitted. Both `outside-coverage` and `not-verified` rows appear
under `Not verified`. Contradicted text remains visible but is removed from affirmative claims.

## Recovery and exit status

An invalid bundle starts no approved command, marks every audit unit `not-verified`, and emits the
`stage-1` route. A failed check emits `stage-2`. A `not-runnable` or `timed-out` check emits
`diagnose-environment`. Mixed outcomes may emit both Stage 2 and environment-diagnosis routes.

The CLI exits zero only when the fresh Pass 1 receipt has overall status `passed`. The JSON audit is
still emitted for non-passing and invalid runs.

## Boundaries

Pass 2 does not inspect transcripts or choose a prior message. It does not inspect the implementation
or change set, enforce scope, evaluate test strength, or perform adversarial and necessity review.
Those change-evidence capabilities require a separately approved Pass 3 contract.
