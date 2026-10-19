"""Runs the connect-mcp validate and selftest commands, and the quickstart gate."""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONNECT = ROOT / "skills/engineering/agent-tooling/connect-mcp/scripts/connect.py"
QUICKSTART_CHECK = Path(__file__).resolve().parent / "quickstart_check.py"


def run(*args):
    return subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True)


def assert_passes(case, result, label):
    case.assertEqual(
        result.returncode,
        0,
        f"{label} exited {result.returncode}:\n{result.stdout}{result.stderr}",
    )


class ConnectMcp(unittest.TestCase):
    def test_validate(self):
        assert_passes(self, run(str(CONNECT), "validate"), "connect.py validate")

    def test_selftest(self):
        assert_passes(self, run(str(CONNECT), "selftest"), "connect.py selftest")

    def test_selftest_optimized(self):
        assert_passes(self, run("-O", str(CONNECT), "selftest"), "connect.py -O selftest")


class QuickstartGate(unittest.TestCase):
    def test_selftest(self):
        assert_passes(
            self, run(str(QUICKSTART_CHECK), "selftest"), "quickstart_check.py selftest"
        )


if __name__ == "__main__":
    unittest.main()
