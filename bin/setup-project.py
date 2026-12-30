#!/usr/bin/env python3
"""Golden-Path Project Starter & Standardizer (Solo Software Factory, Build to Delete).

Scaffolds new repositories (--new) or non-destructively retrofits existing ones (--retrofit)
for Python, TypeScript/Web, or Universal stacks using Python 3.9+ stdlib only.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
TEMPLATE_DIR = (SCRIPT_DIR.parent / "templates" / "project-starter").resolve()
_RAW_PROJECTS_ROOT = os.environ.get("PROJECTS_ROOT", "").strip()
DEFAULT_PROJECTS_ROOT = (
    Path(_RAW_PROJECTS_ROOT).expanduser()
    if _RAW_PROJECTS_ROOT
    else Path.home() / "projects"
)

PROJECT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

STACK_LABELS = {
    "python": "Python (uv, ruff, mypy, pytest)",
    "ts-web": "TypeScript / Web (Node 22, Biome, strict tsc)",
    "universal": "Universal (Python + TypeScript/Web)",
}


def fallback_bin_dirs() -> tuple[str, ...]:
    return (
        "/opt/homebrew/bin",
        "/usr/local/bin",
        os.path.expanduser("~/.local/bin"),
    )


def augmented_path(base_path: str | None = None) -> str:
    """Append common user/Homebrew bin dirs without shadowing active PATH entries."""
    if base_path is None:
        raw = os.environ.get("PATH")
        if raw is None:
            raw = os.defpath
    else:
        raw = base_path
    parts = [p for p in raw.split(os.pathsep) if p]
    seen = {os.path.normpath(p) for p in parts}
    for extra in fallback_bin_dirs():
        norm = os.path.normpath(extra)
        if norm not in seen and Path(extra).is_dir():
            parts.append(extra)
            seen.add(norm)
    return os.pathsep.join(parts)


def log(tag: str, msg: str, dry_run: bool) -> None:
    prefix = f"[dry-run:{tag}]" if dry_run else f"[{tag}]"
    print(f"{prefix} {msg}")


def ensure_dir(path: Path, dry_run: bool) -> None:
    if not path.exists():
        log("mkdir", str(path), dry_run)
        if not dry_run:
            path.mkdir(parents=True, exist_ok=True)


def write_text_file(
    dest: Path,
    content: str,
    *,
    overwrite: bool,
    force: bool,
    dry_run: bool,
    label: str,
) -> None:
    if dest.is_symlink():
        print(f"[skip] {dest} is a symlink (leaving untouched)")
        return
    if dest.exists() and not overwrite and not force:
        print(f"[skip] {dest} (already exists; pass --force to overwrite)")
        return
    log("write", f"{dest} <- {label}", dry_run)
    if not dry_run:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")


def render_template(
    template_name: str,
    dest: Path,
    replacements: dict[str, str],
    *,
    overwrite: bool,
    force: bool,
    dry_run: bool,
) -> None:
    src = TEMPLATE_DIR / template_name
    text = src.read_text(encoding="utf-8")
    for key, value in replacements.items():
        text = text.replace(key, value)
    write_text_file(
        dest,
        text,
        overwrite=overwrite,
        force=force,
        dry_run=dry_run,
        label=template_name,
    )


def validate_ci_appendable(ci_path: Path, job_key: str) -> bool:
    """Validate that `ci_path` can safely accept a 2-space job under `jobs:`.

    Returns True if `job_key` is missing and should be appended, False if already present.
    Raises ValueError if the workflow structure cannot safely accept a trailing job.
    """
    existing = ci_path.read_text(encoding="utf-8")
    lines = existing.splitlines()
    jobs_idx = next(
        (i for i, line in enumerate(lines) if re.match(r"^jobs:\s*(#.*)?$", line)),
        None,
    )
    if jobs_idx is None:
        raise ValueError(
            f"Cannot safely append '{job_key}' to {ci_path}: top-level 'jobs:' key not found."
        )

    checked_first_job = False
    already_present = False
    job_key_re = re.compile(rf"^  {re.escape(job_key)}:\s*(#.*)?$")
    for line in lines[jobs_idx + 1 :]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith((" ", "\t")):
            raise ValueError(
                f"Cannot safely append '{job_key}' to {ci_path}: "
                f"top-level key '{line.strip()}' appears after 'jobs:'."
            )
        if not checked_first_job:
            checked_first_job = True
            if not line.startswith("  ") or line.startswith("   "):
                raise ValueError(
                    f"Cannot safely append '{job_key}' to {ci_path}: "
                    "expected 2-space job indentation."
                )
        if job_key_re.match(line):
            already_present = True

    return not already_present


def append_ci_job(
    ci_path: Path,
    job_template: str,
    job_key: str,
    *,
    ci_overwritten: bool,
    dry_run: bool,
) -> None:
    if ci_path.is_symlink():
        print(f"[skip] {ci_path} is a symlink (leaving untouched)")
        return
    job_block = (TEMPLATE_DIR / job_template).read_text(encoding="utf-8").lstrip("\n")
    if ci_overwritten or not ci_path.exists():
        log("append", f"{ci_path} += {job_template}", dry_run)
        if not dry_run:
            existing = ci_path.read_text(encoding="utf-8")
            sep = "\n\n" if existing and not existing.endswith("\n") else "\n"
            ci_path.write_text(existing + sep + job_block, encoding="utf-8")
        return

    if not validate_ci_appendable(ci_path, job_key):
        print(f"[skip] {ci_path} ({job_key} job already present)")
        return

    log("append", f"{ci_path} += {job_template}", dry_run)
    if not dry_run:
        existing = ci_path.read_text(encoding="utf-8")
        sep = "\n\n" if existing and not existing.endswith("\n") else "\n"
        ci_path.write_text(existing + sep + job_block, encoding="utf-8")


def ensure_gitignore(target_dir: Path, *, force: bool, dry_run: bool) -> None:
    gitignore = target_dir / ".gitignore"
    if gitignore.is_symlink():
        print(f"[skip] {gitignore} is a symlink (leaving untouched)")
        return
    if not gitignore.exists() or force:
        render_template(
            "gitignore.tmpl",
            gitignore,
            {},
            overwrite=True,
            force=force,
            dry_run=dry_run,
        )
        return

    lines = {
        line.strip() for line in gitignore.read_text(encoding="utf-8").splitlines()
    }
    if ".notes/" in lines or ".notes" in lines:
        print(f"[skip] {gitignore} (.notes/ already ignored)")
        return

    log("append", f"Add '.notes/' to {gitignore}", dry_run)
    if not dry_run:
        existing = gitignore.read_text(encoding="utf-8")
        prefix = "" if (not existing or existing.endswith("\n")) else "\n"
        gitignore.write_text(
            existing
            + prefix
            + "\n# Local developer notebook (never commit)\n.notes/\n",
            encoding="utf-8",
        )


def prompt_for_stack(mode: str, target_dir: Path) -> str:
    if not sys.stdin.isatty():
        raise ValueError("Missing --stack (expected: python | ts-web | universal).")
    print("=== Golden-Path Project Standardizer ===")
    print(f"Mode: {mode} | Target: {target_dir}\n")
    print("Select Project Stack:")
    print("1) python    (uv, ruff, mypy, pytest, Semgrep, Trivy)")
    print("2) ts-web    (Node 22, Biome, strict tsc, Semgrep, Trivy)")
    print("3) universal (Python + TypeScript/Web combined)")
    choice = input("Enter choice [1-3]: ").strip()
    mapping = {"1": "python", "2": "ts-web", "3": "universal"}
    if choice not in mapping:
        raise ValueError(f"Invalid choice: {choice!r}")
    return mapping[choice]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Golden-Path Project Starter & Standardizer (Solo Software Factory)."
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--new",
        metavar="PROJECT_NAME",
        help="Scaffold a brand-new repository under $PROJECTS_ROOT/<name> (or --dir)",
    )
    mode_group.add_argument(
        "--retrofit",
        metavar="PATH",
        help="Non-destructively retrofit an existing repository",
    )
    parser.add_argument(
        "path",
        nargs="?",
        help="Target path for implicit retrofit mode (default: current directory)",
    )
    parser.add_argument(
        "--stack",
        choices=["python", "ts-web", "universal"],
        help="Target project stack",
    )
    parser.add_argument(
        "--dir",
        dest="target_dir",
        help="Explicit target directory (overrides $PROJECTS_ROOT/<name> for --new)",
    )
    parser.add_argument(
        "--with-agentshield",
        action="store_true",
        help="Append pinned AgentShield config audit job to CI workflow",
    )
    parser.add_argument(
        "--with-holdout",
        action="store_true",
        help="Append base-branch-pinned Holdout E2E job to CI workflow (python/universal)",
    )
    parser.add_argument(
        "--update-ci",
        action="store_true",
        help="Overwrite existing CI, pre-commit, dependabot, and PR template on --retrofit",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview planned operations without modifying any files",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite all managed files including AGENTS.md, Makefile, docs/adr, .gitignore",
    )
    parser.add_argument(
        "--no-docs",
        action="store_true",
        help="Skip creating committed docs/ARCHITECTURE.md and docs/adr/ (useful for content/vault repos)",
    )
    parser.add_argument(
        "--no-pre-commit-install",
        action="store_true",
        help="Skip running 'pre-commit install'",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if not TEMPLATE_DIR.is_dir():
        print(f"Error: template directory missing: {TEMPLATE_DIR}", file=sys.stderr)
        return 1

    if args.new is not None:
        if args.path is not None:
            print(
                "Error: positional path cannot be combined with --new (use --dir instead).",
                file=sys.stderr,
            )
            return 1
        mode = "new"
        project_name = args.new.strip()
        if not PROJECT_NAME_RE.fullmatch(project_name):
            print(
                f"Error: invalid project name {project_name!r}. "
                "Use 1-64 alphanumeric characters, dots, hyphens, or underscores.",
                file=sys.stderr,
            )
            return 1
        target_dir = (
            Path(args.target_dir).expanduser().resolve()
            if args.target_dir
            else (DEFAULT_PROJECTS_ROOT / project_name).resolve()
        )
    else:
        if args.target_dir is not None:
            print(
                "Error: --dir can only be used with --new.",
                file=sys.stderr,
            )
            return 1
        if args.retrofit is not None and args.path is not None:
            print(
                "Error: pass either --retrofit <path> or a positional <path>, not both.",
                file=sys.stderr,
            )
            return 1
        mode = "retrofit"
        raw_target = args.retrofit or args.path or "."
        target_dir = Path(raw_target).expanduser()
        if not target_dir.is_dir():
            print(
                f"Error: target directory '{raw_target}' does not exist.",
                file=sys.stderr,
            )
            return 1
        target_dir = target_dir.resolve()
        project_name = target_dir.name

    try:
        stack = args.stack or prompt_for_stack(mode, target_dir)
    except (ValueError, EOFError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.with_holdout and stack == "ts-web":
        print(
            "Error: --with-holdout currently supports --stack python or universal only.",
            file=sys.stderr,
        )
        return 1

    npm_package_name = (
        re.sub(r"[^a-z0-9._-]+", "-", project_name.lower()).strip(".-") or "app"
    )
    architecture_section = (
        "- Temporary specs & local scratch notes: gitignored `.notes/` (never commit `.notes/` or link it in GitHub PRs/issues)."
        if args.no_docs
        else (
            "- System map: `docs/ARCHITECTURE.md`\n"
            "- Durable architectural decisions: committed `docs/adr/` (add an ADR when changing core boundaries or invariants).\n"
            "- Temporary specs & local scratch notes: gitignored `.notes/` (never commit `.notes/` or link it in GitHub PRs/issues)."
        )
    )
    replacements = {
        "__PROJECT_NAME__": project_name,
        "__PACKAGE_NAME__": npm_package_name,
        "__STACK_LABEL__": STACK_LABELS[stack],
        "__ARCHITECTURE_SECTION__": architecture_section,
    }

    ci_path = target_dir / ".github/workflows/ci.yml"
    ci_overwrite = mode == "new" or args.update_ci or args.force

    # Preflight: validate existing ci.yml BEFORE creating any files or directories
    # so a rejected --retrofit never leaves partial writes or un-gitignored .notes/.
    if not ci_overwrite and not ci_path.is_symlink() and ci_path.is_file():
        try:
            if args.with_agentshield:
                validate_ci_appendable(ci_path, "agentshield-audit")
            if args.with_holdout:
                validate_ci_appendable(ci_path, "holdout-e2e")
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    print("=== Golden-Path Project Standardizer ===")
    print(f"Mode: {mode} | Stack: {stack} | Target: {target_dir}")
    if args.dry_run:
        print("Running in --dry-run mode (no files will be modified).")

    # 1. Core directories (committed docs/adr unless --no-docs + local gitignored .notes)
    core_dirs = [
        ".",
        ".github/workflows",
        ".notes/decisions",
        ".notes/reviews",
        ".notes/knowledge",
    ]
    if not args.no_docs:
        core_dirs.insert(2, "docs/adr")
    for rel in core_dirs:
        ensure_dir(target_dir / rel, args.dry_run)

    # 2. Managed CI / Pre-commit / Dependabot / PR template files
    render_template(
        f"pre-commit.{stack}.yaml",
        target_dir / ".pre-commit-config.yaml",
        {},
        overwrite=ci_overwrite,
        force=args.force,
        dry_run=args.dry_run,
    )
    render_template(
        f"dependabot.{stack}.yml",
        target_dir / ".github/dependabot.yml",
        {},
        overwrite=ci_overwrite,
        force=args.force,
        dry_run=args.dry_run,
    )
    render_template(
        f"ci.{stack}.yml",
        ci_path,
        {},
        overwrite=ci_overwrite,
        force=args.force,
        dry_run=args.dry_run,
    )

    try:
        if args.with_agentshield:
            append_ci_job(
                ci_path,
                "ci.agentshield-job.yml",
                "agentshield-audit",
                ci_overwritten=ci_overwrite,
                dry_run=args.dry_run,
            )
        if args.with_holdout:
            append_ci_job(
                ci_path,
                "ci.holdout-job.yml",
                "holdout-e2e",
                ci_overwritten=ci_overwrite,
                dry_run=args.dry_run,
            )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    render_template(
        "pull_request_template.md",
        target_dir / ".github/pull_request_template.md",
        {},
        overwrite=ci_overwrite,
        force=args.force,
        dry_run=args.dry_run,
    )

    # 3. Repo contract, committed ADRs/Architecture, Makefile, and local .notes/
    non_destructive_templates: list[tuple[str, str]] = [
        (f"Makefile.{stack}.tmpl", "Makefile"),
        ("notes-readme.md", ".notes/README.md"),
        ("nlspec-10line.md.tmpl", ".notes/decisions/_nlspec-template.md"),
    ]
    # Avoid creating a competing generic AGENTS.md on --retrofit when CLAUDE.md already exists.
    if (
        mode == "retrofit"
        and not args.force
        and (target_dir / "CLAUDE.md").exists()
        and not (target_dir / "AGENTS.md").exists()
    ):
        print(
            f"[skip] {target_dir / 'AGENTS.md'} "
            "(CLAUDE.md already exists; pass --force to also create AGENTS.md)"
        )
    else:
        non_destructive_templates.insert(0, ("AGENTS.md.tmpl", "AGENTS.md"))

    if not args.no_docs:
        non_destructive_templates.extend(
            [
                ("docs-architecture.md.tmpl", "docs/ARCHITECTURE.md"),
                ("docs-adr-readme.md.tmpl", "docs/adr/README.md"),
                ("docs-adr-template.md.tmpl", "docs/adr/_template.md"),
            ]
        )

    for tmpl, rel_dest in non_destructive_templates:
        render_template(
            tmpl,
            target_dir / rel_dest,
            replacements,
            overwrite=False,
            force=args.force,
            dry_run=args.dry_run,
        )

    # 4. .gitignore safety check
    ensure_gitignore(target_dir, force=args.force, dry_run=args.dry_run)

    # 5. Stack starter files for --new mode only
    if mode == "new":
        ensure_dir(target_dir / "src", args.dry_run)
        ensure_dir(target_dir / "tests", args.dry_run)

        if stack in {"python", "universal"}:
            render_template(
                "pyproject.starter.toml",
                target_dir / "pyproject.toml",
                replacements,
                overwrite=False,
                force=args.force,
                dry_run=args.dry_run,
            )
            write_text_file(
                target_dir / "src/app.py",
                'def health() -> str:\n    return "ok"\n',
                overwrite=False,
                force=args.force,
                dry_run=args.dry_run,
                label="starter smoke module",
            )
            write_text_file(
                target_dir / "tests/test_smoke.py",
                "def test_smoke() -> None:\n    assert True\n",
                overwrite=False,
                force=args.force,
                dry_run=args.dry_run,
                label="starter smoke test",
            )
            if args.with_holdout:
                ensure_dir(target_dir / "tests/holdout", args.dry_run)
                write_text_file(
                    target_dir / "tests/holdout/pytest.ini",
                    "[pytest]\naddopts = -q --tb=short --no-header\n",
                    overwrite=False,
                    force=args.force,
                    dry_run=args.dry_run,
                    label="holdout pytest.ini",
                )
                write_text_file(
                    target_dir / "tests/holdout/test_holdout_smoke.py",
                    "def test_holdout_bootstrap() -> None:\n    assert True\n",
                    overwrite=False,
                    force=args.force,
                    dry_run=args.dry_run,
                    label="holdout bootstrap test",
                )

        if stack in {"ts-web", "universal"}:
            render_template(
                "package.starter.json.tmpl",
                target_dir / "package.json",
                replacements,
                overwrite=False,
                force=args.force,
                dry_run=args.dry_run,
            )
            render_template(
                "tsconfig.strict.json",
                target_dir / "tsconfig.json",
                {},
                overwrite=False,
                force=args.force,
                dry_run=args.dry_run,
            )
            render_template(
                "biome.starter.json",
                target_dir / "biome.json",
                {},
                overwrite=False,
                force=args.force,
                dry_run=args.dry_run,
            )
            write_text_file(
                target_dir / "src/index.ts",
                'export function health(): string {\n  return "ok";\n}\n',
                overwrite=False,
                force=args.force,
                dry_run=args.dry_run,
                label="starter TypeScript module",
            )
            write_text_file(
                target_dir / "tests/smoke.test.mjs",
                'import assert from "node:assert/strict";\n'
                'import test from "node:test";\n\n'
                'test("smoke", () => {\n'
                "  assert.equal(true, true);\n"
                "});\n",
                overwrite=False,
                force=args.force,
                dry_run=args.dry_run,
                label="starter Node test",
            )

    # 6. Git init & safe pre-commit registration
    if not (target_dir / ".git").exists():
        log("git", f"Initialize git repository in {target_dir}", args.dry_run)
        if not args.dry_run:
            init = subprocess.run(
                ["git", "-C", str(target_dir), "init", "-b", "main"],
                capture_output=True,
                text=True,
                check=False,
            )
            if init.returncode != 0:
                subprocess.run(
                    ["git", "-C", str(target_dir), "init"],
                    capture_output=True,
                    text=True,
                    check=True,
                )

    if not args.no_pre_commit_install:
        search_path = augmented_path()
        if shutil.which("pre-commit", path=search_path):
            log("pre-commit", f"Install hooks in {target_dir}", args.dry_run)
            if not args.dry_run:
                res = subprocess.run(
                    ["pre-commit", "install"],
                    cwd=str(target_dir),
                    env={**os.environ, "PATH": search_path},
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if res.returncode != 0:
                    detail = (res.stderr or res.stdout).strip()
                    print(
                        f"[warn] 'pre-commit install' skipped: {detail}",
                        file=sys.stderr,
                    )
        else:
            print("[warn] 'pre-commit' not found in PATH; skipping hook registration.")

    print(f"=== Done ({mode} / {stack}) ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
