# Red CI checks: classify, re-run, track

Read at [setup](../SKILL.md#1-set-up-once-for-every-aspect) when a check is red -- the
classification goes in [the brief](../SKILL.md#the-brief), so it has to be settled before
anything is dispatched, not at Gate 1. **The re-run offer is still Gate 1's**, because it
needs the human and it needs the matrix.

Nothing here applies when every check is green.

## Offer to re-run a check that produced no result

**When QA is running and a check is red, classify the red before anything else, and
offer to re-run it when the job never actually produced a result.** A killed runner, a
cancellation, an infrastructure timeout, or a container that died during setup is not
a failing test suite -- it is a *missing* one, and treating the two the same either
blocks a sign-off on nothing or hides a real gap behind "known flaky."

The classification is the whole thing:

| What the evidence shows | Offer a re-run? |
|---|---|
| The job died before tests executed -- runner shutdown, `SIGINT`/exit 130, cancelled, setup or image pull failed, timed out during startup | **Yes.** There is no result to read. Say so in those words |
| Tests ran and some failed | **No.** Re-running to see whether it passes this time is exactly the habit that hides real failures. Read the failure |
| Tests ran, failed, and the same job is green on the merge base and on sibling PRs | **No, not yet.** That is a flake worth *naming* as a flake, with the evidence -- and worth [tracking](#a-flake-worth-naming-is-worth-tracking). Re-running settles nothing you did not already know |

Cross-check before claiming infrastructure: is the same job green on the merge base?
Green on other recent PRs? How many run attempts does this head already have? A job
that has been retried three times is telling you something a fourth will not.

> [!IMPORTANT]
> **This is a deliberate carve-out from the QA aspect's own prohibition on re-running
> CI** -- and that prohibition still binds *the aspect*
> ([guardrail 3](aspects/qa-review.md#guardrails)). Re-running is an
> outward action on shared infrastructure, so it belongs to the layer that owns outward
> actions, with the human present and having said yes. What the original guardrail
> protects against is re-rolling a genuine failure until it turns green; that is the
> middle row above, and it stays forbidden.
>
> The aspect classifies and reports. **The orchestrator offers, and only the human
> triggers it.**

Questions are safe here — ask anything and this exact gate returns. Offer **Ask or
discuss — keep this gate open** beside every CI re-run choice. Free text, an empty
submit, or silence preserves the re-run decision; none triggers a re-run or records
a skip, and the same offer returns. An explicit **Do not re-run** closes this nested
offer and returns to the parent Gate 1 scope/plan decision.

Two practical notes:

- **A green re-run does not erase the red.** Record both -- the original outcome, why
  it was not a result, and what the re-run produced. The evidence table's provenance
  annotation carries this; a row that quietly shows only the good attempt is a false
  claim about what CI has established.
- **`gh run rerun` can print an error and still have started the attempt.** Confirm by
  reading `run_attempt` rather than trusting the exit status, and say which attempt the
  result came from. Budget for the wait, and tell the human roughly how long -- a full
  acceptance suite is not a thirty-second poll.

## A flake worth naming is worth tracking

For the middle case -- **tests ran, something failed, and the evidence says it is
flaky** -- offer two things beyond naming it: **search for an existing ticket, and file
one if there is none.** That is what turns a flake from a line in a review into a row
that is actually settled, and it is nearly free, because the evidence that classified
it as a flake is the evidence the ticket needs.

Use the ticket tracker and the field, label and payload conventions the team already
has, and ask the invoker for any that the session cannot see rather than guessing at
required fields. If no tracker access is available, draft the ticket text from the
evidence and let the invoker file it. Four things differ for a flaky test:

- **Search on the right tokens.** Jira tokenizes on punctuation, so
  `FooBarTest.testBazQux` finds nothing. Search the bare test class, the bare method,
  the job name, and a quoted phrase from the assertion failure -- separately. That
  warning is the single most useful one here, and it is exactly how a
  flake that has had a ticket for a year gets filed again.
- **A ticket that exists gets a comment, not a sibling.** Add this observation as
  evidence -- the run, the attempt, the head sha, and that it was green on the merge
  base -- so the existing ticket accumulates the data that sets its priority. Two
  tickets for one flaky test is worse than none, because neither accumulates the
  frequency data that gets it prioritized.
- **It is not the PR author's bill, and the ticket must not read as if it is.** The
  classification *means* the change did not cause it. Reference the PR as where it was
  observed, never as the cause, and do not assign it to the author. A flake ticket that
  looks like it belongs to whoever happened to be pushing is how these get closed
  unfixed.
- **Propose the type; do not settle it silently.** A flaky test impairs CI rather than
  the product, so it sits awkwardly against LK's own definition of a Bug. Say which you
  are proposing and why, and let the invoker take it.

**Then link the ticket into the evidence table row.** This is the point of the whole
exercise: a `flaky (n/m)` row carrying a ticket link is a question that has been
answered, while the same row bare is one the sign-off has to keep carrying. It is also
the honest version -- the flake was neither fixed nor ignored, it was recorded.

> [!IMPORTANT]
> **Offer; never file as a side effect.** Ticket creation is an outward action against
> shared project state, and an unprompted ticket is unwelcome even when it is correct.
> The invoker approves the ticket the same way they approve a comment -- shown as it
> would be filed, with a yes.
