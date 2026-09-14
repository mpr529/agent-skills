# Implementation — QAF-2717

## Changes

- `skills/devex/local-development/pr-prepare/SKILL.md` (+7/-4) — `## Final gate`
  section: termination condition changed from "any findings were fixed this round
  (CRITICAL, MAJOR, or MINOR)" / "zero findings" to "this round found any CRITICAL
  or MAJOR finding" / "zero CRITICAL or MAJOR findings," with an explicit grep-based
  check against the round artifact's `### Fixed` section tags. `## Notes`'
  `require_clean_gate` bullet updated to match.

## Verification

No automated test suite exists for this skill (it's a markdown instruction file, not
executable code) — verification is manual read-through of the updated logic against
representative `### Fixed` section shapes (CRITICAL+MINOR mixed, MINOR-only,
zero-findings), confirming each produces the intended stop/continue decision. Not
yet exercised against a live PR that actually hits a MINOR-only gate round — see
`02-dev-plan.md`'s Test plan section for the same caveat.
