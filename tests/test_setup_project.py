"""Scaffold, template integrity, SHA parity, skill frontmatter, and zero-leak tests."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import tomllib  # type: ignore[import-not-found]
except ModuleNotFoundError:  # Python < 3.11
    tomllib = None

try:
    import yaml  # type: ignore[import-not-found]
except ModuleNotFoundError:
    yaml = None

REPO_ROOT = Path(__file__).resolve().parent.parent
SETUP_SCRIPT = REPO_ROOT / "bin" / "setup-project.py"
INSTALL_SCRIPT = REPO_ROOT / "install.sh"
SYNC_SKILLS_SCRIPT = REPO_ROOT / "bin" / "sync-skills.sh"
AGENTSHIELD_SCRIPT = REPO_ROOT / "bin" / "agentshield-check.sh"

EXPECTED_SKILLS = {
    "catch-up",
    "cross-model-critic",
    "design-gates",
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


def parse_yaml_file(test: unittest.TestCase, path: Path) -> object:
    """Parse and validate YAML syntax using PyYAML or built-in Ruby YAML parser."""
    if yaml is not None:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    if shutil.which("ruby"):
        res = subprocess.run(
            [
                "ruby",
                "-ryaml",
                "-rjson",
                "-e",
                "puts JSON.generate(YAML.load_file(ARGV[0]))",
                str(path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        test.assertEqual(res.returncode, 0, f"Invalid YAML in {path}:\n{res.stderr}")
        return json.loads(res.stdout)
    test.fail(f"No YAML parser (PyYAML or ruby) available to validate {path}")
    return None


def assert_valid_toml(test: unittest.TestCase, path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    if tomllib is not None:
        tomllib.loads(text)
    else:
        test.assertIn("[project]", text)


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

    def test_all_workflow_actions_are_40_char_sha_pinned_and_in_parity(self) -> None:
        repo_ci = REPO_ROOT / ".github" / "workflows" / "ci.yml"
        canonical_shas: dict[str, str] = {}
        for lineno, line in enumerate(
            repo_ci.read_text(encoding="utf-8").splitlines(), 1
        ):
            if ANY_USES_RE.match(line):
                m = SHA_USES_RE.search(line)
                self.assertIsNotNone(m, f"Unpinned action in ci.yml:{lineno}")
                assert m is not None
                canonical_shas[m.group(1)] = m.group(2)

        self.assertGreater(len(canonical_shas), 0)

        wf_files = [
            *sorted(REPO_ROOT.glob(".github/workflows/*.yml")),
            *sorted(REPO_ROOT.glob("templates/project-starter/ci*.yml")),
        ]
        for wf in wf_files:
            for lineno, line in enumerate(
                wf.read_text(encoding="utf-8").splitlines(), 1
            ):
                if ANY_USES_RE.match(line):
                    m = SHA_USES_RE.search(line)
                    self.assertIsNotNone(
                        m,
                        f"Unpinned GitHub Action at {wf.relative_to(REPO_ROOT)}:{lineno}",
                    )
                    assert m is not None
                    action, sha = m.group(1), m.group(2)
                    if action in canonical_shas:
                        self.assertEqual(
                            sha,
                            canonical_shas[action],
                            f"Action SHA drift for {action} in {wf.relative_to(REPO_ROOT)}:{lineno} "
                            f"(expected {canonical_shas[action]} from .github/workflows/ci.yml)",
                        )

    def test_all_skills_have_strict_harness_agnostic_frontmatter(self) -> None:
        skills_dir = REPO_ROOT / "skills"
        skill_files = sorted(skills_dir.glob("*/SKILL.md"))
        self.assertEqual(
            {sf.parent.name for sf in skill_files},
            EXPECTED_SKILLS,
            "Unexpected skill set under skills/",
        )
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
            REPO_ROOT / "AGENTS.md",
            REPO_ROOT / "skills" / "README.md",
            REPO_ROOT / "templates" / "project-starter" / "README.md",
            *sorted((REPO_ROOT / "docs").rglob("*.md")),
            *sorted((REPO_ROOT / "skills").glob("*/SKILL.md")),
            *sorted((REPO_ROOT / "templates" / "fleet-chores").glob("*.md")),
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
            # 1. Invalid project names rejected
            for bad_name in ("../escape", "bad name", "foo/bar"):
                bad = subprocess.run(
                    [
                        sys.executable,
                        str(SETUP_SCRIPT),
                        "--new",
                        bad_name,
                        "--dir",
                        str(root / "bad"),
                        "--stack",
                        "python",
                        "--no-pre-commit-install",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(bad.returncode, 0, f"Should reject {bad_name!r}")

            # 2. Dry-run leaves disk completely clean
            dry = subprocess.run(
                [
                    sys.executable,
                    str(SETUP_SCRIPT),
                    "--new",
                    "dry-app",
                    "--dir",
                    str(root / "dry-app"),
                    "--stack",
                    "python",
                    "--with-agentshield",
                    "--with-holdout",
                    "--dry-run",
                    "--no-pre-commit-install",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertFalse((root / "dry-app").exists())

            # 3. All 3 stacks scaffold cleanly with valid YAML, TOML, JSON, and runnable tests
            for stack in ("python", "ts-web", "universal"):
                target = root / f"app-{stack}"
                args = [
                    sys.executable,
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

                # Core contract, ADRs, Architecture map, and no Linear/unused boilerplate
                agents_text = (target / "AGENTS.md").read_text(encoding="utf-8")
                self.assertLess(len(agents_text.splitlines()), 100)
                self.assertNotIn("TEAM_UUID", agents_text)
                self.assertFalse((target / ".agents").exists())
                self.assertTrue((target / "docs/ARCHITECTURE.md").is_file())
                self.assertTrue((target / "docs/adr/README.md").is_file())
                self.assertTrue((target / "docs/adr/_template.md").is_file())
                self.assertTrue((target / ".notes/README.md").is_file())
                self.assertIn(
                    "default-days: 7",
                    (target / ".github/dependabot.yml").read_text(encoding="utf-8"),
                )

                # Validate generated YAML files and verify appended jobs exist
                ci_data = parse_yaml_file(self, target / ".github/workflows/ci.yml")
                self.assertIsInstance(ci_data, dict)
                assert isinstance(ci_data, dict)
                self.assertIn("agentshield-audit", ci_data["jobs"])
                if stack != "ts-web":
                    self.assertIn("holdout-e2e", ci_data["jobs"])
                parse_yaml_file(self, target / ".github/dependabot.yml")
                parse_yaml_file(self, target / ".pre-commit-config.yaml")

                if stack in {"python", "universal"}:
                    assert_valid_toml(self, target / "pyproject.toml")
                    self.assertIn(
                        "--ignore=tests/holdout",
                        (target / "pyproject.toml").read_text(encoding="utf-8"),
                    )
                    self.assertTrue((target / "src/app.py").is_file())
                    self.assertTrue((target / "tests/test_smoke.py").is_file())
                    self.assertTrue((target / "tests/holdout/pytest.ini").is_file())
                    self.assertTrue(
                        (target / "tests/holdout/test_holdout_smoke.py").is_file()
                    )

                if stack in {"ts-web", "universal"}:
                    pkg = json.loads(
                        (target / "package.json").read_text(encoding="utf-8")
                    )
                    self.assertEqual(pkg["name"], f"app-{stack}")
                    self.assertIn("@biomejs/biome", pkg.get("devDependencies", {}))
                    self.assertIn("typescript", pkg.get("devDependencies", {}))
                    json.loads((target / "tsconfig.json").read_text(encoding="utf-8"))
                    biome_cfg = json.loads(
                        (target / "biome.json").read_text(encoding="utf-8")
                    )
                    self.assertIn("2.0.0", biome_cfg.get("$schema", ""))
                    self.assertTrue((target / "src/index.ts").is_file())
                    self.assertTrue((target / "tests/smoke.test.mjs").is_file())
                    if shutil.which("node"):
                        nt = subprocess.run(
                            ["node", "--test", "tests/smoke.test.mjs"],
                            cwd=str(target),
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        self.assertEqual(nt.returncode, 0, nt.stderr)

            # 4. Non-destructive retrofit preserves custom AGENTS.md, safely appends CI job,
            #    and is idempotent even when job keys have inline comments
            existing = root / "existing"
            (existing / ".github/workflows").mkdir(parents=True)
            (existing / "AGENTS.md").write_text("# Custom Contract\n", encoding="utf-8")
            (existing / ".gitignore").write_text("*.log", encoding="utf-8")
            (existing / ".github/workflows/ci.yml").write_text(
                "name: Custom\non: [push]\njobs:\n  build: # keep\n    runs-on: ubuntu-latest\n"
                "    steps:\n      - run: |\n          echo agentshield-audit:",
                encoding="utf-8",
            )
            ret = subprocess.run(
                [
                    sys.executable,
                    str(SETUP_SCRIPT),
                    "--retrofit",
                    str(existing),
                    "--stack",
                    "python",
                    "--with-agentshield",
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
            self.assertTrue((existing / "docs/adr/README.md").is_file())
            ci_data = parse_yaml_file(self, existing / ".github/workflows/ci.yml")
            assert isinstance(ci_data, dict)
            self.assertIn("agentshield-audit", ci_data["jobs"])

            # Re-running with an inline comment on `agentshield-audit:` must skip, not duplicate
            ci_with_comment = (
                (existing / ".github/workflows/ci.yml")
                .read_text(encoding="utf-8")
                .replace("  agentshield-audit:", "  agentshield-audit: # custom", 1)
            )
            (existing / ".github/workflows/ci.yml").write_text(
                ci_with_comment, encoding="utf-8"
            )
            ret2 = subprocess.run(
                [
                    sys.executable,
                    str(SETUP_SCRIPT),
                    "--retrofit",
                    str(existing),
                    "--stack",
                    "python",
                    "--with-agentshield",
                    "--no-pre-commit-install",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ret2.returncode, 0, ret2.stderr)
            self.assertEqual(
                (existing / ".github/workflows/ci.yml")
                .read_text(encoding="utf-8")
                .count("  agentshield-audit:"),
                1,
            )

            # --update-ci overwrites CI without overwriting custom AGENTS.md; --force overwrites AGENTS.md
            upd = subprocess.run(
                [
                    sys.executable,
                    str(SETUP_SCRIPT),
                    "--retrofit",
                    str(existing),
                    "--stack",
                    "python",
                    "--update-ci",
                    "--no-pre-commit-install",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(upd.returncode, 0, upd.stderr)
            self.assertIn(
                "# Custom Contract",
                (existing / "AGENTS.md").read_text(encoding="utf-8"),
            )
            self.assertIn(
                "Semgrep SAST",
                (existing / ".github/workflows/ci.yml").read_text(encoding="utf-8"),
            )

            # 5. Incompatible custom ci.yml is rejected BEFORE creating any files (.notes/, docs/, etc.)
            for idx, bad_yaml in enumerate(
                (
                    "name: Bad\non: [push]\njobs:\n  build:\n    runs-on: ubuntu-latest\nenv:\n  FOO: bar\n",
                    "name: NoJobs\non: [push]\n",
                    "name: FourSpace\non: [push]\njobs:\n    build:\n        runs-on: ubuntu-latest\n",
                )
            ):
                bad_ci = root / f"bad-ci-{idx}"
                (bad_ci / ".github/workflows").mkdir(parents=True)
                (bad_ci / ".github/workflows/ci.yml").write_text(
                    bad_yaml, encoding="utf-8"
                )
                refuse = subprocess.run(
                    [
                        sys.executable,
                        str(SETUP_SCRIPT),
                        "--retrofit",
                        str(bad_ci),
                        "--stack",
                        "python",
                        "--with-agentshield",
                        "--no-pre-commit-install",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(refuse.returncode, 0)
                self.assertIn("Cannot safely append", refuse.stderr)
                self.assertFalse((bad_ci / ".notes").exists())
                self.assertFalse((bad_ci / "docs").exists())
                self.assertFalse((bad_ci / ".pre-commit-config.yaml").exists())

            # 6. --with-holdout rejected for ts-web; graceful warning when pre-commit install fails
            hold_ts = subprocess.run(
                [
                    sys.executable,
                    str(SETUP_SCRIPT),
                    "--new",
                    "bad-ts",
                    "--dir",
                    str(root / "bad-ts"),
                    "--stack",
                    "ts-web",
                    "--with-holdout",
                    "--no-pre-commit-install",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(hold_ts.returncode, 0)

            stub_bin = root / "stub-pc"
            stub_bin.mkdir()
            stub_pc = stub_bin / "pre-commit"
            stub_pc.write_text(
                "#!/bin/sh\necho 'Cowardly refusing hooksPath'\nexit 1\n",
                encoding="utf-8",
            )
            stub_pc.chmod(0o755)
            pc_env = {**os.environ, "PATH": f"{stub_bin}:{os.environ.get('PATH', '')}"}
            pc_res = subprocess.run(
                [
                    sys.executable,
                    str(SETUP_SCRIPT),
                    "--new",
                    "pc-warn-app",
                    "--dir",
                    str(root / "pc-warn-app"),
                    "--stack",
                    "python",
                ],
                capture_output=True,
                text=True,
                env=pc_env,
                check=False,
            )
            self.assertEqual(pc_res.returncode, 0, pc_res.stderr)
            self.assertIn("Cowardly refusing hooksPath", pc_res.stderr)

            # 7. --retrofit skips AGENTS.md when CLAUDE.md already exists (unless --force)
            #    and honors --no-docs independently
            claude_repo = root / "claude-repo"
            claude_repo.mkdir()
            (claude_repo / "CLAUDE.md").write_text(
                "# Project Contract\n", encoding="utf-8"
            )
            claude_res = subprocess.run(
                [
                    sys.executable,
                    str(SETUP_SCRIPT),
                    "--retrofit",
                    str(claude_repo),
                    "--stack",
                    "python",
                    "--no-pre-commit-install",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(claude_res.returncode, 0, claude_res.stderr)
            self.assertFalse((claude_repo / "AGENTS.md").exists())
            self.assertTrue((claude_repo / "docs" / "ARCHITECTURE.md").is_file())
            self.assertTrue((claude_repo / "Makefile").is_file())

            # --force overrides the CLAUDE.md skip and creates AGENTS.md
            claude_force = subprocess.run(
                [
                    sys.executable,
                    str(SETUP_SCRIPT),
                    "--retrofit",
                    str(claude_repo),
                    "--stack",
                    "python",
                    "--force",
                    "--no-pre-commit-install",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(claude_force.returncode, 0, claude_force.stderr)
            self.assertTrue((claude_repo / "AGENTS.md").is_file())

            # --no-docs skips docs/ even when CLAUDE.md is absent (creates AGENTS.md without dangling docs/ links)
            vault_repo = root / "vault-repo"
            vault_repo.mkdir()
            vault_res = subprocess.run(
                [
                    sys.executable,
                    str(SETUP_SCRIPT),
                    "--retrofit",
                    str(vault_repo),
                    "--stack",
                    "python",
                    "--no-docs",
                    "--no-pre-commit-install",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(vault_res.returncode, 0, vault_res.stderr)
            self.assertTrue((vault_repo / "AGENTS.md").is_file())
            vault_agents = (vault_repo / "AGENTS.md").read_text(encoding="utf-8")
            self.assertNotIn("docs/ARCHITECTURE.md", vault_agents)
            self.assertNotIn("docs/adr/", vault_agents)
            self.assertFalse((vault_repo / "docs").exists())
            self.assertTrue((vault_repo / "Makefile").is_file())

            # 8. Symlinked ci.yml and .gitignore are never followed or mutated outside the repo
            sym_repo = root / "symlink-repo"
            (sym_repo / ".github/workflows").mkdir(parents=True)
            ext_ci = root / "external-ci.yml"
            ext_ci.write_text(
                "name: Ext\non: [push]\njobs:\n  build:\n    runs-on: ubuntu-latest\n",
                encoding="utf-8",
            )
            ext_gi = root / "external-gitignore"
            ext_gi.write_text("*.log\n", encoding="utf-8")
            (sym_repo / ".github/workflows/ci.yml").symlink_to(ext_ci)
            (sym_repo / ".gitignore").symlink_to(ext_gi)
            for extra_flags in ([], ["--update-ci"]):
                sym_res = subprocess.run(
                    [
                        sys.executable,
                        str(SETUP_SCRIPT),
                        "--retrofit",
                        str(sym_repo),
                        "--stack",
                        "python",
                        "--with-agentshield",
                        "--no-pre-commit-install",
                        *extra_flags,
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(sym_res.returncode, 0, sym_res.stderr)
                self.assertNotIn(
                    "agentshield-audit", ext_ci.read_text(encoding="utf-8")
                )
                self.assertNotIn(".notes/", ext_gi.read_text(encoding="utf-8"))

            # 9. Uppercase --new project name is normalized to lowercase in package.json
            upper_target = root / "MyWebApp"
            upper_res = subprocess.run(
                [
                    sys.executable,
                    str(SETUP_SCRIPT),
                    "--new",
                    "MyWebApp",
                    "--dir",
                    str(upper_target),
                    "--stack",
                    "ts-web",
                    "--no-pre-commit-install",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(upper_res.returncode, 0, upper_res.stderr)
            upper_pkg = json.loads(
                (upper_target / "package.json").read_text(encoding="utf-8")
            )
            self.assertEqual(upper_pkg["name"], "mywebapp")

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
                (bin_dir / "setup-project.py").readlink(),
                (REPO_ROOT / "bin" / "setup-project.py").resolve(),
            )
            self.assertEqual(
                (bin_dir / "worktree-loop.py").readlink(),
                (REPO_ROOT / "bin" / "worktree-loop.py").resolve(),
            )
            self.assertEqual(
                (skills_dir / "catch-up").readlink(),
                (REPO_ROOT / "skills" / "catch-up").resolve(),
            )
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
            self.assertFalse((bin_dir / "setup-project.py").exists())
            self.assertFalse((bin_dir / "setup-project.py").is_symlink())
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

            explicit = subprocess.run(
                [str(AGENTSHIELD_SCRIPT), "--path", "/tmp/demo"],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(explicit.returncode, 0, explicit.stderr)
            self.assertEqual(explicit.stdout.count("--path"), 1, explicit.stdout)

    def test_cross_component_seam_contracts(self) -> None:
        # 1. Fleet chore prompts must not instruct editing protected governance files
        #    without explicitly acknowledging --allow-protected-paths.
        chores_dir = REPO_ROOT / "templates" / "fleet-chores"
        for chore_md in sorted(chores_dir.glob("*.md")):
            if chore_md.name == "README.md":
                continue
            text = chore_md.read_text(encoding="utf-8")
            # Look for imperative instructions to edit/update/modify AGENTS.md or CLAUDE.md
            for line in text.splitlines():
                lower = line.lower()
                if (
                    ("agents.md" in lower or "claude.md" in lower)
                    and any(
                        verb in lower
                        for verb in (
                            "fix ",
                            "edit ",
                            "update ",
                            "modify ",
                            "reconcile ",
                        )
                    )
                    and "not" not in lower
                    and "--allow-protected-paths" not in lower
                ):
                    self.fail(
                        f"Chore {chore_md.name} appears to instruct editing protected "
                        f"governance files without guarding --allow-protected-paths: {line.strip()}"
                    )

        # 2. Python starter pyproject.toml must declare every tool invoked by Makefile.python.tmpl
        pyproject_text = (
            REPO_ROOT / "templates" / "project-starter" / "pyproject.starter.toml"
        ).read_text(encoding="utf-8")
        for tool in ("ruff", "mypy", "pytest"):
            self.assertIn(
                tool,
                pyproject_text,
                f"pyproject.starter.toml missing dev tool '{tool}' expected by Makefile.python.tmpl",
            )

        # 3. Every docs/ path referenced inside a generated AGENTS.md must exist on disk
        doc_ref_re = re.compile(r"`(docs/[A-Za-z0-9._/-]+)`")
        with tempfile.TemporaryDirectory(prefix="ssf-seam-") as tmp:
            root = Path(tmp)
            for stack in ("python", "ts-web", "universal"):
                target = root / f"seam-{stack}"
                res = subprocess.run(
                    [
                        sys.executable,
                        str(SETUP_SCRIPT),
                        "--new",
                        f"seam-{stack}",
                        "--dir",
                        str(target),
                        "--stack",
                        stack,
                        "--no-pre-commit-install",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                agents_text = (target / "AGENTS.md").read_text(encoding="utf-8")
                refs = doc_ref_re.findall(agents_text)
                self.assertGreater(len(refs), 0)
                for ref in refs:
                    self.assertTrue(
                        (target / ref).exists(),
                        f"Generated AGENTS.md ({stack}) points to missing path: {ref}",
                    )


if __name__ == "__main__":
    unittest.main()
