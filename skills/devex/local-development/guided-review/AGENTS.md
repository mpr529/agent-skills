# Editing guided-review (maintainers only)

If you are running the skill to review something, ignore this file: it is not skill
instructions, and the paths below exist only in the `Workiva/agent-skills` repository.

Before your first edit to this directory, read in full:
`tests/guided-review/principles.md`, `tests/guided-review/invariants.md` and
`tests/guided-review/editing.md` (paths from the repository root; deliberately not
Markdown links, because this file is synced into a plugin that has no `tests/` folder).

After every edit run `python3 tests/guided-review/check.py` (seconds), and before pushing
`python3 -m unittest discover -s tests/guided-review` (about a minute). Never edit `check.py`
to turn a red run green; change the skill, or change `invariants.md` and `check.py` together.
Every `.md` file here must be in `SKILL.md`'s layer table, so do not add files casually.
