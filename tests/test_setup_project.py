"""Scaffold, template integrity, skill frontmatter, and zero-personal-leak tests."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SETUP_SCRIPT = REPO_ROOT / "bin" / "setup-project.sh"
INSTALL_SCRIPT = REPO_ROOT / "install.sh"
SYNC_SKILLS_SCRIPT = REPO_ROOT / "bin" / "sync-skills.sh"
AGENTSHIELD_SCRIPT = REPO_ROOT / "bin" / "agentshield-check.sh"

EXPECTED_SKILLS = {
    "catch-up",
    "cross-model-critic",
    "quiz-me-before-merge",
    "retro",
    "tdd",
    "to-spec",
    "to-tickets",
    "writing-for-agents",
}

FORBIDDEN_SKILL_REFS_RE = re.compile(
    r"\b(hunk-review|hunk|spec-gate|grounded-review|pr-review-deep|design-tests|explain-simply"
    r"|ai-security-review|architecture-reviewer|blindspot-pass|compare-architectures"
    r"|handoff|knowledge-extractor|plan-writer|source-verifier|write-docs)\b"
    r"|/(verify|grill-me|to-tickets|review|security-review|security-scan)\b"
    r"|skills/shared|system/critic-review\.py|lens #11|global instructions",
    re.IGNORECASE,
)

MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]*)?\)")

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
        self.assertEqual(
            {sf.parent.name for sf in skill_files},
            EXPECTED_SKILLS,
            "Unexpected skill set under skills/",
        )
        # No non-skill directories (like skills/shared) should exist under skills/
        subdirs = {p.name for p in skills_dir.iterdir() if p.is_dir()}
        self.assertEqual(subdirs, EXPECTED_SKILLS)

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
            bad = FORBIDDEN_SKILL_REFS_RE.search(text)
            self.assertIsNone(
                bad,
                f"Broken or foreign reference in {sf.relative_to(REPO_ROOT)}: {bad.group(0) if bad else ''}",
            )

    def test_local_markdown_links_resolve(self) -> None:
        doc_files = [
            REPO_ROOT / "README.md",
            REPO_ROOT / "skills" / "README.md",
            *sorted((REPO_ROOT / "docs").rglob("*.md")),
        ]
        self.assertTrue((REPO_ROOT / "docs" / "ARCHITECTURE.md").is_file())
        self.assertTrue((REPO_ROOT / "docs" / "adr" / "README.md").is_file())
        broken: list[str] = []
        for doc in doc_files:
            text = doc.read_text(encoding="utf-8")
            for match in MD_LINK_RE.finditer(text):
                target = match.group(1).strip()
                if not target or target.startswith(("http://", "https://", "mailto:")):
                    continue
                resolved = (doc.parent / target).resolve()
                if not resolved.exists():
                    broken.append(f"{doc.relative_to(REPO_ROOT)} -> {target}")
        self.assertEqual(
            broken, [], "Broken local markdown links:\n" + "\n".join(broken)
        )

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

            # 1. Dry-run must leave disk completely untouched
            dry = subprocess.run(
                [
                    str(INSTALL_SCRIPT),
                    "--bin-dir",
                    str(bin_dir),
                    "--skills-dir",
                    str(skills_dir),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertFalse(bin_dir.exists())
            self.assertFalse(skills_dir.exists())

            # 2. Pre-existing foreign symlinks must NOT be overwritten
            bin_dir.mkdir()
            skills_dir.mkdir()
            foreign_bin_target = root / "foreign-tool"
            foreign_bin_target.write_text("#!/bin/sh\n", encoding="utf-8")
            foreign_bin_link = bin_dir / "critic-review.py"
            foreign_bin_link.symlink_to(foreign_bin_target)

            foreign_skill_target = root / "foreign-skill"
            foreign_skill_target.mkdir()
            foreign_skill_link = skills_dir / "tdd"
            foreign_skill_link.symlink_to(foreign_skill_target)

            # 3. Install via symlinked repo path and verify canonical targets (cd -P)
            repo_symlink = root / "repo-link"
            repo_symlink.symlink_to(REPO_ROOT)

            res = subprocess.run(
                [
                    str(repo_symlink / "install.sh"),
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
            self.assertEqual(
                (bin_dir / "setup-project.sh").readlink(),
                (REPO_ROOT / "bin" / "setup-project.sh").resolve(),
            )
            self.assertEqual(
                (bin_dir / "worktree-loop.py").readlink(),
                (REPO_ROOT / "bin" / "worktree-loop.py").resolve(),
            )
            self.assertEqual(
                (skills_dir / "catch-up").readlink(),
                (REPO_ROOT / "skills" / "catch-up").resolve(),
            )
            # Foreign symlinks preserved untouched
            self.assertEqual(foreign_bin_link.readlink(), foreign_bin_target)
            self.assertEqual(foreign_skill_link.readlink(), foreign_skill_target)

            # 4. Uninstall via CANONICAL install.sh cleanly removes repo symlinks while keeping foreign symlinks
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
            self.assertFalse((bin_dir / "setup-project.sh").is_symlink())
            self.assertFalse((skills_dir / "catch-up").exists())
            self.assertFalse((skills_dir / "catch-up").is_symlink())
            self.assertEqual(foreign_bin_link.readlink(), foreign_bin_target)
            self.assertEqual(foreign_skill_link.readlink(), foreign_skill_target)

    def test_shell_cli_arg_guards_and_help(self) -> None:
        for bad_args in (
            [str(INSTALL_SCRIPT), "--bin-dir"],
            [str(INSTALL_SCRIPT), "--bin-dir", ""],
            [str(INSTALL_SCRIPT), "--bin-dir", "--dry-run"],
            [str(INSTALL_SCRIPT), "--skills-dir"],
        ):
            res = subprocess.run(bad_args, capture_output=True, text=True, check=False)
            self.assertNotEqual(res.returncode, 0, f"Expected failure for {bad_args}")
            self.assertIn("requires a non-empty value", res.stderr)

        for bad_sync in (
            [str(SYNC_SKILLS_SCRIPT), "--target"],
            [str(SYNC_SKILLS_SCRIPT), "--target", ""],
            [str(SYNC_SKILLS_SCRIPT), "--target", "--dry-run"],
        ):
            res = subprocess.run(bad_sync, capture_output=True, text=True, check=False)
            self.assertNotEqual(res.returncode, 0, f"Expected failure for {bad_sync}")
            self.assertIn("requires a non-empty directory", res.stderr)

        as_help = subprocess.run(
            [str(AGENTSHIELD_SCRIPT), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(as_help.returncode, 0, as_help.stderr)
        self.assertIn("Usage: agentshield-check.sh", as_help.stdout)

        # Verify agentshield-check.sh forwards leading flags safely with npm_config_ignore_scripts=true
        with tempfile.TemporaryDirectory(prefix="ssf-as-") as tmp:
            stub_bin = Path(tmp)
            stub_npx = stub_bin / "npx"
            stub_npx.write_text(
                '#!/bin/sh\necho "IGNORE=$npm_config_ignore_scripts ARGS=$*"\n',
                encoding="utf-8",
            )
            stub_npx.chmod(0o755)
            env = {**os.environ, "PATH": f"{stub_bin}:{os.environ.get('PATH', '')}"}
            fwd = subprocess.run(
                [str(AGENTSHIELD_SCRIPT), "--format", "json"],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(fwd.returncode, 0, fwd.stderr)
            self.assertIn("IGNORE=true", fwd.stdout)
            self.assertIn("--path . --min-severity high --format json", fwd.stdout)

            # Explicit --path must not be duplicated
            explicit = subprocess.run(
                [str(AGENTSHIELD_SCRIPT), "--path", "/tmp/demo"],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(explicit.returncode, 0, explicit.stderr)
            self.assertEqual(explicit.stdout.count("--path"), 1, explicit.stdout)


if __name__ == "__main__":
    unittest.main()
