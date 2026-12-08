# The guided-review workflow, from dispatch to the close

Read at [the setup stop](../SKILL.md#setup-ends-with-a-stop-not-with-a-dispatch), once the
aspect set is settled and before you dispatch anything -- **or before
[the cheap artifact](re-review.md#the-cheap-artifact) posts**, on a re-review that runs no
aspects and so never reaches that stop but still posts and still owes thread actions. Everything up to that stop --
whether to review at all, which aspects, the brief, the two claims -- is
[`SKILL.md`](../SKILL.md); everything from the first plan gate to the closing message is
here or in [`gates.md`](gates.md), which holds the two human gates and is read at step 3.

**The split is along the one branch that matters for cost.** A pass that concludes there is
nothing to post -- a clean `bender-wk` master merge on a PR without the `Security Review
Required` label, no new commits at all, a session that
wrote the code it was asked to review -- ends before this file is needed, and those are
ordinary outcomes rather than rare ones. An identical-diff rebase is not one of them: it
posts the cheap artifact, so it reads this file. Loading the whole workflow to decide not to run it
is the cost this split removes.

**Read it in full when you read it.** The steps below are one sequence with the two human
gates of [`gates.md`](gates.md) standing at steps 3 and 6, and skipping ahead to the step
you think you are on is how a gate gets treated as a formality.

**Step 3 is [Gate 1](gates.md#3-gate-1-approve-the-combined-plan), and it is in
[`gates.md`](gates.md)** -- the merged plan, the matrix diff on a re-review, and the
editable tables. Read that file here, in guided mode, and read both its
gates at once. Under
[explicit auto-mode activation](../SKILL.md#explicit-auto-mode-activation) you never read it:
you apply Gate 1's operations to the returned plans yourself and dispatch execute.

### 4. Execute

Resume the same subagents with `SendMessage` -- the planning context is what
execution needs, and re-dispatching throws it away. This phase is long.

**A resume can fail, and when it does the path is defined rather than improvised.** If
`SendMessage` errors, comes back empty, or the aspect reports that its shell refused
commands, dispatch that aspect **once** afresh. Give it what the resume would have carried:
the brief, its own `## PLAN` verbatim, and the table as approved at Gate 1 (in auto mode, as
you curated it), with the prompt saying it is the execute phase. **That is legitimate, not
you composing anything** -- the aspect's own plan goes back to a new instance of the same
aspect. Only the reading it did in the plan phase is lost, so say so: in the closing message,
and on the `Aspects:` footer line as `<aspect> (execute re-dispatched — resume failed)`. If the
fresh dispatch fails too, the aspect has failed -- the third row below.

**Say what is happening, and say when they are needed.** Forty to seventy minutes of
silence is the worst part of the pass, and three lines fix it:

- **At dispatch, say when they will be wanted.** *"Nothing needs you until QA hits the two
  UI rows, roughly 30 minutes in — you can leave this."* Being told they can step away is
  worth more than any progress bar.
- **Report each aspect as it lands**, with a count. *"Code review is back — 7 findings.
  QA is on row 9 of 21, ~25 min left."*
- **Do not narrate progress they cannot act on.** A line per aspect landing, not a line
  per row. This is [report outcomes, not checks](../SKILL.md#report-outcomes-not-checks) applied to
  waiting.

Three things arrive from subagents and each needs a different response:

| Return | Response |
|---|---|
| Findings, evidence rows, coverage | Move to step 5 |
| `## QUESTION` | Ask the human, then resume that subagent with the answer. Its context survives; do not re-dispatch |
| Nothing usable, or nothing at all | The aspect **failed**. Name it, in the message and in the footer. Do not silently drop it |

**Mid-run exchanges cannot be pre-negotiated away.** QA's rows that need someone to
look at a running app are genuine: hand over the steps, wait, receive what they saw.
Gate 1 established *whether* they are available, not what they will see.

**An unavailable human degrades the pass; it never blocks it.** The row becomes
`not run` with *"invoker unavailable"* as its reason, and the standing question at
Gate 2 gets it a real answer. Code review's findings are ready either way, and the
`+1` was already gated on those rows. Never let an unanswered row quietly disappear.

#### Validate what comes back

A finding missing a required field gets **one** re-ask, naming the specific field. If
the second attempt is still malformed, the aspect failed -- treat it as the third row
above.

**`scratch-test` is a required field, and a named test has to be in the full draft.** A
finding is malformed when the field is absent, and equally when its value is not `none` and a
full `draft` is present that does not carry both a `<details>` block and the complete
language-tagged source of that test. Re-ask once, naming the test.

**A sketched 🔵 names its test and owes no fold yet.** `draft-sketch` carries no fold by
design, so a named `scratch-test` beside one is well-formed -- do not re-ask for a body the
format has no room for. The source is owed on the full `draft` you resume the aspect for when
the finding survives the prune or gets promoted; validate it there, on the terms above.

**Never write the body yourself**, and **do not lift one out of `evidence` into the draft**
either. The first publishes code under the name of a test that was run, which nobody ran.
The second is you composing a draft, which is the one thing this architecture exists to
prevent -- the aspect still has the file and its context, so the re-ask is both cheaper and
the only version that is true. If the second attempt still has no fold, the aspect failed on
that finding.

**A `withheld:` field never posts.** It carries the detail a security finding deliberately
kept off the PR, so it exists to be spoken at Gate 2 and nowhere else. Do not fold it into
`evidence`, do not summarize it into `draft`, and do not include it when an aspect's
findings get quoted anywhere. Treat it the way you would treat a credential, because
sometimes it is one.

Do not silently repair a finding by inventing the missing field, and do not drop it
quietly. Both turn a subagent bug into a false claim about coverage.

**SR selected-aspect inquiry inclusion (`kind: inclusion`).** Supply the
**previously approved threat-model table** in the brief. The worker returns one
**complete** `## COVERAGE` table: every prior row **verbatim**, exactly one new
numbered row appended for the inclusion with its outcome, investigation limited to
that row only — plus `## INQUIRY-OUTCOME` naming the row number and terminal status.

On return, validate **before** replacing the stored table:

1. **Prior rows** — every supplied row matches verbatim (Threat and Outcome unchanged).
2. **Exactly one new row** — row count is prior count + 1; only one row was appended.
3. **The new row is the inclusion** — its Threat matches the invoker's inclusion from
   `## INVOKER-INQUIRY`; its `#` is the next number after the prior table.
4. **Provenance** — the new row's Threat cell ends with `(invoker inquiry IQ-n)` for
   this inquiry's handle.
5. **Cross-reference** — `## INQUIRY-OUTCOME IQ-n` names that row number.
6. **Outcome vs terminal status** — the new row's Outcome agrees with
   `## INQUIRY-OUTCOME` status: `clear` → **Ruled out** (disclosure-safe wording);
   `finding` → **Confirmed** or **Confirmed — detail routed off-PR** per
   [disclosure](aspects/security-review.md#disclosure); `not-settled` → **Not settled**.

Apply [security disclosure rules](aspects/security-review.md#disclosure) to the new
row's Outcome and any related finding — never launder withheld detail into Threat or
Outcome cells.

If any check fails, or the table is missing or partially merged as prose, **re-ask
once** — do not synthesize, patch, or **replace the stored table with invalid output**.
When every check passes, replace the stored approved threat-model table with this
returned complete version before Gate 2 or posting account for the inclusion.

### 5. Reconcile

You own internal consistency. Five relationships, and the common one is not the
interesting one:

| Relationship | Example | Handling |
|---|---|---|
| **Same defect, two lenses** | Code review reasons empty input panics; QA reproduced it | One comment. QA's repro becomes its evidence fold. Better than either alone |
| **Same gap, said twice** | "New branch, no test" and "empty case not covered in CI" | One comment. **Expect this to be the most common case** |
| **Contradiction** | Code review says a path is dead; QA has a passing row exercising it | Never post both. Send each aspect the other's evidence. **At most two rebuttal round-trips**, then escalate to the human rather than picking a winner. A rebuttal may also *downgrade* a finding rather than killing it -- an issue that is real but unreachable is a 🔵, not a 🔴 |
| **Relocation** | A refactor will move the code another finding sits on | Do not defer. Name the dependency and phrase it to survive either outcome: *"...if you take the refactor on the `mergeRanges` thread, the test belongs on the new signature, same case either way"* |
| **Evaporation** | Remove the dead flag / the flag-off path is untested | No phrasing helps. Hold as a **contingent** entry in [the dismissed block](posting.md#the-considered-and-dismissed-block), raised next round only if the flag survived |

> [!IMPORTANT]
> **Merge criteria are the hard part, not contradiction.** Contradiction is rare and
> has a tidy protocol. "Same gap, said twice" is common, and it is where the judgment
> lives. "No test for the empty case" and "empty case not covered in CI" are one
> finding. "No test for empty input" and "no test for nil input" may well be two.
>
> Over-merging silently deletes a distinct finding; under-merging produces exactly the
> duplicate comments this skill exists to prevent. **Default to not merging when the
> two findings would produce different asks**, even when they share a location, and
> put near-misses on the slate as adjacent rows rather than deciding silently.

Three normalizations, applied without asking:

- **A merged finding takes the highest severity of its inputs**, and its `blocks` set
  is the union. Merging must never lower a severity -- that deletes a blocker by
  combining it with a nit.
- **A finding landing as a reply loses its label prefix.** The thread already carries the
  identifier, the icon and the aspect tag, so the reply is the finding text plus
  Suggestion and Impact; the icon and the `_Blocks:_` line come back only when the
  severity or the blocked set changed. Rules and the worked example in
  [`posting.md`](posting.md#a-reply-restates-none-of-this). **This is the trim, not the
  rewrite forbidden below** -- an aspect drafts icon-first because it does not know
  whether triage will make its finding a reply.
- **An aspect proposing 🔴 for something that blocks no sign-off is corrected down to
  🟡**, and the correction is visible during curation. **A sign-off that is merely
  *suppressed* -- your own PR, an untrained invoker -- is still blocked**, so this
  normalization never fires on that basis. Getting it wrong deletes every security blocker
  on the pass's most common mode, and the ratchet finishes the job next round.

**A merge involving security inherits security's disclosure restriction.** Code review or
QA will happily draft a full repro for a defect that is also a live security weakness --
they were not told not to. If security classified the same defect as
[reproducing on base](aspects/security-review.md#disclosure), the merged comment keeps the
mechanism and drops the exploit path, whichever aspect wrote the draft. **Merging must
never launder detail onto the PR that one of its inputs withheld**, and this is the one
normalization where the *narrower* input wins.

#### Decide the relationship, not just "merge or not"

Merge-or-not is too coarse for the judgment being made, and forcing a binary choice is what
produces both failure modes above. Four relationships -- **equal**, **superset / subset**,
**relevant**, **incomparable** -- plus the rule that agreement between aspects is never a
confidence filter, because the aspects are deliberately non-redundant.

**Rules in [`reconcile.md`](reconcile.md).** Read it when two or more aspects returned
findings; a single-aspect pass has nothing to reconcile.

**Re-anchor, normalize, and trim the drafts. Do not rewrite them.** The prose came from
the layer that read the code; you did not. Composing a body from a summary yields blander
comments and occasionally an ask that is subtly wrong.

**Preserve inquiry provenance through merges.** When combining findings, **union** each
input's `inquiry` field in arrival order (`IQ-1`, `IQ-2`, …). A survivor keeps every
handle so invoker-requested results still reach the proposed-omit bar and the footer.

#### Verify every inline anchor before the walk

Two checks per finding that has a location, and **`check-anchors` runs both** -- because
every finding with a line arrives carrying that line quoted verbatim in `anchor-line`:

1. **The line appears in the PR diff.** If it does not, the review cannot post --
   `posting-to-github.md` is explicit that a bad anchor fails the whole call with a
   `422` and **no comments post at all**. One bad anchor out of nine takes the other
   eight down with it.
2. **The quoted line matches what the diff has at that path and line.** A quote that
   matches is the finding's claim confirmed against a source the aspect did not author.
   That is what makes this a check rather than a courtesy.

**Both are string comparisons against a file, so the utility does them and reports only
what failed.** Write the diff once and hand it over; do not read it yourself to compare
lines by eye.

```bash
# $BASE is the PR's base sha from setup. `gh pr diff` has no revision flag --
# it always diffs the live head, which is not what the aspects read.
. "$REVIEW_DIR/state.env"   # first: shell state does not survive between commands
: "${BASE:?not set -- source $REVIEW_DIR/state.env}" "${REVIEWED:?not set -- source $REVIEW_DIR/state.env}"
gh api repos/{owner}/{repo}/compare/$BASE...$REVIEWED \
  -H "Accept: application/vnd.github.v3.diff" > $REVIEW_DIR/pr.diff
python3 "$PAYLOAD_TOOL" check-anchors \
  --diff $REVIEW_DIR/pr.diff \
  --comments $REVIEW_DIR/comments.json
```

`$REVIEW_DIR/comments.json` is **the same inline array [step 7](#7-post) hands to `assemble`**, each
entry carrying `path`, `line`, `side`, `body`, and the aspect's `anchor-line` as
`anchor_line`. Build it once here and carry it forward -- `assemble` drops `anchor_line`
rather than POSTing it, so one array serves both steps. A clean run prints `anchors verified`
and nothing else; every failure is a `STOP:` line naming the comment, its identifier, and
which of the two checks it failed.

**The quote is a claim to check, not a result to accept** -- which is why a present quote is
not enough on its own and the comparison is mechanical rather than a glance. A finding whose
`anchor-line` does not appear in the diff at its stated location is **malformed**: re-ask
once, per [step 4](#validate-what-comes-back), rather than repairing it yourself. Aspects
already read at `$REVIEWED` under a warning that reading elsewhere is fabrication, so a
mismatch means something is genuinely wrong.

**Diff once and reuse it.** `$REVIEW_DIR/pr.diff` also answers the ratchet's mechanical
`delta-anchor` check, so on a re-review this is one call for both.

**The second check matters more, because the first one fails loudly.** A wrong-but-in-diff
anchor posts successfully onto unrelated code, and the author has to work out what you
meant. That is a worse outcome than a failed submit, and nothing downstream catches it --
which is the reason it is checked by something exact rather than by a reader.

**What comes back is a list, not a decision.** The utility says which anchors do not hold;
choosing among the three fixes below, and whether the finding belongs in the non-inline fold
instead, is still yours.

Three fixes, in order of preference: move the anchor to the right line; anchor to the
nearest in-diff line and name the true location in the comment text (*"the caller at
`util.go:210`"*); or set the location to none and let it go in the body's non-inline
fold. A finding about pre-existing code outside the diff usually wants the third.

**Moving an anchor means re-quoting it.** `anchor_line` is a claim about the line the
comment now sits on, so when you take either of the first two fixes, replace it with that
line's content verbatim -- leaving the aspect's original quote in place makes the second
fix fail the check it was meant to satisfy. **That is not you composing a draft**: you are
correcting a location, and the true location moves into the comment text where the reader
needs it. The comment's prose stays the aspect's.

> [!IMPORTANT]
> **Before the walk, not before submitting.** [Gate 2](gates.md#6b-walk-the-survivors-one-at-a-time)
> shows each comment *exactly as it would post*. An anchor corrected afterwards means
> what the human approved is not what went out -- which is a small breach of the one
> promise that makes the gate worth having.

**Re-verify if the head moved during the pass.** The aspects computed their anchors
against the commit they were dispatched with, and a multi-aspect
pass is long enough for the author to push. Anchors validate against the commit you
pin to, so a push mid-pass can invalidate every one of them at once. Check the head
before Gate 2 rather than discovering it at submit.

#### The ratchet

On a re-review, findings about unchanged code are **🔴 only**, and a finding located
outside the delta that claims the delta caused it must carry a `delta-anchor` naming the
delta line -- checked mechanically. One that fails the check is **reclassified, not dropped**:
a 🔴 stays on the slate marked *pre-existing*, anything lower goes to the suppressed count.
**Rules in [`re-review.md`](re-review.md#the-ratchet).**


#### Prune, harder than the aspects did

The most likely way this skill fails: the slate is too long to walk, so the walk gets
skimmed, and the gate that makes it worth using becomes a formality.

Each aspect already pruned before returning. **Three independently passing prune bars
still sum** -- nothing in them knows about the total. So:

- **Your bar is explicitly higher than theirs.** A 🔵 that earned its place on a
  five-row single-aspect slate does not automatically earn it on a twenty-row merged
  one. The author's attention is fixed; the number of aspects that noticed something
  does not increase it.
- **Aim for a slate the human will finish** -- roughly a dozen rows. Past that, keep
  cutting from the bottom. **Once only 🟡s remain, cut by the ask:** keep the ones you
  would push for, and cut first the ones the author could as easily take as a follow-up.
  Every cut 🟡 lands in the dismissed block, below.
- **Everything cut lands in [the dismissed block](posting.md#the-considered-and-dismissed-block)
  with a folded count**, so the reduction is visible and reversible.
- **Report the pre-prune count.** *"31 findings across two aspects, showing 12."* That
  number is the only observable signal that an aspect is too noisy -- and that fix is
  upstream, in an aspect document, not in the walk.
- **An invoker-requested finding gets the same bar as every other finding; if it would be cut, retain it on the curation slate as `proposed omit` until the invoker keeps or omits it.** Their inquiry is not the aspect's to discard.

**Offer the cheapest bulk reduction with the pre-prune count, before you resume anything.** A
🔵 arrives as a one-line `draft-sketch`
([the contract](aspect-contract.md#sketch-only-the-bottom-tier)), and turning each
survivor into a full comment costs a resume round-trip per finding. So make the offer that
removes whole tiers first, and pay for drafts only on what is left. A slate noisy enough to
be worth bulk-dropping is precisely the slate where those round-trips are most wasted.

**Show the count by tier, and nothing more, then ask.** This is the only view they have at
this point -- the slate table is [6a](gates.md#6a-show-the-slate)'s, and it comes after the
resumes:

```
31 findings across two aspects, 12 after my cut: 1 🔴 · 5 🟡 · 6 🔵.
Drop all six 🔵s before I ask for their drafts? You have not seen them written up.
```

**Say that they are dropping findings they have not seen drafted** -- the last clause above.
That is already true of the same offer at 6a, where they see the table rather than the
drafts, but here it is the first thing they are asked and they have seen even less. Offer
whole tiers and nothing finer: anything that needs the row, let alone the comment, in order
to judge belongs in the walk.

**Under [explicit auto-mode activation](../SKILL.md#explicit-auto-mode-activation) the offer is
not made** -- resume for every survivor. There is nobody to answer it, and answering it
yourself would drop whole tiers before [the audit](#5a-adversarial-audit-when-audit-on), which
is auto mode's only curation, has seen them.

**The offer moves earlier; nothing else does.** [6a](gates.md#6a-show-the-slate) keeps its
own cheapest-reduction offer over whatever survived this one, and Gate 2 still shows the
full draft and never the sketch -- anything that lives through this offer still gets its
resume before the walk.

**Prune before you ask for the missing drafts.** The order matters: cut to your own bar,
make the bulk offer above, and only then resume the owning aspect for a full `draft` on each
sketched finding that survived both. Batch that into one message per aspect rather than one
per finding.

**Keep every aspect resumable until the prune is finished and the missing drafts are in.** A
sketched finding needs its aspect alive to become a comment, so releasing an aspect early
costs a fresh draft worker (below) for what one resume would have done. This is the one
ordering constraint the prune
step imposes on step 4, and **the earlier bulk offer does not relax it** -- an aspect stays
alive across that offer, because everything surviving it still owes a draft.

**Resume for a promoted finding too.** If a merge normalization or a rebuttal moved a sketched
🔵 up to 🟡 or above, it now owes a full draft on the same rule -- ask for it, rather
than walking a sketch because the tier changed after the aspect had returned.

- **You do not write those drafts.** The aspect read the code and its context is still
  live; composing the comment from a `claim` and a sketch is the thing
  [the contract forbids](aspect-contract.md#the-two-rules-that-matter-most), and it is
  worse here because the sketch was never meant to be the whole comment.
- **Gate 2 shows the full draft, never the sketch.** A sketch reaching the walk means the
  resume was skipped, and the invoker would be approving a comment that does not exist yet.
- **If the owning aspect cannot be resumed**, dispatch one fresh **draft worker** for it:
  the brief, the contract, the aspect file, and the `## FINDING` blocks that owe drafts,
  verbatim. It re-reads at `$REVIEWED` and returns each finding with a full `draft`, or
  leaves out one the re-read does not bear out. **A finding still without a draft goes to
  [the dismissed block](posting.md#the-considered-and-dismissed-block) as `draft
  unobtainable`** -- visible and reversible. It is never dropped silently and never written
  by you. Say so in the count line, and name the draft worker on the `Aspects:` footer line.

#### 5a. Adversarial audit (when `audit: on`)

**After** reconcile, prune, and any draft resumes; **before** reading posting.md for
Gate 2. Read
[`intensifiers.md`](intensifiers.md#adversarial-audit--end-of-pass-all-aspects) and run one
audit worker over the **merged slate from every aspect** that contributed. Surviving
rows are what Gate 2 walks. Skipped rows go to the dismissed path with the audit reason.

If `audit: off`, skip this step entirely — do not invent a partial audit.

#### 5b. Read `posting.md` before opening Gate 2

**This is a step, not a suggestion.** Gate 2 shows each comment *exactly as it would post*,
so the label format, the identifier rule, the `_Blocks:_` rule and the body order all have
to be in hand *before* the walk -- not at step 7, by which point the invoker has already
approved comments in a shape that may not be what goes out.

Read [`posting.md`](posting.md) now. The summary in
[Output shape](#output-shape) is a fallback for a skipped read, not a substitute for it.

**Step 6 is [Gate 2](gates.md#6-gate-2-walk-the-merged-slate), and it is in
[`gates.md`](gates.md)** -- the slate, the walk, the fast path, the invoker inquiry lane,
the closing gate (approvals, inquiry and posting in one prompt). You read it at step 3 with Gate 1, so it is
in hand by now. Under [explicit auto-mode activation](../SKILL.md#explicit-auto-mode-activation)
[the audit](#5a-adversarial-audit-when-audit-on) is the curation, the consent ledger is
fixed before assembly, and this gate does not open.

### 7. Post

**One review, carrying every aspect that finished.** Not one review per aspect.
Mechanics in [`posting-to-github.md`](posting-to-github.md) -- and never a stream of
individual comments. **Every posted text body** — review summary, inline comments,
in-progress comment states, thread replies — **is stamped there before the `gh` call.**
Aspects draft plain text only; the orchestrator stamps at post time and does not ask aspects
to watermark their drafts.

The inline findings already say which aspects contributed
([`TD-001 · Finding(CR,QA):`](posting.md#the-label-names-the-aspects-that-contributed)), so the aspect
boundary is carried per finding rather than per review. Splitting by aspect on top of
that spends two or three notifications to express something the comments already say.

Three things this removes outright:

- **"Never two comments on one line"** stops being a rule to enforce. A merged finding
  is one comment in one review, structurally.
- **Holding both artifacts for a merged finding** is moot for the same reason.
- **Choosing which artifact a merged finding belongs to** no longer arises. The
  `_Blocks:_` line already says which sign-offs it holds, which was the only thing that
  decision was for.

> [!IMPORTANT]
> **"Every aspect that finished" is the operative clause, not "every aspect."** An aspect
> held out of the review -- its findings were not all walked -- joins a later posting
> moment rather than this one. What is combined is everything ready *at one posting moment*; the
> pass never posts one aspect early to avoid waiting on another.
>
> A merged finding can only exist once both its aspects have returned, so it can never
> land in a single-aspect post -- reconciliation is what creates it.

#### How each sign-off is expressed, and what a granted marker does not do

The three sign-offs use two mechanisms and they are orthogonal -- the `APPROVE` event is
code review's, `QA +1` is QA's, `security +1` is security's -- which is what lets one
review carry all three. There is a fourth form, `+10`, that you **read** but never post.
And a granted security marker does not turn `gha-security` green on its own, because
nothing you post triggers the scan.

**Rules in [`posting.md`](posting.md#how-each-sign-off-is-actually-expressed)**, which
[step 5b](#5b-read-postingmd-before-opening-gate-2) already has you read *before* Gate 2 --
so by the time you reach this step the detail is in hand, and repeating it here would cost
every pass that never gets to post.

#### Re-read the PR immediately before posting

**The conversation you read at setup is an hour old.** A multi-aspect pass runs long
enough for the PR to move underneath it, and every one of these changes what should be
posted:

| What may have changed | Consequence |
|---|---|
| **Another reviewer opened a thread on something you found** | **Reply on their thread; do not open a second one** -- two threads on one line split the conversation and make the author answer twice. Same for an **AI reviewer bot** thread (Bugbot, Copilot, …): verify, then reply there and adopt their identifier when they have one; when they do not, mint the next PR-wide id for that mode and lead the reply with it. Auto mode does the same after the informational review posts. Status and coverage bots stay noise -- never reply to those |
| Another reviewer approved, or requested changes | **In guided mode,** your `_Blocks:_` lines may be wrong, and the PR's state is not what the verdict assumes. **In auto mode,** there is no `_Blocks:_` line to be wrong -- re-check the verdict lines' facts instead |
| The author pushed | Anchors are invalid and QA's matrix may be. See [anchor verification](#verify-every-inline-anchor-before-the-walk) |
| The author pushed a fix for something you found | The finding may be stale. Posting it anyway reads as not having looked |
| Someone posted a QA review, granted a `+10`, or claimed an aspect | You may be about to duplicate a whole aspect. [The claim comment](../SKILL.md#post-the-in-progress-comment) narrows this race but does not close it |
| Another reviewer posted a considered-and-dismissed block | Read it. Their judgment on a finding you are about to raise is worth knowing, even if you raise it anyway |
| Identifiers were used on this PR already | `scan-pr --pr $REVIEW_DIR/pr.now.json --inline-comments $REVIEW_DIR/pr-comments.json`, **on the refetch below and not on setup's copies**, reports the highest suffix per prefix across every author's inline comments, summary bodies, dismissed blocks and replies — **read its `ident  not counted` line too**, since a ticket key is identifier-shaped and an identifier written in an unrecognized form would otherwise be silently uncounted. **In guided mode,** continue above the highest number with **your initials**; a matching thread **adopts that thread's identifier** (`TD-001` → `TD-002`; if `TD-001` exists from you, Kaitlyn's next is `KC-002`). **In auto mode,** mint only the prefix **`AUTO`** and continue above the highest PR-wide suffix (`AUTO-001`, or `AUTO-002` if `TD-001` already exists); a match on an existing thread still adopts its identifier. When the matched thread has no identifier, mint the next id for that mode and lead the reply with it. Never reuse a number or mint `F1` / `F2`. The [number is PR-wide](posting.md#initials-name-the-reviewer-numbers-are-pr-wide) |

Re-run the thread query from `posting-to-github.md` and re-read the timeline. This is
cheap -- one query against a pass that just cost an hour -- and it is the last moment
anything can be corrected for free.

**Refetch before you scan.** `$REVIEW_DIR/pr.json` is setup's copy and may be an hour old, so
an identifier another reviewer minted since is not in it -- and `pr-comments.json` does not
exist yet, because the only other thing that writes it runs after the post. Write the fresh
fetch to a **new** file: `pr.json` is where `$REVIEWED` came from, and overwriting it would
move the pin.

```bash
gh pr view <n> --json reviews,comments,headRefOid > $REVIEW_DIR/pr.now.json
gh api repos/{owner}/{repo}/pulls/<n>/comments --paginate > $REVIEW_DIR/pr-comments.json
```

> [!IMPORTANT]
> **Reusing an existing thread is the point, not a formality.** The most common thing
> this catches is a duplicate: someone raised your 🟡 forty minutes ago while your
> aspects were running. Replying there costs the author one thread instead of two and
> positions you as agreeing rather than as not having read the page.
>
> [`setup.md`](setup.md#positioning-against-another-reviewers-finding) covers the shape of
> positioning against another reviewer's finding, and
> [`aspects/code-review.md`](aspects/code-review.md#never-create-an-accidental-reference)
> the rule against creating an accidental reference. Use them.

**If anything material changed, say so before posting rather than silently adapting.**
"`@reviewer-a` raised finding 3 while we were running -- I'll reply on their thread
instead of opening a new one" is a one-line confirmation, and it is a change to what
the human approved at Gate 2.

#### Final anchor preflight before assemble

**Revalidate the final post-audit inline array against the pin you will pass to `assemble`
immediately before `assemble`.** After audit — and, in auto mode, [moving-head](auto-mode.md#moving-head)
reconciliation — the inline array is fixed. Re-diff at the pin you are about to post against
and run the same check over the final array:

```bash
# pin it: `gh pr diff` always returns the live head, not the commit you name
. "$REVIEW_DIR/state.env"   # first: shell state does not survive between commands
: "${BASE:?not set -- source $REVIEW_DIR/state.env}" "${REVIEWED:?not set -- source $REVIEW_DIR/state.env}"
gh api repos/{owner}/{repo}/compare/$BASE...${POST_COMMIT:-$REVIEWED} \
  -H "Accept: application/vnd.github.v3.diff" > $REVIEW_DIR/pr.diff
python3 "$PAYLOAD_TOOL" check-anchors \
  --diff $REVIEW_DIR/pr.diff \
  --comments $REVIEW_DIR/comments.json
```

If an entry no longer holds, re-anchor to a relevant changed line -- **re-quoting
`anchor_line` to that line's content**, per
[the step-5 rule](#verify-every-inline-anchor-before-the-walk) -- or move the finding to the
non-inline fold. Step 5's walk-time check is not enough here: audit survivors, moving-head
copies, and identifier assignment can all shift anchors after that gate. This runs in both
modes — auto mode has no human walk, but it still has a final array and one bad anchor still
422s the whole submit.

#### The review posting is half of step 7. Then execute the thread actions

**In [auto mode](../SKILL.md#explicit-auto-mode-activation), the review and its identifier `PUT`
are most of step 7; what remains is replies only.** After the `COMMENT` review posts and
the identifier `PUT` lands, post one REST reply per matching existing **human or AI-reviewer** thread
([`auto-mode.md`](auto-mode.md#post-and-report),
[`posting-to-github.md`](posting-to-github.md#in-auto-mode)), then **stop**. No resolve, no
unresolve, no `$CLAIM_ID` edit, no label — nothing from the guided sequence below runs.

**In guided mode, posting the review resolves nothing.** Every resolve, unresolve, and
thread reply is a separate API call that happens only because you make it -- the review
payload has no field for any of them. Nothing downstream fails when they are skipped, which
is exactly why they get skipped: the pass looks finished, because its visible artifact
posted.

**On a re-review this is the more valuable half.** The author already fixed the code; what
they are waiting on is the acknowledgment. A round that posts *"TD-001 addressed"* in the
body and leaves TD-001's thread open has published a contradiction -- the body says
settled, the open thread says outstanding -- handed the bookkeeping back to the author,
and guaranteed that the next round pays to re-triage a thread that was settled in this one.

Work the triage the brief already carries
([`setup.md`](setup.md#thread-triage-on-a-re-review)) as approved at Gate 2, in this order:

1. **The review posts first.** It carries the verdict the replies refer to.
2. **Then every reply**, on the thread it belongs to -- never as a new comment.
3. **Then the state changes**, resolve and unresolve. Always after the reply, so no
   notification arrives without the explanation attached
   ([mechanics](posting-to-github.md#threads-replying-resolving-unresolving)).
4. **Then release the QA-in-progress label**, unprompted, when the pass added it or the
   invoker applied it -- [rules](setup.md#the-qa-in-progress-label). It is not a gate and
   not a question; skip it only for the reasons listed there, and say which in the closing
   message. It also runs when the invoker chose not to post, because the claim it made is
   over either way.
5. **Then edit `$CLAIM_ID` into a pointer** at what just posted
   ([mechanics](posting-to-github.md#the-in-progress-comment)). Last write of the pass and
   the easiest to lose: nothing downstream fails when a stale *"reviewing now"* is left
   on the page, it simply tells every later reader that a review is still coming.

**A conversation note is a reply and nothing else** -- no resolve, no icon, no marker. The
thread stays open on purpose: it is what the next round finds when it asks
[what came of the conversation](setup.md#collecting-a-conversation-that-was-suggested), and
resolving it now would close the record of a conclusion nobody has posted yet.

**Then verify, and treat it as a check that can fail:**

- **Re-run the thread query and read `isResolved` back.** The approved set and the flipped
  set must match exactly -- in both directions. A thread you resolved that is not on the
  slate is as wrong as one on the slate you left open.
- **A resolve that errors is not a partial success.** `Could not resolve to a node` means
  you used a comment ID; re-run the query for `reviewThreads.nodes[].id`.
- **Report what actually ran**, per the closing message. A resolve that failed silently
  reads to the invoker as a thread they never triaged.

**Only the outcomes the invoker approved.** This step executes the slate; it does not
re-derive it. A thread whose triage you now think was wrong goes back to the invoker
rather than getting a different outcome quietly.

## Output shape

**Full rules in [`posting.md`](posting.md). Read it at the end of step 5, before you open
Gate 2** -- the walk shows each comment exactly as it would post, so the label format, the
identifier rule and the `_Blocks:_` rule are needed *before* the walk. Reading it at step 7
is too late.

The irreducible summary, so that a skipped read is at least shaped like the real thing:

- **One review, carrying every aspect that finished.** Sign-offs stay separate: the
  `APPROVE` event is code review's, `QA +1` is QA's, `security +1` is security's. One
  occurrence of each string.
- **Body order, and it is exhaustive:** the unfolded Sign-offs table · a verdict line per
  aspect (no marker strings) · QA's evidence table · count line · thread actions ·
  non-inline findings fold · coverage fold · dismissed block ·
  footer. **No free-floating prose** -- if it does not map to one of those, cut it, post
  it as a finding, or fold it.
- **About fourteen visible lines**, folds counted as one line each; the Sign-offs table
  counts as one.
- **Comments lead with the icon**, then the identifier and label:
  `🔴 **TD-001 · Finding(CR,QA):**`, then **Suggestion** and **Impact**. In guided mode every
  🔴 carries a `_Blocks:_` line; auto mode omits it everywhere. Identifiers are initials-IDs
  (`TD-001`) in guided mode and `AUTO-001` in auto mode, never `F1` / `F2`.
- **Every reference to a finding by identifier is a link**, `[TD-001](url)` -- never
  backticked, which is the form that silently drops it. Ones you are posting get linked by
  a `PUT` after the POST; ones that already exist link in the first call.
- **A cell that owes something is bold**, and a table past eight rows folds its settled
  rows.


### The cheap artifact

A re-review that ran no aspects produces one line, not a review. **Rules in
[`re-review.md`](re-review.md).**

## Closing message

After posting -- or after deciding not to -- report, in a few lines:

- **What posted and what did not**, per aspect, and which sign-offs were granted or
  withheld -- **the Sign-offs table and the review event as posted**, because the closing
  gate previewed them and this is where the invoker sees what actually went out
- **Which threads were resolved, unresolved, and replied to**, by identifier, on a
  re-review -- and **say so explicitly when none were**, because that is either a
  first-round pass or a step that got skipped, and the invoker cannot tell which from
  silence
- **What the inputs did not carry**, and where it was said -- **explicitly saying so when
  they carried everything.** [Thin inputs](setup.md#1d-thin-inputs-are-derived-around-and-then-said-out-loud)
  are settled at step 1 and reported at step 7, with nothing in between that fails when
  they are dropped, so silence here is indistinguishable from a skipped check
- **Any aspect that failed or was skipped**, matching the footer
- **Invoker inquiries** — when any ran: each `IQ-n`, route, scope (`selected-aspect` or
  `scoped`), terminal outcome (`clear`, `finding`, or `not-settled`), and per-inquiry
  wall-clock and token cost when a scoped worker ran. **Say explicitly when no invoker
  inquiries were added**, so an omitted line cannot look like a skipped checkpoint
- **The QA-in-progress label** -- removed, or the one reason it was not (none added,
  self-review, someone else's, QA still to post, removal failed). **Say so even when there
  was no label**, because an omitted line and a skipped removal look identical
- **What the in-flight comment now says** -- one clause, naming the state it was left in.
  It is the pass's only timeline comment and it is edited rather than posted, so a failed
  edit is invisible on the page: it still reads as the claim it started as
- **Any resume that failed**, and what replaced it -- a fresh execute dispatch or a draft
  worker -- matching the footer
- **Cost, broken down per aspect** -- tokens each aspect spent, tokens spent in the
  main session on reconciliation and the walk, and the wall-clock of the whole pass.
  Plus the pre-prune finding count from [the prune bar](#prune-harder-than-the-aspects-did)

```
Cost: code review ~180k, QA ~410k, security ~150k, orchestration ~90k. 81 min wall-clock.
34 findings across three aspects, 12 shown, 3 posted.

(When audit ran: `audit on` on the tooling / cost line.)
```

**Per aspect, not just a total.** A total says the pass was expensive; the breakdown
says *which aspect* was expensive, which is the only version that tells you what to
change.

**The three-aspect number has never been measured, and it decides whether the full slate is
viable at all** -- so it prints on every pass, well or badly. An intention to measure it does
not survive a first run that is already long.

### The bar an aspect has to clear

An aspect whose findings the author does not act on is too noisy, and the fix is upstream
in its document rather than in the walk. It is measurable only on a later round, when you
can see what the author actually did -- **rules in
[`re-review.md`](re-review.md#the-bar-an-aspect-has-to-clear).**

**Then remove the pass trees** whenever any QA worker ran, the aspect or a scoped inquiry -- `git -C "$REPO" worktree remove --force` on
`$PASS_TREES/reviewed` and `$PASS_TREES/base`, then `prune` and check neither is still listed
([why they are yours](../SKILL.md#2-dispatch-the-plan-phase); the commands are in
[the checklist](setup.md#ending-the-pass-one-checklist-for-the-close-and-every-abort), which
every abort runs too). Nothing needs them once the post and the thread actions are done, and
nothing else removes them.

**Then remove the pass directory** -- `rm -rf "$REVIEW_DIR"`, the one
[setup made](setup.md#1a-what-is-under-review), **through the checklist's guard** so an empty
`$REVIEW_DIR` removes nothing, and only after the trees are gone (they live inside
it). It holds the PR fetch, the diff and every draft body, and no other session shares it, so
removing it cannot touch another review. Never remove anything you did not `mktemp` yourself.

Then suggest a session name once, if the conversation has one worth having.

## Guardrails

**Nothing posts without an explicit human yes** in guided mode -- including an updated
round, and including the one-line re-approval.

**One narrow exception within guided mode, and it is the only one:**
[the in-progress comment](../SKILL.md#post-the-in-progress-comment) at dispatch. It is authorized
by the yes at the setup gate, it states only the aspect set the human just approved,
and it carries no findings. It is also the one post that must never be submitted as a
*review*, because that would dismiss a pending review request. Everything with a
finding, a verdict, or a sign-off in it needs its own go-ahead.

**Auto mode does not widen that, it relocates the yes.**
[Explicit auto-mode activation](../SKILL.md#explicit-auto-mode-activation) is publication consent for
one informational `COMMENT` review with every sign-off withheld, and for replies on
matching existing review threads (human or AI reviewer) -- no in-progress comment, no label,
no resolve, no unresolve, no re-run, no ticket. New findings use `AUTO-` identifiers,
not the invoker's initials. It is never sign-off consent, and no amount of certainty
substitutes for the token. [`auto-mode.md`](auto-mode.md) has the whole boundary.

**You are the only layer with write access.** Aspect subagents return findings. Keep
the redundant read-only line in every aspect document anyway, phrased as a capability
rather than a prohibition: a subagent that believes posting is part of its job will
improvise at exactly the wrong moment, and defense in depth on the only irreversible
action is one cheap line.

**An aspect that was selected and did not complete gets named in the output.**
Subagents die, time out, and return unusable results. If QA fails, the pass still
posts code review -- and says QA did not run, both to the human and in the `Aspects:`
footer line. Silently dropping an announced aspect is the same trust failure as a
coverage fold that implies completeness, and worse, because the human asked for that
aspect by name.

**Never claim an aspect ran when it did not**, and never let an aspect that does not
exist yet appear to have run.

**Watch for an aspect that posted something.** The adapters stop the subagents before
their skill's posting steps, and that stopping instruction is the load-bearing line in
the current build. An aspect that posted, commented, resolved a thread, or approved
anything is a **bug in the adapter** -- report it as one rather than correcting it in
conversation.

### One session, one role, in both directions

The inbound half is [checked up front](../SKILL.md#before-anything-one-session-one-role): if this
session wrote the code, it does not review it. The outbound half is the same rule
running the other way, and it is the one that gets breached, because breaching it looks
like helpfulness.

**Once this session has reviewed a diff, it does not edit the code it reviewed -- and
it does not offer to.** The three reasons -- a reviewer who writes the fix leaves no
reviewer, the judgment stops being independent, and the author loses the second pair of
eyes they were promised -- apply across every aspect. What that section does not say, because it is written
for the moment the user *asks*, is this:

> [!IMPORTANT]
> **Do not offer. The offer is the breach, not the acceptance.**
>
> An offer inverts the burden: a free, competent-sounding *"want me to fix these?"* is
> hard to decline, arrives exactly when the findings are freshest, and means the rule
> only holds if the human happens to remember it. Catching yourself after offering is
> better than not catching it, but the offer should not have been made.
>
> Say what the deliverable is instead, and stop: **the walked slate is the fix list.**
> Writing it down is not editing code, so hand over the list, or hand it to a fresh
> session -- *"start a fresh session on the branch and give it these three asks"*.

**The pressure is worst in self-review**, which is where this will keep coming up. That
mode [defaults to not posting](posting.md#on-your-own-change-default-to-not-posting) on the
grounds that the point is to fix things rather than document them -- so the walk ends
with a list of your own findings, on your own branch, with nothing posted and no
reviewer to wait for. Every incentive points at just applying them. Do not. The session
that judged the code cannot also be the one that fixes it and still be a judgment.

Three clarifications, since "do not change anything" is too broad to be true:

| Allowed | Not allowed |
|---|---|
| Writing the fix list, notes, or a ticket | Editing the code under review, however small -- including "just the 🔵s" |
| Editing the review, replying on threads, resolving, unresolving | Committing or pushing anything to the branch |
| An aspect's scratch tests, in the pass's trees | Porting a worktree edit onto the branch. **A fix drafted in a worktree is still a fix** |

**It stays the user's call.** If they tell you to proceed, proceed -- and say once, in
the follow-up rather than on the PR, that the fixes came from the session that reviewed
them.
