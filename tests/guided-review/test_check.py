"""Runs check.py, the guided-review invariant checks, as part of the repo's CI.

CI discovers test_*.py in each tests/<dir>/ and does not execute check.py on its own, so
this wrapper is what makes the invariant suite a merge gate. See invariants.md G9.
"""
import os
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent

GUIDANCE = """
The guided-review invariant checks failed.

Before changing the skill, read tests/guided-review/principles.md (what the skill is for),
invariants.md (what must survive) and editing.md (how to change it safely). Fix the skill.
Do not edit check.py to turn a failure green: if an invariant itself changed, change
invariants.md and check.py together and say why in the commit message.
"""


class TestGuidedReviewInvariants(unittest.TestCase):
    def test_check_py_passes(self):
        # The full gate: F14 must run here. The governance tests skip it for speed
        # (invariants.md G10), so this is the one place that cannot.
        env = {k: v for k, v in os.environ.items() if k != "GUIDED_REVIEW_SKIP_F14"}
        try:
            result = subprocess.run(
                [sys.executable, str(HERE / "check.py"), "-v"],
                capture_output=True, text=True, cwd=str(HERE), env=env,
                timeout=420,
            )
        except subprocess.TimeoutExpired as exc:
            self.fail(f"check.py did not finish within {exc.timeout}s; some check hung. "
                      "Run `python3 tests/guided-review/check.py -v` to see which." + GUIDANCE)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr + GUIDANCE)
        self.assertRegex(result.stdout, r"ok\s+F14", "F14 did not run in the CI gate")
        self.assertNotIn("F14 SKIPPED", result.stdout)


if __name__ == "__main__":
    unittest.main()
