"""Its presence makes CI run this directory with pytest instead of unittest (see
.github/workflows/ci.yml), which also passes `-n 4 --dist worksteal` here (a fixed count: `-n auto` counts the CI host's cores, not the
runner's share, and started 70+ workers that crashed) to spread the
suite across processes with pytest-xdist. Run it the same way locally:
`python3 -m pytest tests/guided-review -q -n 4 --dist worksteal`; without the flags it runs
serially and needs no xdist.

The slow tests copy the skill into their own `tempfile.TemporaryDirectory()` and point
`check.py` at it with `GUIDED_REVIEW_SKILL`, so they share no state and are safe to run in
parallel. Keep it that way: a test that writes into the real skill tree or a fixed path is not.

`python3 -m unittest discover -s tests/guided-review` also still works, serially.
"""
