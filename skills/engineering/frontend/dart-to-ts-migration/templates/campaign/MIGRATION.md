---
schema_version: 2
plan_revision: 0
plan_status: draft
modernization_baseline_sha: pending
approval:
  identity: pending
  date: pending
---

# Migration: TODO(candidate)

## Plan at a glance

- **Outcome:** TODO(observable result). Done means one LaunchDarkly flag, default false, selects the full TypeScript implementation of this seam. False still selects the full Dart implementation.
- **Source:** TODO(Dart package and real consumers)
- **Target:** TODO(TypeScript owner and surviving seam)
- **Strategy:** LaunchDarkly flag `TODO(flag key)`, default `false`. False runs the full Dart implementation. True runs the full TypeScript implementation. One flag for this seam, not one per slice. Do not delete Dart or the flag checks in this campaign.
- **Authority:** [`WORK.md`](WORK.md)

Drafts use `plan_revision: 0` and do not count as approved predecessors. The
first approved byte set establishes revision `1`; every later new approved byte
set establishes exactly the previous approved revision plus one. Git history
freezes the bytes established by each approved revision.

## Guidance

Repo guidance this plan was built on, and the commit each document was read at.
Write `None configured.` instead of a table when the contract lists no guidance.

| Guidance file | Read at SHA |
|---|---|
| TODO(repo-relative path from docs.guidance) | TODO(short SHA) |

**Reconciled against campaign rules:** TODO(date, and what it found: no
conflicts, or the decisions that recorded them)

Record the reconciliation even when it found nothing. A clean result nobody
wrote down cannot be told apart from a check nobody ran. Plans outlive the
guidance that shaped them, so the SHA is what distinguishes a plan built on
current guidance from one built on guidance that has since been rewritten.

## Boundaries

**In scope:** TODO(owned behavior, paths, consumers, and the LaunchDarkly flag
that selects this seam)

**Not in scope:** TODO(explicit exclusions). Always out of scope: deleting the
Dart implementation, deleting the flag checks in TypeScript and in the
functional tests, unrelated repairs, operational rollout, and
Playwright/framework conversion.

## Source behavior and API dispositions

| Case / surface | Observable source behavior | Dart proof | Disposition / target proof |
|---|---|---|---|
| TODO(stable case ID or API) | TODO(behavior) | TODO(exact test or command) | TODO(keep, relocate, or eliminate; target check) |

Run every applicable case against untouched Dart before target implementation.
If a shared oracle is used, it means one committed corpus consumed by both Dart
and TypeScript with exact case-ID reconciliation. Two independently maintained
native expectation sets are **paired-native**, not shared-oracle. A shared
corpus is strongly recommended only when it is the clearest judge.

### Frozen application-oracle cases

| Case ID | Exact existing command | Routing variants | Audit result |
|---|---|---|---|
| TODO(case ID) | TODO(command) | `flag-off (full Dart) / flag-on (full TypeScript)` | TODO(quality, location, gaps closed) |

For a cloud environment, record the existing CI workflow/profile, routing
inputs, tested commit, and artifact or result URL. Do not require a local
functional-test harness.

If no case exercises the candidate's production routing, or no environment can
run one, do not leave this table empty without a word. Name the gap here as an
exception, state what acceptance becomes instead, and carry it to the approver
as a plan-approval decision: waive the requirement, or add a slice that authors
the case. This is a decision for a person, not a `BLOCKED` result.

## Target decisions

Name the LaunchDarkly flag key. State that it defaults to false, that a
missing flag is false, that false runs the full Dart implementation of this
seam, and that true runs the full TypeScript implementation. State that this
campaign does not delete Dart or the flag checks.

Explain ownership, the Dart/TypeScript boundary, where the flag is read,
nullability, errors, and numeric behavior in plain language. A failure
fallback to Dart is `none` unless a named human asked for it.

The default is one candidate-local aggregate feature object, key, wrapper, and
disposer. A shared API change is an exception and requires a second production
consumer, a compatibility baseline, an independent owner/reviewer, and its own
promotion plan.

**Accepted differences:** TODO(none, or explicit observable differences and why)

## Lifecycle ownership

| Resource creation | Owner and lifetime | Disposer | Ordering / late completion | Idempotency proof |
|---|---|---|---|---|
| TODO(resource creation) | TODO(owner) | TODO(exact cleanup) | TODO(construction, teardown, late completion) | TODO(repeat-disposal check) |

## Shared-infrastructure exceptions

TODO(none, or name each exception with its second production consumer,
compatibility baseline, independent owner/reviewer, and separate promotion plan)

## Ordered slices

| ID | Depends on | Outcome | Focus | Done when |
|---|---|---|---|---|
| `source-contract` | — | Source behavior and plan are approved | source and judge | TODO(exact evidence at SHA) |
| TODO(slice ID) | `source-contract` | TODO(observable result) | TODO(paths and risky seam) | TODO(exact evidence) |

Each slice is one cohesive observable seam, not a file list or unrelated batch.

## Exact acceptance

| Check | Command / procedure | Expected evidence |
|---|---|---|
| Source | TODO(exact Dart commands) | TODO(case IDs and expected result) |
| TypeScript package | TODO(check, typecheck, lint, test, and coverage commands) | TODO(expected result) |
| Interop / consumers | TODO(exact commands or N/A with reason) | TODO(expected result) |
| Application | TODO(frozen oracle commands for flag off and flag on) | TODO(expected result) |
| Flag selection | TODO(procedure: default and missing flag are false; false is full Dart; true is full TypeScript; Dart code and flag checks remain) | TODO(expected result) |
| Generated output | TODO(before/after procedure or N/A) | TODO(clean diff) |
| Changed-path scope | `git diff --name-only TODO(prBase)...TODO(semantic SHA)` | every path classified: modernization, campaign tooling, shared infrastructure, candidate implementation, test harness, or unrelated |
| Current-semantic-SHA review | TODO(independent review procedure) | review and acceptance evidence name `last_verified_sha` |

Diff changed paths against `branches.prBase` from the campaign contract, which
is the branch this campaign's pull request targets (default `master`). Diffing
against anything else classifies changes relative to a branch the pull request
does not target.

`last_verified_sha` is the current semantic SHA: the exact commit whose code,
configuration, WORK, and MIGRATION bytes were reviewed and accepted. Later
commits may touch only this campaign's `RUN.md`; a semantic path touched and
then reverted still invalidates the evidence. Any other dirty path also
invalidates it. Unrelated repairs stay outside campaign slices.

## Risks

- TODO(risk, detection, and owner). A silent return to Dart when TypeScript fails is a risk, not a mitigation, unless the plan records that exception.

## Approval

A named human approves this plan by running
`scripts/approve_dart_to_ts_plan.py` with their identity. That command writes
`plan_status`, `plan_revision`, and the approval identity and date, so the
approval commit belongs to the person who made the decision. Never edit those
fields by hand, and never treat a comment as approval.

The command refuses a plan that is not ready. The working tree must be clean,
`REVIEW.md` must describe this plan with no open findings, the modernization
baseline must be recorded and be an ancestor, and no unresolved slot may
remain. Each later approved amendment establishes the next revision. No
TypeScript target implementation starts before approval.

## Amendments

- None.
