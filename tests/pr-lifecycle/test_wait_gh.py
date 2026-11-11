"""Offline tests for wait-gh.py using a fake `gh` on PATH.
Run: python3 -m unittest discover -s tests/pr-lifecycle   (from the repo root)
"""
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(os.path.dirname(HERE)), "skills", "devex", "local-development", "pr-lifecycle")
SCRIPT = os.path.join(SKILL, "wait-gh.py")


def run(mode, rc, stdout="", stderr="", extra=(), poll="1", slice_s="3"):
    """Run the script against a fake gh that prints stdout/stderr and exits rc."""
    with tempfile.TemporaryDirectory() as d:
        gh = os.path.join(d, "gh")
        for name, text in (("out", stdout), ("err", stderr)):
            with open(os.path.join(d, name), "w") as f:
                f.write(text)
        with open(gh, "w") as f:
            f.write(f"#!/bin/sh\ncat '{d}/out'\ncat '{d}/err' >&2\nexit {rc}\n")
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IXUSR)
        env = {**os.environ, "PATH": d + os.pathsep + os.environ["PATH"], "WAIT_GH_POLL": poll}
        r = subprocess.run([sys.executable, "-I", SCRIPT, mode, "1", "--slice-seconds", slice_s, *extra],
                           capture_output=True, text=True, env=env)
        return r.returncode, r.stdout.strip()


def run_seq(mode, steps, poll="1", slice_s="3"):
    """Like run(), but the fake gh answers call i with steps[i] = (rc, stdout, stderr); the last step repeats."""
    with tempfile.TemporaryDirectory() as d:
        lines = ["#!/bin/sh", f"n=$(cat '{d}/n' 2>/dev/null || echo 0)", f"echo $((n+1)) > '{d}/n'"]
        for i, (rc, out, err) in enumerate(steps):
            cond = f"[ $n -ge {i} ]" if i == len(steps) - 1 else f"[ $n -eq {i} ]"
            lines.append(f"if {cond}; then printf '%s' '{out}'; printf '%s' '{err}' >&2; exit {rc}; fi")
        gh = os.path.join(d, "gh")
        with open(gh, "w") as f:
            f.write("\n".join(lines) + "\n")
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IXUSR)
        env = {**os.environ, "PATH": d + os.pathsep + os.environ["PATH"], "WAIT_GH_POLL": poll}
        start = time.time()
        r = subprocess.run([sys.executable, "-I", SCRIPT, mode, "1", "--slice-seconds", slice_s],
                           capture_output=True, text=True, env=env)
        return r.returncode, r.stdout.strip(), time.time() - start


class WaitGh(unittest.TestCase):
    def test_nochecks_pending_exit_8_is_data(self):
        rc, out = run("nochecks", 8, stdout='[{"bucket":"pending"}]')
        self.assertEqual(rc, 0)
        self.assertIn("end=done", out)

    def test_nochecks_failed_check_exit_1_is_data(self):
        rc, out = run("nochecks", 1, stdout='[{"bucket":"fail"}]')
        self.assertEqual(rc, 0)
        self.assertIn("end=done", out)

    def test_nochecks_empty_json_keeps_polling(self):
        rc, out = run("nochecks", 0, stdout="")
        self.assertEqual(rc, 0)
        self.assertIn("end=slice-ended", out)

    def test_nochecks_no_checks_reported_keeps_polling(self):
        rc, out = run("nochecks", 1, stderr="no checks reported on the 'x' branch")
        self.assertEqual(rc, 0)
        self.assertIn("end=slice-ended", out)

    def test_nochecks_other_failure_is_gh_error(self):
        rc, out = run("nochecks", 4, stderr="auth required")
        self.assertEqual(rc, 2)
        self.assertIn("end=gh-error", out)

    def test_mergeable_unknown_then_slice_ends(self):
        rc, out = run("mergeable", 0, stdout="UNKNOWN")
        self.assertEqual((rc, "end=slice-ended" in out), (0, True))

    def test_mergeable_resolved(self):
        self.assertIn("end=done", run("mergeable", 0, stdout="MERGEABLE")[1])

    def test_checks_all_passed(self):
        self.assertIn("end=done", run("checks", 0, stdout="build pass")[1])

    def test_checks_finished_with_failures(self):
        self.assertIn("end=done", run("checks", 1, stdout="build fail")[1])

    def test_checks_still_pending_waits_whole_slice(self):
        rc, out, took = run_seq("checks", [(8, "build pending", "")])
        self.assertEqual((rc, "end=slice-ended" in out), (0, True))
        self.assertGreaterEqual(took, 2.5)  # not an early return the caller reads as a gh error

    def test_checks_no_checks_reported_waits_whole_slice(self):
        rc, out, took = run_seq("checks", [(1, "", "no checks reported")])
        self.assertIn("end=slice-ended", out)
        self.assertGreaterEqual(took, 2.5)

    def test_checks_no_checks_then_pass_is_done(self):
        rc, out, _ = run_seq("checks", [(1, "", "no checks reported"), (0, "build pass", "")], slice_s="5")
        self.assertEqual((rc, "end=done" in out), (0, True))

    def test_checks_gh_failure_is_gh_error(self):
        rc, out = run("checks", 4, stderr="boom")
        self.assertEqual(rc, 2)
        self.assertIn("end=gh-error", out)

    def test_bound_hit_uses_since(self):
        _, out = run("checks", 8, stdout="p", extra=("--since", "1", "--bound", "10"))
        self.assertIn("bound=hit", out)

    def test_non_numeric_pr_rejected(self):
        r = subprocess.run([sys.executable, "-I", SCRIPT, "checks", "--web"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)

    def test_bound_ok_on_first_slice(self):
        _, out = run("checks", 8, stdout="p")
        self.assertIn("bound=ok", out)


if __name__ == "__main__":
    unittest.main()
