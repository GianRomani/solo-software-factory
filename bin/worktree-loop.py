#!/usr/bin/env python3
"""Thin, stdlib-only git-worktree loop runner with hard circuit breakers (Build to Delete).

Runs bounded Fleet maintenance chores or feature slices inside an isolated git worktree,
enforcing:
  - max iterations (--max-iterations)
  - wall-clock ceiling (--max-wall-seconds)
  - per-turn timeout (--max-turn-seconds)
  - diff-size ceiling (--max-diff-lines)
  - consecutive identical-state no-progress detection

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
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
CHORES_DIR = (SCRIPT_DIR.parent / "templates" / "fleet-chores").resolve()
DEFAULT_CRITIC_SCRIPT = SCRIPT_DIR / "critic-review.py"
MAX_FEEDBACK_CHARS = 8_000
CHORE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
PROTECTED_WORKTREE_PREFIXES = (".github/workflows/", "tests/holdout/")


def run_cmd(
    argv: list[str],
    cwd: Path,
    timeout: Optional[int] = None,
    input_text: Optional[str] = None,
    env: Optional[dict[str, str]] = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        cwd=str(cwd),
        input=input_text,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
        check=False,
    )


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return cleaned[:40] or "chore"


def validate_git_ref_name(value: Optional[str], flag: str) -> None:
    if value is None:
        return
    if (
        not value.strip()
        or value.startswith("-")
        or ".." in value
        or any(c.isspace() for c in value)
    ):
        raise ValueError(f"Invalid {flag} ref '{value}'.")


def resolve_base_ref(repo: Path, base: Optional[str]) -> str:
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
    chore: Optional[str],
    prompt_file: Optional[str],
    prompt_text: Optional[str],
    extra_context: Optional[str],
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


def detect_agent(requested: str, custom_cmd: Optional[str]) -> tuple[str, list[str]]:
    if requested == "custom":
        if not custom_cmd or not shlex.split(custom_cmd):
            raise ValueError("--agent custom requires a non-empty --agent-cmd.")
        return "custom", shlex.split(custom_cmd)

    if requested == "auto":
        for name in ("agy", "claude", "codex", "pi"):
            if shutil.which(name):
                requested = name
                break
        else:
            return "none", []

    if requested == "agy":
        return "agy", ["agy", "--sandbox", "--mode", "accept-edits"]
    if requested == "claude":
        return "claude", ["claude", "-p", "--output-format", "text"]
    if requested == "codex":
        return "codex", ["codex", "exec", "-"]
    if requested == "pi":
        return "pi", ["pi", "-p"]
    raise ValueError(f"Unsupported agent backend: {requested}")


def compute_worktree_state(worktree: Path, base_sha: str) -> tuple[str, int, list[str]]:
    """Return (state_sha256, changed_lines_count, changed_paths) including nested untracked files."""
    worktree_resolved = worktree.resolve()
    status_res = run_cmd(["git", "status", "--porcelain", "-uall", "-z"], worktree)
    diff_res = run_cmd(["git", "diff", "--no-color", base_sha, "--"], worktree)
    names_res = run_cmd(["git", "diff", "--name-only", base_sha, "--"], worktree)
    if (
        status_res.returncode != 0
        or diff_res.returncode != 0
        or names_res.returncode != 0
    ):
        raise RuntimeError(
            f"git status/diff failed in {worktree}: {status_res.stderr.strip()} {diff_res.stderr.strip()}"
        )

    changed_paths: set[str] = {
        (n.strip()[2:] if n.strip().startswith("./") else n.strip())
        for n in names_res.stdout.splitlines()
        if n.strip()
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
        rel = entry[3:]
        # Renamed/copied entries have an extra NUL-terminated original path
        if code[0] in {"R", "C"} or code[1] in {"R", "C"}:
            changed_paths.add(rel[2:] if rel.startswith("./") else rel)
            i += 1
            continue
        if code == "??":
            changed_paths.add(rel[2:] if rel.startswith("./") else rel)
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
                    content = resolved.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    content = ""
                untracked_parts.append(f"FILE:{rel}\n{content}")
                untracked_lines += len(content.splitlines())

    diff_lines = sum(
        1
        for line in diff_res.stdout.splitlines()
        if (line.startswith("+") and not line.startswith("+++"))
        or (line.startswith("-") and not line.startswith("---"))
    )
    total_changed_lines = diff_lines + untracked_lines

    payload = "\n".join([status_res.stdout, diff_res.stdout, *untracked_parts])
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
    last_feedback: Optional[str],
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


def invoke_builder(
    agent_name: str,
    agent_argv: list[str],
    prompt: str,
    worktree: Path,
    timeout: float,
    model: Optional[str],
    iteration: int,
) -> subprocess.CompletedProcess[str]:
    argv = list(agent_argv)
    int_timeout = max(1, int(timeout))
    stdin_payload: Optional[str] = prompt
    if agent_name == "agy":
        argv.extend(["--print-timeout", f"{int_timeout}s"])
        if model:
            argv.extend(["--model", model])
        argv.extend(["--print", prompt])
        stdin_payload = None
    elif agent_name == "codex" and model:
        argv = ["codex", "exec", "--model", model, "-"]
    elif agent_name in {"claude", "pi"} and model:
        argv.extend(["--model", model])

    env = os.environ.copy()
    env["SF_ITERATION"] = str(iteration)
    env["SF_WORKTREE"] = str(worktree)
    return run_cmd(
        argv, cwd=worktree, timeout=int_timeout, input_text=stdin_payload, env=env
    )


def run_check_gate(
    check_cmd: str, worktree: Path, timeout: float
) -> tuple[bool, bool, str]:
    """Return (passed, timed_out, output)."""
    try:
        res = run_cmd(
            ["/bin/bash", "-lc", check_cmd], cwd=worktree, timeout=max(1, int(timeout))
        )
    except subprocess.TimeoutExpired:
        return (
            False,
            True,
            f"Check command timed out after {int(timeout)}s: {check_cmd}",
        )
    combined = "\n".join(part for part in (res.stdout, res.stderr) if part.strip())
    return res.returncode == 0, False, combined


def run_critic_gate(
    critic_cmd: Optional[str],
    worktree: Path,
    base_ref: str,
    avoid_vendor: Optional[str],
    timeout: float,
) -> tuple[str, str]:
    """Return (status: 'passed'|'blocked'|'timeout'|'error', output)."""
    try:
        if critic_cmd:
            res = run_cmd(
                ["/bin/bash", "-lc", critic_cmd],
                cwd=worktree,
                timeout=max(1, int(timeout)),
            )
        else:
            argv = [
                sys.executable,
                str(DEFAULT_CRITIC_SCRIPT),
                "--repo",
                str(worktree),
                "--base",
                base_ref,
            ]
            if avoid_vendor:
                argv.extend(["--avoid-vendor", avoid_vendor])
            res = run_cmd(argv, cwd=worktree, timeout=max(1, int(timeout)))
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
    receipt: dict[str, Any],
) -> tuple[bool, str]:
    if base_ref == "HEAD":
        return (
            False,
            "Cannot open PR against detached/implicit HEAD; pass --base <branch>.",
        )

    commit_msg = f"chore(fleet): {slugify(chore_label)}"
    status_res = run_cmd(["git", "status", "--porcelain"], worktree)
    if status_res.stdout.strip():
        add_res = run_cmd(["git", "add", "-A"], worktree)
        if add_res.returncode != 0:
            return False, f"git add failed: {add_res.stderr.strip()}"
        commit_res = run_cmd(["git", "commit", "-m", commit_msg], worktree)
        if commit_res.returncode != 0:
            return False, f"git commit failed: {commit_res.stderr.strip()}"

    ahead_res = run_cmd(["git", "rev-list", "--count", f"{base_ref}..HEAD"], worktree)
    if ahead_res.returncode != 0 or ahead_res.stdout.strip() == "0":
        return False, "No commits ahead of base branch to open a PR."

    push_res = run_cmd(["git", "push", "-u", "origin", branch], worktree)
    if push_res.returncode != 0:
        return False, f"git push failed: {push_res.stderr.strip()}"

    body = (
        f"# Pull Request\n\n"
        f"## Description\nAutomated Fleet chore (`{slugify(chore_label)}`) executed in an isolated worktree.\n\n"
        f"## Verification\n"
        f"- Iterations: {receipt['iterations']}\n"
        f"- Changed lines: {receipt['diff_lines']}\n"
        f"- Check command: `{receipt['check_cmd']}` (PASS)\n"
        f"- Critic gate: `{receipt['critic_status']}`\n"
    )
    pr_res = run_cmd(
        [
            "gh",
            "pr",
            "create",
            "--draft",
            "--base",
            base_ref,
            "--head",
            branch,
            "--title",
            commit_msg,
            "--body",
            body,
        ],
        worktree,
    )
    if pr_res.returncode != 0:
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


def write_receipt(receipt: dict[str, Any], receipt_path: Optional[str]) -> None:
    rendered = json.dumps(receipt, indent=2)
    if receipt_path:
        p = Path(receipt_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


def remaining_wall_seconds(start_time: float, max_wall_seconds: int) -> float:
    return max_wall_seconds - (time.monotonic() - start_time)


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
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
        "--prompt-file", default=None, help="Path to task/NLSpec prompt markdown"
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
        choices=["auto", "agy", "claude", "codex", "pi", "custom"],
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
        default="make check && make test",
        help="Deterministic gate command (default: 'make check && make test')",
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
        "--avoid-vendor",
        default=os.environ.get("CRITIC_AVOID_VENDOR", "gemini"),
        choices=["", "gemini", "anthropic", "openai"],
        help="Vendor to avoid in default critic-review.py (default: gemini)",
    )

    # Hard circuit breakers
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
        help="Allow edits under .github/workflows/ or tests/holdout/ (blocked by default)",
    )

    # Output & lifecycle
    parser.add_argument(
        "--open-pr",
        action="store_true",
        help="Commit, push, and open a DRAFT PR after checks + critic pass",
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


def main(argv: Optional[list[str]] = None) -> int:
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
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    nonce = uuid.uuid4().hex[:6]
    branch = args.branch or f"chore/fleet-{slugify(chore_label)}-{ts}-{nonce}"
    wt_root = Path(tempfile.gettempdir()) / "sf-worktrees"
    worktree = wt_root / f"{slugify(repo.name)}-{slugify(chore_label)}-{ts}-{nonce}"

    receipt: dict[str, Any] = {
        "schema_version": 1,
        "repo": str(repo),
        "base_ref": base_ref,
        "branch": branch,
        "worktree_path": str(worktree),
        "chore": chore_label,
        "agent": agent_name,
        "check_cmd": args.check_cmd,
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

    if args.dry_run:
        receipt["prompt_chars"] = len(base_prompt)
        write_receipt(receipt, args.receipt)
        return 0

    if agent_name == "none":
        print(
            "Error: No builder agent CLI (agy/claude/codex/pi) found on PATH. "
            "Pass --agent custom --agent-cmd '<cmd>' or install a supported CLI.",
            file=sys.stderr,
        )
        return 1

    wt_root.mkdir(parents=True, exist_ok=True)
    wt_res = run_cmd(
        ["git", "worktree", "add", "-b", branch, str(worktree), base_ref], repo
    )
    if wt_res.returncode != 0:
        print(f"Error creating worktree: {wt_res.stderr.strip()}", file=sys.stderr)
        return 1

    start_time = time.monotonic()
    prev_state_key: Optional[str] = None
    last_feedback: Optional[str] = None
    last_failure_kind: Optional[str] = None
    exit_code = 2
    delete_branch_on_cleanup = True

    try:
        for iteration in range(1, args.max_iterations + 1):
            rem = remaining_wall_seconds(start_time, args.max_wall_seconds)
            if rem <= 0:
                receipt["status"] = "stopped"
                receipt["stop_reason"] = "max_wall_seconds"
                break

            receipt["iterations"] = iteration
            turn_budget = min(float(args.max_turn_seconds), rem)
            wall_capped = rem < args.max_turn_seconds

            prompt = build_iteration_prompt(
                base_prompt=base_prompt,
                iteration=iteration,
                max_iterations=args.max_iterations,
                check_cmd=args.check_cmd,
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
                receipt["status"] = "error"
                receipt["stop_reason"] = f"agent_not_found: {exc}"
                exit_code = 1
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
                receipt["status"] = "stopped"
                receipt["stop_reason"] = reason
                break

            state_hash, diff_lines, changed_paths = compute_worktree_state(
                worktree, base_sha
            )
            receipt["diff_lines"] = diff_lines

            protected_hits = [
                p for p in changed_paths if p.startswith(PROTECTED_WORKTREE_PREFIXES)
            ]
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
                receipt["status"] = "stopped"
                receipt["stop_reason"] = "protected_path_modified"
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
                receipt["status"] = "stopped"
                receipt["stop_reason"] = "max_diff_lines"
                break

            rem = remaining_wall_seconds(start_time, args.max_wall_seconds)
            if rem <= 0:
                receipt["status"] = "stopped"
                receipt["stop_reason"] = "max_wall_seconds"
                break

            check_budget = min(float(args.max_turn_seconds), rem)
            check_ok, check_timed_out, check_out = run_check_gate(
                args.check_cmd, worktree, timeout=check_budget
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
                receipt["status"] = "stopped"
                receipt["stop_reason"] = reason
                break

            # Deterministic state key: repo state + gate pass/fail (immune to noisy timestamps in stdout)
            state_key = f"{state_hash}:{check_ok}"

            entry: dict[str, Any] = {
                "iteration": iteration,
                "agent_exit": agent_res.returncode,
                "state_sha256": state_hash,
                "diff_lines": diff_lines,
                "check_ok": check_ok,
            }
            if agent_res.returncode != 0:
                err_msg = (agent_res.stderr or agent_res.stdout).strip()
                if err_msg:
                    entry["agent_error"] = err_msg[:300]
            elif agent_res.stdout.strip():
                entry["agent_summary"] = agent_res.stdout.strip()[-400:]

            if agent_res.returncode != 0 and diff_lines == 0 and args.allow_empty_diff:
                entry["event"] = "agent_failed"
                receipt["history"].append(entry)
                last_failure_kind = "agent_failed"
                if prev_state_key is not None and state_key == prev_state_key:
                    receipt["status"] = "stopped"
                    receipt["stop_reason"] = "no_progress"
                    break
                prev_state_key = state_key
                last_feedback = f"Builder exited with status {agent_res.returncode}:\n{agent_res.stderr or agent_res.stdout}"
                continue

            if not check_ok:
                entry["event"] = "check_failed"
                receipt["history"].append(entry)
                last_failure_kind = "check_failed"
                if prev_state_key is not None and state_key == prev_state_key:
                    receipt["status"] = "stopped"
                    receipt["stop_reason"] = "no_progress"
                    break
                prev_state_key = state_key
                last_feedback = (
                    f"Deterministic check failed (`{args.check_cmd}`):\n{check_out}"
                )
                continue

            if diff_lines == 0 and not args.allow_empty_diff:
                entry["event"] = "empty_diff"
                receipt["history"].append(entry)
                last_failure_kind = "empty_diff"
                if prev_state_key is not None and state_key == prev_state_key:
                    receipt["status"] = "stopped"
                    receipt["stop_reason"] = "no_progress"
                    break
                prev_state_key = state_key
                last_feedback = (
                    "Checks passed, but no repository changes were produced."
                )
                continue

            if not args.skip_critic:
                rem = remaining_wall_seconds(start_time, args.max_wall_seconds)
                if rem <= 0:
                    receipt["status"] = "stopped"
                    receipt["stop_reason"] = "max_wall_seconds"
                    break
                critic_budget = min(float(args.max_turn_seconds), rem)
                critic_status, critic_out = run_critic_gate(
                    critic_cmd=args.critic_cmd,
                    worktree=worktree,
                    base_ref=base_ref,
                    avoid_vendor=args.avoid_vendor or None,
                    timeout=critic_budget,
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
                    receipt["status"] = "stopped"
                    receipt["stop_reason"] = reason
                    break
                if critic_status == "error":
                    receipt["critic_status"] = "error"
                    entry["event"] = "critic_error"
                    receipt["history"].append(entry)
                    receipt["status"] = "error"
                    receipt["stop_reason"] = critic_out
                    exit_code = 1
                    break
                if critic_status == "blocked":
                    receipt["critic_status"] = "blocked"
                    entry["event"] = "critic_blocked"
                    receipt["history"].append(entry)
                    last_failure_kind = "critic_blocked"
                    critic_key = f"{state_hash}:critic_blocked"
                    if prev_state_key is not None and critic_key == prev_state_key:
                        receipt["status"] = "stopped"
                        receipt["stop_reason"] = "critic_blocked"
                        break
                    prev_state_key = critic_key
                    last_feedback = f"Critic pre-review blocked:\n{critic_out}"
                    continue
                receipt["critic_status"] = "passed"

            entry["event"] = "passed"
            receipt["history"].append(entry)
            receipt["status"] = "passed"
            receipt["stop_reason"] = "gates_passed"
            exit_code = 0
            delete_branch_on_cleanup = False

            if args.open_pr:
                pr_ok, pr_msg = create_draft_pr(
                    worktree, branch, base_ref, chore_label, receipt
                )
                if pr_ok:
                    receipt["pr_url"] = pr_msg
                else:
                    receipt["status"] = "pr_failed"
                    receipt["stop_reason"] = pr_msg
                    exit_code = 1
            break
        else:
            receipt["status"] = "stopped"
            receipt["stop_reason"] = (
                "critic_blocked"
                if last_failure_kind == "critic_blocked"
                else "max_iterations"
            )
    finally:
        receipt["elapsed_seconds"] = round(time.monotonic() - start_time, 2)
        should_keep = args.keep_worktree or (
            receipt["status"] in {"passed", "pr_failed"} and not receipt.get("pr_url")
        )
        receipt["worktree_kept"] = should_keep
        if not should_keep:
            receipt["cleanup_warnings"] = cleanup_worktree(
                repo, worktree, branch, delete_branch=delete_branch_on_cleanup
            )

    write_receipt(receipt, args.receipt)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
