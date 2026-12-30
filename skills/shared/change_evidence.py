"""Validate declared text-file changes against an approved bundle and current state."""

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
    from skills.shared.acceptance_checks import (
        ContractError,
        approval_path_for,
        verify_approval,
    )
else:
    from acceptance_checks import ContractError, approval_path_for, verify_approval

ROOT_FIELDS = {"schema_version", "changes"}
CHANGE_FIELDS = {"id", "path", "operation", "before_text", "after_text"}
OPERATIONS = {"add", "modify", "delete"}
KEBAB_CASE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


class _EvidenceError(ValueError):
    pass


@dataclass(frozen=True)
class ChangeRecord:
    """Status-only representation of one validated declared change."""

    id: str
    path: str
    operation: str
    before_sha256: str | None
    after_sha256: str | None


@dataclass(frozen=True)
class ChangeEvidenceResult:
    """Present-consistency result for one declared change-evidence file."""

    schema_version: int
    evidence_path: str
    evidence_sha256: str | None
    checks_path: str
    checks_sha256: str | None
    spec_path: str | None
    spec_sha256: str | None
    trust_basis: str
    bundle_status: str
    evidence_status: str
    changes: tuple[ChangeRecord, ...]
    routes: tuple[str, ...]
    error: str | None


def validate_change_evidence(
    evidence_path: Path,
    checks_path: Path,
    repo_root: Path,
) -> ChangeEvidenceResult:
    """Validate declared text changes against approved and current repository state.

    Args:
        evidence_path: UTF-8 JSON file containing structured before-and-after records.
        checks_path: Approved Stage 1 checks file associated with the implementation.
        repo_root: Project root used to resolve every declared change path.

    Returns:
        A status-only result that binds represented final states to current bytes.

    Example:
        >>> result = validate_change_evidence(evidence, checks, project_root)
        >>> result.evidence_status
        'consistent'
    """
    root = repo_root.resolve()
    evidence_display = str(evidence_path.resolve())
    checks_display = _display_path(checks_path, root)
    try:
        contract = verify_approval(checks_path, root)
        resolved_checks = checks_path.resolve()
        checks_relative = resolved_checks.relative_to(root).as_posix()
        checks_sha256 = hashlib.sha256(resolved_checks.read_bytes()).hexdigest()
    except (ContractError, OSError, ValueError) as error:
        return ChangeEvidenceResult(
            schema_version=1,
            evidence_path=evidence_display,
            evidence_sha256=None,
            checks_path=checks_display,
            checks_sha256=None,
            spec_path=None,
            spec_sha256=None,
            trust_basis="trusted-declared-input",
            bundle_status="invalid",
            evidence_status="invalid",
            changes=(),
            routes=("stage-1",),
            error=str(error),
        )

    bundle_fields = {
        "checks_path": checks_relative,
        "checks_sha256": checks_sha256,
        "spec_path": contract.spec_path.as_posix(),
        "spec_sha256": contract.spec_sha256,
    }
    try:
        evidence_bytes = _read_evidence_bytes(evidence_path)
    except OSError as error:
        return _invalid_evidence(evidence_display, None, bundle_fields, str(error))

    evidence_sha256 = hashlib.sha256(evidence_bytes).hexdigest()
    try:
        evidence_text = evidence_bytes.decode("utf-8")
        document = _parse_json(evidence_text)
        changes = _validate_document(
            document,
            root,
            {
                contract.spec_path.as_posix(),
                checks_relative,
                approval_path_for(resolved_checks).resolve().relative_to(root).as_posix(),
            },
        )
    except (UnicodeError, _EvidenceError, OSError, ValueError) as error:
        return _invalid_evidence(
            evidence_display,
            evidence_sha256,
            bundle_fields,
            str(error),
        )

    return ChangeEvidenceResult(
        schema_version=1,
        evidence_path=evidence_display,
        evidence_sha256=evidence_sha256,
        checks_path=bundle_fields["checks_path"],
        checks_sha256=bundle_fields["checks_sha256"],
        spec_path=bundle_fields["spec_path"],
        spec_sha256=bundle_fields["spec_sha256"],
        trust_basis="trusted-declared-input",
        bundle_status="consistent",
        evidence_status="consistent",
        changes=changes,
        routes=(),
        error=None,
    )


def _read_evidence_bytes(path: Path) -> bytes:
    return path.read_bytes()


