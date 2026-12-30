"""Tests for deterministic PR risk classification and protected-path tripwires in critic-review.py."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

SYSTEM_DIR = Path(__file__).resolve().parent.parent / "bin"
CRITIC_SCRIPT = SYSTEM_DIR / "critic-review.py"

spec = importlib.util.spec_from_file_location("critic_review", CRITIC_SCRIPT)
assert spec is not None and spec.loader is not None
critic_review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(critic_review)


class CriticRiskClassifierTests(unittest.TestCase):
    def test_low_risk_docs_and_unit_tests(self) -> None:
        risk = critic_review.classify_pr_risk(
            ["README.md", "tests/test_utils.py"], changed_lines=45
        )
        self.assertEqual(risk["tier"], "LOW")
        self.assertEqual(risk["protected_paths_touched"], [])
        self.assertFalse(risk["mini_threat_check_enabled"])

    def test_medium_risk_normal_source_and_deps(self) -> None:
        risk = critic_review.classify_pr_risk(
            ["src/pkg/formatter.py", "pyproject.toml"], changed_lines=80
        )
        self.assertEqual(risk["tier"], "MEDIUM")
        self.assertEqual(risk["protected_paths_touched"], [])
        self.assertFalse(risk["mini_threat_check_enabled"])

    def test_high_risk_protected_paths_and_holdout_tripwire(self) -> None:
        risk = critic_review.classify_pr_risk(
            [".github/workflows/ci.yml", "tests/holdout/test_critical_flows.py"],
            changed_lines=12,
        )
        self.assertEqual(risk["tier"], "HIGH")
        self.assertEqual(
            risk["protected_paths_touched"],
            [".github/workflows/ci.yml", "tests/holdout/test_critical_flows.py"],
        )
        self.assertTrue(risk["mini_threat_check_enabled"])

    def test_high_risk_architecture_auth_db_and_large_diff(self) -> None:
        for path in (
            "docs/adr/0005-new-storage.md",
            "src/app/auth_middleware.py",
            "src/myapp/db.py",
            "src/myapp/dashboard/app.py",
            "Dockerfile",
        ):
            risk = critic_review.classify_pr_risk([path], changed_lines=20)
            self.assertEqual(risk["tier"], "HIGH", f"Expected HIGH for {path}")
            self.assertTrue(risk["mini_threat_check_enabled"])

        large = critic_review.classify_pr_risk(["src/pkg/helper.py"], changed_lines=450)
        self.assertEqual(large["tier"], "HIGH")

        wide = critic_review.classify_pr_risk(
            [f"src/pkg/f{i}.py" for i in range(9)], changed_lines=50
        )
        self.assertEqual(wide["tier"], "HIGH")

    def test_https_post_json_rejects_disallowed_host_and_path(self) -> None:
        with self.assertRaises(ValueError):
            critic_review.https_post_json("example.com", "/v1/test", {}, {})
        with self.assertRaises(ValueError):
            critic_review.https_post_json("api.anthropic.com", "v1/messages", {}, {})


if __name__ == "__main__":
    unittest.main()
