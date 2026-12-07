# The two human gates

Read at [Gate 1](#3-gate-1-approve-the-combined-plan) -- step 3, once the aspects are
dispatched -- and read both gates then, in one sitting. [`workflow.md`](workflow.md) holds
the steps around them and points here at step 3 and again at step 6; everything before
dispatch is [`SKILL.md`](../SKILL.md).

**Under [explicit auto-mode activation](../SKILL.md#explicit-auto-mode-activation) this file is
never read.** The overlay replaces exactly the things in it -- Gate 1, Gate 2, sign-off
selection and the publication yes -- so an unattended pass that loaded this would be paying
for the one part of the workflow it discards. That branch is why the gates are their own
file: everything auto mode does use, from the brief through dispatch, reconcile, prune and
posting, is outside them.

**Both gates in one read.** Gate 1 opens before the aspects have finished and Gate 2 after
they have, but the second is the one that curates the review, and arriving at it unread is
how the walk becomes a formality.

### 3. Gate 1: approve the combined plan

**Only for aspects that returned `needs-approval: yes`** -- QA's test matrix and
security's threat model. A code review reading list is not a real decision; approving
"I will read `merge.go` and its callers" is a rubber stamp, so code review skips this gate
and was already dispatched to execute in step 2.

So by the time this gate opens, the ungated aspects are already working. **Open it
promptly rather than waiting for them** -- that concurrency is the point. Under
[explicit auto-mode activation](../SKILL.md#explicit-auto-mode-activation) it does not open at all:
you apply its operations to the returned plans yourself and dispatch execute.

#### A red check needs classifying before the matrix is honest

**The classification was settled at setup and is in the brief** -- caused by this change,
pre-existing, or **no result at all**, because a killed runner is not a failing suite. What
is left for this gate is the part that needs the human: that third case is re-runnable and
the other two are not, and a flake is worth tracking rather than re-rolling. **Rules in
[`ci-reds.md`](ci-reds.md).**

If QA's plan disputes a classification, take QA's reading -- it read the jobs more closely
-- and say the record changed before offering anything.


#### 3a. Present one merged plan

One plan, not one per aspect. Three things to settle:

- **Cross-aspect redundancy, cut before it is paid for.** Two aspects planning to
  exercise the same path is the cheapest possible thing to fix, and this is the only
  moment it is free.
- **Availability**, for any `needs-invoker` line. Not the content of those exchanges,
  which does not exist yet -- just whether the human will be around, and for how
  long.
- **The tables themselves -- and they are editable, not just approvable.** See below. If a
  table renders as settled when it is not, apply
  [the bolding rules](posting.md#the-evidence-table): that is the failure direction that
  misleads.

#### On a re-review, Gate 1 is a matrix diff

**Do not present a fresh table the invoker has already approved once.** A re-review's matrix
is mostly the prior one, and the decision in front of them is not *"are these 21 cases
right"* -- they settled that last round -- but *"is this the right split between carried and
re-run"*. Three groups, and the only one worth their attention is the third:

```
Matrix for LK-15361, round 2 — 21 cases, 4 re-running.

Re-verified free (CI ran on d4e5f6):     11 rows
Carried from 8f31c02 (delta misses them): 6 rows  — 2 of them carried 2 rounds
Re-running:                               4 rows  — merge.go and its two callers moved
Still not run:                            0 rows

Rows 7 and 12 are the carried wk-local ones. Say the word if you want either re-run.
```

Questions are safe here — ask anything and this exact gate returns. Offer **Ask or
discuss — keep this gate open** beside the carried-row re-run choice. Free text, an
empty submit, or silence preserves the re-run decision and does not record a skip;
return to the same offer. An explicit **Do not re-run** closes this nested offer and
returns to the parent Gate 1 scope/plan decision.

- **Name what moved and why those rows re-run.** *"`merge.go` and its two callers moved"* is
  checkable; "the delta affects these" is not.
- **Flag any row carried more than one round**, per
  [the evidence ratchet](re-review.md#a-carried-row-keeps-its-own-commit). That is the
  number most likely to change their answer.
- **Offer the reverse operation too.** "Re-run a carried row" is an edit like any other at
  [3b](#3b-the-gate-is-an-edit-not-a-yes-or-no), and it is the one they are most likely to
  want -- a row they have a bad feeling about is worth minutes.
- **If nothing re-runs and nothing carried is stale, say so and skip the gate.** A matrix
  where every row re-verified free is not a decision; it is a report. Fold it into the setup
  message rather than opening a gate for it.

**Full rules in [`re-review.md`](re-review.md#the-evidence-ratchet).**

#### 3b. The gate is an edit, not a yes-or-no

**Both gated aspects return a numbered table, and the invoker may change it before anything
runs.** Offer the operations explicitly, because a plan presented as a fait accompli gets a
"looks fine" that means nothing:

| Operation | Applies to |
|---|---|
| **Add** a row they thought of | Both. A threat you did not model, a case you did not plan |
| **Drop** a row | Both. *"that path is dead, skip 3"* |
| **Reword** a row | Security especially -- a threat stated wrongly produces a finding aimed at the wrong thing |
| **Change a depth or a method** | Both. *"trace all the callers on 2, don't just read the check"* |
| **Answer a row outright** | Security especially. *"3 is fine, the subject carries the user id"* -- which settles it without the aspect spending anything |

Two rules on applying the edits:

- **Resume the aspect with the edited table, and say it was edited.** The aspect works what
  comes back, not what it proposed, and it must not silently reinstate a dropped row. If the
  resume fails, [step 4's fallback](workflow.md#4-execute) carries this table to a fresh
  dispatch. That
  edited table is also what its coverage claim is measured against.
- **An answered row is settled, not skipped.** Record the invoker's answer as the outcome
  with them as the source. It still appears in coverage -- and it is the cheapest possible
  row, which is why offering this operation is worth a line.

**Say what security's table is for**, or the edit does not happen: each row is a claim about
what someone could do, and *"drop 3, nobody can reach that subject"* is a judgment the invoker
is better placed to make than the subagent.

#### 3c. Offering the gate through a structured question tool

> [!IMPORTANT]
> **Through a structured question tool this needs its own question.** Such tools present a
> fixed option set, so a decision you did not model as a question has no slot and vanishes
> silently -- a more reliable way to lose a step than forgetting a sentence. The gate carries
> one independent decision question:
>
> | Question | Options |
> |---|---|
> | How far to take it | the full matrix · a named subset · rung 0 only |
>
> **Ask or discuss — keep this gate open** is an optional sibling option on the
> structured submit, never a required question. When the invoker actively selects or types
> that named hatch, discussion wins: all sibling selections in that submit remain
> uncommitted, and this unchanged plan gate returns. An empty submit or other
> non-action free text also preserves the unchanged gate.
>
> Add another question for anything genuinely undecided -- a `not testable here` row you want
> overruled. Free text or an empty submit returns to the unchanged plan gate.

**Nothing is posted at this gate, and no matrix post is offered.** The approved matrix does not go
to the PR as a timeline comment, an edit to
[the in-progress comment](../SKILL.md#post-the-in-progress-comment), or a review. It reaches the
PR once, as the coverage the single combined review carries at
[step 7](workflow.md#7-post); the in-progress comment stays the claim it was at dispatch until
step 7 edits it into a pointer. An early matrix is a public claim about what *will* be
exercised, made before the review that settles it, and it costs a second notification and a
second live description of one pass.

**Nor is one aspect's review offered ahead of another's.** A pass has one posting moment, so
a long QA run holds code review's findings until the single combined review rather than
prompting an early post. The wait is already on the table at the setup stop's time budget.

**Between the gates: [step 4](workflow.md#4-execute) and
[step 5](workflow.md#5-reconcile), back in [`workflow.md`](workflow.md)** -- execute,
[validate what comes back](workflow.md#validate-what-comes-back), reconcile,
[verify every inline anchor](workflow.md#verify-every-inline-anchor-before-the-walk),
[prune](workflow.md#prune-harder-than-the-aspects-did), the optional audit, and the
`posting.md` read Gate 2 depends on. None of them is a gate, which is why they stayed
there.

### 6. Gate 2: walk the merged slate

**Never skipped, never silently.** The reviews post from the invoker's account, under
their name, so they have to stand behind every comment *and every row of the evidence
table*. The single exception is
[explicit auto-mode activation](../SKILL.md#explicit-auto-mode-activation), where the adversarial
audit is the curation and the review grants nothing anyone has to stand behind.

The goal is a two-way conversation, not a sign-off queue. If a question reveals a
finding is wrong, drop it and say so. If they push back and are mistaken, hold it and
explain once. Either is a success.

#### Invoker inquiries: states, routing, and resume

Each ledger entry (`IQ-1`, …) starts `open` when the invoker opens it at setup or
Gate 2. Terminal states:

```
open → clear | finding | not-settled
```

- `clear`, `finding`, and `not-settled` are terminal for the question.
- `not-settled` can make a selected sign-off ineligible; it does not keep the
  inquiry lane mechanically open. A terminal `not-settled` result is shown in
  evidence/coverage and handled by the sign-off eligibility rules; it is not
  silently converted to `clear`.
- A selected aspect gets the inquiry with `scope: selected-aspect`: **resume** when
  the aspect is still resumable; when it is **no longer resumable** (after prune,
  or because only sketch-tier findings remain), launch one **selected-aspect inquiry
  worker** — same brief, `$REVIEWED`, `aspect-contract.md`, `aspect-blocks.md`, and
  aspect file, read-only, with `scope: selected-aspect` in the prompt.
  It is **not relabeled `scoped`** merely because the prior session exited. The
  worker investigates **only the inquiry prompt** — no plan, full matrix, full
  threat model, or unrelated findings; it returns inquiry-relevant
  `## FINDING`, `## COVERAGE`, and `## INQUIRY-OUTCOME`, plus `## QUESTION` only if
  genuinely blocked. **QA selected-aspect `kind: inclusion` may also return one
  `## EVIDENCE-ROW`** for the added case only (see [inquiry worker bounds](aspect-blocks.md#inquiry-worker-bounds-selected-aspect-one-shot-and-scoped));
  scoped workers and selected-aspect **questions** never return evidence rows.
  **SR selected-aspect `kind: inclusion`** receives the **previously approved
  threat-model table** in the brief and returns one **complete** `## COVERAGE`
  table with prior rows verbatim and exactly one appended invoker-added row settled
  — see [validate what comes back](workflow.md#validate-what-comes-back); scoped SR never
  returns a threat-model table. Selected-aspect sign-off semantics preserved.
- An unselected route launches one **scoped investigation** — one read-only worker
  with the shared brief, pinned SHA, `aspect-contract.md`, `aspect-blocks.md`, and
  that aspect's self-contained file. Its prompt says `scope: scoped`, names the
  inquiry, forbids a plan/full matrix/full threat model, and requests only
  inquiry-relevant `## FINDING`, prose `## COVERAGE` (never a threat-model table
  for scoped SR), and `## INQUIRY-OUTCOME`, plus `## QUESTION` only if genuinely
  blocked.
- A finding keeps the routed aspect's attribution. It may block another selected
  sign-off when the evidence warrants it (for example, a scoped SR finding may
  block code approval), but it does not add or block the unselected aspect's
  sign-off. If it blocks no selected sign-off, its maximum severity is 🟡 under
  the existing normalization.
- Split across aspects only when both lenses are necessary; confirm the split
  before dispatch and reconcile their returns normally.
- Keep all workers read-only. None is dispatched with `isolation: "worktree"`
  ([why](../SKILL.md#2-dispatch-the-plan-phase)); a QA worker runs in the pass's trees, which
  you create before dispatching it if the pass has none yet -- a scoped QA inquiry on a pass
  that did not select QA is exactly that case.
- **Inquiry returns use the same pipeline as every other finding** — [validate what
  comes back](workflow.md#validate-what-comes-back), [reconcile](workflow.md#5-reconcile), [verify every
  inline anchor](workflow.md#verify-every-inline-anchor-before-the-walk), then
  [prune](workflow.md#prune-harder-than-the-aspects-did). No inquiry finding reaches
  [6a](#6a-show-the-slate) until validation and anchor verification have both run.
- If the PR head moves during an inquiry, check the head and re-pin before that
  pipeline — the moved-head case is not a shortcut past validation or anchors.

**The closing gate at [6e](#6e-the-closing-gate-approvals-and-post-or-inquire) cannot be shown while an inquiry is `open`.** A recorded
`not-settled` outcome closes the inquiry but withholds the selected aspect's
sign-off as applicable.

**Keep in-flight curation state in one scratch file**, written after each finding and
deleted once the review posts:

```
<scratchpad>/guided-review-<repo>-<pr>.md
```

A dozen findings and a twenty-row table is more than one sitting for some people, and
without this a walk cannot survive the invoker stepping away -- the state exists only in
the transcript. **This is not a hole in the no-durable-state rule.** That rule is about the
*dismissal record*, which lives visibly on the PR precisely so nothing has to be stored;
it was never about session bookkeeping. Nothing in this file is a claim about the PR, and
it does not outlive the pass.

#### 6a. Show the slate

In this order:

1. **Verdict line**
2. **The evidence table**, when QA ran. It is the deliverable and the part they are least
   likely to check on their own -- but *in full* only while it is short. Past eight rows,
   show the summary line plus every row that owes something and state the settled count,
   the same split [the posted body uses](posting.md#past-eight-rows-fold-the-settled-ones). Offer the
   whole table on request. **"In full" is justified only while it is short**; at twenty-four
   rows that premise is false, and 6d's bold-cell check still works, because bold cells are
   exactly the rows you are showing
3. **The merged findings table**
4. **QA's two standing questions**, raised separately -- never folded into a table
   being skimmed for results
5. **Thread actions**, on a re-review -- and on any pass proposing
   [a conversation](setup.md#when-the-exchange-shows-a-misunderstanding-suggest-a-conversation)
   -- **as rows, one per thread the invoker raised, with
   its outcome**, not as prose saying the threads were triaged. They are the input to
   [the execution step](workflow.md#the-review-posting-is-half-of-step-7-then-execute-the-thread-actions),
   and an outcome that never became a row is one that never runs
6. **Invoker inquiries**, when any ran on this pass — as **rows, one per ledger
   entry**, the same shape as thread actions. Include terminal `clear` coverage
   clauses, invoker-added evidence or threat-model rows, any `not-settled` row
   that still owes an answer under the aspect bar, and any inquiry still `open`.
   Each `open` row names route, scope, and prompt and is a row owing an answer
   until dispatch returns a terminal outcome or the invoker records `not-settled`.
   Show these with the slate before the invoker can approve it. Open inquiries
   block the closing gate; `not-settled` is a recorded outcome, not an open
   inquiry. Rules in
   [`posting.md`](posting.md#invoker-inquiries-in-coverage-evidence-and-the-footer).

Offer the cheapest reduction first, before walking anything: *"drop all six 🔵s?"* **This
is the second time it is offered.** [Step 5 makes it at the count line](workflow.md#prune-harder-than-the-aspects-did),
before paying a resume round-trip for each sketched finding's draft; this one runs over
whatever survived that, now that the comments exist and the whole slate is in front of them.

```
Verdict: does what LK-15361 claims for the refresh paths; the empty-range case panics.

Evidence — 12 cases: 9 pass, 1 fail, 2 not run · 6 CI-backed, 6 not
 (the table)

31 findings across two aspects, showing 12.

 #  Pri  Aspect  Artifact  Location        Ask (short)
 1  🔴   CR+QA   CR        merge.go:88     Return early on empty input     [merged]
 2  🟡   CR      CR        sync.go:140     Retry only covers 5xx
 3  🟡   QA      QA        --              Empty case not covered in CI
 4  🟡   QA      QA        ranges.go:20    CONTINGENT on thread #1
 5  🟡   CR/QA   --        sync.go:62      CONTRADICTION — needs your call
```

Thread actions, on a re-review, in the same shape -- every thread the invoker raised,
never a subset, because "no action" is itself an outcome the invoker is approving:

```
 T1  TD-001  merge.go:88   RESOLVE     empty-input guard added, test covers it
 T2  TD-002  sync.go:140   REPLY       429 path still unhandled — leave open
 T3  TD-004  ranges.go:20  RESOLVE     declined nit, author's call
 T4  TD-003  doc.go:12     UNRESOLVE   author resolved it; the panic still repros  ← needs its own yes
 T5  TD-005  ranges.go:44  CHAT        we mean different things by "range" — suggest 10 min live
```

A `CHAT` row is [the conversation note](setup.md#when-the-exchange-shows-a-misunderstanding-suggest-a-conversation),
and it is a row here for the same reason the others are: it posts under the invoker's name
and asks a colleague for their time.

Inquiries, in the same shape — every ledger entry, including any still `open`:

```
 IQ  Route  Scope            Status        Question / outcome
 IQ-1  CR    selected-aspect  clear         Batch bypass ruled out — in coverage fold
 IQ-2  SR    scoped           open          Can a member read another user's NATS payload? — dispatch or record not-settled
 IQ-3  QA    selected-aspect  not-settled   Acceptance path not re-run — bold row, QA sign-off ineligible
```

An `open` row is the Gate 2 interaction point: offer to dispatch the scoped or
selected-aspect worker, or record `not-settled` if the invoker will not complete it
now. Return to [dispatch and resume](#invoker-inquiries-states-routing-and-resume)
when they choose dispatch; re-show the changed slate at [6a](#6a-show-the-slate)
after validation, reconciliation, anchors, and prune.

**Severity descending, and within a tier grouped by aspect.** Both properties matter:

- Every 🔴 is walked before any 🟡 regardless of aspect, so an *interrupted* walk has
  still settled everything that blocks a merge. **That is insurance against the invoker
  having to step away, not a licence to stop early** -- what an interrupted walk did not
  reach does not post. See [6c](#6c-the-fast-path-is-the-invokers-to-invoke).
- Judging code and judging test evidence are different mental modes. Grouping by
  aspect inside the tier cuts the switches from one per row to one per tier.

Within an aspect group, keep file order. **A merged finding sorts with the aspect that
will post it**, so row 1 walks as a code review row that happens to carry QA's repro.
**A contradiction sorts last within its tier** -- it is the one row that cannot be
judged from inside a single aspect's mode.

The two standing questions, as their own lines:

```
2 rows not run. Both need wk-local — about 10 min for the pair. Attempt them before
I draft the +1, record a reason each isn't needed, or hold the sign-off on them?
(The acceptance suite is also still running — that one doesn't hold the +1, I'll cite it.)

3 scratch tests. Asking the author to commit two; recording the third as a one-off
probe with no regression risk. Move any of them?
```

What else should we investigate before closing this review? You can name CR, QA
or SR, or leave routing to me — **if you omit it, I will propose a route (or split)
and confirm it before dispatch**, the same rule as setup. An **explicit invoker route
is not re-confirmed** unless `selected-aspect` vs `scoped` is ambiguous. Offer these
named options:

- `start the walk` — this agenda is complete; the closing gate at [6e](#6e-the-closing-gate-approvals-and-post-or-inquire) offers inquiry once more
- **Ask or discuss — keep this gate open** — answer or investigate, then return to
  this unchanged agenda

Questions are safe here — ask anything and this exact gate returns. Non-action free
text or an empty submit preserves this agenda gate; neither closes the inquiry lane,
starts the walk, nor selects a sign-off.

**Print the slate before this question**, and again after any discussion turn, and have the
question's text restate the verdict line, as [6b](#6b-walk-the-survivors-one-at-a-time)
requires of a finding.

#### 6b. Walk the survivors one at a time

Present each comment **exactly as it would post** -- icon, labels, body, `file:line`,
any evidence fold, and the `_Blocks:_` line -- plus the four things staying out of it,
straight from the `verification` field:

- the exact command and what it printed
- whether it reproduces on the base branch
- for a coverage Gap, what was read to conclude CI does not cover it
- confidence, and what would have to be true for it to be wrong

**Say those in ordinary words.** The walk is for the invoker, not a transcript of skill
jargon -- *"the test still passes if you remove the fix"* beats *"non-vacuous / vacuity"*.

**Prefix each finding with its position** -- `4/12` -- so they know how much is left.

**Show the finding, then ask -- in that order, every time.** Print the finding as ordinary
message text first, and make the structured question the last thing in the turn. Never
open the question before the finding is on screen: the form carries only the options, so
an invoker who cannot see the finding is guessing, and has to type *"I can't see it"* into
**Other** to get it. In Cursor the form has sometimes appeared without the text printed
before it, and whether the harness or the ordering was at fault is not established, so
**the question's own text repeats the identifying line** --
`4/12 · 🟡 <title> · file:line` -- and never stands alone or says only *"see above"*.

**Re-show the finding before every return to it** -- after **explain**, **run**,
**investigate**, **edit** (show the result), **Ask or discuss** or free text -- because a
long answer leaves it far above the next form. If they say they cannot see the finding,
printing has already failed once, so print it again **and put its body in the question
text itself**, then ask again, unchanged. The same order governs the
[6a agenda](#6a-show-the-slate) and the [6e closing gate](#6e-the-closing-gate-approvals-and-post-or-inquire).

Then offer the choices. **State the menu once, at the top of the walk**, and after that
end each finding with a bare *"keep / edit / omit / explain / run / investigate / split /
reassign / defer / Ask or discuss — keep this gate open?"* -- twelve findings times a
ten-row table is too much repeated menu, which is the
same noise this skill prunes findings to avoid. Keep offering until they pick:

| Choice | Effect |
|---|---|
| **keep** | Posts as drafted |
| **edit** | Reword, re-anchor, change the icon, convert between label pairs. Re-show the result |
| **omit** | Dropped entirely |
| **explain** | Answer, show the code or the output, re-offer. No limit on rounds |
| **run** | They want a case exercised differently. Resume the QA subagent, add the row, come back. A failed resume takes [step 4's fallback](workflow.md#4-execute) |
| **investigate** | Open or refine an IQ item from this finding. If the invoker did not explicitly route it, **propose route and `selected-aspect` vs `scoped` interpretation and confirm in one line before dispatch**; an explicit route skips confirmation unless scope is ambiguous. Then dispatch, [validate the return](workflow.md#validate-what-comes-back), reconcile through the normal pipeline including [anchor verification](workflow.md#verify-every-inline-anchor-before-the-walk), and return to the current walk position |
| **split** | One comment becomes two, each curated separately. Also how they disagree with a merge |
| **reassign** | Change which aspect owns the finding -- which rewrites its label and its `_Blocks:_` line |
| **defer** | Park it, revisit after the rest |
| **Ask or discuss — keep this gate open** | Answer or investigate, then return to this finding unchanged |

Free text that is not an unambiguous walk choice, or an empty submit, preserves this
gate: answer it and return to the same finding position without changing that
finding's curation state or selecting consent.

`run` is the most valuable option on the list -- the invoker often knows the one input
that matters. Take it. `reassign` and `split` are new here and exist because merging
and aspect attribution are the two judgments most worth overriding.

Track state per finding: `kept`, `edited`, `omitted`, `reassigned`, `split`, `deferred`,
`uncurated`. Record it tersely as you go, and **close the walk with no finding left
`deferred` or `uncurated`** -- a deferred finding is one you promised to come back to, and an
`uncurated` one is a comment nobody stood behind. **`uncurated` at close is legitimate only
where the invoker waived the walk over it**; without that, those findings do not post and
their aspect is held. See [6c](#6c-the-fast-path-is-the-invokers-to-invoke).

> [!IMPORTANT]
> **An omitted finding is gone from what posts.** Do not re-raise it in a body, fold it
> into a neighboring comment, mention it as an aside, or leave its row in the evidence
> table implying it. Otherwise "omit" means nothing and they stop trusting the step.
>
> **Reversible until the go-ahead, irreversible in what posts.** They can un-omit
> anything while the walk is open; say so once, so a mistaken "omit" does not make them
> hedge on every later row.

#### 6c. The fast path is the invoker's to invoke

Both single-aspect skills let the invoker say *"they all look fine, post them"* rather than
walking every row. Inherit that, with their carve-outs and one of its own:

| Survives the fast path | Why |
|---|---|
| **Every sign-off** — code approval, QA, and security | The fast path covers findings only, not sign-offs. Choosing to post does not grant any of them; each is its own checkbox at [§6e](#6e-the-closing-gate-approvals-and-post-or-inquire) |
| **Open inquiries** | "Post them" covers known findings; it cannot answer or abandon a question the invoker opened |
| **An override of the core-claim clause** | Its own yes, separately from the QA sign-off itself. See [the second clause](posting.md#the-qa-1-bar-has-a-second-clause-and-it-is-the-one-that-does-the-work) |
| **Both standing questions** | The `not run` rows and the `local scratch test` rows are decisions only the invoker can make |
| **Unresolves** | Reopening someone's thread is never implied by "post them" |
| **The evidence table** | Still shown -- but at 24 rows, only the rows that owe something, with the settled count stated |

**It is a thing the invoker says, and it covers only what they said it over.** One explicit
*"post them"*, given before the findings it covers post, over a slate whose shape they have
seen at [6a](#6a-show-the-slate). **You never elect it and never read it into a silence.** An
invoker who asked to walk the findings asked for all of them.

**When the walk is running long, ask -- do not truncate.** *"6 left, all 🔵 and 🟡 -- walk
them, or post them as-is with the disclosure?"* is the fast path offered over the remainder,
and it is a good thing to offer: it costs one line, it names exactly what they are waiving,
and their answer licenses whatever follows. Offering the
[cheapest reduction](#6a-show-the-slate) instead -- *"drop the four 🔵s?"* -- is just as good
an answer. **What is not allowed is skipping the question and treating the marker as their
reply.**

**A finding that posts un-walked is marked as such.** The single-aspect skills append a
disclosure to the count line for exactly this -- if any finding went out uncurated, the
count line says so and the footer carries the `**Unreviewed:**` line. Do not let the fast
path silently produce a review that claims *"all reviewed by me before posting."*

> [!IMPORTANT]
> **Two ways findings reach the end of the gate un-walked, and they get opposite answers.**
> Both look identical from where you are standing -- *findings I have not walked* -- which is
> why they are one table:
>
> | What happened | What posts |
> |---|---|
> | The invoker waived the walk over them | All of them, carrying [the disclosure](posting-to-github.md#the-uncurated-disclosure-suffix) and the `**Unreviewed:**` footer line |
> | The walk stopped short of them -- they left, the sitting ran out, you ran long | **Nothing from that aspect.** [Hold the whole aspect](posting.md#posting-only-part-of-the-pass), say in one line what is held and why, and let its findings join the next posting moment |
>
> **Disclosure is not consent.** *"(not reviewed by me)"* on a finding they never saw is
> honest about the wrong thing: it publishes an ask under their name that they never agreed
> to make, and it reads as compliant *because* it is labelled. The count line being truthful
> is not the test -- the test is whether they said yes.

**If a fast-path yes is what you are relying on, you can name the moment it was given.** If
you cannot, there was not one.

#### 6d. Close the gate

Before any go-ahead:

- **Every bold cell in the evidence table has what it owes** -- every `not run` has a
  recorded reason in its posted cell, every bold `How` has its Gap or its clause.
  **`pending CI` is a complete reason** where the check gates the merge; *"nobody got to
  it"* is not. See
  [a check still running](posting.md#a-check-still-running-does-not-hold-the-sign-off).
- **Unresolves get their own yes**, flagged explicitly rather than sitting as one row
  among many.
- **The core-claim clause is checked separately from the bold cells**, because a core-claim gap
  resting on a passing local run is a **plain** `pass` cell by construction -- the bold-cell
  sweep cannot see it. Ask: is the behavior this PR exists to produce covered by a test
  committed on the branch? If not, the QA sign-off is withheld or explicitly overridden,
  never granted by omission. Same for any **carried** row, which is also plain by design.
- **Open inquiries and `not-settled` inquiry rows** — every inquiry still `open`
  appears as a row at [6a](#6a-show-the-slate) and owes an answer: dispatch to
  complete it or record `not-settled`. The closing gate cannot be shown while any
  inquiry is `open`. A `not-settled` selected-aspect evidence, coverage, or
  threat-model row that stays bold owes an answer under the existing aspect bar —
  **including code approval when the route is CR**; a `not-settled` scoped inquiry
  remains visibly unsettled but blocks no unselected aspect sign-off.

#### 6e. The closing gate: approvals and post, or inquire

**One gate ends the pass, and it has three exits.** It replaces what used to be three
prompts in a row -- close the inquiry lane, select the sign-offs, confirm publication --
because each asked the invoker to restate the answer the one before it had implied.
**Choosing to post *is* the statement that they have no further inquiry**, so there is no
separate question closing the lane, and choosing which approvals to grant *is* the
publication decision, so there is no confirmation after it. **The one exception is a
withheld sign-off: it cannot post until it says why** ([6f](#6f-withhold-reasons-then-post)).
So when an eligible box is left unticked, the post button moves to the prompt that collects
the reasons, beside what it depends on. It is not offered here, before posting is possible.

**Do not show this gate while any inquiry is `open`.** Remind the invoker which `IQ-n` is
open, offer to dispatch it now or record `not-settled`, and wait for that choice -- the same
interaction as an `open` row at [6a](#6a-show-the-slate). A fast-path *"post them"* does not
close an open inquiry. A recorded `not-settled` is terminal: it withholds the selected
aspect's sign-off as applicable and does not keep the lane open.

Show, above the options and as message text, the review as it will post: the verdict line,
the finding count, and what each approval would do. The question's text restates the verdict
line ([6b](#6b-walk-the-survivors-one-at-a-time)). Selections are made in the same submit as
the post, so the Sign-offs table cannot be shown in its final form first. State instead what the table
will say for every outcome:

```
Posts as APPROVE if you select the code-review approval, COMMENT otherwise.

 Aspect   Eligible   If selected   If not selected
 Code     yes        APPROVE       WITHHELD — your reason, asked next
 QA       yes        QA +1         WITHHELD — would like TD-004 (rename res→resp) addressed first. Reviewer's note: we forgot the empty case
 Security no         --            WITHHELD — you are not a trained security reviewer (no marker is read)
```

Nothing withheld posts from this preview: [6f](#6f-withhold-reasons-then-post) shows the exact
table first.

**After a [Return to sign-offs](#6f-withhold-reasons-then-post), the preview is the
invoker's saved work.** Each `If not selected` cell carries that sign-off's saved reasons in
the exact wording the row would post with ([`posting.md`](posting.md#sign-offs-come-first)),
not a summary of them. A sign-off granted before the Return reads *granted last time — tick
again* in its `If selected` cell. **The sign-offs question's own text carries the same table**,
so the saved reasons are on screen where the decision is made, even when the message text above
it did not render (the [6b](#6b-walk-the-survivors-one-at-a-time) rule).

An ineligible sign-off is absent from the options and records `no` for its stated
reason, never for omission.

Offer these options as one **multi-select**, **none preselected** (recommend in prose on a
self-review; do not check a box for them):

- Grant the code-review approval
- Grant the QA sign-off
- Grant the security sign-off
- **Post or continue** -- posts now when every eligible sign-off is ticked; otherwise goes
  to [6f](#6f-withhold-reasons-then-post), which asks why and carries the post button.
  Implies no further inquiry
- **Make an inquiry** -- add an inclusion or question before posting
- **Do not post a review; retract or delete the in-progress comment so it no longer says a
  review is coming**
- **Ask or discuss — keep this gate open**

**Tell the invoker, on the option itself, what an untick costs.** Each sign-off option's
description says what happens if it is left unticked, so the next prompt is expected rather
than a surprise:

| The sign-off has... | Its description reads |
|---|---|
| Nothing saved | *If unticked, you'll be asked why before posting.* |
| Saved reasons, from an earlier [6f](#6f-withhold-reasons-then-post) | *If unticked, posts with: TD-004 (rename res→resp) + your note. If ticked, the saved reasons are discarded.* |
| A grant ticked before a **Return to sign-offs** | *You granted this last time; tick again to keep it.* A grant is never carried: the tool cannot pre-tick, and **none preselected** holds |

The question's own text says reasons come on the next step, so they are not typed here.
**Through a structured question tool**, which caps a question's options, ask the sign-offs as
one multi-select question and the exits as a second, single-select question in the same
prompt. Each is still its own slot. Use your tool's own limits. Claude Code's allows 2 to 4
options per question, plus an automatic **Other**, and up to 4 questions per prompt.

Questions are safe here — ask anything and this exact gate returns.

| What was submitted | What happens |
|---|---|
| **Post or continue**, with every eligible sign-off ticked (zero eligible counts) | Every selected approval writes `yes`; every other eligible sign-off writes `no` -- there are none -- and the ledger is final. Assemble, verify and post **without asking again** |
| **Post or continue**, with an eligible sign-off unticked | Every selected approval writes `yes`; every other eligible sign-off writes `no`. **Nothing posts yet**: go to [6f](#6f-withhold-reasons-then-post), which collects each `no`'s reason and carries **Post the review** |
| **Make an inquiry**, with or without approvals | The approvals stay uncommitted. Open the inquiry, then return here -- see below |
| **Ask or discuss — keep this gate open**, with anything | Discussion wins: every sibling selection in that submit remains uncommitted, and this gate returns |
| **Do not post a review…**, with no approval selected | Ends the pass -- see below |
| Approvals alone, free text that is not an unambiguous option, or an empty submit | Preserves the gate and writes nothing. Ticked boxes without **Post or continue** are not consent. Text typed in the sign-offs question's **Other** box is not a reason either: say where reasons go and show this gate again |
| Two exits together, or **Do not post** with an approval selected | Contradictory. Say which two collide and return to the same gate |

A typed *"post it"* counts only as **Post or continue** with no approvals, and only when it
answers this gate. One given before this gate was shown cannot be carried forward, because
the invoker had not yet seen which approvals they were declining.

**Make an inquiry.** Confirm orchestrator-inferred routing in one line before dispatch
(same rule as setup and the 6a agenda). Return to
[dispatch and resume](#invoker-inquiries-states-routing-and-resume), then
[validate what comes back](workflow.md#validate-what-comes-back),
[reconcile](workflow.md#5-reconcile),
[verify every inline anchor](workflow.md#verify-every-inline-anchor-before-the-walk), and
[prune](workflow.md#prune-harder-than-the-aspects-did) before showing the changed slate at
[6a](#6a-show-the-slate) and walking every new survivor at
[6b](#6b-walk-the-survivors-one-at-a-time). Then show this gate again, with the approvals
unselected. After each late investigation, report elapsed wall-clock and whether another
inquiry will need the invoker present.

Before payload assembly, record a final **consent ledger** containing only `code: yes|no`,
`qa: yes|no`, and `security: yes|no`. During orchestration each eligible sign-off is
`yes | no | undecided`; this gate is the only place `undecided` resolves, and **Post or
continue** is the only submit that resolves it. [6f](#6f-withhold-reasons-then-post)'s
**Return to sign-offs** puts every entry back to `undecided` and keeps the reasons. Carry the
ledger unchanged into assembly; the payload utility does not accept or resolve `undecided`,
and publication cannot begin while any eligible sign-off is `undecided`, **or while a `no`
the invoker chose has no withhold reason** (6f).

Use a separate prompt when a sign-off needs detail or additional options -- for example the
[core-claim override](posting.md#the-qa-1-bar-has-a-second-clause-and-it-is-the-one-that-does-the-work),
an [unresolve](#6d-close-the-gate) that affects approval, or any follow-up that
cannot fit a checkbox. Ask it **before** showing this gate, so the submit that posts has
nothing left to branch on. The branch records only that extra decision; eligible entries
remain `undecided` until this gate resolves them.

**Nothing else grants a sign-off:**

| Does not grant | Examples |
|---|---|
| Eligibility alone | QA ran and every row passed |
| Approving findings or the evidence table | *"I approve all the comments as drafted"* |
| The fast path | *"post them"* over unwalked 🔵s |
| Choosing **Post or continue** or **Post the review** | They grant exactly the boxes ticked at this gate, and none when none are |
| Picking or keeping a withhold reason at 6f | A reason explains a `no`; only a tick here is a `yes` |
| Silence or ambiguity | Grants nothing; eligible entries remain `undecided` |

**Posting consent does not grant a sign-off.** **Post the review** authorizes the payload
its own selections produce, and so does **Post or continue** when it posts directly. Neither
can fill in a missing sign-off answer -- an unticked box is a recorded `no`, which is what
makes it safe to post once its reason is in, without a second question.

**Why there is no confirmation after it, and what stands in for one.** The invoker's last act
is choosing **Post or continue** against a gate that stated what every outcome posts as, or
**Post the review** under the exact table at 6f, so the table is previewed rather than
hidden. **The only check on the preview itself is yours,
before posting:** if the table the payload would produce differs from what the gate stated --
an eligibility changed, the head moved and a sign-off was invalidated -- do not post; show
this gate again. `verify` then stops the post on a mismatch between the payload and the
ledger's grants and markers, but it is given the flags by hand and never compares
eligibility or the `WITHHELD` reasons with the preview. The closing message afterwards reports
the Sign-offs table and the event as posted, which tells the invoker what went out and
confirms nothing beforehand.

**The review event is derived from the consent ledger, never asked for again:** `APPROVE`
when the ledger has `code: yes`, `COMMENT` otherwise. The code-review sign-off is decided by
the checkbox, and an `APPROVE` *is* that sign-off, so a second approve-or-comment question
would only re-ask it — or worse, let the two answers disagree.
**One override:** if the invoker explicitly asks for `REQUEST_CHANGES`, that replaces the
derived event. It requires `code: no` — `verify` rejects it alongside `code: yes`. **It is a
separate prompt asked before this gate, like the core-claim override**: the code-review
checkbox is then absent, the preview's first line reads `Posts as REQUEST_CHANGES`, and
**Post or continue** grants nothing for code. A request typed at this gate is not remembered
across the submit -- say so, ask the separate prompt, and show the gate again with the
changed preview.
**The QA and security boxes are absent under `REQUEST_CHANGES` too**: `verify` rejects a grant
of either, because Raven never reads a marker in that event's body, so a ticked box would STOP
the post after this gate said it would not ask again. The preview's Sign-offs table reads
WITHHELD for every aspect. **No box is left, so Post or continue posts directly**: each of
these rows already has its reason, so 6f does not open. Code reads **WITHHELD — changes
requested**; QA and security read **WITHHELD — not read on a changes-requested review**.

**Do not post a review.** The option **ends the pass**. It is not a hold for follow-up
questions — use **Ask or discuss — keep this gate open** and return here. It posts
**no review and no new comment**. Cleanup is an edit
or delete of `$CLAIM_ID`, plus
[releasing a QA-in-progress label the pass added](setup.md#the-qa-in-progress-label), and
it is not a pointer: there is no review to point at.

#### 6f. Withhold reasons, then post

**A withheld sign-off posts with a reason the author can act on.** Without one the author
cannot tell what would earn it, and a review carrying only 🔵s reads as a reviewer who held
back over nothing -- or as a scale whose tiers mean something other than they say.

**This prompt opens only from 6e's Post or continue, with an eligible box unticked.** A
withhold the pass already has a reason for is never asked about:

| Withheld because | Row reads | Asked here |
|---|---|---|
| A 🔴 whose `blocks` names it | **WITHHELD — TD-001 blocks approval** | No |
| Ineligible: a capability limit, your own PR, a `not-settled` inquiry, an unmet core-claim clause, `REQUEST_CHANGES` | its stated, marker-free reason | No |
| The invoker left an eligible box unticked | the reason given here | **Yes** |

**Print the exact Sign-offs table first**, as message text, with the decided rows filled in
and each row being asked marked *(your reasons below)*. Then ask one prompt:

- **One reasons question per unticked sign-off**, multi-select, **none preselected**. Its
  text starts **Required:** when nothing is saved, or **Saved: TD-004 + your note. Leave
  blank to keep.** when something is.
- **Its options are findings**, labelled `TD-003 Hard-coded timeout` -- the identifier and a
  few words -- with the icon, the location and the one-line title in the description, plus the
  aspect when it is not this sign-off's own (*QA: empty range list not covered in CI*). **Sort
  by severity, then by identifier**, so every sign-off shows the same list in the same order.
  Any finding may be a reason, whichever aspect raised it, **as long as the author can find
  it**: one that posts in this review, or one still open on an earlier round's thread. Never
  offer a finding the walk omitted or dropped, or one whose aspect is held out of this post,
  because a row naming it would point at nothing on the page.
- **A saved note is its own option**, `Keep my note`, with the note as its description, and a
  saved finding says *(saved)* in its description. The tool cannot pre-tick, so what is saved
  has to be visible as text.
- **Overflow.** When the findings do not fit, add a `More findings (<aspect>)` question in the
  same prompt that continues the same order. Keep one question for posting, and name whatever
  still does not fit in the question text: *TD-005, TD-006 can be typed in Other.*
- **Other is "Provide my own reasons"**, and the question text says so. Identifiers or slate
  numbers typed there count as picked findings, and the rest of the text is the note. Text in
  any of one sign-off's Other boxes merges into that sign-off's reasons. **An identifier that is
  not among the findings on offer is not a reason**: show the prompt again, naming it, rather
  than posting it or quietly dropping it. A ticket key in the note is just text.
- **The last question repeats the exact table in its own text** and offers **Post the
  review**, **Return to sign-offs**, and **Ask or discuss — keep this gate open**.

| What was submitted | What happens |
|---|---|
| **Post the review**, every reasons question answered, or blank with something saved | Record the reasons, then assemble, verify and post **without asking again** |
| **Post the review**, a reasons question blank with nothing saved | That `no` has no reason, so nothing posts. Show this prompt again with only that sign-off's questions and the posting question |
| A reasons question answered | The answer *is* the reasons: the findings picked, the note if `Keep my note` is ticked, and any Other text. Saved reasons not picked again are dropped |
| A reasons question left blank, with something saved | Keeps what was saved |
| **Return to sign-offs** | Back to 6e with every sign-off `undecided`. Everything given here, this submit included, is saved per sign-off, and nothing posts |
| **Ask or discuss — keep this gate open**, with anything | Discussion wins: nothing in the submit is committed, its reasons are kept as saved, and this prompt returns |
| Free text that is not an answer, or an empty posting question | Preserves the prompt and writes nothing |

**Reason text never carries a marker.** A typed reason containing `QA +1` or `security +1`, in
any case, or `+10`, grants the sign-off it is explaining
([`posting.md`](posting.md#sign-offs-come-first)). Show the prompt again and ask for other
wording, and never rewrite their words silently. Escape a `|` as `\|` so the cell holds.

**Saved reasons belong to a sign-off, not to a prompt.** They survive a Return and a
discussion, they appear in 6e's option descriptions and preview, and they are discarded when
that sign-off is ticked at 6e or the pass ends. **Grants are never saved**, because none is
preselected.

**A hold changes nothing about the finding it names.** Picking a 🔵 does not make it 🔴, add a
`_Blocks:_` line, or change its comment, and the walk never asks the invoker to raise a tier so
that a sign-off can be withheld. Reviewers rarely promote something minor to blocking, even when
they want it addressed now. A hold lets them say so, and it leaves the severity scale honest.

**Record the result beside the ledger as a withhold record**: for each withheld sign-off, the
finding identifiers and the note. Assembly writes it into the Sign-offs table. The payload
utility still takes only the ledger, so the record never becomes a grant. `verify` stops a
row that names a finding the review does not carry. Pass `--on-page-id` for each held finding
that lives on an earlier round's thread
([`posting-to-github.md`](posting-to-github.md#what-it-checks)).
