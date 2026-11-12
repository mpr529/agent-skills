# Posting part of a pass early

**Read at [Gate 1](gates.md#3a-present-one-merged-plan)** when the approved matrix says one
aspect will run much longer than another -- that is where the offer is made. **On a
single-aspect pass none of this applies**, because there is no other aspect to post ahead of.

This file exists so that decision has somewhere to read from *at Gate 1*. It used to sit in
[`posting.md`](posting.md), which is not read until step 5b, so the choice was made either
unread or at the cost of opening 47KB early.

**What deliberately stays in `posting.md`:**
[Posting only part of the pass](posting.md#posting-only-part-of-the-pass), the
hold-the-whole-aspect rule. That fires when a walk is abandoned at Gate 2 -- discovered after
5b, and not an early-post decision.

## When one aspect will take much longer than the other

QA can take an hour or more -- a full acceptance suite, a re-run poll, rows that need a
running service. Code review is usually back long before that. **Offer to post code
review as soon as its findings are walked, rather than making the author wait on QA.**
An author who could have started on two findings an hour ago is being made to wait for
information that was ready.

**Raise it at [Gate 1](gates.md#3-gate-1-approve-the-combined-plan), not at the end.** The
approved matrix carries QA's own cost estimate, so that is the moment the wait is
knowable and the moment the expectation can be set. Decide it once code review's
findings are in hand, though, because that is when the actual cost is assessable:

**The cost is forfeited reconciliation.** Post code review early and a finding QA would
have merged with can no longer merge -- QA reports it independently, and the author gets
the two comments on one gap that this skill exists to prevent. So weigh it per finding,
against the approved matrix:

| Code review finding sits... | Do |
|---|---|
| On ground the matrix does not touch | **Post it.** There is nothing coming that could merge with it |
| On ground the matrix explicitly covers | **Hold that finding**, and post the rest. QA is about to have evidence about exactly this, and its version may be better -- or may contradict yours |
| On a 🔴 that blocks the approval | **Post it.** A blocker is the finding most worth delivering early, and holding one to preserve a possible merge is the wrong trade |

Holding a subset is fine here in a way it is not when bailing mid-walk, because the
count line stays true -- *"2 inline comments; a third is held pending QA"* is an honest
review. What is not allowed is posting a review whose count implies it is everything.

Three things the early post must do:

- **Say QA is still coming**, in the body and in the `Aspects:` footer line as
  `QA (in progress)`. Otherwise the author reads a code review as the whole review.
  **And show what is outstanding**, in a collapsed fold -- see below.
- **Ask them not to push yet, or tell them what a push costs.** A push while QA is
  running invalidates the approved matrix and every anchor computed against the old
  head. This is the real hazard of the early post and the reason it needs a sentence
  rather than a footer note.
- **The later review references the earlier one** rather than restating it. Two reviews
  from one pass should read as one pass.

**None of this applies on your own change**, which
[defaults to not posting](posting.md#on-your-own-change-default-to-not-posting) -- there is no
author waiting.

## The outstanding-work fold

**Ask every still-running aspect for an `## OUTSTANDING` block, and put it in the early
post as one collapsed fold.** The footer's `(in progress)` says a review is incomplete;
this says *what* is incomplete, which is the part the author can actually use. For QA
that is the approved matrix minus the settled rows -- the same partially-filled table
the approved matrix itself uses, with everything unsettled reading `not run — pending`.

```
<details><summary>QA still running — 6 of 21 cases settled, ~45 min</summary>

| Case | Status |
|---|---|
| Each adapter assignment is one-to-one | **not run** — pending |
| Polling-off stall terminates at the run batch DLQ | running |
| Acceptance suite, full | **not run** — pending re-run, attempt 2 |

</details>
```

- **It is aspect-neutral.** Any aspect can return one; a security review's is its approved
  threat model minus the rows it has settled. Nothing here is QA-specific except the shape
  of QA's rows.
- **Status, never results.** [The bolding rules](posting.md#the-evidence-table) apply, so `not run`
  is bold -- and for the same asymmetry reason: a pending row that does not look pending
  reads as settled.
- **One fold, and it is optional.** If an aspect returns nothing useful, fall back to the
  approved plan or omit the fold. Do not synthesize a table from what you imagine it is
  doing.
- **Never a commitment you then quietly drop.** Every row in this fold has to be
  accounted for when that aspect's own review lands -- settled, dropped with a reason,
  or changed. A row the author saw here and never heard about again is the same broken
  promise as an unanswered `not run` row, and it is more visible because they were shown
  it on purpose.
