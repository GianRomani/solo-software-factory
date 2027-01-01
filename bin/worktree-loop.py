#!/usr/bin/env python3
"""Thin, stdlib-only git-worktree loop runner with hard circuit breakers (Build to Delete).

Runs bounded Fleet maintenance chores or scoped tasks inside an isolated git worktree,
enforcing:
  - max iterations (--max-iterations)
  - wall-clock ceiling (--max-wall-seconds)
  - per-turn timeout (--max-turn-seconds) with process-group cleanup
  - diff-size ceiling (--max-diff-lines) including untracked files
  - consecutive identical-state no-progress detection
  - protected-path tripwire blocking governance/holdout modifications (including renames)

Exit codes:
  0 -> PASS (deterministic checks + critic passed, or --dry-run)
  2 -> CIRCUIT BREAKER / BLOCKED (stop_reason recorded in JSON receipt)
  1 -> configuration or runtime error
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
CHORES_DIR = (SCRIPT_DIR.parent / "templates" / "fleet-chores").resolve()
DEFAULT_CRITIC_SCRIPT = SCRIPT_DIR / "critic-review.py"
MAX_FEEDBACK_CHARS = 8_000
MAX_UNTRACKED_HASH_BYTES = 1_000_000
CHORE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")

PROTECTED_WORKTREE_PREFIXES = (
    ".github/workflows/",
    ".github/actions/",
    "tests/holdout/",
)
PROTECTED_WORKTREE_FILES = {
    ".pre-commit-config.yaml",
    "agents.md",
    "claude.md",
    "makefile",
    "gnumakefile",
    "pyproject.toml",
    "ruff.toml",
    ".ruff.toml",
    "pytest.ini",
    ".pytest.ini",
    "mypy.ini",
    ".mypy.ini",
    "setup.cfg",
    "tox.ini",
    "package.json",
    "tsconfig.json",
    "biome.json",
    "biome.jsonc",
    "conftest.py",
}
PROTECTED_NESTED_FILENAMES = {
    "conftest.py",
    "pytest.ini",
    ".pytest.ini",
    "ruff.toml",
    ".ruff.toml",
}

AGENT_VENDORS = {
    "claude": "anthropic",
    "codex": "openai",
    "gemini": "gemini",
    "agy": "gemini",
}

ALWAYS_STRIPPED_BUILDER_ENV = {
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "LINEAR_API_KEY",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
}

VENDOR_API_KEYS = {
    "anthropic": ("ANTHROPIC_API_KEY",),
    "openai": ("OPENAI_API_KEY",),
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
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


def resolve_default_check_cmd(repo: Path, base_ref: str | None = None) -> str:
    """Detect whether the target commit's Makefile provides check, test, or both."""
    text: str | None = None
    if base_ref:
        res = run_cmd(["git", "show", f"{base_ref}:Makefile"], repo)
        if res.returncode == 0:
            text = res.stdout
    else:
        makefile = repo / "Makefile"
        if makefile.is_file():
            text = makefile.read_text(encoding="utf-8", errors="replace")
    if text is None:
        return "make check && make test"
    has_check = bool(re.search(r"^check\s*:(?!:?=)", text, re.MULTILINE))
    has_test = bool(re.search(r"^test\s*:(?!:?=)", text, re.MULTILINE))
    if has_check and has_test:
        return "make check && make test"
    if has_check:
        return "make check"
    if has_test:
        return "make test"
    return "make check && make test"


