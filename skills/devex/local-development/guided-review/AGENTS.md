# Editing guided-review (maintainers only)

If you are running the skill to review something, ignore this file: it is not skill
instructions, and the paths below exist only in the `Workiva/agent-skills` repository.

Before your first edit to this directory, read in full:
[`principles.md`](../../../../tests/guided-review/principles.md),
[`invariants.md`](../../../../tests/guided-review/invariants.md) and
[`editing.md`](../../../../tests/guided-review/editing.md), all in `tests/guided-review/`.

After every edit run `python3 tests/guided-review/check.py` (seconds), and before pushing the
suite the way CI runs it (about 40s): `pip install pytest==9.1.1 pytest-xdist==3.8.0
pyyaml==6.0.2`, then `python3 -m pytest tests/guided-review -q -n 4 --dist worksteal`. Without
those packages, `python3 -m unittest discover -s tests/guided-review` runs the same tests
serially in about 80s, but never exercises the parallel path. Never edit `check.py` to turn a
red run green; change the skill, or change `invariants.md` and `check.py` together.
Supporting markdown lives in `references/` (aspect files in `references/aspects/`); only `SKILL.md`
sits at the skill root. Every `.md` file in `references/` must be in `SKILL.md`'s layer table, so
do not add files casually.

Those checks read the skill's text; only the behavioral evals run it. Before opening a PR with a
substantive change (anything that changes what the pass does, not wording alone), run
`python3 tests/guided-review/evals/loop.py --name <your-change>` (about $4; add `--preset full`
for auto mode, posting or QA execution, about $40). Put its pass-rate table in the PR
description. They are deliberately not in CI because every run is a paid agent session; see
[`tests/guided-review/evals/README.md`](../../../../tests/guided-review/evals/README.md).