def _invalid_evidence(
    evidence_path: str,
    evidence_sha256: str | None,
    bundle_fields: dict[str, str],
    error: str,
) -> ChangeEvidenceResult:
    return ChangeEvidenceResult(
        schema_version=1,
        evidence_path=evidence_path,
        evidence_sha256=evidence_sha256,
        checks_path=bundle_fields["checks_path"],
        checks_sha256=bundle_fields["checks_sha256"],
        spec_path=bundle_fields["spec_path"],
        spec_sha256=bundle_fields["spec_sha256"],
        trust_basis="trusted-declared-input",
        bundle_status="consistent",
        evidence_status="invalid",
        changes=(),
        routes=("regenerate-evidence",),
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
        raise _EvidenceError(f"invalid evidence JSON: {error.msg}") from error


def _strict_object(pairs: Sequence[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _EvidenceError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise _EvidenceError(f"invalid JSON constant: {value}")


def _validate_document(
    document: object,
    root: Path,
    protected_paths: set[str],
) -> tuple[ChangeRecord, ...]:
    _require_mapping(document, "root")
    _require_exact_fields(document, ROOT_FIELDS, "root")
    if type(document["schema_version"]) is not int or document["schema_version"] != 1:
        raise _EvidenceError("schema_version must be 1")
    values = document["changes"]
    if type(values) is not list or not values:
        raise _EvidenceError("changes must be a non-empty list")

    changes: list[ChangeRecord] = []
    seen_ids: set[str] = set()
    seen_paths: set[str] = set()
    for index, value in enumerate(values):
        change = _validate_change(value, index, root, protected_paths)
        if change.id in seen_ids:
            raise _EvidenceError(f"duplicate change id: {change.id}")
        if change.path in seen_paths:
            raise _EvidenceError(f"duplicate change path: {change.path}")
        seen_ids.add(change.id)
        seen_paths.add(change.path)
        changes.append(change)
    return tuple(changes)


def _validate_change(
    value: object,
    index: int,
    root: Path,
    protected_paths: set[str],
) -> ChangeRecord:
    label = f"change {index}"
    _require_mapping(value, label)
    _require_exact_fields(value, CHANGE_FIELDS, label)

    change_id = _require_nonempty_string(value["id"], f"{label} id")
    if not _is_kebab_case(change_id):
        raise _EvidenceError(f"{label} id must be kebab-case")
    path = _canonical_path(value["path"], f"{label} path")
    path_text = path.as_posix()
    if path_text in protected_paths:
        raise _EvidenceError(f"{label} path is part of the approved bundle")
    target = _validated_target(root, path, label)

    operation = value["operation"]
    if type(operation) is not str or operation not in OPERATIONS:
        raise _EvidenceError(f"{label} operation must be add, modify, or delete")
    before_text = value["before_text"]
    after_text = value["after_text"]
    _require_operation_fields(operation, before_text, after_text, label)

    before_bytes = _optional_utf8(before_text, f"{label} before_text")
    after_bytes = _optional_utf8(after_text, f"{label} after_text")
    if operation == "delete":
        if target.exists() or target.is_symlink():
            raise _EvidenceError(f"{label} deleted path still exists")
    else:
        if not target.is_file():
            raise _EvidenceError(f"{label} current path must be a regular file")
        if target.read_bytes() != after_bytes:
            raise _EvidenceError(f"{label} after_text does not match current bytes")

    return ChangeRecord(
        id=change_id,
        path=path_text,
        operation=operation,
        before_sha256=_digest(before_bytes),
        after_sha256=_digest(after_bytes),
    )


def _require_operation_fields(
    operation: str,
    before_text: object,
    after_text: object,
    label: str,
) -> None:
    if operation == "add":
        valid = before_text is None and type(after_text) is str
    elif operation == "modify":
        valid = (
            type(before_text) is str
            and type(after_text) is str
            and before_text != after_text
        )
    else:
        valid = type(before_text) is str and after_text is None
    if not valid:
        raise _EvidenceError(f"{label} fields do not match {operation} operation")


def _optional_utf8(value: object, label: str) -> bytes | None:
    if value is None:
        return None
    if type(value) is not str:
        raise _EvidenceError(f"{label} must be a string or null")
    try:
        return value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise _EvidenceError(f"{label} must encode as UTF-8") from error


def _digest(value: bytes | None) -> str | None:
    return None if value is None else hashlib.sha256(value).hexdigest()


def _canonical_path(value: object, label: str) -> PurePosixPath:
    path_text = _require_nonempty_string(value, label)
    if "\\" in path_text:
        raise _EvidenceError(f"{label} must use forward slashes")
    path = PurePosixPath(path_text)
    if (
        path.is_absolute()
        or path == PurePosixPath(".")
        or ".." in path.parts
        or path.as_posix() != path_text
    ):
        raise _EvidenceError(f"{label} must be a normalized repository-relative path")
    return path


def _validated_target(root: Path, path: PurePosixPath, label: str) -> Path:
    target = root
    for part in path.parts:
        target = target / part
        if target.is_symlink():
            raise _EvidenceError(f"{label} contains a symlink path component")
    resolved = target.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as error:
        raise _EvidenceError(f"{label} resolves outside the repository") from error
    return target


def _require_mapping(value: object, label: str) -> None:
    if type(value) is not dict:
        raise _EvidenceError(f"{label} must be an object")


def _require_exact_fields(value: dict[str, Any], expected: set[str], label: str) -> None:
    actual = set(value)
    if actual != expected:
        missing = sorted(expected - actual)
        unknown = sorted(actual - expected)
        raise _EvidenceError(
            f"{label} must have exact fields; missing={missing}, unknown={unknown}"
        )


def _require_nonempty_string(value: object, label: str) -> str:
    if type(value) is not str or not value:
        raise _EvidenceError(f"{label} must be a non-empty string")
    return value


def _is_kebab_case(value: str) -> bool:
    return KEBAB_CASE.fullmatch(value) is not None


def _display_path(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root).as_posix()
    except ValueError:
        return str(path)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checks_path", type=Path)
    parser.add_argument("evidence_path", type=Path)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    return parser


def main() -> int:
    """Run the declared change-evidence command-line interface."""
    args = _build_parser().parse_args()
    result = validate_change_evidence(args.evidence_path, args.checks_path, args.repo_root)
    print(json.dumps(asdict(result), indent=2))
    return 0 if result.bundle_status == result.evidence_status == "consistent" else 1


if __name__ == "__main__":
    sys.exit(main())
