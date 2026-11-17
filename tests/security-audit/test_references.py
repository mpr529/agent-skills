"""Pins the SKILL.md rules and script constants that depend on the reference files.
Run: python3 -m unittest discover -s tests/security-audit -v   (from the repo root)
"""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(HERE), "..", "skills", "devex", "local-development", "security-audit")
SKILL = os.path.normpath(SKILL)
sys.path.insert(0, os.path.join(SKILL, "scripts"))
import fetch_pr  # noqa: E402


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8", newline="") as f:
        return f.read().replace("\r\n", "\n")


class References(unittest.TestCase):
    def test_save_report_prefix_is_template_first_line(self):
        first = read(SKILL, "references", "report-template.md").split("\n")[0]
        self.assertTrue(first.startswith(fetch_pr.REPORT_PREFIX))

    def test_skill_has_print_report_overrides(self):
        text = read(SKILL, "SKILL.md")
        self.assertRegex(text, r'"Post a threaded reply on the original message[^\n]*replaced by "print report"')
        self.assertRegex(text, r'"4\. Output format \(posted as threaded reply\)" is replaced by "print report"')

    def test_skill_has_stop_rule(self):
        text = read(SKILL, "SKILL.md")
        self.assertIn("Never fall back to raw `gh`", text)
        self.assertIn("Stop rule", text)

    def test_skill_allowed_tools_is_read_only(self):
        self.assertRegex(read(SKILL, "SKILL.md"), r"(?m)^allowed-tools: Read$")


if __name__ == "__main__":
    unittest.main()
