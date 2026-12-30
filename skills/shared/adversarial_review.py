"""Validate fresh adversarial-review reports and their evidence locators."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import Any

if __package__:
    from skills.shared.acceptance_checks import verify_approval
    from skills.shared.change_evidence import (
        ChangeEvidenceResult,
        validate_change_evidence,
    )
else:
    from acceptance_checks import verify_approval
    from change_evidence import ChangeEvidenceResult, validate_change_evidence

ROOT_FIELDS = {
    "schema_version",
    "evidence_sha256",
    "reviewed_change_ids",
    "reviewed_surfaces",
    "findings",
    "unverified",
}
FINDING_FIELDS = {"id", "severity", "surface", "summary", "failure", "evidence", "route"}
EVIDENCE_FIELDS = {"source", "reference"}
UNVERIFIED_FIELDS = {"id", "reason", "cwd", "proposed_argv"}
SURFACES = ("behavior", "weak-check", "scope", "needs-human", "necessity")
SEVERITIES = {"blocker", "warning"}
SOURCES = {"change", "check", "spec", "file"}
ROUTES = {"stage-1", "stage-2", "needs-human"}
KEBAB_CASE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


class _ReviewError(ValueError):
    pass


@dataclass(frozen=True)
class ReviewEvidence:
    """One syntactically valid evidence locator from a review finding."""

    source: str
    reference: str


@dataclass(frozen=True)
class ReviewFinding:
    """One preserved reviewer finding with validated evidence locators."""

    id: str
    severity: str
    surface: str
    summary: str
    failure: str
    evidence: tuple[ReviewEvidence, ...]
    route: str


@dataclass(frozen=True)
class UnverifiedItem:
    """One unexecuted probe proposal requiring human confirmation."""

    id: str
    reason: str
    cwd: str
    proposed_argv: tuple[str, ...]


@dataclass(frozen=True)
class AdversarialReviewResult:
    """Validation result for one fresh adversarial-review report."""

    schema_version: int
    report_path: str
    report_sha256: str | None
    evidence_path: str
    evidence_sha256: str | None
    checks_path: str
    checks_sha256: str | None
    spec_path: str | None
    spec_sha256: str | None
    trust_basis: str
    validation_status: str
    findings: tuple[ReviewFinding, ...]
    unverified: tuple[UnverifiedItem, ...]
    routes: tuple[str, ...]
    error: str | None


def validate_adversarial_review(
    report_path: Path,
    evidence_path: Path,
    checks_path: Path,
    repo_root: Path,
) -> AdversarialReviewResult:
    """Validate a structured review report against declared change evidence.

    Args:
        report_path: Temporary UTF-8 JSON report produced by a fresh reviewer.
        evidence_path: Structured change evidence previously validated by Pass 3A.
        checks_path: Approved Stage 1 checks file for the reviewed implementation.
        repo_root: Project root used to resolve evidence locators and probe working directories.

    Returns:
        Valid findings and proposals, or a whole-report invalid result with recovery routes.

    Example:
        >>> result = validate_adversarial_review(report, evidence, checks, project_root)
        >>> result.validation_status
        'consistent'
    """
    root = repo_root.resolve()
    report_display = str(report_path.resolve())
    prior = validate_change_evidence(evidence_path, checks_path, root)
    if prior.bundle_status != "consistent" or prior.evidence_status != "consistent":
        return _invalid_prior(report_display, prior)

    try:
        report_bytes = _read_report_bytes(report_path)
    except OSError as error:
        return _invalid_report(report_display, None, prior, str(error))
    report_sha256 = hashlib.sha256(report_bytes).hexdigest()

    try:
        report_text = report_bytes.decode("utf-8")
        document = _parse_json(report_text)
        contract = verify_approval(checks_path, root)
        findings, unverified = _validate_report(
            document,
            prior,
            {check.id for check in contract.checks},
            root,
        )
    except (UnicodeError, _ReviewError, OSError, ValueError) as error:
        return _invalid_report(report_display, report_sha256, prior, str(error))

    routes = _routes_for(findings, unverified)
    return AdversarialReviewResult(
        schema_version=1,
        report_path=report_display,
        report_sha256=report_sha256,
        evidence_path=prior.evidence_path,
        evidence_sha256=prior.evidence_sha256,
        checks_path=prior.checks_path,
        checks_sha256=prior.checks_sha256,
        spec_path=prior.spec_path,
        spec_sha256=prior.spec_sha256,
        trust_basis="validated-locators-only",
        validation_status="consistent",
        findings=findings,
        unverified=unverified,
        routes=routes,
        error=None,
    )


def _read_report_bytes(path: Path) -> bytes:
    return path.read_bytes()


def _invalid_prior(report_path: str, prior: ChangeEvidenceResult) -> AdversarialReviewResult:
    return AdversarialReviewResult(
        schema_version=1,
        report_path=report_path,
        report_sha256=None,
        evidence_path=prior.evidence_path,
        evidence_sha256=prior.evidence_sha256,
        checks_path=prior.checks_path,
        checks_sha256=prior.checks_sha256,
        spec_path=prior.spec_path,
        spec_sha256=prior.spec_sha256,
        trust_basis="validated-locators-only",
        validation_status="invalid",
        findings=(),
        unverified=(),
        routes=prior.routes,
        error=prior.error,
    )


def _invalid_report(
    report_path: str,
    report_sha256: str | None,
    prior: ChangeEvidenceResult,
    error: str,
) -> AdversarialReviewResult:
    return AdversarialReviewResult(
        schema_version=1,
        report_path=report_path,
        report_sha256=report_sha256,
        evidence_path=prior.evidence_path,
        evidence_sha256=prior.evidence_sha256,
        checks_path=prior.checks_path,
        checks_sha256=prior.checks_sha256,
        spec_path=prior.spec_path,
        spec_sha256=prior.spec_sha256,
        trust_basis="validated-locators-only",
        validation_status="invalid",
        findings=(),
        unverified=(),
        routes=("regenerate-review",),
        error=error,
    )


def _parse_json(text: str) -> dict[str, Any]:
    try:
        return json.loads(
            text,
            object_pairs_hook=_strict_object,
            parse_constant=lambda value: _reject_constant(value),
        )
    except json.JSONDecodeError as error:
        raise _ReviewError(f"invalid review JSON: {error.msg}") from error


def _strict_object(pairs: Sequence[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _ReviewError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise _ReviewError(f"invalid JSON constant: {value}")


def _validate_report(
    document: object,
    prior: ChangeEvidenceResult,
    check_ids: set[str],
    root: Path,
) -> tuple[tuple[ReviewFinding, ...], tuple[UnverifiedItem, ...]]:
    _require_mapping(document, "root")
    _require_exact_fields(document, ROOT_FIELDS, "root")
    if type(document["schema_version"]) is not int or document["schema_version"] != 1:
        raise _ReviewError("schema_version must be 1")
    digest = _require_nonempty_string(document["evidence_sha256"], "evidence_sha256")
    if digest != prior.evidence_sha256:
        raise _ReviewError("evidence_sha256 does not match validated change evidence")

    expected_changes = {change.id for change in prior.changes}
    _require_exact_coverage(document["reviewed_change_ids"], expected_changes, "change IDs")
    _require_exact_coverage(document["reviewed_surfaces"], set(SURFACES), "review surfaces")

    findings = _validate_findings(
        document["findings"],
        expected_changes,
        check_ids,
        prior.spec_path,
        root,
    )
    unverified = _validate_unverified(document["unverified"], root)
    return findings, unverified


def _require_exact_coverage(value: object, expected: set[str], label: str) -> None:
    if type(value) is not list or any(type(item) is not str for item in value):
        raise _ReviewError(f"reviewed {label} must be a list of strings")
    if len(value) != len(set(value)):
        raise _ReviewError(f"reviewed {label} must not contain duplicates")
    if set(value) != expected:
        raise _ReviewError(f"reviewed {label} must exactly match validated values")


def _validate_findings(
    value: object,
    change_ids: set[str],
    check_ids: set[str],
    spec_path: str | None,
    root: Path,
) -> tuple[ReviewFinding, ...]:
    if type(value) is not list:
        raise _ReviewError("findings must be a list")
    findings: list[ReviewFinding] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(value):
        finding = _validate_finding(item, index, change_ids, check_ids, spec_path, root)
        if finding.id in seen_ids:
            raise _ReviewError(f"duplicate finding id: {finding.id}")
        seen_ids.add(finding.id)
        findings.append(finding)
    return tuple(findings)


def _validate_finding(
    value: object,
    index: int,
    change_ids: set[str],
    check_ids: set[str],
    spec_path: str | None,
    root: Path,
) -> ReviewFinding:
    label = f"finding {index}"
    _require_mapping(value, label)
    _require_exact_fields(value, FINDING_FIELDS, label)
    finding_id = _require_kebab_case(value["id"], f"{label} id")
    severity = _require_enum(value["severity"], SEVERITIES, f"{label} severity")
    surface = _require_enum(value["surface"], set(SURFACES), f"{label} surface")
    summary = _require_nonempty_string(value["summary"], f"{label} summary")
    failure = _require_nonempty_string(value["failure"], f"{label} failure")
    route = _require_enum(value["route"], ROUTES, f"{label} route")

    raw_evidence = value["evidence"]
    if type(raw_evidence) is not list or not raw_evidence:
        raise _ReviewError(f"{label} evidence must be a non-empty list")
    evidence = tuple(
        _validate_locator(item, label, change_ids, check_ids, spec_path, root)
        for item in raw_evidence
    )
    return ReviewFinding(finding_id, severity, surface, summary, failure, evidence, route)


def _validate_locator(
    value: object,
    label: str,
    change_ids: set[str],
    check_ids: set[str],
    spec_path: str | None,
    root: Path,
) -> ReviewEvidence:
    _require_mapping(value, f"{label} evidence")
    _require_exact_fields(value, EVIDENCE_FIELDS, f"{label} evidence")
    source = _require_enum(value["source"], SOURCES, f"{label} evidence source")
    reference = _require_nonempty_string(value["reference"], f"{label} evidence reference")
    if source == "change":
        if reference not in change_ids:
            raise _ReviewError(f"{label} references an unknown change")
    elif source == "check":
        if reference not in check_ids:
            raise _ReviewError(f"{label} references an unknown check")
    elif source == "spec":
        if spec_path is None:
            raise _ReviewError(f"{label} has no bound specification")
        path, line = _parse_line_reference(reference, label)
        if path.as_posix() != spec_path:
            raise _ReviewError(f"{label} references a different specification")
        _validate_text_line(root, path, line, label)
    else:
        path, line = _parse_line_reference(reference, label)
        _validate_text_line(root, path, line, label)
    return ReviewEvidence(source, reference)


def _parse_line_reference(reference: str, label: str) -> tuple[PurePosixPath, int]:
    path_text, separator, line_text = reference.rpartition(":")
    if not separator or not line_text.isdigit() or line_text.startswith("0"):
        raise _ReviewError(f"{label} evidence must use path:positive-line form")
    return _canonical_path(path_text, f"{label} evidence path"), int(line_text)


def _validate_text_line(root: Path, path: PurePosixPath, line: int, label: str) -> None:
    target = _validated_target(root, path, label)
    if not target.is_file():
        raise _ReviewError(f"{label} evidence path must be a regular file")
    try:
        text = target.read_text(encoding="utf-8")
    except UnicodeError as error:
        raise _ReviewError(f"{label} evidence file must be UTF-8") from error
    if line > len(text.splitlines()):
        raise _ReviewError(f"{label} evidence line is out of range")


def _validate_unverified(value: object, root: Path) -> tuple[UnverifiedItem, ...]:
    if type(value) is not list:
        raise _ReviewError("unverified must be a list")
    items: list[UnverifiedItem] = []
    seen_ids: set[str] = set()
    for index, raw in enumerate(value):
        label = f"unverified {index}"
        _require_mapping(raw, label)
        _require_exact_fields(raw, UNVERIFIED_FIELDS, label)
        item_id = _require_kebab_case(raw["id"], f"{label} id")
        if item_id in seen_ids:
            raise _ReviewError(f"duplicate unverified id: {item_id}")
        seen_ids.add(item_id)
        reason = _require_nonempty_string(raw["reason"], f"{label} reason")
        cwd_path = _canonical_cwd(raw["cwd"], f"{label} cwd")
        cwd = _validated_target(root, cwd_path, label)
        if not cwd.is_dir():
            raise _ReviewError(f"{label} cwd must be an existing directory")
        raw_argv = raw["proposed_argv"]
        if type(raw_argv) is not list or not raw_argv:
            raise _ReviewError(f"{label} proposed_argv must be a non-empty list")
        if any(type(argument) is not str or not argument for argument in raw_argv):
            raise _ReviewError(f"{label} proposed_argv items must be non-empty strings")
        items.append(UnverifiedItem(item_id, reason, cwd_path.as_posix(), tuple(raw_argv)))
    return tuple(items)


def _routes_for(
    findings: tuple[ReviewFinding, ...],
    unverified: tuple[UnverifiedItem, ...],
) -> tuple[str, ...]:
    routes: list[str] = []
    for finding in findings:
        if finding.route not in routes:
            routes.append(finding.route)
    if unverified and "needs-human" not in routes:
        routes.append("needs-human")
    return tuple(routes)


def _canonical_path(value: object, label: str) -> PurePosixPath:
    path_text = _require_nonempty_string(value, label)
    if "\\" in path_text:
        raise _ReviewError(f"{label} must use forward slashes")
    path = PurePosixPath(path_text)
    if (
        path.is_absolute()
        or path == PurePosixPath(".")
        or ".." in path.parts
        or path.as_posix() != path_text
    ):
        raise _ReviewError(f"{label} must be a normalized repository-relative path")
    return path


def _canonical_cwd(value: object, label: str) -> PurePosixPath:
    path_text = _require_nonempty_string(value, label)
    if "\\" in path_text:
        raise _ReviewError(f"{label} must use forward slashes")
    path = PurePosixPath(path_text)
    if path.is_absolute() or ".." in path.parts or path.as_posix() != path_text:
        raise _ReviewError(f"{label} must be a normalized repository-relative path")
    return path


def _validated_target(root: Path, path: PurePosixPath, label: str) -> Path:
    target = root
    for part in path.parts:
        target = target / part
        if target.is_symlink():
            raise _ReviewError(f"{label} contains a symlink path component")
    resolved = target.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as error:
        raise _ReviewError(f"{label} resolves outside the repository") from error
    return target


def _require_mapping(value: object, label: str) -> None:
    if type(value) is not dict:
        raise _ReviewError(f"{label} must be an object")


def _require_exact_fields(value: dict[str, Any], expected: set[str], label: str) -> None:
    actual = set(value)
    if actual != expected:
        missing = sorted(expected - actual)
        unknown = sorted(actual - expected)
        raise _ReviewError(
            f"{label} must have exact fields; missing={missing}, unknown={unknown}"
        )


def _require_nonempty_string(value: object, label: str) -> str:
    if type(value) is not str or not value.strip():
        raise _ReviewError(f"{label} must be a non-empty string")
    return value


def _require_kebab_case(value: object, label: str) -> str:
    text = _require_nonempty_string(value, label)
    if KEBAB_CASE.fullmatch(text) is None:
        raise _ReviewError(f"{label} must be ASCII kebab-case")
    return text


def _require_enum(value: object, allowed: set[str], label: str) -> str:
    if type(value) is not str or value not in allowed:
        raise _ReviewError(f"{label} must be one of {sorted(allowed)}")
    return value


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checks_path", type=Path)
    parser.add_argument("evidence_path", type=Path)
    parser.add_argument("report_path", type=Path)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    return parser


def main() -> int:
    """Run the adversarial-review report-validation command-line interface."""
    args = _build_parser().parse_args()
    result = validate_adversarial_review(
        args.report_path,
        args.evidence_path,
        args.checks_path,
        args.repo_root,
    )
    print(json.dumps(asdict(result), indent=2))
    return 0 if result.validation_status == "consistent" else 1


if __name__ == "__main__":
    sys.exit(main())
