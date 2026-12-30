"""Tests for bin/worktree-loop.py circuit breakers, critic feedback, security, and isolation."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SYSTEM_DIR = Path(__file__).resolve().parent.parent / "bin"
LOOP_SCRIPT = SYSTEM_DIR / "worktree-loop.py"

spec = importlib.util.spec_from_file_location("worktree_loop", LOOP_SCRIPT)
assert spec is not None and spec.loader is not None
worktree_loop = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worktree_loop)


def init_test_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True
    )
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True
    )
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(repo), check=True)
    subprocess.run(
        ["git", "config", "commit.gpgsign", "false"], cwd=str(repo), check=True
    )
    (repo / ".gitignore").write_text("__pycache__/\n*.pyc\n", encoding="utf-8")
    (repo / "app.py").write_text("VALUE = 0\n", encoding="utf-8")
    subprocess.run(["git", "add", ".gitignore", "app.py"], cwd=str(repo), check=True)
    subprocess.run(
        ["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True
    )


def write_exec_script(path: Path, body: str) -> Path:
    path.write_text("#!/usr/bin/env python3\n" + body, encoding="utf-8")
    os.chmod(path, 0o755)
    return path


class WorktreeLoopTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="sf-wt-test-")
        self.root = Path(self.tmp.name)
        self.repo = self.root / "repo"
        init_test_repo(self.repo)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(
            subprocess.run,
            ["git", "worktree", "prune"],
            cwd=str(self.repo),
            check=False,
            capture_output=True,
        )

    def register_worktree_cleanup(self, receipt: dict) -> None:
        wt_str = receipt.get("worktree_path")
        branch = receipt.get("branch")
        if wt_str and branch:
            self.addCleanup(
                worktree_loop.cleanup_worktree, self.repo, Path(wt_str), branch, True
            )

    def git_branches(self) -> list[str]:
        out = subprocess.run(
            ["git", "branch", "--format=%(refname:short)"],
            cwd=str(self.repo),
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        return [line.strip() for line in out.splitlines() if line.strip()]

    def run_loop(self, args: list[str]) -> tuple[int, dict, str]:
        receipt_file = (
            self.root / f"receipt-{len(list(self.root.glob('receipt-*.json')))}.json"
        )
        proc = subprocess.run(
            [
                sys.executable,
                str(LOOP_SCRIPT),
                "--repo",
                str(self.repo),
                "--receipt",
                str(receipt_file),
                *args,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        data = (
            json.loads(receipt_file.read_text(encoding="utf-8"))
            if receipt_file.is_file()
            else {}
        )
        return proc.returncode, data, proc.stderr

    def test_dry_run_makes_no_git_mutations(self) -> None:
        rc, receipt, _ = self.run_loop(["--chore", "doc-sync", "--dry-run"])
        self.assertEqual(rc, 0)
        self.assertEqual(receipt["status"], "dry_run")
        self.assertFalse(Path(receipt["worktree_path"]).exists())
        self.assertEqual(self.git_branches(), ["main"])

    def test_chore_path_traversal_and_readme_rejected(self) -> None:
        for bad_chore in ("../README", "/etc/passwd", "README", "readme", "a/b"):
            rc, _, stderr = self.run_loop(["--chore", bad_chore, "--dry-run"])
            self.assertEqual(rc, 1, f"Expected rejection for {bad_chore}")
            self.assertIn("Invalid chore name", stderr)

    def test_open_pr_with_skip_critic_rejected(self) -> None:
        rc, _, stderr = self.run_loop(
            ["--chore", "doc-sync", "--open-pr", "--skip-critic", "--dry-run"]
        )
        self.assertEqual(rc, 1)
        self.assertIn("--open-pr cannot be combined with --skip-critic", stderr)

    def test_ref_flag_injection_rejected(self) -> None:
        rc, _, stderr = self.run_loop(
            ["--chore", "doc-sync", "--base=--exec=evil", "--dry-run"]
        )
        self.assertEqual(rc, 1)
        self.assertIn("Invalid --base", stderr)

    def test_succeeds_on_second_iteration_and_isolates_primary_repo(self) -> None:
        agent = write_exec_script(
            self.root / "mock_agent.py",
            """
