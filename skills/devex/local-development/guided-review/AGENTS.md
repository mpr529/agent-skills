# Editing guided-review (maintainers only)

If you are running the skill to review something, ignore this file: it is not skill
instructions, and the paths below exist only in the `Workiva/agent-skills` repository.

Before your first edit to this directory, read in full:
[`principles.md`](../../../../tests/guided-review/principles.md),
[`invariants.md`](../../../../tests/guided-review/invariants.md) and
[`editing.md`](../../../../tests/guided-review/editing.md), all in `tests/guided-review/`.

After every edit run `python3 tests/guided-review/check.py` (seconds), and before pushing
`python3 -m pytest tests/guided-review -q -n auto --dist worksteal` (needs pytest-xdist, about 30s locally; drop the flags, or use `python3 -m unittest discover -s tests/guided-review`, to run it serially in about 80s). Never edit `check.py`
to turn a red run green; change the skill, or change `invariants.md` and `check.py` together.
Every `.md` file here must be in `SKILL.md`'s layer table, so do not add files casually.
