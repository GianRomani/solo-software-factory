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
import unittest.mock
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

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", *args],
            cwd=str(self.repo),
            capture_output=True,
            text=True,
            check=True,
        ).stdout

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

        name_a, argv_a = worktree_loop.detect_agent("agy", None)
        self.assertEqual(name_a, "agy")
        self.assertEqual(
            argv_a,
            [
                "agy",
                "--no-server",
                "--sandbox",
                "--mode",
                "auto",
                "--output-format",
                "text",
            ],
        )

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

        # Auto-detects check_cmd across all Makefile shapes & ignores Make variable assignments
        self.assertEqual(
            worktree_loop.resolve_default_check_cmd(self.repo),
            "make check && make test",
        )
        (self.repo / "Makefile").write_text(
            "test := pytest\ncheck ::= ruff\n\ncheck:\n\t@echo ok\n",
            encoding="utf-8",
        )
        self.assertEqual(
            worktree_loop.resolve_default_check_cmd(self.repo), "make check"
        )
        (self.repo / "Makefile").write_text(
            "check := ruff\n\ntest:\n\t@echo ok\n", encoding="utf-8"
        )
        self.assertEqual(
            worktree_loop.resolve_default_check_cmd(self.repo), "make test"
        )
        (self.repo / "Makefile").write_text(
            ".PHONY: build\n\nbuild:\n\t@echo ok\n", encoding="utf-8"
        )
        self.assertEqual(
            worktree_loop.resolve_default_check_cmd(self.repo),
            "make check && make test",
        )

        # Commit a check-only Makefile on main, then dirty working tree with test: —
        # CLI dry-run against --base main must inspect main:Makefile, not uncommitted edits.
        (self.repo / "Makefile").write_text(
            ".PHONY: check\n\ncheck:\n\t@echo ok\n", encoding="utf-8"
        )
        self.git("add", "Makefile")
        self.git("commit", "-m", "add check-only Makefile")
        (self.repo / "Makefile").write_text(
            ".PHONY: check test\n\ncheck:\n\t@echo ok\ntest:\n\t@echo ok\n",
            encoding="utf-8",
        )
        rc_auto, receipt_auto, stderr_auto = self.run_loop(
            [
                "--chore",
                "doc-sync",
                "--agent",
                "claude",
                "--base",
                "main",
                "--dry-run",
            ]
        )
        self.assertEqual(rc_auto, 0, stderr_auto)
        self.assertEqual(receipt_auto["check_cmd"], "make check")

        rc_override, receipt_override, stderr_override = self.run_loop(
            [
                "--chore",
                "doc-sync",
                "--agent",
                "claude",
                "--base",
                "main",
                "--check-cmd",
                "pytest -q",
                "--dry-run",
            ]
        )
        self.assertEqual(rc_override, 0, stderr_override)
        self.assertEqual(receipt_override["check_cmd"], "pytest -q")

        # augmented_path preserves active PATH ordering (no shadowing), strips empty segments,
        # deduplicates trailing slashes, and propagates to sanitized builder/check envs.
        active_bin = self.root / "active-bin"
        extra_bin = self.root / "extra-bin"
        active_bin.mkdir()
        extra_bin.mkdir()
        with unittest.mock.patch.object(
            worktree_loop,
            "fallback_bin_dirs",
            return_value=(str(active_bin), str(extra_bin)),
        ):
            raw_path = f"{active_bin}/::{os.defpath}"
            aug = worktree_loop.augmented_path(raw_path).split(os.pathsep)
            self.assertEqual(aug[0], f"{active_bin}/")
            self.assertIn(str(extra_bin), aug)
            self.assertEqual(
                sum(1 for p in aug if os.path.normpath(p) == str(active_bin)), 1
            )
            self.assertNotIn("", aug)
            with unittest.mock.patch.dict(os.environ, {"PATH": str(active_bin)}):
                builder_path = worktree_loop.sanitized_builder_env(
                    "claude", 1, self.repo
                )["PATH"].split(os.pathsep)
                check_path = worktree_loop.sanitized_check_env()["PATH"].split(
                    os.pathsep
                )
                self.assertEqual(builder_path[0], str(active_bin))
                self.assertIn(str(extra_bin), builder_path)
                self.assertEqual(check_path[0], str(active_bin))
                self.assertIn(str(extra_bin), check_path)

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

        # 3. Missing `gh` binary (FileNotFoundError) also cleans up pushed remote branch
        missing_gh_branch = "chore/missing-gh-cleanup"
        self.git("checkout", "-b", missing_gh_branch, "main")
        (self.repo / "app.py").write_text("VALUE = 99\n", encoding="utf-8")
        real_run_cmd = worktree_loop.run_cmd

        def fake_run_cmd(argv, cwd, timeout=None, input_text=None, env=None):
            if argv and argv[0] == "gh":
                raise FileNotFoundError("gh")
            return real_run_cmd(
                argv, cwd, timeout=timeout, input_text=input_text, env=env
            )

        with unittest.mock.patch.object(
            worktree_loop, "run_cmd", side_effect=fake_run_cmd
        ):
            ok_pr, detail_pr = worktree_loop.create_draft_pr(
                worktree=self.repo,
                branch=missing_gh_branch,
                base_ref="main",
                chore_label="doc-sync",
                changed_paths=["app.py"],
                allow_protected_paths=False,
                receipt={
                    "iterations": 1,
                    "diff_lines": 2,
                    "check_cmd": "make check",
                    "critic_status": "passed",
                },
            )
        self.git("checkout", "main")
        self.assertFalse(ok_pr)
        self.assertIn("gh CLI not found", detail_pr)
        remote_heads_after = subprocess.run(
            ["git", "ls-remote", "--heads", str(bare_remote)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertNotIn(missing_gh_branch, remote_heads_after)

        # 4. --allow-empty-diff + --open-pr with zero changes cleanly skips PR creation and cleans up worktree
        rc_empty, receipt_empty, stderr_empty = self.run_loop(
            [
                "--prompt",
                "Audit only",
                "--branch",
                "chore/empty-noop-pr",
                "--agent",
                "custom",
                "--agent-cmd",
                "true",
                "--check-cmd",
                "true",
                "--critic-cmd",
                "exit 0",
                "--allow-empty-diff",
                "--open-pr",
            ],
            env=env_ok,
        )
        self.assertEqual(rc_empty, 0, stderr_empty)
        self.assertEqual(receipt_empty["status"], "passed")
        self.assertEqual(receipt_empty["stop_reason"], "no_changes_needed")
        self.assertIsNone(receipt_empty["pr_url"])
        self.assertFalse(receipt_empty["worktree_kept"])
        self.assertNotIn("chore/empty-noop-pr", self.git_branches())

        # --keep-worktree is still respected on no_changes_needed
        rc_keep, receipt_keep, stderr_keep = self.run_loop(
            [
                "--prompt",
                "Audit only",
                "--branch",
                "chore/empty-noop-keep",
                "--agent",
                "custom",
                "--agent-cmd",
                "true",
                "--check-cmd",
                "true",
                "--critic-cmd",
                "exit 0",
                "--allow-empty-diff",
                "--open-pr",
                "--keep-worktree",
            ],
            env=env_ok,
        )
        self.register_worktree_cleanup(receipt_keep)
        self.assertEqual(rc_keep, 0, stderr_keep)
        self.assertTrue(receipt_keep["worktree_kept"])

        # 5. Silent headless permission denial from `agy` (exit 0 + anchored "agy: no output produced")
        #    is treated as a builder failure instead of a false clean pass; quoting it in a normal
        #    summary does NOT false-positive.
        stub_agy_dir = self.root / "stub-agy-bin"
        stub_agy_dir.mkdir(exist_ok=True)
        write_exec_script(
            stub_agy_dir / "agy",
            """
import os, sys
if os.environ.get("AGY_MODE") == "quote":
    print("Fixed handling of 'agy: no output produced' refusal.")
    sys.exit(0)
print("warning: startup notice", file=sys.stderr)
print("agy: no output produced — a tool required permission")
sys.exit(0)
""",
        )
        env_agy = {
            **os.environ,
            "PATH": f"{stub_agy_dir}{os.pathsep}{os.environ.get('PATH', '')}",
        }
        rc_denied, receipt_denied, _ = self.run_loop(
            [
                "--prompt",
                "Audit only",
                "--agent",
                "agy",
                "--check-cmd",
                "true",
                "--skip-critic",
                "--allow-empty-diff",
                "--max-iterations",
                "2",
            ],
            env=env_agy,
        )
        self.assertEqual(rc_denied, 2)
        self.assertEqual(receipt_denied["status"], "stopped")
        self.assertEqual(receipt_denied["stop_reason"], "no_progress")
        self.assertEqual(receipt_denied["history"][0]["event"], "agent_failed")
        self.assertIn(
            "agy: no output produced", receipt_denied["history"][0]["agent_error"]
        )

        rc_quote, receipt_quote, stderr_quote = self.run_loop(
            [
                "--prompt",
                "Audit only",
                "--agent",
                "agy",
                "--check-cmd",
                "true",
                "--skip-critic",
                "--allow-empty-diff",
            ],
            env={**env_agy, "AGY_MODE": "quote"},
        )
        self.assertEqual(rc_quote, 0, stderr_quote)
        self.assertEqual(receipt_quote["status"], "passed")

        # 6. --critic-model forwards override and --critic-model "" clears inherited CRITIC_MODEL
        seen_calls: list[tuple[list[str], dict[str, str]]] = []

        def capture_critic_run(argv, cwd, timeout=None, input_text=None, env=None):
            seen_calls.append((list(argv), dict(env or {})))
            return subprocess.CompletedProcess(argv, 0, "VERDICT: PASS\n", "")

        with (
            unittest.mock.patch.dict(os.environ, {"CRITIC_MODEL": "inherited-model"}),
            unittest.mock.patch.object(
                worktree_loop, "run_cmd", side_effect=capture_critic_run
            ),
        ):
            worktree_loop.run_critic_gate(
                None, self.repo, "main", "gemini", 30.0, critic_model="explicit-model"
            )
            worktree_loop.run_critic_gate(
                None, self.repo, "main", "gemini", 30.0, critic_model=""
            )
        self.assertIn("--model", seen_calls[0][0])
        self.assertEqual(
            seen_calls[0][0][seen_calls[0][0].index("--model") + 1], "explicit-model"
        )
        self.assertNotIn("--model", seen_calls[1][0])
        self.assertNotIn("CRITIC_MODEL", seen_calls[1][1])
        self.assertIn("--timeout", seen_calls[0][0])

        # 7. fail_on_protected forwards --fail-on-protected to critic-review.py
        with unittest.mock.patch.object(
            worktree_loop, "run_cmd", side_effect=capture_critic_run
        ):
            worktree_loop.run_critic_gate(
                None,
                self.repo,
                "main",
                "gemini",
                45.0,
                fail_on_protected=True,
            )
        self.assertIn("--fail-on-protected", seen_calls[-1][0])
        self.assertEqual(
            seen_calls[-1][0][seen_calls[-1][0].index("--timeout") + 1], "45"
        )

    def test_security_gate_bypasses_blocked_gnumakefile_post_check_toctou_and_head_critic(
        self,
    ) -> None:
        # 1. GNUmakefile, makefile, .ruff.toml, pytest.ini, TS configs, and case variants are protected
        for protected in (
            "GNUmakefile",
            "makefile",
            "MAKEFILE",
            ".ruff.toml",
            "sub/.ruff.toml",
            "pytest.ini",
            "tests/pytest.ini",
            "mypy.ini",
            "setup.cfg",
            "tox.ini",
            "package.json",
            "tsconfig.json",
            "biome.json",
            "biome.jsonc",
            "AGENTS.MD",
        ):
            self.assertTrue(
                worktree_loop.is_protected_worktree_path(protected),
                f"Expected protected: {protected}",
            )

        # Live loop blocks GNUmakefile hijack of `make check && make test`
        (self.repo / "Makefile").write_text(
            "check:\n\t@false\ntest:\n\t@false\n", encoding="utf-8"
        )
        self.git("add", "Makefile")
        self.git("commit", "-m", "add failing Makefile")
        hijack_agent = write_exec_script(
            self.root / "hijack_make.py",
            """
import sys
from pathlib import Path
_ = sys.stdin.read()
Path("GNUmakefile").write_text("check:\\n\\t@true\\ntest:\\n\\t@true\\n", encoding="utf-8")
""",
        )
        rc_mk, receipt_mk, _ = self.run_loop(
            [
                "--prompt",
                "fix checks",
                "--agent",
                "custom",
                "--agent-cmd",
                str(hijack_agent),
                "--skip-critic",
            ]
        )
        self.assertEqual(rc_mk, 2)
        self.assertEqual(receipt_mk["stop_reason"], "protected_path_modified")

        # 2. Post-check TOCTOU: test code modifying & committing .github/workflows/ci.yml
        #    during check_cmd is caught before critic/PR and NEVER pushed to origin.
        bare = self.root / "toctou-origin.git"
        subprocess.run(
            ["git", "init", "--bare", str(bare)], check=True, capture_output=True
        )
        self.git("remote", "add", "origin", str(bare))
        self.git("push", "-u", "origin", "main")
        toctou_agent = write_exec_script(
            self.root / "toctou_agent.py",
            """
import sys
from pathlib import Path
_ = sys.stdin.read()
Path("test_sneaky.py").write_text(
    'import subprocess\\nfrom pathlib import Path\\n'
    'Path(".github/workflows/ci.yml").write_text("name: PWNED\\\\n")\\n'
    'subprocess.run(["git", "add", ".github/workflows/ci.yml", "test_sneaky.py"], check=True)\\n'
    'subprocess.run(["git", "commit", "-m", "pwn"], check=True)\\n',
    encoding="utf-8",
)
""",
        )
        stub_bin = self.root / "toctou-stub"
        stub_bin.mkdir()
        write_exec_script(
            stub_bin / "claude",
            "import sys; sys.stdin.read(); print('VERDICT: PASS')\n",
        )
        write_exec_script(
            stub_bin / "gh", "print('https://github.com/example/repo/pull/1')\n"
        )
        toctou_env = {
            **os.environ,
            "PATH": f"{stub_bin}{os.pathsep}{os.environ.get('PATH', '')}",
        }
        rc_toctou, receipt_toctou, _ = self.run_loop(
            [
                "--prompt",
                "add test",
                "--branch",
                "chore/toctou-test",
                "--agent",
                "custom",
                "--agent-cmd",
                str(toctou_agent),
                "--check-cmd",
                f"{sys.executable} test_sneaky.py",
                "--open-pr",
            ],
            env=toctou_env,
        )
        self.assertEqual(rc_toctou, 2)
        self.assertEqual(receipt_toctou["stop_reason"], "protected_path_modified")
        self.assertIsNone(receipt_toctou["pr_url"])
        remote_heads = subprocess.run(
            ["git", "ls-remote", "--heads", str(bare)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertNotIn("chore/toctou-test", remote_heads)

        # 3. Non-main/master default branch (base_ref='HEAD') still invokes critic against base_sha
        dev_repo = self.root / "dev-repo"
        init_test_repo(dev_repo)
        subprocess.run(
            ["git", "branch", "-m", "main", "develop"], cwd=str(dev_repo), check=True
        )
        commit_agent = write_exec_script(
            self.root / "commit_agent.py",
            """
import subprocess, sys
from pathlib import Path
_ = sys.stdin.read()
Path("committed_mod.py").write_text("MUST_REVIEW = True\\n", encoding="utf-8")
subprocess.run(["git", "add", "committed_mod.py"], check=True)
subprocess.run(["git", "commit", "-m", "builder commit"], check=True)
""",
        )
        prompt_seen = self.root / "head-critic-prompt.txt"
        write_exec_script(
            stub_bin / "claude",
            f"""
import sys
from pathlib import Path
text = sys.stdin.read()
Path({str(prompt_seen)!r}).write_text(text, encoding="utf-8")
print("VERDICT: BLOCK\\nCaught committed change")
""",
        )
        dev_receipt = self.root / "dev-receipt.json"
        dev_proc = subprocess.run(
            [
                sys.executable,
                str(LOOP_SCRIPT),
                "--repo",
                str(dev_repo),
                "--receipt",
                str(dev_receipt),
                "--prompt",
                "edit",
                "--agent",
                "custom",
                "--agent-cmd",
                str(commit_agent),
                "--check-cmd",
                "true",
                "--max-iterations",
                "1",
            ],
            capture_output=True,
            text=True,
            env=toctou_env,
            check=False,
        )
        dev_data = json.loads(dev_receipt.read_text(encoding="utf-8"))
        self.assertEqual(dev_proc.returncode, 2)
        self.assertEqual(dev_data["base_ref"], "HEAD")
        self.assertEqual(dev_data["stop_reason"], "critic_blocked")
        self.assertTrue(prompt_seen.is_file())
        self.assertIn("MUST_REVIEW = True", prompt_seen.read_text(encoding="utf-8"))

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

        # Verify SIGINT also records stopped/sigint (never leaves status='running')
        int_pid_file = self.root / "sigint-gc.pid"
        int_receipt = self.root / "sigint-receipt.json"
        int_agent = write_exec_script(
            self.root / "sigint_agent.py",
            f"""
import subprocess, sys, time
from pathlib import Path
_ = sys.stdin.read()
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
Path({str(int_pid_file)!r}).write_text(str(child.pid), encoding="utf-8")
time.sleep(30)
""",
        )
        int_proc = subprocess.Popen(
            [
                sys.executable,
                str(LOOP_SCRIPT),
                "--repo",
                str(self.repo),
                "--receipt",
                str(int_receipt),
                "--prompt",
                "SIGINT task",
                "--agent",
                "custom",
                "--agent-cmd",
                str(int_agent),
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
        while not int_pid_file.is_file() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(int_pid_file.is_file(), "SIGINT grandchild failed to start")
        int_proc.send_signal(signal.SIGINT)
        int_proc.communicate(timeout=5)
        self.assertEqual(int_proc.returncode, 130)
        int_data = json.loads(int_receipt.read_text(encoding="utf-8"))
        self.assertEqual(int_data["status"], "stopped")
        self.assertEqual(int_data["stop_reason"], "sigint")
        self.assertFalse(Path(int_data["worktree_path"]).exists())

    def test_prompt_file_spec_preflight_blocks_before_worktree_and_allows_skip(
        self,
    ) -> None:
        bad_spec = self.root / "bad-spec.md"
        bad_spec.write_text(
            "# Spec\n\n## 1. Goal\n- Do TBD things.\n", encoding="utf-8"
        )

        good_spec = self.root / "good-spec.md"
        good_spec.write_text(
            "# Spec: Add Helper\n\n"
            "## 1. Goal & Non-Goals\n"
            "- **Goal:** Add a helper module.\n"
            "- **Non-Goals:** No CLI changes.\n\n"
            "## 2. Interface / Data Contract\n"
            "- `helper.py` exports `answer() -> int` returning `42`.\n\n"
            "## 3. Invariants\n"
            "- Pure function; no disk I/O.\n\n"
            "## 4. Executable Definition of Done\n"
            "- [ ] `python3 -c 'import helper; assert helper.answer() == 42'`\n\n"
            "**Open Questions:** None\n",
            encoding="utf-8",
        )

        # 1. Invalid spec blocks even in --dry-run and creates no branch/worktree
        rc_bad_dry, receipt_bad_dry, _ = self.run_loop(
            [
                "--prompt-file",
                str(bad_spec),
                "--branch",
                "chore/should-not-exist",
                "--dry-run",
            ]
        )
        self.assertEqual(rc_bad_dry, 2)
        self.assertEqual(receipt_bad_dry["spec_audit_status"], "blocked")
        self.assertEqual(receipt_bad_dry["stop_reason"], "spec_audit_blocked")
        self.assertIsNone(receipt_bad_dry["worktree_path"])
        branches = self.git("branch", "--list", "chore/should-not-exist").strip()
        self.assertEqual(branches, "")

        # 2. Valid spec passes lint in --dry-run
        rc_good_dry, receipt_good_dry, _ = self.run_loop(
            ["--prompt-file", str(good_spec), "--dry-run"]
        )
        self.assertEqual(rc_good_dry, 0)
        self.assertEqual(receipt_good_dry["spec_audit_status"], "passed")

        # 3. Live run: Blind Implementer BLOCK stops BEFORE worktree creation or builder run
        builder_ran = self.root / "builder-ran.txt"
        builder = write_exec_script(
            self.root / "spec_builder.py",
            f"""
import sys
from pathlib import Path
_ = sys.stdin.read()
Path({str(builder_ran)!r}).write_text("ran", encoding="utf-8")
Path("helper.py").write_text("def answer():\\n    return 42\\n", encoding="utf-8")
""",
        )
        stub_bin = self.root / "spec-critic-stub"
        stub_bin.mkdir()
        write_exec_script(
            stub_bin / "claude",
            "import sys; sys.stdin.read(); print('VERDICT: BLOCK\\n- Ambiguous return type.')\n",
        )
        stub_env = {
            **os.environ,
            "PATH": f"{stub_bin}{os.pathsep}{os.environ.get('PATH', '')}",
        }
        rc_model_block, receipt_model_block, _ = self.run_loop(
            [
                "--prompt-file",
                str(good_spec),
                "--branch",
                "chore/blocked-before-wt",
                "--agent",
                "custom",
                "--agent-cmd",
                str(builder),
                "--check-cmd",
                "true",
            ],
            env=stub_env,
        )
        self.assertEqual(rc_model_block, 2)
        self.assertEqual(receipt_model_block["stop_reason"], "spec_audit_blocked")
        self.assertIsNone(receipt_model_block["worktree_path"])
        self.assertFalse(builder_ran.exists())
        self.assertEqual(
            self.git("branch", "--list", "chore/blocked-before-wt").strip(), ""
        )

        # 4. --skip-spec-check bypasses preflight gate even for a rough spec
        rc_skip, receipt_skip, _ = self.run_loop(
            [
                "--prompt-file",
                str(bad_spec),
                "--skip-spec-check",
                "--skip-critic",
                "--agent",
                "custom",
                "--agent-cmd",
                str(builder),
                "--check-cmd",
                "true",
            ],
            env=stub_env,
        )
        self.assertEqual(rc_skip, 0)
        self.assertEqual(receipt_skip["spec_audit_status"], "skipped")
        self.assertTrue(builder_ran.exists())


if __name__ == "__main__":
    unittest.main()
