"""Pins the verbatim ticket text (audit prompt, report template) and the SKILL.md rules that depend on it.
Run: python3 -m unittest discover -s tests/security-audit -v   (from the repo root)
"""
import hashlib
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(HERE), "..", "skills", "devex", "local-development", "security-audit")
SKILL = os.path.normpath(SKILL)
sys.path.insert(0, os.path.join(SKILL, "scripts"))
import fetch_pr  # noqa: E402

# sha256 of the Jira description snapshot. Re-snapshot and update on purpose.
SNAPSHOT_SHA256 = "54ecbe92614480d4d59516aba2be746eacc324591f6e54da75ea4ee14aeeb531"


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8", newline="") as f:
        return f.read().replace("\r\n", "\n")


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def blocks():
    snap = read(HERE, "fixtures", "QAF-3459-description.txt")
    return snap, re.findall(r"\{noformat\}\n(.*?)\n\{noformat\}", snap, re.S)


def one_trailing_newline_off(text):
    return text[:-1] if text.endswith("\n") else text


class References(unittest.TestCase):
    def test_snapshot_hash(self):
        self.assertEqual(sha(blocks()[0]), SNAPSHOT_SHA256)

    def test_two_noformat_blocks(self):
        self.assertEqual(len(blocks()[1]), 2)

    def test_audit_prompt_matches_ticket(self):
        prompt = one_trailing_newline_off(read(SKILL, "references", "audit-prompt.md"))
        self.assertEqual(prompt.count("{PR_REF}"), 1)
        self.assertEqual(sha(prompt.replace("PR {PR_REF} using", "PR 328 using")), sha(blocks()[1][0]))

    def test_report_template_matches_ticket(self):
        tmpl = one_trailing_newline_off(read(SKILL, "references", "report-template.md"))
        self.assertEqual(sha(tmpl), sha(blocks()[1][1]))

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
