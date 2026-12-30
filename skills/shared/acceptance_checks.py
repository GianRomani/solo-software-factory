"""Validate and freeze executable acceptance-check contracts."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Optional

ROOT_FIELDS = {"schema_version", "spec_path", "spec_sha256", "checks"}
CHECK_FIELDS = {
    "id",
    "requirement",
    "cwd",
    "argv",
    "timeout_seconds",
    "expect",
}
EXPECT_FIELDS = {"exit_code"}
APPROVAL_FIELDS = {"schema_version", "checks_path", "checks_sha256"}
KEBAB_CASE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
SPEC_PATH = re.compile(r"\.spec/([a-z0-9]+(?:-[a-z0-9]+)*)\.md\Z")
CHECKS_SUFFIX = ".checks.json"
APPROVAL_SUFFIX = ".approved.json"


class ContractError(ValueError):
    """Raised when an acceptance contract or approval record is invalid."""


@dataclass(frozen=True)
class AcceptanceCheck:
    """One self-verifying acceptance command."""

    id: str
    requirement: str
    cwd: PurePosixPath
    argv: tuple[str, ...]
    timeout_seconds: int
    expected_exit_code: int


@dataclass(frozen=True)
class AcceptanceContract:
    """A validated acceptance contract bound to one specification."""

    spec_path: PurePosixPath
    spec_sha256: str
    checks: tuple[AcceptanceCheck, ...]


@dataclass(frozen=True)
class CheckRunResult:
    """Status-only result for one executed acceptance check."""

    id: str
    requirement: str
    outcome: str
    exit_code: Optional[int]
    duration_seconds: float


@dataclass(frozen=True)
class RunReceipt:
    """Status-only receipt for one approved acceptance-check run."""

    schema_version: int
    checks_path: str
    checks_sha256: Optional[str]
    spec_path: Optional[str]
    spec_sha256: Optional[str]
    trust_basis: str
    bundle_status: str
    overall_status: str
    checks: tuple[CheckRunResult, ...]
    error: Optional[str]


def approval_path_for(checks_path: Path) -> Path:
    """Return the approval-record path paired with a checks file."""
    if not checks_path.name.endswith(CHECKS_SUFFIX):
        raise ContractError(f"checks filename must end with {CHECKS_SUFFIX}")
    change_name = checks_path.name[: -len(CHECKS_SUFFIX)]
    return checks_path.with_name(f"{change_name}{APPROVAL_SUFFIX}")


def validate_contract(checks_path: Path, repo_root: Path) -> AcceptanceContract:
    """Load and validate one acceptance contract and its bound specification."""
    root = repo_root.resolve()
    checks_path = _existing_file_inside(checks_path, root, "checks path")
    checks_relative = _relative_to_root(checks_path, root, "checks path")
    expected_spec_path = _expected_spec_path(checks_relative)
    resolved_spec = _existing_file_inside(
        root / Path(*expected_spec_path.parts),
        root,
        "spec_path",
    )
    document = _load_json(checks_path)
    return _validate_contract_data(
        document,
        checks_relative,
        resolved_spec.read_bytes(),
        repo_root=root,
    )


def validate_contract_text(
    checks_text: str,
    checks_path: PurePosixPath,
    spec_bytes: bytes,
) -> AcceptanceContract:
    """Validate exact checks JSON text and exact specification bytes."""
    if type(checks_text) is not str:
        raise ContractError("checks_text must be a string")
    document = _parse_json(checks_text, "checks JSON")
    return _validate_contract_data(document, checks_path, spec_bytes)


def _validate_contract_data(
    document: object,
    checks_path: PurePosixPath,
    spec_bytes: bytes,
    repo_root: Optional[Path] = None,
) -> AcceptanceContract:
    """Validate parsed contract data and its exact specification bytes."""
    expected_spec_path = _expected_spec_path(checks_path)
    _require_mapping(document, "root")
    _require_exact_fields(document, ROOT_FIELDS, "root fields")

    schema_version = document["schema_version"]
    if type(schema_version) is not int or schema_version != 1:
        raise ContractError("schema_version must be 1")

    spec_path_value = _require_nonempty_string(document["spec_path"], "spec_path")
    if spec_path_value != expected_spec_path.as_posix():
        raise ContractError(
            f"spec_path must pair with {checks_path.as_posix()}: "
            f"{expected_spec_path.as_posix()}"
        )
    if not SPEC_PATH.fullmatch(spec_path_value):
        raise ContractError("spec_path must match .spec/<change-name>.md")
    spec_path = _canonical_relative_path(spec_path_value, "spec_path")

    spec_sha256 = _require_digest(document["spec_sha256"], "spec_sha256")
    _require_utf8(spec_bytes, "spec_path")
    actual_spec_sha256 = hashlib.sha256(spec_bytes).hexdigest()
    if spec_sha256 != actual_spec_sha256:
        raise ContractError("spec_sha256 does not match spec_path bytes")

    checks_value = document["checks"]
    if type(checks_value) is not list or not checks_value:
        raise ContractError("checks must be a non-empty list")

    checks: list[AcceptanceCheck] = []
    seen_ids: set[str] = set()
    for index, check_value in enumerate(checks_value):
        check = _validate_check(check_value, index, repo_root)
        if check.id in seen_ids:
            raise ContractError(f"duplicate check id: {check.id}")
        seen_ids.add(check.id)
        checks.append(check)

    return AcceptanceContract(
        spec_path=spec_path,
        spec_sha256=spec_sha256,
        checks=tuple(checks),
    )


def create_approval(checks_path: Path, repo_root: Path) -> Path:
    """Validate a contract and create its write-once approval record."""
    requested_approval_path = approval_path_for(checks_path)
    validate_contract(checks_path, repo_root)
    root = repo_root.resolve()
    resolved_checks = _existing_file_inside(checks_path, root, "checks path")
    relative_checks = _relative_to_root(resolved_checks, root, "checks path")
    approval_path = approval_path_for(resolved_checks)
    if approval_path.exists():
        raise ContractError(f"approval record already exists: {approval_path}")

    approval = {
        "schema_version": 1,
        "checks_path": relative_checks.as_posix(),
        "checks_sha256": hashlib.sha256(resolved_checks.read_bytes()).hexdigest(),
    }
    temporary_path = approval_path.with_name(f".{approval_path.name}.tmp")
    try:
        with temporary_path.open("x", encoding="utf-8") as output:
            json.dump(approval, output, indent=2)
            output.write("\n")
    except FileExistsError as error:
        raise ContractError(f"temporary approval path already exists: {temporary_path}") from error

    try:
        os.link(temporary_path, approval_path)
    except FileExistsError as error:
        raise ContractError(f"approval record already exists: {approval_path}") from error
    except OSError as error:
        raise ContractError(f"could not create approval record: {error}") from error
    finally:
        if temporary_path.is_file():
            temporary_path.unlink()
    return requested_approval_path


def verify_approval(checks_path: Path, repo_root: Path) -> AcceptanceContract:
    """Verify the frozen checks and spec bytes before any command runs."""
    root = repo_root.resolve()
    resolved_checks = _existing_file_inside(checks_path, root, "checks path")
    relative_checks = _relative_to_root(resolved_checks, root, "checks path")
    approval_path = _existing_file_inside(
        approval_path_for(resolved_checks),
        root,
        "approval record",
    )

    approval = _load_json(approval_path)
    _require_mapping(approval, "approval")
    _require_exact_fields(approval, APPROVAL_FIELDS, "approval")
    schema_version = approval["schema_version"]
    if type(schema_version) is not int or schema_version != 1:
        raise ContractError("approval schema_version must be 1")

    checks_path_value = _require_nonempty_string(approval["checks_path"], "checks_path")
    if checks_path_value != relative_checks.as_posix():
        raise ContractError("approval checks_path does not match checks file")
    checks_sha256 = _require_digest(approval["checks_sha256"], "checks_sha256")
    actual_checks_sha256 = hashlib.sha256(resolved_checks.read_bytes()).hexdigest()
    if checks_sha256 != actual_checks_sha256:
        raise ContractError("checks_sha256 does not match checks file bytes")

    return validate_contract(resolved_checks, root)


def run_checks(checks_path: Path, repo_root: Path) -> RunReceipt:
    """Execute every check in a currently consistent approval bundle.

    Args:
        checks_path: Path to the Stage 1 executable checks file.
        repo_root: Project root used to resolve approved working directories.

    Returns:
        A status-only receipt covering the bundle and every approved check.
    """
    root = repo_root.resolve()
    display_path = _display_path(checks_path, root)
    try:
        contract = verify_approval(checks_path, root)
        resolved_checks = _existing_file_inside(checks_path, root, "checks path")
        checks_relative = _relative_to_root(resolved_checks, root, "checks path")
    except ContractError as error:
        return RunReceipt(
            schema_version=1,
            checks_path=display_path,
            checks_sha256=None,
            spec_path=None,
            spec_sha256=None,
            trust_basis="trusted-local-input",
            bundle_status="invalid",
            overall_status="invalid",
            checks=(),
            error=str(error),
        )

    results = tuple(_run_check(check, root) for check in contract.checks)
    overall_status = (
        "passed" if all(result.outcome == "passed" for result in results) else "unverified"
    )
    return RunReceipt(
        schema_version=1,
        checks_path=checks_relative.as_posix(),
        checks_sha256=hashlib.sha256(resolved_checks.read_bytes()).hexdigest(),
        spec_path=contract.spec_path.as_posix(),
        spec_sha256=contract.spec_sha256,
        trust_basis="trusted-local-input",
        bundle_status="consistent",
        overall_status=overall_status,
        checks=results,
        error=None,
    )


def _display_path(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root).as_posix()
    except ValueError:
        return str(path)


def _run_check(check: AcceptanceCheck, root: Path) -> CheckRunResult:
    cwd = (root / Path(*check.cwd.parts)).resolve()
    started = time.monotonic()
    try:
        process = subprocess.Popen(
            list(check.argv),
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **_process_group_options(),
        )
    except OSError:
        return CheckRunResult(
            check.id,
            check.requirement,
            "not-runnable",
            None,
            round(time.monotonic() - started, 6),
        )

    try:
        exit_code = process.wait(timeout=check.timeout_seconds)
    except subprocess.TimeoutExpired:
        _terminate_process_tree(process)
        return CheckRunResult(
            check.id,
            check.requirement,
            "timed-out",
            None,
            round(time.monotonic() - started, 6),
        )

    outcome = "passed" if exit_code == check.expected_exit_code else "failed"
    return CheckRunResult(
        check.id,
        check.requirement,
        outcome,
        exit_code,
        round(time.monotonic() - started, 6),
    )


def _process_group_options() -> dict[str, Any]:
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def _terminate_process_tree(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        except OSError:
            pass
        if process.poll() is None:
            process.kill()
        process.wait()
        return

    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        process.wait()
        return
    try:
        process.wait(timeout=0.5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def _validate_check(
    value: object,
    index: int,
    root: Optional[Path],
) -> AcceptanceCheck:
    label = f"check {index}"
    _require_mapping(value, label)
    _require_exact_fields(value, CHECK_FIELDS, "check fields")

    check_id = _require_nonempty_string(value["id"], f"{label} id")
    if not KEBAB_CASE.fullmatch(check_id):
        raise ContractError(f"{label} id must be unique kebab-case")

    requirement = _require_nonempty_string(value["requirement"], f"{label} requirement")
    cwd_value = _require_nonempty_string(value["cwd"], f"{label} cwd")
    cwd = _canonical_relative_path(cwd_value, f"{label} cwd")
    if root is not None:
        resolved_cwd = (root / Path(*cwd.parts)).resolve()
        _require_inside(resolved_cwd, root, "cwd")
        if not resolved_cwd.is_dir():
            raise ContractError(f"{label} cwd must be an existing directory")

    argv_value = value["argv"]
    if type(argv_value) is not list or not argv_value:
        raise ContractError(f"{label} argv must be a non-empty list")
    argv: list[str] = []
    for argument in argv_value:
        if type(argument) is not str or not argument:
            raise ContractError(f"{label} argv items must be non-empty strings")
        argv.append(argument)

    timeout_seconds = value["timeout_seconds"]
    if type(timeout_seconds) is not int or timeout_seconds <= 0:
        raise ContractError(f"{label} timeout_seconds must be a positive integer")

    expect = value["expect"]
    _require_mapping(expect, f"{label} expect")
    _require_exact_fields(expect, EXPECT_FIELDS, f"{label} expect")
    exit_code = expect["exit_code"]
    if type(exit_code) is not int or exit_code != 0:
        raise ContractError(f"{label} expect.exit_code must be 0")

    return AcceptanceCheck(
        id=check_id,
        requirement=requirement,
        cwd=cwd,
        argv=tuple(argv),
        timeout_seconds=timeout_seconds,
        expected_exit_code=exit_code,
    )


def _load_json(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise ContractError(f"{path} must be UTF-8") from error
    return _parse_json(text, str(path))


def _parse_json(text: str, label: str) -> dict[str, Any]:
    try:
        value = json.loads(
            text,
            object_pairs_hook=_strict_object,
            parse_constant=lambda value: _reject_constant(value),
        )
    except json.JSONDecodeError as error:
        raise ContractError(f"invalid JSON in {label}: {error.msg}") from error
    return value


def _strict_object(pairs: Sequence[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ContractError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ContractError(f"invalid JSON constant: {value}")


def _require_mapping(value: object, label: str) -> None:
    if type(value) is not dict:
        raise ContractError(f"{label} must be an object")


def _require_exact_fields(value: dict[str, Any], expected: set[str], label: str) -> None:
    actual = set(value)
    if actual != expected:
        missing = sorted(expected - actual)
        unknown = sorted(actual - expected)
        raise ContractError(f"{label} must have exact fields; missing={missing}, unknown={unknown}")


def _require_nonempty_string(value: object, label: str) -> str:
    if type(value) is not str or not value.strip():
        raise ContractError(f"{label} must be a non-empty string")
    return value


def _require_digest(value: object, label: str) -> str:
    if type(value) is not str or not SHA256.fullmatch(value):
        raise ContractError(f"{label} must be a lowercase SHA-256 digest")
    return value


def _canonical_relative_path(value: str, label: str) -> PurePosixPath:
    if "\\" in value:
        raise ContractError(f"{label} must use forward slashes")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or path.as_posix() != value:
        raise ContractError(f"{label} must be a normalized repo-relative path")
    return path


def _existing_file_inside(path: Path, root: Path, label: str) -> Path:
    resolved = path.resolve()
    _require_inside(resolved, root, label)
    if not resolved.is_file():
        raise ContractError(f"{label} does not exist: {path}")
    return resolved


def _require_inside(path: Path, root: Path, label: str) -> None:
    try:
        path.relative_to(root)
    except ValueError as error:
        raise ContractError(f"{label} must resolve inside the repository") from error


def _relative_to_root(path: Path, root: Path, label: str) -> PurePosixPath:
    _require_inside(path, root, label)
    return PurePosixPath(path.relative_to(root).as_posix())


def _expected_spec_path(checks_relative: PurePosixPath) -> PurePosixPath:
    if checks_relative.parent != PurePosixPath(".spec"):
        raise ContractError("checks file must be directly under .spec")
    if not checks_relative.name.endswith(CHECKS_SUFFIX):
        raise ContractError(f"checks filename must end with {CHECKS_SUFFIX}")
    change_name = checks_relative.name[: -len(CHECKS_SUFFIX)]
    if not KEBAB_CASE.fullmatch(change_name):
        raise ContractError("checks filename must use a kebab-case change name")
    return PurePosixPath(".spec") / f"{change_name}.md"


def _require_utf8(value: bytes, label: str) -> None:
    try:
        value.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ContractError(f"{label} must contain UTF-8 bytes") from error


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("validate", "approve", "verify", "run"))
    parser.add_argument("checks_path", type=Path)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    return parser


def main() -> int:
    """Run the acceptance-contract command-line interface."""
    args = _build_parser().parse_args()
    try:
        if args.action == "validate":
            contract = validate_contract(args.checks_path, args.repo_root)
            suffix = "" if len(contract.checks) == 1 else "s"
            print(f"valid: {len(contract.checks)} check{suffix}")
        elif args.action == "approve":
            path = create_approval(args.checks_path, args.repo_root)
            print(f"approved: {path}")
        elif args.action == "verify":
            contract = verify_approval(args.checks_path, args.repo_root)
            suffix = "" if len(contract.checks) == 1 else "s"
            print(f"verified: {len(contract.checks)} check{suffix}")
        else:
            receipt = run_checks(args.checks_path, args.repo_root)
            print(json.dumps(asdict(receipt), indent=2))
            return 0 if receipt.overall_status == "passed" else 1
    except ContractError as error:
        print(f"invalid: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
