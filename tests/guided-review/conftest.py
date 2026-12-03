"""Its presence makes CI run this directory with pytest (see .github/workflows/ci.yml), which
is what lets `pytest.ini` here spread the suite across processes with pytest-xdist.

The slow tests copy the skill into their own `tempfile.TemporaryDirectory()` and point
`check.py` at it with `GUIDED_REVIEW_SKILL`, so they share no state and are safe to run in
parallel. Keep it that way: a test that writes into the real skill tree or a fixed path is not.

Without xdist installed, `python3 -m unittest discover -s tests/guided-review` still works,
serially.
"""
