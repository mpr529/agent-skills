# Implementation — QAF-2718

## Changes

- `skills/devex/local-development/pr-lifecycle/SKILL.md` (+352) — new skill: maintains
  the full 00-06 `ai-sdlc/PR-{N}/` audit trail (dispatch, ticket snapshot, clarification
  gate, plan, implementation log, CI result, code review handoff to `/pr-prepare`, QA).
  Stateful/idempotent continuous-run invocation; bounded CI-fix-attempt cap with
  precedent-backed code-scanning dismissal as a legitimate resolution path;
  tool-agnostic autonomous CI-waiting; draft-PR enforcement with a retroactive-bootstrap
  carve-out.
- `skills/devex/local-development/pr-lifecycle/pr-lifecycle.example.yml` (+43) — config
  template: `audit_dir`, `plan_review_rounds`, `max_ci_fix_attempts`, `qa_paths`,
  `jira_base`/`jira_token_env`, `slack_notifications`/`slack_channel`/`slack_token_env`/
  `slack_token_source`.

## Verification

Validated end-to-end against real PRs rather than by static review alone (see
`02-dev-plan.md`'s Test plan section for detail): full runs against baymax PR #234
(surfaced and fixed the invocation-model gap and a wrong `qa_paths` default) and
baymax PR #267 (retroactive bootstrap — validated the draft-PR-enforcement carve-out
for already-reviewed PRs), plus dogfooding against this same agent-skills repo's
own PR #180 in this session.
