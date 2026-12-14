"""Its presence makes CI run this directory with pytest instead of unittest (see
.github/workflows/ci.yml), which also passes `-n 4 --dist worksteal` here (a fixed count: `-n auto`
counts the CI host's cores, not the runner's share, and started 70+ workers that crashed) to spread
the suite across processes with pytest-xdist. Run it the same way locally:
`python3 -m pytest tests/guided-review -q -n 4 --dist worksteal`; without the flags it runs
serially and needs no xdist. `python3 -m unittest discover -s tests/guided-review` also works.

The safety contract for running in parallel: the slow tests copy the skill into their own
`tempfile.TemporaryDirectory()` and point `check.py` at it with `GUIDED_REVIEW_SKILL`, so they
share no state, and nothing may write into the real skill tree or a fixed path. Two things here
enforce that rather than leave it to convention:

- bytecode is never written (a `.pyc` landing in the real tree while another worker copies it
  raised `shutil.Error` on CI), and
- the session fails if the real skill tree differs at the end from how it was at the start.
"""
import os
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")  # inherited by check.py subprocesses

SKILL_TREE = (Path(__file__).resolve().parents[2]
              / "skills" / "devex" / "local-development" / "guided-review")
_before = {}


def _snapshot():
    return {
        str(p.relative_to(SKILL_TREE)): (p.stat().st_size, p.stat().st_mtime_ns)
        for p in sorted(SKILL_TREE.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts
    }


def _is_controller(config):
    return not hasattr(config, "workerinput")  # xdist workers have it; the controller does not


def pytest_sessionstart(session):
    if _is_controller(session.config):
        _before.update(_snapshot())


def pytest_sessionfinish(session, exitstatus):
    if not _is_controller(session.config) or not _before:
        return
    after = _snapshot()
    changed = sorted(k for k in _before.keys() | after.keys() if _before.get(k) != after.get(k))
    if changed:
        print(f"\nERROR: the tests changed the real skill tree, which parallel runs must not: "
              f"{changed[:10]}", file=sys.stderr)
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
