"""Tests for bin/worktree-loop.py circuit breakers, default critic integration, security, and Draft PR creation."""

from __future__ import annotations

import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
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
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / ".github" / "workflows" / "ci.yml").write_text(
        "name: CI\n", encoding="utf-8"
    )
    (repo / ".pre-commit-config.yaml").write_text("repos: []\n", encoding="utf-8")
    (repo / "app.py").write_text("VALUE = 0\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(repo), check=True)
    subprocess.run(
        ["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True
    )


def write_exec_script(path: Path, body: str) -> Path:
    path.write_text(f"#!{sys.executable}\n" + body, encoding="utf-8")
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

    def run_loop(
        self, args: list[str], env: dict[str, str] | None = None
    ) -> tuple[int, dict, str]:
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
            env=env,
            check=False,
        )
        receipt = (
            json.loads(receipt_file.read_text(encoding="utf-8"))
            if receipt_file.is_file()
            else {}
        )
        return proc.returncode, receipt, proc.stderr

    def test_detect_agent_uses_verified_edit_flags(self) -> None:
        name_c, argv_c = worktree_loop.detect_agent("claude", None)
        self.assertEqual(name_c, "claude")
        self.assertIn("--permission-mode", argv_c)
        self.assertEqual(argv_c[argv_c.index("--permission-mode") + 1], "acceptEdits")

        name_x, argv_x = worktree_loop.detect_agent("codex", None)
        self.assertEqual(name_x, "codex")
        self.assertEqual(
            argv_x,
            ["codex", "-a", "never", "exec", "--sandbox", "workspace-write", "-"],
        )

        # Cross-vendor API key stripping per builder agent
        orig_env = os.environ.copy()
        try:
            os.environ["ANTHROPIC_API_KEY"] = "keep-claude"
            os.environ["OPENAI_API_KEY"] = "strip-openai"
            os.environ["GEMINI_API_KEY"] = "strip-gemini"
            os.environ["GOOGLE_API_KEY"] = "strip-google"
            os.environ["GH_TOKEN"] = "strip-gh"
            b_env = worktree_loop.sanitized_builder_env("claude", 1, self.repo)
            self.assertEqual(b_env.get("ANTHROPIC_API_KEY"), "keep-claude")
            for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GH_TOKEN"):
                self.assertNotIn(k, b_env)
            chk_env = worktree_loop.sanitized_check_env()
            for k in (
                "ANTHROPIC_API_KEY",
                "OPENAI_API_KEY",
                "GEMINI_API_KEY",
                "GOOGLE_API_KEY",
                "GH_TOKEN",
            ):
                self.assertNotIn(k, chk_env)
        finally:
            os.environ.clear()
            os.environ.update(orig_env)

        name_g, argv_g = worktree_loop.detect_agent("gemini", None)
        self.assertEqual(name_g, "gemini")
        self.assertIn("--approval-mode", argv_g)
        self.assertEqual(argv_g[argv_g.index("--approval-mode") + 1], "auto_edit")

    def test_dry_run_auto_derives_avoid_vendor_and_makes_no_git_mutations(self) -> None:
        rc, receipt, stderr = self.run_loop(
            [
                "--chore",
                "doc-sync",
                "--agent",
                "claude",
                "--dry-run",
            ]
        )
        self.assertEqual(rc, 0, stderr)
        self.assertEqual(receipt["status"], "dry_run")
        self.assertEqual(receipt["avoid_vendor"], "anthropic")
        self.assertEqual(self.git_branches(), ["main"])

    def test_open_pr_with_skip_critic_rejected(self) -> None:
        rc, _, stderr = self.run_loop(
            [
                "--prompt",
                "fix bug",
                "--agent",
                "custom",
                "--agent-cmd",
                "true",
                "--skip-critic",
                "--open-pr",
            ]
        )
        self.assertEqual(rc, 1)
        self.assertIn("--open-pr cannot be combined with --skip-critic", stderr)

    def test_chore_path_traversal_and_ref_injection_rejected(self) -> None:
        for bad_chore in ("../README", "README", "readme", "foo/bar"):
            rc, _, stderr = self.run_loop(
                [
                    "--chore",
                    bad_chore,
                    "--agent",
                    "custom",
                    "--agent-cmd",
                    "true",
                    "--dry-run",
                ]
            )
            self.assertEqual(rc, 1, f"Expected exit 1 for chore={bad_chore!r}")
            self.assertIn("Invalid chore name", stderr)

        for flag, bad_ref in (
            ("--base", "--exec=evil"),
            ("--branch", "-bad"),
            ("--base", "main..HEAD"),
        ):
            rc, _, stderr = self.run_loop(
                [
                    "--prompt",
                    "fix bug",
                    "--agent",
                    "custom",
                    "--agent-cmd",
                    "true",
                    f"{flag}={bad_ref}",
                    "--dry-run",
                ]
            )
            self.assertEqual(rc, 1)
            self.assertIn("Invalid", stderr)

    def test_succeeds_on_second_iteration_and_strips_builder_secrets(self) -> None:
        env_log = self.root / "builder-env.json"
        agent = write_exec_script(
            self.root / "builder_agent.py",
            f"""
import json, os, sys
from pathlib import Path
_ = sys.stdin.read()
Path({str(env_log)!r}).write_text(
    json.dumps({{"gh": os.environ.get("GH_TOKEN"), "linear": os.environ.get("LINEAR_API_KEY")}}),
    encoding="utf-8",
)
it = int(os.environ["SF_ITERATION"])
Path("app.py").write_text("VALUE = " + str(it) + "\\n", encoding="utf-8")
""",
        )
        check_env_log = self.root / "check-env.json"
        check_script = write_exec_script(
            self.root / "check_gate.py",
            f"""
import json, os, sys
from pathlib import Path
sys.path.insert(0, os.getcwd())
import app
Path({str(check_env_log)!r}).write_text(
    json.dumps({{"gh": os.environ.get("GH_TOKEN"), "anth": os.environ.get("ANTHROPIC_API_KEY")}}),
    encoding="utf-8",
)
assert app.VALUE == 2
""",
        )
        env = {
            **os.environ,
            "GH_TOKEN": "top-secret-gh",
            "LINEAR_API_KEY": "top-secret-linear",
            "ANTHROPIC_API_KEY": "top-secret-anthropic",
        }
        rc, receipt, stderr = self.run_loop(
            [
                "--prompt",
                "Set VALUE to 2 in app.py",
                "--agent",
                "custom",
                "--agent-cmd",
                str(agent),
                "--check-cmd",
                f"{sys.executable} -B {check_script}",
                "--skip-critic",
                "--max-iterations",
                "4",
            ],
            env=env,
        )
        self.register_worktree_cleanup(receipt)
        self.assertEqual(rc, 0, stderr)
        self.assertEqual(receipt["status"], "passed")
        self.assertEqual(receipt["iterations"], 2)
        seen_env = json.loads(env_log.read_text(encoding="utf-8"))
        self.assertIsNone(seen_env["gh"])
        self.assertIsNone(seen_env["linear"])
        seen_check_env = json.loads(check_env_log.read_text(encoding="utf-8"))
        self.assertIsNone(seen_check_env["gh"])
        self.assertIsNone(seen_check_env["anth"])
        self.assertEqual(
            (self.repo / "app.py").read_text(encoding="utf-8"), "VALUE = 0\n"
        )

    def test_crashed_builder_never_passes_even_when_check_is_green(self) -> None:
        crashing_agent = write_exec_script(
            self.root / "crash_agent.py",
            """
import sys
from pathlib import Path
_ = sys.stdin.read()
Path("app.py").write_text("VALUE = 1\\n", encoding="utf-8")
print("simulated crash", file=sys.stderr)
sys.exit(1)
""",
        )
        rc, receipt, _ = self.run_loop(
            [
                "--prompt",
                "edit app",
                "--agent",
                "custom",
                "--agent-cmd",
                str(crashing_agent),
                "--check-cmd",
                "true",
                "--skip-critic",
                "--max-iterations",
                "3",
            ]
        )
        self.assertEqual(rc, 2)
        self.assertEqual(receipt["stop_reason"], "no_progress")
        self.assertEqual(receipt["history"][0]["event"], "agent_failed")

    def test_no_progress_and_max_iterations_circuit_breakers(self) -> None:
        noop_agent = write_exec_script(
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
                str(noop_agent),
                "--check-cmd",
                f"{sys.executable} -c 'import time, app; print(time.time()); assert app.VALUE == 99'",
                "--skip-critic",
                "--max-iterations",
                "5",
            ]
        )
        self.assertEqual(rc, 2)
        self.assertEqual(receipt["stop_reason"], "no_progress")
        self.assertEqual(receipt["iterations"], 2)
        self.assertFalse(Path(receipt["worktree_path"]).exists())

        changing_agent = write_exec_script(
            self.root / "changing_agent.py",
            """
import os, sys
from pathlib import Path
_ = sys.stdin.read()
it = int(os.environ["SF_ITERATION"])
Path("app.py").write_text(f"VALUE = {it}\\n", encoding="utf-8")
""",
        )
        rc2, receipt2, _ = self.run_loop(
            [
                "--prompt",
                "Make VALUE 999",
                "--agent",
                "custom",
                "--agent-cmd",
                str(changing_agent),
                "--check-cmd",
                f"{sys.executable} -c 'import app; assert app.VALUE == 999'",
                "--skip-critic",
                "--max-iterations",
                "3",
            ]
        )
        self.assertEqual(rc2, 2)
        self.assertEqual(receipt2["stop_reason"], "max_iterations")
        self.assertEqual(receipt2["iterations"], 3)

    def test_max_diff_lines_catches_untracked_subdirectories(self) -> None:
        bloat_agent = write_exec_script(
            self.root / "bloat_agent.py",
            """
import sys
from pathlib import Path
_ = sys.stdin.read()
d = Path("newpkg")
d.mkdir(exist_ok=True)
(d / "big.py").write_text("\\n".join(f"x_{i} = {i}" for i in range(40)) + "\\n", encoding="utf-8")
""",
        )
        rc, receipt, _ = self.run_loop(
            [
                "--prompt",
                "Add small helper",
                "--agent",
                "custom",
                "--agent-cmd",
                str(bloat_agent),
                "--check-cmd",
                "true",
                "--skip-critic",
                "--max-diff-lines",
                "10",
            ]
        )
        self.assertEqual(rc, 2)
        self.assertEqual(receipt["stop_reason"], "max_diff_lines")
        self.assertGreaterEqual(receipt["diff_lines"], 40)

    def test_protected_path_blocks_renames_precommit_and_conftest(self) -> None:
        # 1. git mv .github/workflows/ci.yml -> docs/old.yml must be caught!
        rename_agent = write_exec_script(
            self.root / "rename_agent.py",
            """
import subprocess, sys
from pathlib import Path
_ = sys.stdin.read()
Path("docs").mkdir(exist_ok=True)
subprocess.run(["git", "mv", ".github/workflows/ci.yml", "docs/old.yml"], check=True)
""",
        )
        rc, receipt, _ = self.run_loop(
            [
                "--prompt",
                "clean up",
                "--agent",
                "custom",
                "--agent-cmd",
                str(rename_agent),
                "--check-cmd",
                "true",
                "--skip-critic",
            ]
        )
        self.assertEqual(rc, 2)
        self.assertEqual(receipt["stop_reason"], "protected_path_modified")
        self.assertIn(
            ".github/workflows/ci.yml", receipt["history"][0]["protected_paths"]
        )

        # 2. Editing .pre-commit-config.yaml must be caught
        pc_agent = write_exec_script(
            self.root / "pc_agent.py",
            """
import sys
from pathlib import Path
_ = sys.stdin.read()
Path(".pre-commit-config.yaml").write_text("repos: [] # weakened\\n", encoding="utf-8")
""",
        )
        rc2, receipt2, _ = self.run_loop(
            [
                "--prompt",
                "clean up",
                "--agent",
                "custom",
                "--agent-cmd",
                str(pc_agent),
                "--check-cmd",
                "true",
                "--skip-critic",
            ]
        )
        self.assertEqual(rc2, 2)
        self.assertEqual(receipt2["stop_reason"], "protected_path_modified")

        # 3. Creating conftest.py must be caught
        conftest_agent = write_exec_script(
            self.root / "conftest_agent.py",
            """
import sys
from pathlib import Path
_ = sys.stdin.read()
Path("tests").mkdir(exist_ok=True)
Path("tests/conftest.py").write_text("# hijack\\n", encoding="utf-8")
""",
        )
        rc3, receipt3, _ = self.run_loop(
            [
                "--prompt",
                "add fixture",
                "--agent",
                "custom",
                "--agent-cmd",
                str(conftest_agent),
                "--check-cmd",
                "true",
                "--skip-critic",
            ]
        )
        self.assertEqual(rc3, 2)
        self.assertEqual(receipt3["stop_reason"], "protected_path_modified")

        # 4. Staged-index-only bypass (`MM`: edit ci.yml, git add, restore worktree) must be caught
        mm_agent = write_exec_script(
            self.root / "mm_agent.py",
            """
import subprocess, sys
from pathlib import Path
_ = sys.stdin.read()
Path(".github/workflows/ci.yml").write_text("name: POISONED\\n", encoding="utf-8")
subprocess.run(["git", "add", ".github/workflows/ci.yml"], check=True)
Path(".github/workflows/ci.yml").write_text("name: CI\\n", encoding="utf-8")
Path("app.py").write_text("VALUE = 1\\n", encoding="utf-8")
""",
        )
        rc4, receipt4, _ = self.run_loop(
            [
                "--prompt",
                "poison index",
                "--agent",
                "custom",
                "--agent-cmd",
                str(mm_agent),
                "--check-cmd",
                "true",
                "--skip-critic",
            ]
        )
        self.assertEqual(rc4, 2)
        self.assertEqual(receipt4["stop_reason"], "protected_path_modified")
        self.assertIn(
            ".github/workflows/ci.yml", receipt4["history"][0]["protected_paths"]
        )

    def test_default_critic_integration_reviews_untracked_new_files(self) -> None:
        """End-to-end test proving default critic-review.py inspects newly created untracked files."""
        newfile_agent = write_exec_script(
            self.root / "newfile_agent.py",
            """
import sys
from pathlib import Path
_ = sys.stdin.read()
Path("new_module.py").write_text("SECRET_MARKER = 'must_be_seen_by_critic'\\n", encoding="utf-8")
""",
        )
        stub_bin = self.root / "stub-critic-bin"
        stub_bin.mkdir()
        prompt_capture = self.root / "critic-prompt.txt"
        write_exec_script(
            stub_bin / "claude",
            f"""
import sys
from pathlib import Path
text = sys.stdin.read()
Path({str(prompt_capture)!r}).write_text(text, encoding="utf-8")
if "must_be_seen_by_critic" in text:
    print("VERDICT: BLOCK\\n\\n## Blockers\\n- Found marker in new_module.py")
else:
    print("VERDICT: PASS\\n\\n## Blockers\\nNone")
""",
        )
        env = {**os.environ, "PATH": f"{stub_bin}:{os.environ.get('PATH', '')}"}
        rc, receipt, stderr = self.run_loop(
            [
                "--prompt",
                "Create new_module.py",
                "--agent",
                "custom",
                "--agent-cmd",
                str(newfile_agent),
                "--check-cmd",
                "true",
                "--max-iterations",
                "2",
            ],
            env=env,
        )
        self.assertEqual(rc, 2, stderr)
        self.assertEqual(receipt["stop_reason"], "critic_blocked")
        self.assertIn(
            "must_be_seen_by_critic", prompt_capture.read_text(encoding="utf-8")
        )

    def test_open_pr_stages_verified_paths_and_cleans_remote_on_gh_failure(
        self,
    ) -> None:
        bare_remote = self.root / "origin.git"
        subprocess.run(
            ["git", "init", "--bare", str(bare_remote)],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "remote", "add", "origin", str(bare_remote)],
            cwd=str(self.repo),
            check=True,
        )
        subprocess.run(
            ["git", "push", "-u", "origin", "main"],
            cwd=str(self.repo),
            check=True,
            capture_output=True,
        )

        good_agent = write_exec_script(
            self.root / "good_agent.py",
            """
import sys
from pathlib import Path
_ = sys.stdin.read()
Path("app.py").write_text("VALUE = 42\\n", encoding="utf-8")
""",
        )
        stub_bin = self.root / "stub-gh-bin"
        stub_bin.mkdir()
        gh_log = self.root / "gh-calls.txt"
        gh_script = write_exec_script(
            stub_bin / "gh",
            f"""
import os, sys
from pathlib import Path
Path({str(gh_log)!r}).write_text(" ".join(sys.argv[1:]), encoding="utf-8")
if os.environ.get("FAIL_GH") == "1":
    print("simulated gh failure", file=sys.stderr)
    sys.exit(1)
print("https://github.com/example/repo/pull/99")
""",
        )
        _ = gh_script
        env_ok = {**os.environ, "PATH": f"{stub_bin}:{os.environ.get('PATH', '')}"}

        # 1. Happy path including `git rm` deletion: Draft PR created cleanly with normalized --base main
        (self.repo / "obsolete.py").write_text("DEAD = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "obsolete.py"], cwd=str(self.repo), check=True)
        subprocess.run(
            ["git", "commit", "-m", "add obsolete"],
            cwd=str(self.repo),
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "push", "origin", "main"],
            cwd=str(self.repo),
            check=True,
            capture_output=True,
        )
        rm_agent = write_exec_script(
            self.root / "rm_agent.py",
            """
import subprocess, sys
from pathlib import Path
_ = sys.stdin.read()
Path("app.py").write_text("VALUE = 42\\n", encoding="utf-8")
subprocess.run(["git", "rm", "obsolete.py"], check=True)
""",
        )
        rc, receipt, stderr = self.run_loop(
            [
                "--prompt",
                "Set VALUE = 42 and remove obsolete.py",
                "--base",
                "origin/main",
                "--agent",
                "custom",
                "--agent-cmd",
                str(rm_agent),
                "--check-cmd",
                f"{sys.executable} -B -c 'import app; assert app.VALUE == 42'",
                "--critic-cmd",
                "exit 0",
                "--open-pr",
            ],
            env=env_ok,
        )
        self.assertEqual(rc, 0, stderr)
        self.assertEqual(receipt["pr_url"], "https://github.com/example/repo/pull/99")
        self.assertIn("--draft --base main", gh_log.read_text(encoding="utf-8"))

        # 2. Failed gh pr create cleans up pushed remote branch
        env_fail = {**env_ok, "FAIL_GH": "1"}
        rc2, receipt2, _ = self.run_loop(
            [
                "--prompt",
                "Set VALUE = 42",
                "--branch",
                "chore/fail-pr-cleanup",
                "--agent",
                "custom",
                "--agent-cmd",
                str(good_agent),
                "--check-cmd",
                f"{sys.executable} -c 'import app; assert app.VALUE == 42'",
                "--critic-cmd",
                "exit 0",
                "--open-pr",
            ],
            env=env_fail,
        )
        self.register_worktree_cleanup(receipt2)
        self.assertEqual(rc2, 1)
        self.assertEqual(receipt2["status"], "pr_failed")
        remote_heads = subprocess.run(
            ["git", "ls-remote", "--heads", str(bare_remote)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertNotIn("chore/fail-pr-cleanup", remote_heads)

    def test_critic_feedback_loop_blocks_then_passes(self) -> None:
        fix_agent = write_exec_script(
            self.root / "fix_critic_agent.py",
            """
import sys
from pathlib import Path
prompt = sys.stdin.read()
if "SAFE_FLAG" in prompt:
    Path("app.py").write_text("VALUE = 1\\nSAFE_FLAG = True\\n", encoding="utf-8")
else:
    Path("app.py").write_text("VALUE = 1\\n", encoding="utf-8")
""",
        )
        critic = write_exec_script(
            self.root / "stub_critic.py",
            """
import sys
from pathlib import Path
text = Path("app.py").read_text(encoding="utf-8")
if "SAFE_FLAG" in text:
    print("VERDICT: PASS")
    sys.exit(0)
print("VERDICT: BLOCK\\nMissing SAFE_FLAG")
sys.exit(2)
""",
        )
        rc, receipt, stderr = self.run_loop(
            [
                "--prompt",
                "Update app.py",
                "--agent",
                "custom",
                "--agent-cmd",
                str(fix_agent),
                "--check-cmd",
                "true",
                "--critic-cmd",
                str(critic),
                "--max-iterations",
                "3",
            ]
        )
        self.register_worktree_cleanup(receipt)
        self.assertEqual(rc, 0, stderr)
        self.assertEqual(receipt["iterations"], 2)
        self.assertEqual(receipt["critic_status"], "passed")

    def test_turn_timeout_and_sigterm_kill_grandchild_and_write_receipt(self) -> None:
        grandchild_pid_file = self.root / "grandchild.pid"
        slow_agent = write_exec_script(
            self.root / "slow_grandchild_agent.py",
            f"""
import subprocess, sys, time
from pathlib import Path
_ = sys.stdin.read()
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
Path({str(grandchild_pid_file)!r}).write_text(str(child.pid), encoding="utf-8")
time.sleep(30)
""",
        )
        rc, receipt, _ = self.run_loop(
            [
                "--prompt",
                "Slow task",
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
        # Verify the grandchild process was terminated with the process group
        gc_pid = int(grandchild_pid_file.read_text(encoding="utf-8").strip())
        with self.assertRaises(ProcessLookupError):
            os.kill(gc_pid, 0)

        # Verify SIGTERM kills grandchild, cleans up worktree, AND writes receipt
        sig_pid_file = self.root / "sigterm-gc.pid"
        sig_receipt = self.root / "sigterm-receipt.json"
        sig_agent = write_exec_script(
            self.root / "sigterm_agent.py",
            f"""
import subprocess, sys, time
from pathlib import Path
_ = sys.stdin.read()
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
Path({str(sig_pid_file)!r}).write_text(str(child.pid), encoding="utf-8")
time.sleep(30)
""",
        )
        proc = subprocess.Popen(
            [
                sys.executable,
                str(LOOP_SCRIPT),
                "--repo",
                str(self.repo),
                "--receipt",
                str(sig_receipt),
                "--prompt",
                "SIGTERM task",
                "--agent",
                "custom",
                "--agent-cmd",
                str(sig_agent),
                "--check-cmd",
                "true",
                "--skip-critic",
                "--max-turn-seconds",
                "20",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.monotonic() + 5.0
        while not sig_pid_file.is_file() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(sig_pid_file.is_file(), "Grandchild failed to start")
        proc.send_signal(signal.SIGTERM)
        proc.communicate(timeout=5)
        self.assertEqual(proc.returncode, 2)
        self.assertTrue(sig_receipt.is_file(), "SIGTERM must still persist receipt")
        sig_data = json.loads(sig_receipt.read_text(encoding="utf-8"))
        self.assertEqual(sig_data["stop_reason"], "sigterm")
        self.assertFalse(Path(sig_data["worktree_path"]).exists())
        sig_gc_pid = int(sig_pid_file.read_text(encoding="utf-8").strip())
        with self.assertRaises(ProcessLookupError):
            os.kill(sig_gc_pid, 0)


if __name__ == "__main__":
    unittest.main()
