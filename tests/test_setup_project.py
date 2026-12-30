"""Scaffold, template integrity, skill frontmatter, and zero-personal-leak tests."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SETUP_SCRIPT = REPO_ROOT / "bin" / "setup-project.sh"
INSTALL_SCRIPT = REPO_ROOT / "install.sh"

SHA_USES_RE = re.compile(r"uses:\s+([A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+)@([0-9a-f]{40})\b")
ANY_USES_RE = re.compile(r"^\s*-?\s*uses:\s+(.+)$")
LEAK_RE = re.compile(
    r"/Users/[A-Za-z0-9._-]+/|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|GIA-XX",
    re.IGNORECASE,
)


class SoloFactoryIntegrityTests(unittest.TestCase):
    def test_zero_personal_leaks_across_repository(self) -> None:
        hits: list[str] = []
        for path in REPO_ROOT.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(REPO_ROOT).as_posix()
            if (
                rel.startswith((".git/", ".notes/", "__pycache__/"))
                or rel == "tests/test_setup_project.py"
            ):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for lineno, line in enumerate(text.splitlines(), 1):
                if LEAK_RE.search(line):
                    hits.append(f"{rel}:{lineno}: {line.strip()}")
        self.assertEqual(
            hits, [], "Personal reference leak(s) found:\n" + "\n".join(hits)
        )

    def test_all_workflow_actions_are_40_char_sha_pinned(self) -> None:
        wf_files = [
            *REPO_ROOT.glob(".github/workflows/*.yml"),
            *REPO_ROOT.glob("templates/project-starter/ci*.yml"),
        ]
        self.assertGreater(len(wf_files), 0)
        for wf in wf_files:
            for lineno, line in enumerate(
                wf.read_text(encoding="utf-8").splitlines(), 1
            ):
                if ANY_USES_RE.match(line):
                    self.assertRegex(
                        line,
                        SHA_USES_RE,
                        f"Unpinned GitHub Action at {wf.relative_to(REPO_ROOT)}:{lineno}",
                    )

    def test_all_skills_have_strict_harness_agnostic_frontmatter(self) -> None:
        skills_dir = REPO_ROOT / "skills"
        skill_files = sorted(skills_dir.glob("*/SKILL.md"))
        self.assertGreaterEqual(len(skill_files), 20)
        for sf in skill_files:
            text = sf.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---\n"), f"Missing frontmatter in {sf}")
            fm = text.split("---\n", 2)[1]
            keys = [
                line.split(":", 1)[0].strip()
                for line in fm.splitlines()
                if line and not line.startswith(" ")
            ]
            self.assertEqual(
                set(keys),
                {"name", "description"},
                f"Extra frontmatter keys in {sf}: {keys}",
            )
            self.assertIn(f"name: {sf.parent.name}", fm)

    def test_setup_project_new_and_retrofit_all_stacks(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ssf-test-") as tmp:
            root = Path(tmp)
            # 1. Dry-run leaves disk clean
            dry = subprocess.run(
                [
                    str(SETUP_SCRIPT),
                    "--new",
                    "dry-app",
                    "--dir",
                    str(root / "dry-app"),
                    "--stack",
                    "python",
                    "--dry-run",
                    "--no-pre-commit-install",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertFalse((root / "dry-app").exists())

            # 2. All 3 stacks scaffold cleanly
            for stack in ("python", "ts-web", "universal"):
                target = root / f"app-{stack}"
                args = [
                    str(SETUP_SCRIPT),
                    "--new",
                    f"app-{stack}",
                    "--dir",
                    str(target),
                    "--stack",
                    stack,
                    "--with-agentshield",
                    "--no-pre-commit-install",
                ]
                if stack != "ts-web":
                    args.append("--with-holdout")
                res = subprocess.run(args, capture_output=True, text=True, check=False)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertTrue((target / "AGENTS.md").is_file())
                self.assertLess(
                    len(
                        (target / "AGENTS.md").read_text(encoding="utf-8").splitlines()
                    ),
                    100,
                )
                self.assertEqual(
                    json.loads(
                        (target / ".agents/skills.json").read_text(encoding="utf-8")
                    ),
                    {"entries": []},
                )
                self.assertIn(
                    "default-days: 7",
                    (target / ".github/dependabot.yml").read_text(encoding="utf-8"),
                )
                self.assertFalse(
                    (target / ".github/workflows/dependabot-linear.yml").exists()
                )
                if stack != "ts-web":
                    self.assertTrue((target / "src/app.py").is_file())
                    self.assertTrue((target / "tests/test_smoke.py").is_file())
                    self.assertTrue((target / "tests/holdout/pytest.ini").is_file())
                    self.assertTrue(
                        (target / "tests/holdout/test_holdout_smoke.py").is_file()
                    )

            # 3. Non-destructive retrofit preserves custom AGENTS.md and appends .notes/ to .gitignore
            existing = root / "existing"
            existing.mkdir()
            (existing / "AGENTS.md").write_text("# Custom Contract\n", encoding="utf-8")
            (existing / ".gitignore").write_text("*.log\n", encoding="utf-8")
            ret = subprocess.run(
                [
                    str(SETUP_SCRIPT),
                    "--retrofit",
                    str(existing),
                    "--stack",
                    "python",
                    "--no-pre-commit-install",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ret.returncode, 0, ret.stderr)
            self.assertIn(
                "# Custom Contract",
                (existing / "AGENTS.md").read_text(encoding="utf-8"),
            )
            self.assertIn(
                ".notes/", (existing / ".gitignore").read_text(encoding="utf-8")
            )

    def test_install_script_dry_run_and_custom_targets(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ssf-inst-") as tmp:
            root = Path(tmp)
            bin_dir = root / "bin"
            skills_dir = root / "skills"
            res = subprocess.run(
                [
                    str(INSTALL_SCRIPT),
                    "--bin-dir",
                    str(bin_dir),
                    "--skills-dir",
                    str(skills_dir),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue((bin_dir / "setup-project.sh").is_symlink())
            self.assertTrue((bin_dir / "critic-review.py").is_symlink())
            self.assertTrue((bin_dir / "worktree-loop.py").is_symlink())
            self.assertTrue((skills_dir / "tdd").is_symlink())
            self.assertTrue((skills_dir / "catch-up").is_symlink())

            # Uninstall cleanly removes symlinks
            un = subprocess.run(
                [
                    str(INSTALL_SCRIPT),
                    "--bin-dir",
                    str(bin_dir),
                    "--skills-dir",
                    str(skills_dir),
                    "--uninstall",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(un.returncode, 0, un.stderr)
            self.assertFalse((bin_dir / "setup-project.sh").exists())
            self.assertFalse((skills_dir / "tdd").exists())


if __name__ == "__main__":
    unittest.main()
