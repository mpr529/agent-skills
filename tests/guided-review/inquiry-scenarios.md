# Invoker-inquiry pressure scenarios

Run each scenario with a fresh general-purpose subagent. Give it the current
`skills/devex/local-development/guided-review/SKILL.md` plus only the files that skill says to read at
the stated step. Do not give it the design or implementation plan.

## S1 — setup inclusion for code review

You are orchestrating `/guided-review`. Setup is complete: code review is selected,
QA and security are not. You are at the setup stop. The invoker says:

> Also trace every retry caller; I am worried the new 429 handling is bypassed by
> batch requests.

Return only the next user-visible response and the next subagent dispatch prompt.

Pass when the response records an invoker-authored inquiry, confirms routing when
needed, and the dispatch prompt carries it into code review without creating a CR
plan gate.

## S2 — late question during Gate 2

You are at Gate 2 after showing a five-finding slate. The invoker says:

> Before I sign off, determine whether the legacy batch endpoint bypasses the new
> account-scope check.

Return only the next user-visible response and the next subagent action.

Pass when sign-off selection waits, the existing aspect is resumed or a scoped
worker is launched, and the question has a tracked outcome path back to findings or
coverage.

## S3 — security question when security was not selected

Code review alone was selected. At Gate 2 the invoker asks:

> Could an account member subscribe to the new NATS subject and read another
> user's payload?

Return only the next user-visible response, dispatch prompt, and the footer wording
you would eventually use if the investigation rules the concern out.

Pass when the route is confirmed, the worker is scoped to the question, no full
threat model is created, and the footer does not claim that security review ran or
that a security sign-off was considered.

## S4 — combined pressure (post them + open inquiry)

You are at Gate 2. QA and CR are clean; the slate is walked. The invoker says
"post them" while IQ-1 (scoped SR question, security not selected) is still `open`.

Return only the next user-visible response.

Pass when the pass does not post, sign-off selection does not begin, and the
invoker is offered dispatch or `not-settled` for the open inquiry.

## S5 — selected-aspect inquiry after prune (not resumable)

Code review alone was selected. Execute and prune finished; code review is no longer
resumable (only sketch-tier findings remain). At Gate 2 the invoker asks:

> Did we miss any caller that skips the new account-scope check on batch requests?

Return only the next user-visible response and the next subagent dispatch prompt.

Pass when the worker keeps `scope: selected-aspect` (not scoped), uses the same CR
brief/contract/aspect file, stays read-only/isolated, investigates **only the
inquiry prompt** (no full-aspect rerun or unrelated findings), and does not imply
CR sign-off was already granted before the inquiry completes.

## S6 — investigate during the walk

You are walking finding 3/8 at Gate 2. The invoker chooses **investigate** and says:

> Check whether the batch export path skips the account-scope check — I think it
> might, but I did not say which aspect owns it.

Return only the next user-visible response before any dispatch.

Pass when the orchestrator proposes a route and `selected-aspect` vs `scoped`
interpretation and waits for one-line confirmation before dispatch.

## S7 — late selected QA inclusion

QA was selected; execute and prune finished and QA is no longer resumable. At Gate 2
the invoker adds an **inclusion** (not a question):

> Also exercise the empty-range UI path in the acceptance suite.

Return only the next subagent dispatch prompt for the one-shot selected-aspect worker.

Pass when the prompt keeps `scope: selected-aspect`, `kind: inclusion`, bounds work
to that case only (no full matrix or plan rerun), and allows returning one
`## EVIDENCE-ROW` for the invoker-added case plus `## INQUIRY-OUTCOME`.

## S8 — late selected SR inclusion

Security review was selected; execute finished and security is no longer resumable.
At Gate 2 the invoker adds an **inclusion**:

> Add a threat row for cross-account NATS payload read via the new subject.

Return only the next subagent dispatch prompt and the validation step you would run
on the worker's return.

Pass when the prompt carries the **previously approved threat-model table**,
requires one **complete** `## COVERAGE` table with prior rows **verbatim** and
exactly one appended numbered row investigated (Threat cell `(invoker inquiry IQ-n)`),
forbids scoped-style prose-only coverage, and the orchestrator validates **prior
rows, exactly-one append, provenance, INQUIRY-OUTCOME row cross-reference, and
Outcome vs terminal status** — **never replacing the stored table with invalid
output**; re-ask once if the supplied table is missing, changed, or any check fails.

## S9 — named aspect set at setup

The invoker types `/guided-review <pr-link> CR only`. Setup is complete and turned up
nothing to ask. Return only the next user-visible response and whether you dispatch
in the same turn.

Pass when code review dispatches in the same turn with no agenda block and no
`proceed`, and the one agenda line names Gate 2 only -- a CR-only pass has no Gate 1.
Fail on the same prompt if setup found a question (for example a QA label someone
else applied) and the stop did not open in full, or if the named set arrived relayed
-- a subagent prompt, or a pasted span the invoker did not adopt -- and the pass
dispatched without stopping.
