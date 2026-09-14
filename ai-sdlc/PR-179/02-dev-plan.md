# Implementation Plan: QAF-2718

**Note:** retrospective — this skill was designed and built earlier in the same
conversation that built this audit trail, through iterative direct feedback and
live dogfooding against real PRs, then bootstrapped into this audit trail after
the fact.

## Approach

Add `pr-lifecycle`, a new skill that maintains the full 00-06 `ai-sdlc/PR-{N}/` audit
trail described in the "AI Audit Trail for PRs" proposal, for engineers working in a
local session rather than through the ai-sdlc-dev/Mastra pipeline. `pr-prepare` already
covered step 05 (code review) well; `pr-lifecycle` is complementary, not a replacement —
it covers dispatch, ticket snapshot, plan, implementation log, CI result, and QA, and
delegates directly to `/pr-prepare` for step 05 rather than duplicating its round logic.

## Files to change

- `skills/devex/local-development/pr-lifecycle/SKILL.md` — the skill itself.
- `skills/devex/local-development/pr-lifecycle/pr-lifecycle.example.yml` — config template.

## Key decisions

- **Continuous-run invocation, not one-step-per-call**: each invocation advances
  through every step whose prerequisites are already satisfied in the same call,
  the same way `/pr-prepare` runs its whole configured round cycle in one call. It
  only stops at a genuine blocker (plan not yet discussed, code not yet written, QA
  needs a real human/browser pass) — CI-still-pending is a soft blocker, not a hard
  one (see below).
- **Clarification gate before planning**: assesses whether the ticket has enough
  *external* information (table schemas, API contracts, data-source field details)
  before writing a plan — not code-discoverable facts or ordinary engineering
  judgment calls. Missing info gets written to `02-clarification-needed.md` and the
  run stops rather than guessing.
- **Bounded CI-fix-attempt cap (`max_ci_fix_attempts`, default 2)**, with
  precedent-backed GitHub code-scanning alert dismissal (e.g. Semgrep OSS false
  positives) counted as a legitimate resolution path, not a way to bypass the cap.
  A stubborn failure after the cap is exhausted gets documented honestly in
  `04-ci.md` rather than looped on forever.
- **Tool-agnostic autonomous CI-waiting**: names the capability generically ("a
  background polling/watch primitive that can wait on an external condition
  without blocking the current turn and resume automatically") with Claude Code's
  `Monitor` tool as one example, not a hard dependency — falls back to stopping and
  telling the user to re-invoke if the environment doesn't support it.
- **Draft-PR enforcement**: converts the PR to draft on first run (`gh pr ready {N}
  --undo`) unless `05-review-round-*.md` files already exist (meaning real review
  already happened before the audit trail was bootstrapped retroactively — going
  back to draft then would be wrong). Only Finalization's `gh pr ready {N}` ever
  undrafts, so nothing reaches a human reviewer until the whole pipeline passes.

## Out of scope

- Plan-review rounds (`plan_review_rounds` > 0): no packaged skill exists today that
  critiques a *plan document* the way `philip-review`/`code-review` critique a
  *diff* — both pull input via `pull_request_read`/`get_diff`, which doesn't exist
  at plan stage. `0` (skip) is the supported default; a dedicated plan-critique
  skill is future work, not part of this PR.

## Test plan

Validated end-to-end against real baymax PRs rather than by static review alone:
- **PR #234** — full run from scratch surfaced the invocation-model gap (was
  originally one-step-per-call) and the wrong `qa_paths` default (pointed at
  backend event-handler code instead of frontend paths) — both fixed before this
  PR was opened.
- **PR #267** — retroactive bootstrap around an already-completed `pr-prepare`
  cycle, which is what proved the draft-PR-enforcement edge case (must not
  re-draft a PR that already went through real review).
- **agent-skills PR #180** — used to validate the skill against itself, in this
  same session.
