"""The CI workflow keeps the promises the docs make about it (text checks: no YAML parser needed)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def jobs(text: str):
    out, current = {}, None
    for line in text.splitlines():
        m = re.match(r"^  ([a-z_]+):\s*$", line)
        if m and line.startswith("  ") and not line.startswith("   "):
            current = m.group(1)
            out[current] = []
        elif current is not None and not line.strip().startswith("#"):
            out[current].append(line)
    return {k: "\n".join(v) for k, v in out.items()}


class CiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        cls.jobs = jobs(cls.text)

    def test_expected_jobs_exist(self):
        for name in ("test", "lint", "ui", "smoke", "golden", "types", "research", "coverage", "security", "sbom"):
            self.assertIn(name, self.jobs)

    def test_new_jobs_are_informational_until_a_human_has_read_a_run(self):
        for name in ("coverage", "security", "sbom"):
            self.assertIn("continue-on-error: true", self.jobs[name], name)

    def test_the_global_ignore_missing_imports_flag_is_gone(self):
        self.assertNotIn("--ignore-missing-imports", self.text)
        self.assertIn("python -m mypy core", self.jobs["types"])

    def test_coverage_prints_the_measured_report(self):
        body = self.jobs["coverage"]
        self.assertIn("coverage report", body)
        self.assertIn("GITHUB_STEP_SUMMARY", body)

    def test_lint_and_unit_jobs_stay_blocking(self):
        for name in ("test", "lint", "ui", "smoke", "research"):
            self.assertNotIn("continue-on-error", self.jobs[name], name)

    def test_unverified_commands_are_labelled(self):
        self.assertIn("UNVERIFIED", self.text)

    def test_dev_requirements_have_the_new_tools_with_bounds(self):
        dev = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
        self.assertRegex(dev, r"(?m)^hypothesis>=6\.80,<7")
        self.assertRegex(dev, r"(?m)^coverage>=7,<8")


if __name__ == "__main__":
    unittest.main()