def run_cmd(
    argv: list[str],
    cwd: Path,
    timeout: int | None = None,
    input_text: str | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Execute command in its own process group and kill the full group on timeout."""
    proc = subprocess.Popen(
        argv,
        cwd=str(cwd),
        stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        start_new_session=True,
    )
    try:
        stdout, stderr = proc.communicate(input=input_text, timeout=timeout)
    except BaseException:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        if proc.poll() is None:
            proc.wait()
        raise
    return subprocess.CompletedProcess(argv, proc.returncode, stdout, stderr)


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return cleaned[:40] or "chore"


def validate_git_ref_name(value: str | None, flag: str) -> None:
    if value is None:
        return
    if (
        not value.strip()
        or value.startswith("-")
        or ".." in value
        or any(c.isspace() for c in value)
    ):
        raise ValueError(f"Invalid {flag} ref '{value}'.")


def resolve_base_ref(repo: Path, base: str | None) -> str:
    validate_git_ref_name(base, "--base")
    candidates = [base] if base else ["main", "master", "HEAD"]
    for ref in candidates:
        if not ref:
            continue
        res = run_cmd(["git", "rev-parse", "--verify", "--quiet", ref], repo)
        if res.returncode == 0:
            return ref
    raise RuntimeError(
        f"Could not resolve base git ref in {repo} (tried: {candidates})."
    )


def load_task_prompt(
    chore: str | None,
    prompt_file: str | None,
    prompt_text: str | None,
    extra_context: str | None,
) -> tuple[str, str]:
    sources = [bool(chore), bool(prompt_file), bool(prompt_text)]
    if sum(sources) != 1:
        raise ValueError("Provide exactly one of --chore, --prompt-file, or --prompt.")

    if chore:
        if not CHORE_NAME_RE.fullmatch(chore) or chore.lower() == "readme":
            raise ValueError(
                f"Invalid chore name '{chore}'. Must match [a-z0-9][a-z0-9_-]* and not be 'readme'."
            )
        candidate = (CHORES_DIR / f"{chore}.md").resolve()
        if candidate.parent != CHORES_DIR or not candidate.is_file():
            available = sorted(
                p.stem for p in CHORES_DIR.glob("*.md") if p.name != "README.md"
            )
            raise FileNotFoundError(
                f"Unknown chore '{chore}'. Available chores in {CHORES_DIR}: {', '.join(available)}"
            )
        label = chore
        body = candidate.read_text(encoding="utf-8").strip()
    elif prompt_file:
        p = Path(prompt_file)
        if not p.is_file():
            raise FileNotFoundError(f"Prompt file not found: {p}")
        label = slugify(p.stem)
        body = p.read_text(encoding="utf-8").strip()
    else:
        assert prompt_text is not None
        label = "adhoc"
        body = prompt_text.strip()

    if extra_context:
        body = f"{body}\n\n## Additional Task Context\n{extra_context.strip()}"
    return label, body


def detect_agent(requested: str, custom_cmd: str | None) -> tuple[str, list[str]]:
    if requested == "custom":
        if not custom_cmd or not shlex.split(custom_cmd):
            raise ValueError("--agent custom requires a non-empty --agent-cmd.")
        return "custom", shlex.split(custom_cmd)

    if requested == "auto":
        search_path = augmented_path()
        for name in ("claude", "codex", "gemini", "agy"):
            if shutil.which(name, path=search_path):
                requested = name
                break
        else:
            return "none", []

    if requested == "claude":
        return "claude", [
            "claude",
            "-p",
            "--output-format",
            "text",
            "--permission-mode",
            "acceptEdits",
        ]
    if requested == "codex":
        return "codex", [
            "codex",
            "-a",
            "never",
            "exec",
            "--sandbox",
            "workspace-write",
            "-",
        ]
    if requested == "gemini":
        return "gemini", [
            "gemini",
            "--approval-mode",
            "auto_edit",
            "--output-format",
            "text",
            "-p",
            "",
        ]
    if requested == "agy":
        return "agy", [
            "agy",
            "--no-server",
            "--sandbox",
            "--mode",
            "auto",
            "--output-format",
            "text",
        ]
    raise ValueError(f"Unsupported agent backend: {requested}")


def is_protected_worktree_path(rel_path: str) -> bool:
    norm = rel_path.removeprefix("./").lower()
    if norm.startswith(PROTECTED_WORKTREE_PREFIXES) or norm in PROTECTED_WORKTREE_FILES:
        return True
    return Path(norm).name in PROTECTED_NESTED_FILENAMES


def _hash_untracked_file(path: Path) -> tuple[str, int]:
    """Stream-hash an untracked file without OOMing on large binaries."""
    hasher = hashlib.sha256()
    size = 0
    lines = 0
    is_binary = False
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65_536)
            if not chunk:
                break
            hasher.update(chunk)
            if not is_binary and size < MAX_UNTRACKED_HASH_BYTES:
                if b"\0" in chunk:
                    is_binary = True
                else:
                    lines += chunk.count(b"\n")
            size += len(chunk)
    if size > 0 and not is_binary and lines == 0:
        lines = 1
    return hasher.hexdigest(), (1 if is_binary else lines)


def compute_worktree_state(worktree: Path, base_sha: str) -> tuple[str, int, list[str]]:
    """Return (state_sha256, changed_lines_count, changed_paths) including renames & untracked files."""
    worktree_resolved = worktree.resolve()
    git_prefix = ["git", "-c", "core.quotepath=false"]
    status_res = run_cmd(
        [*git_prefix, "status", "--porcelain", "-uall", "-z"], worktree
    )
    diff_res = run_cmd(
        [*git_prefix, "diff", "--no-color", "--no-renames", base_sha, "--"], worktree
    )
    cached_diff_res = run_cmd(
        [*git_prefix, "diff", "--cached", "--no-color", "--no-renames", base_sha, "--"],
        worktree,
    )
    names_res = run_cmd(
        [*git_prefix, "diff", "--name-only", "--no-renames", "-z", base_sha, "--"],
        worktree,
    )
    cached_names_res = run_cmd(
        [
            *git_prefix,
            "diff",
            "--cached",
            "--name-only",
            "--no-renames",
            "-z",
            base_sha,
            "--",
        ],
        worktree,
    )
    if (
        status_res.returncode != 0
        or diff_res.returncode != 0
        or cached_diff_res.returncode != 0
        or names_res.returncode != 0
        or cached_names_res.returncode != 0
    ):
        raise RuntimeError(
            f"git status/diff failed in {worktree}: {status_res.stderr.strip()} {diff_res.stderr.strip()}"
        )

    changed_paths: set[str] = {
        n.removeprefix("./")
        for n in [*names_res.stdout.split("\0"), *cached_names_res.stdout.split("\0")]
        if n
    }
    untracked_parts: list[str] = []
    untracked_lines = 0
    raw_entries = status_res.stdout.split("\0")
    i = 0
    while i < len(raw_entries):
        entry = raw_entries[i]
        i += 1
        if not entry:
            continue
        code = entry[:2]
        rel = entry[3:].removeprefix("./")
        if rel:
            changed_paths.add(rel)
        # Renamed/copied entries have an extra NUL-terminated original path: record BOTH!
        if code[0] in {"R", "C"} or code[1] in {"R", "C"}:
            if i < len(raw_entries) and raw_entries[i]:
                changed_paths.add(raw_entries[i].removeprefix("./"))
            i += 1
            continue
        if code == "??":
            p = worktree / rel
            if p.is_symlink():
                untracked_parts.append(f"SYMLINK:{rel}->{os.readlink(p)}")
                untracked_lines += 1
                continue
            try:
                resolved = p.resolve()
                resolved.relative_to(worktree_resolved)
            except (OSError, ValueError):
                continue
            if resolved.is_file():
                try:
                    file_hash, file_lines = _hash_untracked_file(resolved)
                except OSError:
                    file_hash, file_lines = "err", 0
                untracked_parts.append(f"FILE:{rel}:{file_hash}")
                untracked_lines += file_lines

    def _count_diff_lines(text: str) -> int:
        return sum(
            1
            for line in text.splitlines()
            if (line.startswith("+") and not line.startswith("+++"))
            or (line.startswith("-") and not line.startswith("---"))
        )

    diff_lines = max(
        _count_diff_lines(diff_res.stdout),
        _count_diff_lines(cached_diff_res.stdout),
    )
    total_changed_lines = diff_lines + untracked_lines

    payload = "\n".join(
        [status_res.stdout, diff_res.stdout, cached_diff_res.stdout, *untracked_parts]
    )
    digest = hashlib.sha256(payload.encode("utf-8", errors="replace")).hexdigest()
    return digest, total_changed_lines, sorted(changed_paths)


def truncate_feedback(text: str, limit: int = MAX_FEEDBACK_CHARS) -> str:
    cleaned = text.strip().replace("```", "` ` `")
    if len(cleaned) <= limit:
        return cleaned
    return "... [earlier output truncated] ...\n" + cleaned[-limit:]


def build_iteration_prompt(
    base_prompt: str,
    iteration: int,
    max_iterations: int,
    check_cmd: str,
    max_diff_lines: int,
    last_feedback: str | None,
) -> str:
    sections = [
        f"## Loop Iteration {iteration}/{max_iterations}",
        "You are operating inside an isolated git worktree.",
        f"- Keep total diff under {max_diff_lines} changed lines.",
        f"- Deterministic gate that must exit 0: `{check_cmd}`.",
        "- Never weaken assertions, skip tests, or disable linters to pass.",
        "- Do not commit or push; the outer harness handles git commit/PR after checks pass.",
        "",
        "## Task Instructions",
        base_prompt,
    ]
    if last_feedback:
        sections.extend(
            [
                "",
                "## Previous Gate / Critic Feedback (Fix These Specific Issues)",
                "```text",
                truncate_feedback(last_feedback),
                "```",
            ]
        )
    return "\n".join(sections)


def sanitized_builder_env(
    agent_name: str, iteration: int, worktree: Path
) -> dict[str, str]:
    """Strip unrelated tokens and other vendors' API keys from builder subprocess env."""
    keep_vendor = AGENT_VENDORS.get(agent_name)
    blocked = set(ALWAYS_STRIPPED_BUILDER_ENV)
    for vendor, keys in VENDOR_API_KEYS.items():
        if vendor != keep_vendor:
            blocked.update(keys)
    env = {k: v for k, v in os.environ.items() if k not in blocked}
    env["PATH"] = augmented_path(env.get("PATH"))
    env["SF_ITERATION"] = str(iteration)
    env["SF_WORKTREE"] = str(worktree)
    return env


def sanitized_check_env() -> dict[str, str]:
    """Strip all cloud/tracker/LLM secrets before running builder-edited code/tests."""
    blocked = set(ALWAYS_STRIPPED_BUILDER_ENV)
    for keys in VENDOR_API_KEYS.values():
        blocked.update(keys)
    env = {k: v for k, v in os.environ.items() if k not in blocked}
    env["PATH"] = augmented_path(env.get("PATH"))
    return env


def invoke_builder(
    agent_name: str,
    agent_argv: list[str],
    prompt: str,
    worktree: Path,
    timeout: float,
    model: str | None,
    iteration: int,
) -> subprocess.CompletedProcess[str]:
    argv = list(agent_argv)
    int_timeout = max(1, int(timeout))
    stdin_payload: str | None = prompt
    if agent_name == "agy":
        argv.extend(["--print-timeout", f"{max(1, int_timeout - 2)}s"])
        if model:
            argv.extend(["--model", model])
        argv.extend(["--print", prompt])
        stdin_payload = None
    elif agent_name == "codex" and model:
        argv = [*argv[:-1], "--model", model, "-"]
    elif agent_name == "gemini" and model:
        argv = [*argv[:-2], "--model", model, "-p", ""]
    elif agent_name == "claude" and model:
        argv.extend(["--model", model])

    env = sanitized_builder_env(agent_name, iteration, worktree)
    return run_cmd(
        argv, cwd=worktree, timeout=int_timeout, input_text=stdin_payload, env=env
    )


def run_check_gate(
    check_cmd: str, worktree: Path, timeout: float
) -> tuple[bool, bool, str]:
    """Return (passed, timed_out, output)."""
    try:
        res = run_cmd(
            ["/bin/sh", "-c", check_cmd],
            cwd=worktree,
            timeout=max(1, int(timeout)),
            env=sanitized_check_env(),
        )
    except subprocess.TimeoutExpired:
        return (
            False,
            True,
            f"Check command timed out after {int(timeout)}s: {check_cmd}",
        )
    combined = "\n".join(part for part in (res.stdout, res.stderr) if part.strip())
    return res.returncode == 0, False, combined


def is_agy_headless_denial(stdout: str, stderr: str) -> bool:
    """Detect agy's silent exit-0 permission refusal without false-positives on quoted prose."""
    out_lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    err_lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    if out_lines and out_lines[0].startswith("agy: no output produced"):
        return True
    return not out_lines and any(
        line.startswith("agy: no output produced") for line in err_lines
    )


def run_spec_preflight_gate(
    prompt_file: Path,
    repo: Path,
    avoid_vendor: str | None,
    timeout: float,
    critic_model: str | None = None,
    lint_only: bool = False,
) -> tuple[str, str]:
    """Run deterministic lint + optional read-only Blind Implementer audit before worktree creation."""
    critic_env = {**os.environ, "PATH": augmented_path()}
    if critic_model == "":
        critic_env.pop("CRITIC_MODEL", None)
    argv = [
        sys.executable,
        str(DEFAULT_CRITIC_SCRIPT),
        "--audit-spec",
        str(prompt_file.resolve()),
        "--timeout",
        str(max(1, int(timeout))),
    ]
    if lint_only:
        argv.append("--dry-run")
    else:
        if avoid_vendor:
            argv.extend(["--avoid-vendor", avoid_vendor])
        if critic_model:
            argv.extend(["--model", critic_model])
    try:
        res = run_cmd(argv, cwd=repo, timeout=max(1, int(timeout)), env=critic_env)
    except subprocess.TimeoutExpired:
        return "timeout", f"Spec preflight audit timed out after {int(timeout)}s"

    combined = "\n".join(part for part in (res.stdout, res.stderr) if part.strip())
    if res.returncode == 0:
        return "passed", combined
    if res.returncode == 2:
        return "blocked", combined
    return "error", f"Spec preflight error (exit {res.returncode}): {combined}"


def run_critic_gate(
    critic_cmd: str | None,
    worktree: Path,
    base_ref: str,
    avoid_vendor: str | None,
    timeout: float,
    critic_model: str | None = None,
    fail_on_protected: bool = False,
) -> tuple[str, str]:
    """Return (status: 'passed'|'blocked'|'timeout'|'error', output)."""
    critic_env = {**os.environ, "PATH": augmented_path()}
    if critic_model == "":
        critic_env.pop("CRITIC_MODEL", None)
    try:
        if critic_cmd:
            res = run_cmd(
                ["/bin/sh", "-c", critic_cmd],
                cwd=worktree,
                timeout=max(1, int(timeout)),
                env=critic_env,
            )
        else:
            argv = [
                sys.executable,
                str(DEFAULT_CRITIC_SCRIPT),
                "--repo",
                str(worktree),
                "--base",
                base_ref,
                "--timeout",
                str(max(1, int(timeout))),
            ]
            if avoid_vendor:
                argv.extend(["--avoid-vendor", avoid_vendor])
            if critic_model:
                argv.extend(["--model", critic_model])
            if fail_on_protected:
                argv.append("--fail-on-protected")
            res = run_cmd(
                argv, cwd=worktree, timeout=max(1, int(timeout)), env=critic_env
            )
    except subprocess.TimeoutExpired:
        return "timeout", f"Critic timed out after {int(timeout)}s"

    combined = "\n".join(part for part in (res.stdout, res.stderr) if part.strip())
    if res.returncode == 0:
        return "passed", combined
    if res.returncode == 2:
        return "blocked", combined
    return "error", f"Critic runtime error (exit {res.returncode}): {combined}"


def create_draft_pr(
    worktree: Path,
    branch: str,
    base_ref: str,
    chore_label: str,
    changed_paths: list[str],
    allow_protected_paths: bool,
    receipt: dict[str, Any],
    base_sha: str | None = None,
) -> tuple[bool, str]:
    if base_ref == "HEAD":
        return (
            False,
            "Cannot open PR against detached/implicit HEAD; pass --base <branch>.",
        )

    pr_env = {**os.environ, "PATH": augmented_path()}
    commit_msg = f"chore(fleet): {slugify(chore_label)}"
    if changed_paths:
        # Stage ONLY verified paths that still exist on disk or remain tracked in the index
        # (paths already deleted via `git rm` / `git mv` / commit are already staged/committed).
        tracked_res = run_cmd(
            [
                "git",
                "-c",
                "core.quotepath=false",
                "ls-files",
                "-z",
                "--",
                *changed_paths,
            ],
            worktree,
        )
        tracked_set = {
            p.removeprefix("./") for p in tracked_res.stdout.split("\0") if p
        }
        stageable = [
            p
            for p in changed_paths
            if (worktree / p).exists()
            or (worktree / p).is_symlink()
            or p in tracked_set
        ]
        if stageable:
            add_res = run_cmd(["git", "add", "--", *stageable], worktree)
            if add_res.returncode != 0:
                return False, f"git add failed: {add_res.stderr.strip()}"

        staged_res = run_cmd(
            [
                "git",
                "-c",
                "core.quotepath=false",
                "diff",
                "--cached",
                "--name-only",
                "--no-renames",
                "-z",
                "--",
            ],
            worktree,
        )
        staged_paths = [
            p.removeprefix("./") for p in staged_res.stdout.split("\0") if p
        ]
        if staged_paths:
            if not allow_protected_paths:
                bad_protected = [
                    p for p in staged_paths if is_protected_worktree_path(p)
                ]
                if bad_protected:
                    return (
                        False,
                        f"Refusing to commit protected staged paths: {', '.join(bad_protected)}",
                    )
            unexpected = set(staged_paths) - set(changed_paths)
            if unexpected:
                return (
                    False,
                    f"Refusing to commit unverified staged paths: {', '.join(sorted(unexpected))}",
                )
            commit_res = run_cmd(
                ["git", "commit", "-m", commit_msg], worktree, env=pr_env
            )
            if commit_res.returncode != 0:
                return False, f"git commit failed: {commit_res.stderr.strip()}"

    compare_ref = base_sha or base_ref
    ahead_res = run_cmd(
        ["git", "rev-list", "--count", f"{compare_ref}..HEAD"], worktree
    )
    if ahead_res.returncode != 0 or ahead_res.stdout.strip() == "0":
        return False, "No commits ahead of base branch to open a PR."

    # Enforce invariants at the push sink across all commits in compare_ref..HEAD
    # (catches files committed directly by the builder or check_cmd).
    committed_res = run_cmd(
        [
            "git",
            "-c",
            "core.quotepath=false",
            "diff",
            "--name-only",
            "--no-renames",
            "-z",
            compare_ref,
            "HEAD",
            "--",
        ],
        worktree,
    )
    if committed_res.returncode != 0:
        return (
            False,
            f"Failed to verify committed diff before push: {committed_res.stderr.strip()}",
        )
    committed_paths = [
        p.removeprefix("./") for p in committed_res.stdout.split("\0") if p
    ]
    if not allow_protected_paths:
        bad_committed = [p for p in committed_paths if is_protected_worktree_path(p)]
        if bad_committed:
            return (
                False,
                f"Refusing to push protected committed paths: {', '.join(bad_committed)}",
            )
    unexpected_committed = set(committed_paths) - set(changed_paths)
    if unexpected_committed:
        return (
            False,
            f"Refusing to push unverified committed paths: {', '.join(sorted(unexpected_committed))}",
        )

    push_res = run_cmd(["git", "push", "-u", "origin", branch], worktree, env=pr_env)
    if push_res.returncode != 0:
        return False, f"git push failed: {push_res.stderr.strip()}"

    pr_base = base_ref.removeprefix("origin/")
    body = (
        f"# Pull Request\n\n"
        f"## Description\nAutomated Fleet chore (`{slugify(chore_label)}`) executed in an isolated worktree.\n\n"
        f"## Verification\n"
        f"- Iterations: {receipt['iterations']}\n"
        f"- Changed files: {len(changed_paths)} | Changed lines: {receipt['diff_lines']}\n"
        f"- Check command: `{receipt['check_cmd']}` (PASS)\n"
        f"- Critic gate: `{receipt['critic_status']}`\n"
    )
    try:
        pr_res = run_cmd(
            [
                "gh",
                "pr",
                "create",
                "--draft",
                "--base",
                pr_base,
                "--head",
                branch,
                "--title",
                commit_msg,
                "--body",
                body,
            ],
            worktree,
            env=pr_env,
        )
    except FileNotFoundError as exc:
        run_cmd(["git", "push", "origin", "--delete", branch], worktree, env=pr_env)
        return False, f"gh CLI not found in PATH: {exc}"
    if pr_res.returncode != 0:
        # Avoid leaving an orphaned remote branch when PR creation fails.
        run_cmd(["git", "push", "origin", "--delete", branch], worktree, env=pr_env)
        return False, f"gh pr create failed: {pr_res.stderr.strip()}"
    return True, pr_res.stdout.strip()


def cleanup_worktree(
    repo: Path, worktree: Path, branch: str, delete_branch: bool
) -> list[str]:
    warnings: list[str] = []
    rm_res = run_cmd(["git", "worktree", "remove", "--force", str(worktree)], repo)
    if rm_res.returncode != 0 and worktree.exists():
        shutil.rmtree(worktree, ignore_errors=True)
        run_cmd(["git", "worktree", "prune"], repo)
        if worktree.exists():
            warnings.append(
                f"Failed to remove worktree {worktree}: {rm_res.stderr.strip()}"
            )
    if delete_branch:
        br_res = run_cmd(["git", "branch", "-D", branch], repo)
        if br_res.returncode != 0:
            warnings.append(
                f"Failed to delete branch {branch}: {br_res.stderr.strip()}"
            )
    return warnings


def write_receipt(receipt: dict[str, Any], receipt_path: str | None) -> None:
    rendered = json.dumps(receipt, indent=2)
    if receipt_path:
        p = Path(receipt_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


def remaining_wall_seconds(start_time: float, max_wall_seconds: int) -> float:
    return max_wall_seconds - (time.monotonic() - start_time)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a bounded agent chore inside an isolated git worktree with circuit breakers."
    )
    parser.add_argument(
        "--repo", default=".", help="Target git repository (default: .)"
    )
    parser.add_argument(
        "--base", default=None, help="Base git ref (default: auto main/master/HEAD)"
    )
    parser.add_argument("--branch", default=None, help="Branch name for the worktree")
    parser.add_argument(
        "--chore", default=None, help="Chore preset name under templates/fleet-chores/"
    )
    parser.add_argument(
        "--prompt-file", default=None, help="Path to task/spec prompt markdown"
    )
    parser.add_argument("--prompt", default=None, help="Inline task prompt string")
    parser.add_argument(
        "--context",
        default=None,
        help="Optional extra context appended to the chore prompt",
    )

    parser.add_argument(
        "--agent",
        default="auto",
        choices=["auto", "claude", "codex", "gemini", "agy", "custom"],
        help="Builder agent CLI backend (default: auto)",
    )
    parser.add_argument(
        "--agent-cmd", default=None, help="Custom builder command (with --agent custom)"
    )
    parser.add_argument(
        "--model", default=None, help="Optional model override for the builder agent"
    )
    parser.add_argument(
        "--check-cmd",
        default=None,
        help="Deterministic gate command (default: auto-detected from Makefile, e.g. 'make check && make test' or 'make check')",
    )
    critic_group = parser.add_mutually_exclusive_group()
    critic_group.add_argument(
        "--critic-cmd",
        default=None,
        help="Optional custom critic command (0=PASS, 2=BLOCK)",
    )
    critic_group.add_argument(
        "--skip-critic",
        action="store_true",
        help="Skip critic gate (forbidden with --open-pr)",
    )
    parser.add_argument(
        "--skip-spec-check",
        action="store_true",
        help="Skip pre-worktree spec lint & blind-implementer audit for --prompt-file",
    )
    parser.add_argument(
        "--avoid-vendor",
        default=None,
        choices=["", "gemini", "anthropic", "openai"],
        help="Vendor to avoid in critic-review.py (default: auto-derived from builder agent)",
    )
    parser.add_argument(
        "--critic-model",
        default=None,
        help="Optional model override passed to critic-review.py (pass '' to clear CRITIC_MODEL)",
    )

    parser.add_argument(
        "--max-iterations",
        type=int,
        default=5,
        help="Hard iteration ceiling (default: 5)",
    )
    parser.add_argument(
        "--max-wall-seconds",
        type=int,
        default=900,
        help="Hard wall-clock ceiling in seconds (default: 900)",
    )
    parser.add_argument(
        "--max-turn-seconds",
        type=int,
        default=300,
        help="Per-turn timeout in seconds (default: 300)",
    )
    parser.add_argument(
        "--max-diff-lines",
        type=int,
        default=600,
        help="Hard changed-lines ceiling (default: 600)",
    )
    parser.add_argument(
        "--allow-empty-diff",
        action="store_true",
        help="Allow PASS when chore requires zero edits",
    )
    parser.add_argument(
        "--allow-protected-paths",
        action="store_true",
        help="Allow edits to protected governance/holdout files (blocked by default)",
    )

    parser.add_argument(
        "--open-pr",
        action="store_true",
        help="Commit verified files, push, and open a DRAFT PR after checks + critic pass",
    )
    parser.add_argument(
        "--keep-worktree",
        action="store_true",
        help="Preserve the worktree directory on exit",
    )
    parser.add_argument(
        "--receipt", default=None, help="Optional path to save JSON run receipt"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate config and print plan without creating worktree",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if (
        args.max_iterations < 1
        or args.max_wall_seconds < 1
        or args.max_turn_seconds < 1
        or args.max_diff_lines < 1
    ):
        print(
            "Error: circuit breaker limits must be positive integers.", file=sys.stderr
        )
        return 1

    if args.open_pr and args.skip_critic:
        print(
            "Error: --open-pr cannot be combined with --skip-critic "
            "(both deterministic checks and critic must pass before opening a PR).",
            file=sys.stderr,
        )
        return 1

    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        print(f"Error: repository directory not found: {repo}", file=sys.stderr)
        return 1

    if run_cmd(["git", "rev-parse", "--is-inside-work-tree"], repo).returncode != 0:
        print(f"Error: {repo} is not inside a git repository.", file=sys.stderr)
        return 1

    try:
        validate_git_ref_name(args.branch, "--branch")
        base_ref = resolve_base_ref(repo, args.base)
        base_sha = run_cmd(
            ["git", "rev-parse", "--verify", base_ref], repo
        ).stdout.strip()
        chore_label, base_prompt = load_task_prompt(
            args.chore, args.prompt_file, args.prompt, args.context
        )
        agent_name, agent_argv = detect_agent(args.agent, args.agent_cmd)
    except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    avoid_vendor = (
        args.avoid_vendor
        if args.avoid_vendor is not None
        else os.environ.get("CRITIC_AVOID_VENDOR", AGENT_VENDORS.get(agent_name, ""))
    )

    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    nonce = uuid.uuid4().hex[:6]
    branch = args.branch or f"chore/fleet-{slugify(chore_label)}-{ts}-{nonce}"

    check_cmd = args.check_cmd or resolve_default_check_cmd(repo, base_ref)

    receipt: dict[str, Any] = {
        "schema_version": 1,
        "repo": str(repo),
        "base_ref": base_ref,
        "branch": branch,
        "worktree_path": None,
        "chore": chore_label,
        "agent": agent_name,
        "avoid_vendor": avoid_vendor or None,
        "check_cmd": check_cmd,
        "spec_audit_status": (
            "pending" if (args.prompt_file and not args.skip_spec_check) else "skipped"
        ),
        "critic_status": "skipped" if args.skip_critic else "pending",
        "limits": {
            "max_iterations": args.max_iterations,
            "max_wall_seconds": args.max_wall_seconds,
            "max_turn_seconds": args.max_turn_seconds,
            "max_diff_lines": args.max_diff_lines,
        },
        "status": "dry_run" if args.dry_run else "running",
        "stop_reason": None,
        "iterations": 0,
        "diff_lines": 0,
        "elapsed_seconds": 0.0,
        "history": [],
        "pr_url": None,
        "cleanup_warnings": [],
    }

    if args.prompt_file and not args.skip_spec_check:
        lint_only = bool(args.dry_run or args.skip_critic)
        spec_status, spec_output = run_spec_preflight_gate(
            Path(args.prompt_file),
            repo,
            avoid_vendor or None,
            min(args.max_turn_seconds, args.max_wall_seconds),
            critic_model=args.critic_model,
            lint_only=lint_only,
        )
        receipt["spec_audit_status"] = spec_status
        if spec_status == "blocked":
            receipt["status"] = "blocked"
            receipt["stop_reason"] = "spec_audit_blocked"
            receipt["spec_audit_output"] = spec_output[:MAX_FEEDBACK_CHARS]
            print(spec_output, file=sys.stderr)
            write_receipt(receipt, args.receipt)
            return 2
        if spec_status != "passed":
            receipt["status"] = "error"
            receipt["stop_reason"] = f"spec_audit_{spec_status}"
            receipt["spec_audit_output"] = spec_output[:MAX_FEEDBACK_CHARS]
            print(spec_output, file=sys.stderr)
            write_receipt(receipt, args.receipt)
            return 1

    if args.dry_run:
        receipt["prompt_chars"] = len(base_prompt)
        write_receipt(receipt, args.receipt)
        return 0

    if agent_name == "none":
        print(
            "Error: No builder agent CLI (claude/codex/gemini/agy) found on PATH. "
            "Pass --agent custom --agent-cmd '<cmd>' or install a supported CLI.",
            file=sys.stderr,
        )
        return 1

    wt_parent = Path(tempfile.mkdtemp(prefix="sf-wt-"))
    worktree = wt_parent / f"{slugify(repo.name)}-{slugify(chore_label)}-{nonce}"
    receipt["worktree_path"] = str(worktree)

    wt_res = run_cmd(
        ["git", "worktree", "add", "-b", branch, str(worktree), base_ref], repo
    )
    if wt_res.returncode != 0:
        shutil.rmtree(wt_parent, ignore_errors=True)
        print(f"Error creating worktree: {wt_res.stderr.strip()}", file=sys.stderr)
        return 1

    start_time = time.monotonic()
    prev_state_key: str | None = None
    last_feedback: str | None = None
    last_failure_kind: str | None = None
    exit_code = 2
    delete_branch_on_cleanup = True

    def _handle_sigterm(_signum: int, _frame: Any) -> None:
        receipt["status"] = "stopped"
        receipt["stop_reason"] = "sigterm"
        raise SystemExit(2)

    prev_sigterm = signal.signal(signal.SIGTERM, _handle_sigterm)

    def _stop(reason: str, status: str = "stopped", code: int = 2) -> None:
        nonlocal exit_code
        receipt["status"] = status
        receipt["stop_reason"] = reason
        exit_code = code

    def _record_retry_or_stop(
        entry: dict[str, Any],
        event: str,
        state_key: str,
        feedback: str,
        stop_reason: str = "no_progress",
    ) -> bool:
        """Record a retryable failure; returns True if circuit breaker halted the loop."""
        nonlocal prev_state_key, last_feedback, last_failure_kind
        entry["event"] = event
        receipt["history"].append(entry)
        last_failure_kind = event
        if prev_state_key is not None and state_key == prev_state_key:
            _stop(stop_reason)
            return True
        prev_state_key = state_key
        last_feedback = feedback
        return False

    try:
        for iteration in range(1, args.max_iterations + 1):
            rem = remaining_wall_seconds(start_time, args.max_wall_seconds)
            if rem <= 0:
                _stop("max_wall_seconds")
                break

            receipt["iterations"] = iteration
            turn_budget = min(float(args.max_turn_seconds), rem)
            wall_capped = rem < args.max_turn_seconds

            prompt = build_iteration_prompt(
                base_prompt=base_prompt,
                iteration=iteration,
                max_iterations=args.max_iterations,
                check_cmd=check_cmd,
                max_diff_lines=args.max_diff_lines,
                last_feedback=last_feedback,
            )

            try:
                agent_res = invoke_builder(
                    agent_name=agent_name,
                    agent_argv=agent_argv,
                    prompt=prompt,
                    worktree=worktree,
                    timeout=turn_budget,
                    model=args.model,
                    iteration=iteration,
                )
            except FileNotFoundError as exc:
                _stop(f"agent_not_found: {exc}", status="error", code=1)
                break
            except subprocess.TimeoutExpired:
                reason = (
                    "max_wall_seconds"
                    if (
                        wall_capped
                        or remaining_wall_seconds(start_time, args.max_wall_seconds)
                        <= 0
                    )
                    else "turn_timeout"
                )
                receipt["history"].append({"iteration": iteration, "event": reason})
                _stop(reason)
                break

            state_hash, diff_lines, changed_paths = compute_worktree_state(
                worktree, base_sha
            )
            receipt["diff_lines"] = diff_lines

            protected_hits = [p for p in changed_paths if is_protected_worktree_path(p)]
            if protected_hits and not args.allow_protected_paths:
                receipt["history"].append(
                    {
                        "iteration": iteration,
                        "state_sha256": state_hash,
                        "diff_lines": diff_lines,
                        "protected_paths": protected_hits,
                        "event": "protected_path_blocked",
                    }
                )
                _stop("protected_path_modified")
                break

            if diff_lines > args.max_diff_lines:
                receipt["history"].append(
                    {
                        "iteration": iteration,
                        "state_sha256": state_hash,
                        "diff_lines": diff_lines,
                        "event": "max_diff_lines_exceeded",
                    }
                )
                _stop("max_diff_lines")
                break

            entry: dict[str, Any] = {
                "iteration": iteration,
                "agent_exit": agent_res.returncode,
                "state_sha256": state_hash,
                "diff_lines": diff_lines,
                "changed_files": len(changed_paths),
            }
            silent_headless_denial = agent_name == "agy" and is_agy_headless_denial(
                agent_res.stdout or "", agent_res.stderr or ""
            )
            if agent_res.returncode != 0 or silent_headless_denial:
                err_msg = "\n".join(
                    part
                    for part in (
                        (agent_res.stderr or "").strip(),
                        (agent_res.stdout or "").strip(),
                    )
                    if part
                )
                if err_msg:
                    entry["agent_error"] = err_msg[:300]
                fail_code = (
                    "headless_denied"
                    if silent_headless_denial
                    else str(agent_res.returncode)
                )
                if _record_retry_or_stop(
                    entry,
                    "agent_failed",
                    f"{state_hash}:agent_failed:{fail_code}",
                    f"Builder failed ({fail_code}):\n{err_msg}",
                ):
                    break
                continue
            if agent_res.stdout.strip():
                entry["agent_summary"] = agent_res.stdout.strip()[-400:]

            rem = remaining_wall_seconds(start_time, args.max_wall_seconds)
            if rem <= 0:
                _stop("max_wall_seconds")
                break

            check_budget = min(float(args.max_turn_seconds), rem)
            check_ok, check_timed_out, check_out = run_check_gate(
                check_cmd, worktree, timeout=check_budget
            )
            if check_timed_out:
                reason = (
                    "max_wall_seconds"
                    if remaining_wall_seconds(start_time, args.max_wall_seconds) <= 0
                    else "turn_timeout"
                )
                receipt["history"].append(
                    {
                        "iteration": iteration,
                        "state_sha256": state_hash,
                        "event": f"check_{reason}",
                    }
                )
                _stop(reason)
                break

            entry["check_ok"] = check_ok

            # Re-verify worktree invariants AFTER check_cmd (which executes builder-edited code/tests).
            post_hash, post_diff_lines, post_changed_paths = compute_worktree_state(
                worktree, base_sha
            )
            state_hash = post_hash
            diff_lines = post_diff_lines
            changed_paths = post_changed_paths
            receipt["diff_lines"] = diff_lines
            entry["state_sha256"] = state_hash
            entry["diff_lines"] = diff_lines
            entry["changed_files"] = len(changed_paths)

            post_protected = [p for p in changed_paths if is_protected_worktree_path(p)]
            if post_protected and not args.allow_protected_paths:
                entry["protected_paths"] = post_protected
                entry["event"] = "post_check_protected_path_blocked"
                receipt["history"].append(entry)
                _stop("protected_path_modified")
                break

            if diff_lines > args.max_diff_lines:
                entry["event"] = "post_check_max_diff_lines_exceeded"
                receipt["history"].append(entry)
                _stop("max_diff_lines")
                break

            state_key = f"{state_hash}:{check_ok}"

            if not check_ok:
                if _record_retry_or_stop(
                    entry,
                    "check_failed",
                    state_key,
                    f"Deterministic check failed (`{check_cmd}`):\n{check_out}",
                ):
                    break
                continue

            if diff_lines == 0 and not changed_paths and not args.allow_empty_diff:
                if _record_retry_or_stop(
                    entry,
                    "empty_diff",
                    state_key,
                    "Checks passed, but no repository changes were produced.",
                ):
                    break
                continue

            if not args.skip_critic:
                rem = remaining_wall_seconds(start_time, args.max_wall_seconds)
                if rem <= 0:
                    _stop("max_wall_seconds")
                    break
                critic_budget = min(float(args.max_turn_seconds), rem)
                critic_status, critic_out = run_critic_gate(
                    critic_cmd=args.critic_cmd,
                    worktree=worktree,
                    base_ref=base_sha,
                    avoid_vendor=avoid_vendor or None,
                    timeout=critic_budget,
                    critic_model=args.critic_model,
                    fail_on_protected=not args.allow_protected_paths,
                )
                entry["critic_status"] = critic_status
                if critic_status == "timeout":
                    reason = (
                        "max_wall_seconds"
                        if remaining_wall_seconds(start_time, args.max_wall_seconds)
                        <= 0
                        else "turn_timeout"
                    )
                    entry["event"] = f"critic_{reason}"
                    receipt["history"].append(entry)
                    _stop(reason)
                    break
                if critic_status == "error":
                    receipt["critic_status"] = "error"
                    entry["event"] = "critic_error"
                    receipt["history"].append(entry)
                    _stop(critic_out, status="error", code=1)
                    break
                if critic_status == "blocked":
                    receipt["critic_status"] = "blocked"
                    if _record_retry_or_stop(
                        entry,
                        "critic_blocked",
                        f"{state_hash}:critic_blocked",
                        f"Critic pre-review blocked:\n{critic_out}",
                        stop_reason="critic_blocked",
                    ):
                        break
                    continue
                receipt["critic_status"] = "passed"

            entry["event"] = "passed"
            receipt["history"].append(entry)

            ahead_res = run_cmd(
                ["git", "rev-list", "--count", f"{base_sha}..HEAD"], worktree
            )
            commits_ahead = (
                int(ahead_res.stdout.strip())
                if ahead_res.returncode == 0 and ahead_res.stdout.strip().isdigit()
                else 0
            )
            has_repo_changes = (
                bool(changed_paths) or diff_lines > 0 or commits_ahead > 0
            )

            if not has_repo_changes and args.allow_empty_diff:
                _stop("no_changes_needed", status="passed", code=0)
                delete_branch_on_cleanup = True
                break

            _stop("gates_passed", status="passed", code=0)
            delete_branch_on_cleanup = False

            if args.open_pr:
                pr_ok, pr_msg = create_draft_pr(
                    worktree,
                    branch,
                    base_ref,
                    chore_label,
                    changed_paths,
                    args.allow_protected_paths,
                    receipt,
                    base_sha=base_sha,
                )
                if pr_ok:
                    receipt["pr_url"] = pr_msg
                else:
                    _stop(pr_msg, status="pr_failed", code=1)
            break
        else:
            _stop(
                "critic_blocked"
                if last_failure_kind == "critic_blocked"
                else "max_iterations"
            )
    except KeyboardInterrupt:
        _stop("sigint", status="stopped", code=130)
    except (RuntimeError, OSError, ValueError) as exc:
        _stop(f"unhandled_error: {exc}", status="error", code=1)
    finally:
        signal.signal(signal.SIGTERM, prev_sigterm)
        receipt["elapsed_seconds"] = round(time.monotonic() - start_time, 2)
        should_keep = args.keep_worktree or (
            receipt["status"] in {"passed", "pr_failed"}
            and receipt.get("stop_reason") != "no_changes_needed"
            and not receipt.get("pr_url")
        )
        receipt["worktree_kept"] = should_keep
        if not should_keep:
            receipt["cleanup_warnings"] = cleanup_worktree(
                repo, worktree, branch, delete_branch=delete_branch_on_cleanup
            )
            shutil.rmtree(wt_parent, ignore_errors=True)
        write_receipt(receipt, args.receipt)

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
