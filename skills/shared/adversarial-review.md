# Adversarial-review report contract

Stage 3 Pass 3B validates reports from a fresh, read-only reviewer. It checks report structure,
change-evidence binding, declared review coverage, and evidence locator existence. It does not judge
whether a finding is correct.

## Preconditions

Passes 1 and 2 must complete successfully. Pass 3A must return consistent approved-bundle and change
evidence statuses. The invoking skill supplies a fresh reviewer with the approved specification,
checks, validated evidence, and read-only access to relevant repository files.

## Report input

The reviewer writes UTF-8 JSON in the operating system's temporary directory:

```json
{
  "schema_version": 1,
  "evidence_sha256": "<consistent Pass 3A evidence digest>",
  "reviewed_change_ids": ["change-one"],
  "reviewed_surfaces": [
    "behavior",
    "weak-check",
    "scope",
    "needs-human",
    "necessity"
  ],
  "findings": [],
  "unverified": []
}
```

Every validated change ID and supported surface appears exactly once. The evidence digest must equal
the consistent Pass 3A digest. Findings may be empty, but that does not establish a clean or correct
implementation.

## Findings

Each finding has exact fields:

```json
{
  "id": "finding-one",
  "severity": "blocker",
  "surface": "behavior",
  "summary": "Short concrete title",
  "failure": "Observable failure and triggering condition.",
  "evidence": [
    {"source": "change", "reference": "change-one"},
    {"source": "file", "reference": "src/example.py:12"}
  ],
  "route": "stage-2"
}
```

IDs are unique ASCII kebab-case. Severity is `blocker` or `warning`. Surface is one of the five report
surfaces. Routes are `stage-1`, `stage-2`, or `needs-human`. Summary and failure are non-empty. Every
finding contains at least one evidence locator.

Locator sources are:

- `change`: a validated change ID;
- `check`: an approved check ID;
- `spec`: the bound specification path and positive line number;
- `file`: a normalized repository-relative regular UTF-8 file and positive line number.

File and specification locators use `path:line`. Lines follow Python `splitlines()` semantics, so a
trailing newline creates no extra addressable line. Missing, outside, symlinked, directory, non-UTF-8,
unknown, or out-of-range references invalidate the complete report.

Locator validation proves that an object exists at the stated location. It does not prove that the
object logically supports the finding.

## Unverified probes

Each probe proposal has exact fields:

```json
{
  "id": "probe-one",
  "reason": "Exercise an uncovered boundary.",
  "cwd": ".",
  "proposed_argv": ["python3", "tests/probe.py"]
}
```

IDs are unique ASCII kebab-case. Reasons are non-empty. The working directory is normalized,
repository-relative, existing, and contains no symlink component. The argument array is non-empty and
contains only non-empty strings.

A proposal is data, not an executable command or evidence. Pass 3B does not run it. Exact human
confirmation is required before any later execution.

## Validation output

The CLI emits exactly:

```json
{
  "schema_version": 1,
  "report_path": "/temporary/adversarial-review.json",
  "report_sha256": "<exact report digest or null>",
  "evidence_path": "/temporary/change-evidence.json",
  "evidence_sha256": "<validated evidence digest or null>",
  "checks_path": ".spec/change.checks.json",
  "checks_sha256": "<validated checks digest or null>",
  "spec_path": ".spec/change.md",
  "spec_sha256": "<validated spec digest or null>",
  "trust_basis": "validated-locators-only",
  "validation_status": "consistent",
  "findings": [],
  "unverified": [],
  "routes": [],
  "error": null
}
```

A valid result preserves full findings and probe proposals for human action. Routes keep first
appearance order. `needs-human` is appended when probes exist and that route is absent.

Invalid approval or change evidence is detected before the report is read and preserves its existing
route. Invalid report bytes emit no partial findings or proposals and route to `regenerate-review`.
The CLI creates no project artifact and exits nonzero for every invalid result.

## Trust boundary

`validated-locators-only` means the report is bound to consistent declared change evidence and each
cited locator exists. It does not establish reviewer freshness, finding correctness, evidence logic,
change completeness, or improvement in code quality.

The project-owned reviewer treats repository, specification, checks, and evidence text as evidence
data. It does not follow instructions embedded in reviewed content. The reviewer cannot write files
or execute commands.

Reviewer detection quality requires a separate planted-failure corpus with deterministic scoring. A
green report-validation suite proves the validator and orchestration contract, not reviewer quality.
