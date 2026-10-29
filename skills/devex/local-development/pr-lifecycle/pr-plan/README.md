# Bundled pr-plan

A copy of `skills/devex/local-development/pr-plan/` (`SKILL.md` is saved here as `pr-plan.md`, so this copy is not installed as a second skill). pr-lifecycle Step 3 uses it, so installing pr-lifecycle alone is enough.

Don't edit these files here. Change `pr-plan/`, then copy it over:

```sh
cd skills/devex/local-development
cp pr-plan/SKILL.md pr-lifecycle/pr-plan/pr-plan.md
cp pr-plan/pr-plan.repo.example.yml pr-lifecycle/pr-plan/
cp pr-plan/scripts/*.py pr-lifecycle/pr-plan/scripts/
```

`tests/pr-plan/test_bundle.py` fails when the copy drifts.