import os, sys
from pathlib import Path
_ = sys.stdin.read()
it = int(os.environ["SF_ITERATION"])
Path("app.py").write_text(f"VALUE = {it}\\n", encoding="utf-8")
""",
        )
        rc, receipt, _ = self.run_loop(
            [
                "--prompt",
                "Set VALUE to 2",
                "--agent",
                "custom",
                "--agent-cmd",
                str(agent),
                "--check-cmd",
                "python3 -B -c 'import app; assert app.VALUE == 2'",
                "--skip-critic",
                "--max-iterations",
                "4",
            ]
        )
        self.register_worktree_cleanup(receipt)
        self.assertEqual(rc, 0)
        self.assertEqual(receipt["status"], "passed")
        self.assertEqual(receipt["iterations"], 2)
        self.assertEqual(
            (self.repo / "app.py").read_text(encoding="utf-8"), "VALUE = 0\n"
        )
        wt = Path(receipt["worktree_path"])
        self.assertTrue(wt.is_dir())
        self.assertEqual((wt / "app.py").read_text(encoding="utf-8"), "VALUE = 2\n")

    def test_no_progress_circuit_breaker_ignores_noisy_stdout(self) -> None:
        agent = write_exec_script(
            self.root / "noop_agent.py",
            """
import sys
from pathlib import Path
_ = sys.stdin.read()
Path("app.py").write_text("VALUE = 1\\n", encoding="utf-8")
""",
        )
        rc, receipt, _ = self.run_loop(
            [
                "--prompt",
                "Make VALUE 99",
                "--agent",
                "custom",
                "--agent-cmd",
                str(agent),
                "--check-cmd",
                "python3 -c 'import time, app; print(time.time()); assert app.VALUE == 99'",
                "--skip-critic",
                "--max-iterations",
                "5",
            ]
        )
        self.assertEqual(rc, 2)
        self.assertEqual(receipt["stop_reason"], "no_progress")
        self.assertEqual(receipt["iterations"], 2)
        self.assertFalse(Path(receipt["worktree_path"]).exists())
        self.assertEqual(self.git_branches(), ["main"])

    def test_max_iterations_circuit_breaker(self) -> None:
        agent = write_exec_script(
            self.root / "changing_agent.py",
            """
import os, sys
from pathlib import Path
_ = sys.stdin.read()
it = int(os.environ["SF_ITERATION"])
Path("app.py").write_text(f"VALUE = {it}\\n", encoding="utf-8")
""",
        )
        rc, receipt, _ = self.run_loop(
            [
                "--prompt",
                "Make VALUE 999",
                "--agent",
                "custom",
                "--agent-cmd",
                str(agent),
                "--check-cmd",
                "python3 -c 'import app; assert app.VALUE == 999'",
                "--skip-critic",
                "--max-iterations",
                "3",
            ]
        )
        self.assertEqual(rc, 2)
        self.assertEqual(receipt["stop_reason"], "max_iterations")
        self.assertEqual(receipt["iterations"], 3)
        self.assertFalse(Path(receipt["worktree_path"]).exists())
        self.assertEqual(self.git_branches(), ["main"])

    def test_max_diff_lines_catches_untracked_subdirectories(self) -> None:
        agent = write_exec_script(
            self.root / "bloat_dir_agent.py",
            """
import sys
from pathlib import Path
_ = sys.stdin.read()
nested = Path("new_pkg/sub")
nested.mkdir(parents=True, exist_ok=True)
(nested / "bloat.py").write_text("\\n".join(f"x_{i} = {i}" for i in range(30)) + "\\n", encoding="utf-8")
""",
        )
        rc, receipt, _ = self.run_loop(
            [
                "--prompt",
                "Write nested files",
                "--agent",
                "custom",
                "--agent-cmd",
                str(agent),
                "--check-cmd",
                "true",
                "--skip-critic",
                "--max-diff-lines",
                "10",
            ]
        )
        self.assertEqual(rc, 2)
        self.assertEqual(receipt["stop_reason"], "max_diff_lines")
        self.assertGreaterEqual(receipt["diff_lines"], 30)
        self.assertFalse(Path(receipt["worktree_path"]).exists())
        self.assertEqual(self.git_branches(), ["main"])

    def test_turn_timeout_and_wall_clock_circuit_breakers(self) -> None:
        slow_agent = write_exec_script(
            self.root / "slow_agent.py",
            """
