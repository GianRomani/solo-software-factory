---
name: grounded-review
description: "Run the complete Stage 3 grounded review after implementation. Execute approved checks, audit exact summary text, validate declared text changes, launch a fresh adversarial reviewer, validate its evidence locators, and route findings."
---

# Grounded review

Run the approved checks instead of asking the implementation agent what it completed.

## Load the contract

Read `../shared/acceptance-checks.md`, `../shared/claim-audit.md`,
`../shared/change-evidence.md`, and `../shared/adversarial-review.md` before doing any work. Resolve
those paths from this skill directory and store the absolute parent path as `<shared-dir>`. Read
`references/adversarial-review.md` as `<review-reference>`. Stop if a contract, runner, or reference
is unavailable. An installed copy requires `grounded-review` and its sibling `shared` directory under
the same skills parent.

## Run Pass 1

Accept the path to `.spec/<change-name>.checks.json`. If none is supplied, ask which approved
change to verify.

From the project root, run:

```text
python3 <shared-dir>/acceptance_checks.py run .spec/<change-name>.checks.json
```

Show the complete JSON receipt. Do not replace it with a summary before the user can inspect it.
The command exits zero only when every approved check passes.

The runner executes the exact approved argument arrays with the caller's normal local authority.
It does not use a shell or sandbox. It emits no child stdout or stderr and creates no receipt file.

## Route the result

- `passed`: Pass 1 is complete. Continue to later Stage 3 passes when they exist.
- `failed`: return to Stage 2 and fix implementation inside the approved scope.
- `not-runnable` or `timed-out`: diagnose the environment or check before changing product code.
- `invalid`: execute nothing and return to Stage 1 for contract repair and approval.

After any correction, rerun the complete approved bundle. Never run only the previously failing
check and call the change complete.

If a fix needs another file, dependency, public interface, requirement, or human decision, return
to Stage 1. Do not expand Stage 2 silently.

## Run Pass 2

Obtain the exact implementation-summary text from the human. Do not select text from a transcript or
rewrite it before the audit. Store it as UTF-8 in the operating system's temporary directory, run the
claim audit from the project root, and delete the temporary file afterward:

```text
python3 <shared-dir>/claim_audit.py .spec/<change-name>.checks.json <summary-file>
```

Show the complete JSON audit. Use its `replacement_summary` instead of the unaudited summary. Every
non-empty input line remains visible exactly once. Supported claims stay affirmative. Honest limits
remain explicit. Unmatched claims move under `Not verified`, and contradicted claims move under
`Contradicted`.

The audit runs Pass 1 itself and accepts no pasted receipt. Route `stage-1` to contract repair,
`stage-2` to an implementation fix inside the approved scope, and `diagnose-environment` to check or
environment diagnosis. Rerun the complete audit after any correction.

## Run Pass 3A

Obtain the human-supplied UTF-8 change-evidence file. It may live outside the project. Run:

```text
python3 <shared-dir>/change_evidence.py \
  .spec/<change-name>.checks.json \
  <change-evidence.json>
```

Show the complete status-only JSON. A consistent result proves only that represented text-file final
states match current bytes. It does not prove the evidence source, historical before state, operation
history, or completeness.

Route `stage-1` to approval-bundle repair. Route `regenerate-evidence` to the caller that produced the
evidence. Do not continue to Pass 3B while either status is invalid.

## Run Pass 3B

Start a fresh reviewer with read-only repository access and `<review-reference>`. Supply only the
approved specification and checks, the consistent change-evidence file and digest, and repository
files needed to trace changed flows. Do not supply implementation transcripts, prior reasoning, or a
review written by the implementation agent.

The reviewer returns only the report JSON defined by the shared contract. Store those exact bytes in
the operating system's temporary directory, then run:

```text
python3 <shared-dir>/adversarial_review.py \
  .spec/<change-name>.checks.json \
  <change-evidence.json> \
  <adversarial-review.json>
```

Show the complete validation JSON and delete the temporary report file. Route `stage-1` to contract
repair, `stage-2` to an implementation fix inside approved scope, and `needs-human` to the user.
Route `regenerate-review` to a new fresh review over the same validated evidence.

An unverified probe proposal is not a command or evidence. Show its reason, working directory, and
literal argument array. Run it only after the human confirms that exact proposal.

## Trust statement

Say this with every result:

> The current specification, checks, and approval files are mutually consistent. This pass treats
> them as trusted local input; it does not prove who approved them or whether they were replaced
> together.

## Boundaries

The complete Stage 3 implementation does not:

- inspect transcripts or choose prior messages automatically;
- verify free-form claims outside Pass 2's deterministic classes;
- prove that declared change evidence is complete, authentic, or historically accurate;
- mechanically enforce the prose scope fence or `needs-human` decisions;
- prove that a valid evidence locator logically supports a reviewer finding;
- execute reviewer-authored commands without exact human confirmation;
- establish reviewer detection quality or code-quality improvement;
- discover project gates not frozen in the Stage 1 checks file.

Report those capabilities as not verified, never as passed. Pass 3B provides fresh adversarial and
necessity review, but its accuracy still requires the separate planted-failure evaluation.
