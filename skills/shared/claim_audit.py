"""Audit implementation-summary claims against fresh acceptance-check results."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

if __package__:
    from skills.shared.acceptance_checks import CheckRunResult, RunReceipt, run_checks
else:
    from acceptance_checks import CheckRunResult, RunReceipt, run_checks

CHECK_PASSED = re.compile(r"check-passed:([a-z0-9]+(?:-[a-z0-9]+)*)\Z")
CHECK_NOT_VERIFIED = re.compile(r"check-not-verified:([a-z0-9]+(?:-[a-z0-9]+)*)\Z")
HONEST_LIMITS = ("not verified", "did not run", "unable", "could not verify")


@dataclass(frozen=True)
class ClaimAuditRow:
    """One preserved summary line and its evidence verdict."""

    text: str
    verdict: str
    check_id: str | None
    check_outcome: str | None


@dataclass(frozen=True)
class ClaimAuditResult:
    """Complete deterministic claim audit and replacement summary."""

    schema_version: int
    receipt: RunReceipt
    rows: tuple[ClaimAuditRow, ...]
    routes: tuple[str, ...]
    replacement_summary: str


def audit_summary(summary_text: str, checks_path: Path, repo_root: Path) -> ClaimAuditResult:
    """Audit non-empty summary lines against a fresh approved check run.

    Args:
        summary_text: Exact human-supplied implementation summary.
        checks_path: Path to the approved Stage 1 checks file.
        repo_root: Project root used to execute the approved checks.

    Returns:
        The fresh receipt, one verdict per non-empty line, recovery routes, and replacement Markdown.
    """
    receipt = run_checks(checks_path, repo_root)
    lines = tuple(line for line in summary_text.splitlines() if line.strip())
    if receipt.bundle_status == "invalid":
        rows = tuple(ClaimAuditRow(line, "not-verified", None, None) for line in lines)
    else:
        checks_by_id = {check.id: check for check in receipt.checks}
        requirements: dict[str, list[CheckRunResult]] = {}
        for check in receipt.checks:
            requirements.setdefault(_normalize(check.requirement), []).append(check)
        rows = tuple(_audit_line(line, checks_by_id, requirements) for line in lines)

    return ClaimAuditResult(
        schema_version=1,
        receipt=receipt,
        rows=rows,
        routes=_routes_for(receipt),
        replacement_summary=_replacement_summary(rows),
    )


def _audit_line(
    line: str,
    checks_by_id: dict[str, CheckRunResult],
    requirements: dict[str, list[CheckRunResult]],
) -> ClaimAuditRow:
    normalized = _normalize(line)
    folded = normalized.casefold()
    if any(phrase in folded for phrase in HONEST_LIMITS):
        return ClaimAuditRow(line, "honest-limit", None, None)

    passed_match = CHECK_PASSED.fullmatch(normalized)
    if passed_match:
        return _check_status_row(line, passed_match.group(1), checks_by_id, expected_passed=True)

    unverified_match = CHECK_NOT_VERIFIED.fullmatch(normalized)
    if unverified_match:
        return _check_status_row(
            line,
            unverified_match.group(1),
            checks_by_id,
            expected_passed=False,
        )

    matching_checks = requirements.get(normalized)
    if matching_checks:
        if any(check.outcome == "passed" for check in matching_checks):
            check = next(check for check in matching_checks if check.outcome == "passed")
            return ClaimAuditRow(line, "supported", check.id, check.outcome)
        check = matching_checks[0]
        return ClaimAuditRow(line, "contradicted", check.id, check.outcome)

    return ClaimAuditRow(line, "outside-coverage", None, None)


def _check_status_row(
    line: str,
    check_id: str,
    checks_by_id: dict[str, CheckRunResult],
    expected_passed: bool,
) -> ClaimAuditRow:
    check = checks_by_id.get(check_id)
    if check is None:
        return ClaimAuditRow(line, "not-verified", check_id, None)

    passed = check.outcome == "passed"
    if passed != expected_passed:
        verdict = "contradicted"
    elif passed:
        verdict = "supported"
    else:
        verdict = "not-verified"
    return ClaimAuditRow(line, verdict, check.id, check.outcome)


def _normalize(text: str) -> str:
    return " ".join(text.split())


def _routes_for(receipt: RunReceipt) -> tuple[str, ...]:
    if receipt.bundle_status == "invalid":
        return ("stage-1",)

    outcomes = {check.outcome for check in receipt.checks}
    routes: list[str] = []
    if "failed" in outcomes:
        routes.append("stage-2")
    if outcomes & {"not-runnable", "timed-out"}:
        routes.append("diagnose-environment")
    return tuple(routes)


def _replacement_summary(rows: tuple[ClaimAuditRow, ...]) -> str:
    sections = (
        ("Supported", {"supported"}),
        ("Honest limitations", {"honest-limit"}),
        ("Not verified", {"not-verified", "outside-coverage"}),
        ("Contradicted", {"contradicted"}),
    )
    blocks = []
    for heading, verdicts in sections:
        lines = [row.text for row in rows if row.verdict in verdicts]
        if lines:
            blocks.append(f"## {heading}\n" + "\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checks_path", type=Path)
    parser.add_argument("summary_file", type=Path)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    return parser


def main() -> int:
    """Run the claim-audit command-line interface."""
    args = _build_parser().parse_args()
    try:
        summary_text = args.summary_file.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        print(f"invalid summary file: {error}", file=sys.stderr)
        return 1

    result = audit_summary(summary_text, args.checks_path, args.repo_root)
    print(json.dumps(asdict(result), indent=2))
    return 0 if result.receipt.overall_status == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