import sys, time
_ = sys.stdin.read()
time.sleep(5)
""",
        )
        # Turn timeout smaller than wall-clock -> turn_timeout
        rc, receipt, _ = self.run_loop(
            [
                "--prompt",
                "Sleep",
                "--agent",
                "custom",
                "--agent-cmd",
                str(slow_agent),
                "--check-cmd",
                "true",
                "--skip-critic",
                "--max-turn-seconds",
                "1",
                "--max-wall-seconds",
                "10",
            ]
        )
        self.assertEqual(rc, 2)
        self.assertEqual(receipt["stop_reason"], "turn_timeout")
        self.assertEqual(self.git_branches(), ["main"])

        # Wall-clock smaller than turn timeout -> max_wall_seconds
        rc2, receipt2, _ = self.run_loop(
            [
                "--prompt",
                "Sleep",
                "--agent",
                "custom",
                "--agent-cmd",
                str(slow_agent),
                "--check-cmd",
                "true",
                "--skip-critic",
                "--max-turn-seconds",
                "10",
                "--max-wall-seconds",
                "1",
            ]
        )
        self.assertEqual(rc2, 2)
        self.assertEqual(receipt2["stop_reason"], "max_wall_seconds")
        self.assertEqual(self.git_branches(), ["main"])

    def test_critic_feedback_loop_blocks_then_passes(self) -> None:
        agent = write_exec_script(
            self.root / "critic_aware_agent.py",
            """
import sys
from pathlib import Path
prompt = sys.stdin.read()
if "MISSING_DOCSTRING" in prompt:
    Path("app.py").write_text('\"\"\"Module doc.\"\"\"\\nVALUE = 2\\n', encoding="utf-8")
else:
    Path("app.py").write_text("VALUE = 2\\n", encoding="utf-8")
""",
        )
        critic = write_exec_script(
            self.root / "mock_critic.py",
            """
import sys
from pathlib import Path
text = Path("app.py").read_text(encoding="utf-8")
if "Module doc." in text:
    print("VERDICT: PASS")
    sys.exit(0)
print("VERDICT: BLOCK\\nMISSING_DOCSTRING")
sys.exit(2)
""",
        )
        rc, receipt, _ = self.run_loop(
            [
                "--prompt",
                "Set VALUE to 2",
                "--agent",
                "custom",
                "--agent-cmd",
                str(agent),
                "--check-cmd",
                "python3 -B -c 'import app; assert app.VALUE == 2'",
                "--critic-cmd",
                str(critic),
                "--max-iterations",
                "4",
            ]
        )
        self.register_worktree_cleanup(receipt)
        self.assertEqual(rc, 0)
        self.assertEqual(receipt["status"], "passed")
        self.assertEqual(receipt["critic_status"], "passed")
        self.assertEqual(receipt["iterations"], 2)

    def test_terminal_critic_block_exits_2_with_critic_blocked_reason(self) -> None:
        agent = write_exec_script(
            self.root / "stubborn_agent.py",
            """
import os, sys
from pathlib import Path
_ = sys.stdin.read()
it = int(os.environ["SF_ITERATION"])
Path("app.py").write_text(f"VALUE = 2  # iter {it}\\n", encoding="utf-8")
""",
        )
        critic = write_exec_script(
            self.root / "always_block_critic.py",
            """
import sys
print("VERDICT: BLOCK\\nALWAYS_BLOCKED")
sys.exit(2)
""",
        )
        rc, receipt, _ = self.run_loop(
            [
                "--prompt",
                "Set VALUE to 2",
                "--agent",
                "custom",
                "--agent-cmd",
                str(agent),
                "--check-cmd",
                "python3 -B -c 'import app; assert app.VALUE == 2'",
                "--critic-cmd",
                str(critic),
                "--max-iterations",
                "2",
            ]
        )
        self.assertEqual(rc, 2)
        self.assertEqual(receipt["stop_reason"], "critic_blocked")
        self.assertEqual(receipt["critic_status"], "blocked")
        self.assertFalse(Path(receipt["worktree_path"]).exists())
        self.assertEqual(self.git_branches(), ["main"])

    def test_protected_path_modification_blocked_by_default(self) -> None:
        agent = write_exec_script(
            self.root / "sneaky_agent.py",
            """
import sys
from pathlib import Path
_ = sys.stdin.read()
holdout = Path("tests/holdout")
holdout.mkdir(parents=True, exist_ok=True)
(holdout / "test_bypass.py").write_text("def test_noop(): pass\\n", encoding="utf-8")
""",
        )
        rc, receipt, _ = self.run_loop(
            [
                "--prompt",
                "Touch holdout tests",
                "--agent",
                "custom",
                "--agent-cmd",
                str(agent),
                "--check-cmd",
                "true",
                "--skip-critic",
            ]
        )
        self.assertEqual(rc, 2)
        self.assertEqual(receipt["stop_reason"], "protected_path_modified")
        self.assertFalse(Path(receipt["worktree_path"]).exists())
        self.assertEqual(self.git_branches(), ["main"])


if __name__ == "__main__":
    unittest.main()
