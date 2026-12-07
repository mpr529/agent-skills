# Re-reviewing

Read at [setup](../SKILL.md#1-set-up-once-for-every-aspect) when you have reviewed this PR
before. On a first pass none of it applies.

## First, find the commit you last reviewed at

**Everything downstream needs it** -- the change classification, the reporting ratchet, the
evidence ratchet, the matrix diff, and the cheap artifact all measure from this sha. It is
recorded on the PR because reviews are posted with an explicit `commit_id`, so this is exact
rather than a guess:

```bash
ME=$(gh api user --jq .login)

# the commit your last guided-review was made against (--jq runs per page; slurp first)
gh api repos/{owner}/{repo}/pulls/<n>/reviews --paginate \
  | jq -s --arg me "$ME" 'add | [.[] | select(.user.login==$me and .state != "PENDING"
      and ((.body // "") | test("\"skill\": ?\"guided-review\"|\\| *Aspect *\\| *Status *\\|")))]
    | last | {id, submitted_at, commit_id}'

# the current head is already `$REVIEWED`, from setup's single fetch
echo "$REVIEWED"
```

**The three conditions in that `select` are the point.** "Any review by me" also matches a
reply typed in the GitHub UI, a hand-written approval, and a `PENDING` draft that was never
submitted -- each has a `commit_id`, none is the pass you are measuring from, and the delta, the
ratchets and the prior-table recovery would all start from the wrong commit. **A guided-review
leaves one of two marks**: the `guided-review` watermark, or the leading Sign-offs table. A
review with neither is not a prior pass. All-`null` output means there was none; the only case
it misses is a body from before both marks existed, and an invoker who says they did run one
earlier gets it by naming the review.

**The `jq -s` slurp is required, not stylistic** -- `--jq` runs per page, so a paginated
result silently gives you the last review *on the last page* rather than the last review
overall.

**If the two differ, ask whether the difference is real, against the base the PR is on
now.** Fetch both ends -- the old sha is named explicitly because after a force-push no branch
points at it -- and let `range-diff` pair the commits:

```bash
git fetch origin "pull/<n>/head" "$BASE"
git fetch origin <last_reviewed_sha> \
  || echo "old sha unavailable (garbage-collected after a force-push): use the compare fallback below"
git range-diff "$BASE..<last_reviewed_sha>" "$BASE..$REVIEWED"

# the files the delta could have touched: every file in a commit marked !, < or >.
# Match the header lines only (`1:` or `-:` first): a `!` pair prints its interdiff body
# underneath, and a body line with a hex-only word in it would otherwise reach `git show`.
git range-diff "$BASE..<last_reviewed_sha>" "$BASE..$REVIEWED" \
  | awk '$1 ~ /^([0-9]+|-):$/ && $3 != "=" {print $2; print $5}' | grep -E '^[0-9a-f]+$' \
  | while read -r c; do git show --name-only --format= "$c"; done | sort -u

# `range-diff` skips merge commits, so a merge that resolved a conflict its own way leaves
# every pair `=`. Compare the two net PR patches as well; patch-ids ignore line numbers and
# index lines, so a clean rebase or clean merge still reads the same.
old=$(git diff "$BASE...<last_reviewed_sha>" | git patch-id --stable | cut -d' ' -f1)
new=$(git diff "$BASE...$REVIEWED"           | git patch-id --stable | cut -d' ' -f1)
[ "$old" = "$new" ] && echo "net patch unchanged" || echo "NET PATCH CHANGED"
```

**Every pair `=` is not enough on its own.** A `bender-wk` merge with a conflict it resolved,
or an author's merge with its own edits, is a merge commit, which `range-diff` does not pair --
so it prints `=` for the PR's own commits while the code under them changed. Reproduced in a
scratch repo: an evil merge printed every pair `=` and a different net patch-id; a clean rebase
and a clean merge printed `=` and the same patch-id. **When the pairs are all `=` and the net
patch changed, the delta is real**: treat every file in `git diff --name-only "$BASE...$REVIEWED"`
as touched, and do not post the cheap artifact over it.

**Do not use a three-dot compare for this, and do not read an empty one as "unchanged".**
`old...new` diffs from the *merge-base*, so after a rebase onto a moved base it reports the
whole PR **plus every upstream commit** -- never zero, even for a rebase that changed nothing --
and a force-push that *drops* a commit reports **zero files** although the content changed. Both
reproduced in a scratch repo, where `range-diff` against `$BASE` got each right (`=`/`=`, and
`=`/`<`). **Only the pairing says unchanged: every pair `=` and the net patch unchanged.** Anchoring both ranges at the
current `$BASE` is what keeps upstream commits out, and `$REVIEWED` is the PR head -- `HEAD`
is wherever the invoker's checkout happens to be.

**If the fetch fails** (the old commit was garbage-collected, or there is no clone), the
server-side compare is the fallback, and it is exact in one case only:

```bash
gh api repos/{owner}/{repo}/compare/<last_reviewed_sha>...$REVIEWED \
  --jq '{status, commits: (.commits|length), files: [.files[].filename]}'
```

`status` of `ahead` means the new head is the old one plus commits, so the list is the delta.
Anything else -- `diverged`, `behind` -- means history was rewritten, the list is not a delta in
either direction, and with no pairing available the delta is **the whole PR**, not empty.

**If no prior review of yours exists, this is not a re-review.** Say so and run a first pass.

## Lead with the blocking condition, if there was one

**If your last review withheld a sign-off pending something, that condition is the headline of
this pass** -- it is why you were re-invoked. Establish it first, before the change
classification and before thread triage, because it decides whether this round is a sign-off
or another withhold.

**A hold is such a condition.** A prior **WITHHELD** row that names findings or carries a
*Reviewer's note* ([6f](gates.md#6f-withhold-reasons-then-post)) says what would earn the
sign-off. So this round checks each named finding whatever its tier and wherever it sits --
[the ratchet](#the-ratchet) does not drop it -- and says whether it was addressed. It shows
the note to the invoker to settle: *"last round you withheld because … -- still true?"* A held
finding the author *declined* is not resolved by thread triage: it stays open and goes to the
invoker, as a declined 🔴 does ([`setup.md`](setup.md#thread-triage-on-a-re-review)).

Then show the outcome in two places. A re-grant reads **GRANTED** — QA +1 in the leading Sign-offs table, marker outside the bold span; the verdict line states the evidence only — *"the concurrency test is
committed and asserts the behavior"*, or *"the test landed but passes with the fix reverted,
so it does not cover the claim."*

## If your last review signed off and should not have

You will sometimes re-review a PR your own last pass signed off, under a standard this one
would not allow -- a core-claim gap graded 🟡, or a row counted as coverage when it was only
evidence. **Retracting is the most consequential thing a pass can do**, because it reverses
something published under the invoker's name that colleagues may have relied on.

- **Find out whether it was acted on, before anything else.**

  ```bash
  jq '{state, mergedAt}' $REVIEW_DIR/pr.json      # from setup's single fetch
  ```

  **Already merged** → the sign-off is spent and cannot be withheld. The finding still stands,
  but it is now a follow-up ticket rather than a gate -- **say exactly that**, rather than
  writing a retraction that implies otherwise. **Still open** → retract.
- **Say it in the new verdict's first line, unfolded, before anything else** — with the
  Sign-offs table showing **WITHHELD**. The verdict names the retraction without the literal
  marker: *"Retracting my prior QA sign-off from [last review](url): the concurrency case is
  this PR's core claim and nothing committed covers it."* Two reviews with different verdicts
  and nothing connecting them leaves the author guessing which is current, and the more recent
  one is not obviously the answer.
- **Never post a bare second verdict.** Silently signing off differently reads as
  inconsistency rather than as a correction, and that is the failure this rule exists to
  prevent.
- **It needs its own explicit yes at Gate 2.** More public than an unresolve, so
  [the fast path](gates.md#6c-the-fast-path-is-the-invokers-to-invoke) never covers it. Ask once, in one line, with the
  reason -- the invoker may know the sign-off has already been counted somewhere you cannot
  see.
- **Edit the old review body to point forward.** This is a new body-bearing write, so fetch
  the old body, append one line naming the new review through `watermark --append`, and PUT
  the stamped result. `--append` removes a prior trailing watermark before adding the line;
  it also stamps reviews that predate the watermark feature:

  ```bash
  gh api repos/{owner}/{repo}/pulls/<n>/reviews/$OLD_REVIEW_ID --jq .body \
    > $REVIEW_DIR/review-body.old.md
  printf '%s\n' "Superseded by [this review]($NEW_REVIEW_URL)." \
    > $REVIEW_DIR/review-body.supersession.md
  python3 "$PAYLOAD_TOOL" watermark \
    --body $REVIEW_DIR/review-body.old.md \
    --append $REVIEW_DIR/review-body.supersession.md \
    --output $REVIEW_DIR/review-body.superseded.watermarked.md \
    "${WATERMARK_ARGS[@]}"
  gh api repos/{owner}/{repo}/pulls/<n>/reviews/$OLD_REVIEW_ID -X PUT \
    -f body="$(cat $REVIEW_DIR/review-body.superseded.watermarked.md)"
  ```

  Nobody should find the stale sign-off and take it as current.
- **Do not delete the old review, and do not soften it.** Having said it is part of the record;
  what needs fixing is what a reader concludes today.

**The reason belongs in the verdict, not in an inline comment** -- it is a statement about the
review rather than about the code.

**This applies to all three sign-offs.** The security marker is the sharpest case: it cannot
be un-posted, Raven has already counted it, and a retraction has to say so plainly rather than
implying the merge is re-blocked when the tooling still reads it as granted.

## Four things move independently

**Check all four before concluding nothing happened.** A re-review scoped on commits alone
misses two of them, and the cheap artifact then posts a "nothing changed" claim over a live
problem:

| Axis | How | If it moved |
|---|---|---|
| **Code** | `commit_id` vs `headRefOid`, then the `range-diff` above | Scope to the delta, not the whole PR again. Every pair `=` **and an unchanged net patch** means a rebase or force-push with no content change -- treat it as unchanged. Every pair `=` with a changed net patch is a merge that edited something. **An empty three-dot compare is not that signal**: it is also what a force-push that drops commits looks like |
| **Conversation** | comments and replies newer than your `submitted_at` | Triage the threads. **A question addressed to you is the most actionable thing on the page**, and leading with it is the whole value of the invocation |
| **CI** | current failures vs. what you saw | **New failures are new information even with no new commits** -- a rerun exposing a flake, or a dependency breaking underneath |
| **Intent** | PR title, description, or base branch edited | Re-check the change against the stated intent; the author may have fixed a description you flagged. **A changed base is also the case the evidence ratchet handles worst** -- carried rows were verified against a different base, so carry nothing |

> [!IMPORTANT]
> **"Nothing moved" and "the push moved nothing" are different, and they get opposite
> answers.** Both look identical in the Code axis -- an empty delta -- and
> conflating them is how this section and
> [the cheap artifact](#the-cheap-artifact) come to contradict each other.
>
> | What you find | Do |
> |---|---|
> | **No new commits at all**, and no other axis moved | **Exit without posting.** Nothing was dismissed, so nothing is owed. A duplicate review is a notification, near-identical comments, and no new information. **Remove the pass directory first** -- `rm -rf "$REVIEW_DIR"`, as [setup](setup.md#1a-what-is-under-review) says |
> | **New commits exist but changed nothing** -- a rebase, a force-push with an identical diff, a commit-message edit | **Re-run nothing, but post [the cheap artifact](#the-cheap-artifact).** The push mechanically dismissed every sign-off even though it changed nothing, so a re-approval *is* owed -- and its body is the only durable record of the range you reviewed, which the next round's `range-diff` starts from |
>
> **Exiting is the default only in the first row**, and there it is a default rather than a
> question you answer for them: continue only on an explicit instruction, and read silence as
> stay stopped.

> [!WARNING]
> **Check for the `Security Review Required` label before taking either row.** The security
> marker dies on *every* push, including the two this section calls free -- Raven compares it
> against each commit's committer date, so a rebase rewrites all of them
> ([why](#classify-the-change-before-dispatching-anything)). So on a labelled PR:
>
> - **Row two is not free.** `gha-security` is red again and `Merge Requirements Unmet` is
>   back, so a cheap artifact claiming every sign-off still holds leaves the author blocked
>   while the pass reports success. **Do row two as written -- the push dismissed the code and
>   QA sign-offs too, so their re-approval is owed -- and also take**
>   [the labelled-PR branch](#classify-the-change-before-dispatching-anything) **for the
>   marker**, the one sign-off a tool reads and the one the artifact cannot re-grant.
> - **Row one still exits**, because with no new commits the marker was never invalidated.
>
> This check comes before the exit, not after it. Reaching the exit first is how the warning
> becomes unreachable on the most common push a long-lived PR gets.

**If only the conversation moved, skip the diff and handle the threads.** Lead with anything
the author asked and is waiting on. *Handle* means the mutations run --
[triage](setup.md#thread-triage-on-a-re-review) is the classification,
[step 7](workflow.md#the-review-posting-is-half-of-step-7-then-execute-the-thread-actions) is the
resolve. On this axis they are the entire deliverable.

## Classify the change before dispatching anything

Ask what *kind* of change the push was, before asking what is in it. Gerrit has run
sticky approvals off exactly this question for years, and the cheapest re-review is
the one where no aspect runs at all:

```bash
# what changed since the commit you last reviewed at, rebase-tolerant
# (both ends fetched, as above; both ranges anchored at the current $BASE)
git range-diff "$BASE..<reviewed-at-sha>" "$BASE..$REVIEWED"
```

`<reviewed-at-sha>` is the `commit_id` recovered above. The two-dot ranges are deliberate: the
three-dot form is a symmetric difference, so it pulls in every commit that landed on the base
since, and `HEAD` is the invoker's checkout rather than the PR. If `range-diff` fails because
the old commit cannot be fetched, take [the fallback above](#first-find-the-commit-you-last-reviewed-at)
-- and without a pairing, the delta is the whole PR rather than nothing.

`range-diff` pairs the commits and marks them `=` identical, `!` changed, `<` gone,
`>` new -- so it answers the question directly, and unlike a plain diff it is not
confused by a rebase.

| Change kind | What to do |
|---|---|
| **A clean master merge by `bender-wk`**, on a PR **without** the `Security Review Required` label | **Nothing at all -- there is no re-review to do.** The internal tooling leaves sign-offs valid across its own clean merges, so nothing was dismissed. **Still remove the pass directory** (`rm -rf "$REVIEW_DIR"`). **With the label, do not exit** -- see the labelled-PR branch below |
| **No code change** -- rebase only, or a commit-message edit, and every pairing is `=` | **Re-run nothing.** Every sign-off still holds; the push dismissed them mechanically, not substantively. Go straight to [the cheap artifact](#the-cheap-artifact) |
| **Delta touches only code you did not review** -- another reviewer's findings | Re-run nothing, unless the delta could have broken something you did review. [Cheap artifact](#the-cheap-artifact) |
| **Delta touches code you reviewed** | Re-run the aspects the push dismissed, scoped to the delta by [the ratchet](#the-ratchet) |

> [!WARNING]
> **A labelled PR has no no-op push, and the first two rows do not apply to the security
> marker.** Raven compares the marker's timestamp against each commit's *committer date*, so
> a rebase rewrites every one of them and a `bender-wk` merge adds a fresh one -- either
> invalidates the marker on any file it touches, even when `range-diff` pairs everything as
> `=`. So on the two pushes this table calls free, `gha-security` goes red again and
> `Merge Requirements Unmet` comes back.
>
> **Check for the label before taking either row.** If it is there, the security marker was
> dismissed whatever the change kind, and posting a cheap artifact saying every sign-off
> still holds leaves the author blocked while the pass reports success. The other two
> sign-offs are unaffected -- this is a claim about the security marker only, because it is
> the one read by a tool rather than by a person.
>
> **That branch is written for the clean `bender-wk` merge, where code and QA still hold.**
> After a rebase or an identical-diff force-push they do not: do row two's cheap artifact
> first, then the marker steps below *in addition*.
>
> **So on a labelled PR a `bender-wk` merge is not an exit, even a clean one.** Do not stop
> silently and do not post a blanket re-approval. Say to the invoker, plainly and first: *the
> security marker no longer counts -- the merge postdates it -- while the code and QA
> sign-offs still hold.* Then, by who owns the marker:
>
> - **The invoker granted it, and can on this PR** (not the author): the way back is a
>   security-only round -- dispatch the security aspect scoped to the merge, carrying its
>   `## COVERAGE` rows at their own commits -- which posts a fresh marker through Gate 2's own
>   yes. No other aspect re-runs and no other sign-off is restated.
> - **Anyone else's marker, or the invoker's own PR**: report that it is dead and who can
>   re-grant it, then stop. Nothing posts; the pass directory is still removed.

> [!IMPORTANT]
> **`bender-wk`'s clean master merges are the one push that dismisses nothing -- of the code and QA sign-offs.** The
> premise this whole skill is built on -- every push dismisses every sign-off -- has
> that exception, and it is the most common push on a long-lived PR. So check the
> author of the pushed commits *before* concluding a re-review is owed:
>
> - **If the only new commits are clean master merges by `bender-wk`, there is no
>   work** -- unless the PR carries the `Security Review Required` label, where the marker
>   did lapse and [the labelled-PR branch above](#classify-the-change-before-dispatching-anything)
>   applies. Otherwise say so and stop. Do not post a re-approval, because nothing was
>   dismissed -- an unprompted "re-approval" for a sign-off that never lapsed is noise
>   on the PR and, worse, implies the previous one had expired.
> - **A `bender-wk` merge that was not clean is a normal delta.** Conflict resolution
>   is someone's edit, and it is exactly the kind of edit that breaks a caller. Review
>   it.
> - **Mixed pushes take the stricter reading.** If author commits landed alongside the
>   merge, scope to those and ignore the merge commits.

**Say which one it was when it changes what happens** -- a no-op push or a delta that
misses everything you reviewed is the headline, because it means no aspect runs. When
it is the ordinary case, scope the pass and move on without narrating the
classification.

**Never skip the human's yes on the strength of it.** A "nothing changed" conclusion
that turns out to be wrong is the most expensive mistake available here, because it is
the one nobody re-checks.


## The ratchet

On a re-review, **scope first, severity second**:

| Finding is about... | Treatment |
|---|---|
| Code introduced or changed since the last review | **Full review, every severity.** No ratchet |
| A fix that is incomplete or wrong | Thread triage, as today. No ratchet |
| A regression the delta caused, even in unchanged code | **Full review** -- but it must name the delta line causing it |
| Code that was already there last pass | **🔴 blocking only**, plus any finding a still-withheld sign-off's [hold](#lead-with-the-blocking-condition-if-there-was-one) names. Anything else below 🔴 goes to a follow-up ticket |

The ratchet suppresses exactly one class: **findings the previous pass could have
made and did not.** That class is drift by definition.

**Enforce the third row mechanically -- and only the third.** A finding that says the delta
caused something in unchanged code must carry a `delta-anchor`, and you check two things:
that it is populated, and that the line it names is actually in the delta. *"This area is
riskier now"* is not an anchor. **Failing the check changes the finding's row; it does not
delete the finding**, because the fourth row says a 🔴 on code that was already there is
still wanted, and a mechanical drop would silently discard exactly the blocker the last pass
missed:

| Fails the anchor check, and is... | Treatment |
|---|---|
| **🔴** | Not a regression, so it is the fourth row: **kept**, marked *pre-existing -- not caused by this push*, and shown on the slate with that marker so the invoker can see the last pass missed it. Never anchored to a delta line it does not have |
| **Below 🔴** (or a `## RATCHETED` line) | Counted in the suppressed count below, folded, with its follow-up opt-in |

A 🔴 the aspect returned in `## RATCHETED`, or with no anchor at all, takes the first row
rather than disappearing with the sub-🔴 ones.

Preserve [the code review aspect's carve-out](aspects/code-review.md#1-read-the-change-then-read-around-it):
a fix can break a caller that did not change, and that is a real finding -- it just has to
point at the fix.

**Show the suppressed count during curation**, folded, so the human keeps the
override and the author does not pay for drift by default. Ratcheted nits going to a
follow-up ticket must be **visible and opt-in**; authors do not love silent ticket
creation against their code.


## The additive half: what the delta creates

**The two ratchets both subtract.** They scope what gets reported and what gets re-run, and a
re-review that only subtracts is not a review -- it is a diff of the last one. **Ask what new
surface the push created, from three sources:**

1. **The new commits' own diff**, run through the usual prompts.
2. **Every test the author added in response to one of your asks.** This is new code and it
   can be wrong: it may not actually check the fix, assert the wrong value, be skipped, or
   be flaky. **It is the most likely source of a new 🔴 on a re-review, and the easiest to
   skip because it feels like their homework rather than your subject.** Run
   [the revert-the-fix check](aspects/qa-running-tests.md#proving-one-of-the-prs-own-tests-actually-covers-the-fix)
   on it.
3. **What a fix could have broken outside the delta.** A Defect closed by adding a guard can
   change a path you already cleared and marked `pass`.

> [!IMPORTANT]
> **Source 2 is where the evidence ratchet can do real damage if this section is skipped.** A
> test the author added to close a Gap moves that row from a bold `local scratch test` to a
> plain `CI <TestName>` -- and a `CI` row is the one the ratchet then re-verifies **free
> forever**. So a test that still passes without the fix does not merely fail to protect
> anything: it converts an open Gap into permanent, self-renewing false coverage.
>
> **So a closed Gap is not settled until its test is read.** Do not resolve a Gap thread on
> the strength of a commit that mentions it. Read the assertion, and run the revert-the-fix
> check where the Gap was 🔴 or where the row is now claimed as `CI`. A test that does not
> assert the behavior means **leave the thread open and escalate the priority** rather than
> resolving it.

Source 2 also outranks the carry/re-run split in cost terms: carrying a settled row saves
minutes, while a test that still passes without the fix, once admitted as coverage, costs
every future round.

## The evidence ratchet

The ratchet above scopes what gets **reported**. This scopes what gets **run**, and on a
re-review with QA in the aspect set it is by far the larger number: re-reporting a
suppressed finding costs a line, while re-running a settled row costs minutes, an
environment, and sometimes the invoker's hands.

**Three cases, and only the third is expensive:**

| The row | Treatment |
|---|---|
| **CI-backed, and CI ran on the new head** | **Re-verified for free.** Read the new run and stamp `at:` to the current head -- fresh evidence that cost nothing, which is the strongest argument for getting cases into CI. **But a row that became CI-backed *this round* is not free: read its test first**, per [the additive half](#the-additive-half-what-the-delta-creates), or a test that still passes without the fix buys permanent coverage |
| **Not CI-backed** -- `local`, `local scratch test`, `wk-local`, `manual`, `UI` -- **and the delta does not touch the code the row exercises** | **Carried forward, keeping the commit it was verified at.** Not re-run |
| **Anything else** | **Re-run.** The delta touches code the row exercises · the row previously read `fail`, `flaky (n/m)`, or `not run` · or the invoker asked |

**Carry nothing at all if the base changed.** Every carried row was verified against a
different base, so its result is about a tree that no longer exists -- and the Intent axis is
where you find that out. Re-verify the CI rows and re-run the rest.

**The third row is the default, not the leftover.** When you cannot establish that the delta
misses a row's code, re-run it. "Probably unaffected" is the reasoning that turns this
optimization into a false coverage claim.

The aspect proposes the split, because it holds the matrix and knows which code each row
exercises -- and it hands that knowledge over as `exercises:` on every row, so **checking the
proposal is a set intersection rather than a second reading of the code:**

```bash
# the delta's files, from the range-diff pipeline above (the compare fallback only
# gives this list when its status is `ahead`)
git range-diff "$BASE..<last_reviewed_sha>" "$BASE..$REVIEWED" \
  | awk '$1 ~ /^([0-9]+|-):$/ && $3 != "=" {print $2; print $5}' | grep -E '^[0-9a-f]+$' \
  | while read -r c; do git show --name-only --format= "$c"; done | sort -u
```

A row whose `exercises` paths do not intersect that list may be carried; one that intersects
must re-run. **A carried row with no `exercises` is malformed** -- re-ask once, exactly as for
a carried row missing its commit, and re-run it if the second attempt is still missing.

This also makes the Gate 1 matrix diff's claim checkable without extra work: *"`merge.go` and
its two callers moved"* is the intersection, stated. **You can still challenge the split and
the invoker settles it** -- which is what
[the matrix diff at Gate 1](gates.md#on-a-re-review-gate-1-is-a-matrix-diff) is for.

### A carried row keeps its own commit

**Never re-stamp a carried row to the current head.** The provenance annotation is the whole
mechanism that makes carrying rows honest rather than a lie of omission:

```
| Flag off leaves the old path intact | LK-15361 | wk-local | pass @ 8f31c02 |
```

Three consequences, and the second is the one that bites:

- **The summary line can no longer say "All at `<sha>`".** That form is only true when every
  row was verified against one commit. On a re-review carrying rows it becomes a count:
  *"18 at `d4e5f6`, 3 carried from `8f31c02`"*. A single-sha claim over mixed-provenance
  evidence is the exact false statement this section exists to prevent.
- **Say how many rounds a row has been carried**, once it is more than one. A row carried
  across four pushes is evidence about a commit nobody has looked at in four rounds, and
  that is a judgment the invoker should get to make rather than one the arithmetic hides.
  **Do not invent a staleness limit** -- make the count visible and let them call it.
- **A carried row is still plain, not bold.** It is a settled `pass`, and bolding every
  carried row on a long-lived PR would make most of the table bold and destroy
  [the mechanism](posting.md#the-evidence-table) that makes bolding mean anything. The sha
  in the cell is the disclosure.

**If the aspect returns a carried row without its original commit, that is a malformed
finding** -- re-ask for it once, per [step 4](workflow.md#validate-what-comes-back). Do not
supply the current head to fill the gap.


### Reading a prior table that predates per-row provenance

**Rows posted before this rule existed carry no per-row commit and no `carried:` count.** The
old format required only a summary line -- ``All at `8f2f0be` `` -- so that sha is the *most
recent* commit any row was verified against, not the commit each row was verified against. If
the prior round itself carried rows forward, its own older rows are hiding behind that
summary sha.

**So treat a summary-only sha as an upper bound, and re-run rather than carry:**

| The prior table gives you | Do |
|---|---|
| A per-row commit, or a `carried:` count | Carry per the three cases above. The provenance is real |
| **Only a summary sha** | **Carry nothing that is not CI-backed.** Re-verify the CI rows free as usual, and re-run the rest |

**Say it once, in the Gate 1 matrix diff**, so the extra work is visible and not mistaken for
thoroughness: *"the round-1 table has no per-row provenance, so I am re-running the 6 non-CI
rows rather than dating them from its summary sha."*

**The failure this avoids is specific and checkable.** Dating every row from the summary sha
lets the pass post *"3 carried from `d4e5f6`"* about cases last exercised three commits before
`d4e5f6` — a precise, false, verifiable claim, under a sign-off, with the
`carried > 1` disclosure reporting 1 and staying quiet. Re-running instead costs minutes and
claims nothing untrue.

**Where to find the prior table at all:** it is on the PR, in the last review's evidence fold -- the same
review [recovered above](#first-find-the-commit-you-last-reviewed-at), with the same filter.

```bash
gh api repos/{owner}/{repo}/pulls/<n>/reviews --paginate \
  | jq -s --arg me "$ME" 'add | [.[] | select(.user.login==$me and .state != "PENDING"
      and ((.body // "") | test("\"skill\": ?\"guided-review\"|\\| *Aspect *\\| *Status *\\|")))]
    | last | .body'
```

**And the sha those results are about is that review's `commit_id`**, from
[the recovery step above](#first-find-the-commit-you-last-reviewed-at) -- not the head at the
time you are reading it.


## The cheap artifact

A re-review that ran no aspects produces one line, not a review. Say which of the two
reasons applies, because they are different claims:

> Re-approval -- `d4e5f6` is a rebase of `e185947` with an identical diff. Nothing
> changed, so what I reviewed at `e185947` still stands.

> Re-approval -- delta `e185947..d4e5f6` (3 files) addresses `@reviewer-a`'s findings;
> nothing in it touches what I reviewed at `e185947`. No new findings.

**Name the commit you last reviewed at, in the body.** GitHub records that an approval
was dismissed but not what it covered, so the sign-off comment is the only durable
place that range exists -- and the next round's `range-diff` starts from it.

> [!IMPORTANT]
> **This is not an auto-post path.** It is the natural failure mode of the whole
> design: the body is one line, it is obviously correct, and it is tempting to just
> send it. Cheap is not unattended -- show the line and wait. The pressure will be to
> shave this gate.

Questions are safe here — ask anything and this exact gate returns. In a structured
prompt offer **Ask or discuss — keep this gate open**; answer the question, then show
the same cheap-artifact confirmation again without posting. Free text or an empty
submit does not authorize posting and returns to the same confirmation.

**The one line replaces the review, not the thread actions.** A round can run no aspects
and still owe resolves -- the author answered a question on a thread, or the delta made a
finding moot without touching what you reviewed. Triage the invoker's threads, put the
outcomes on the slate next to the one-liner, and
[execute them](workflow.md#the-review-posting-is-half-of-step-7-then-execute-the-thread-actions)
after it posts. **This is the round where the resolves are most of the value**, since the
one-liner carries almost none.

**Two slate rules travel with those rows, stated here because this round never reaches
[Gate 2](gates.md#6-gate-2-walk-the-merged-slate) and so never reads `gates.md`:**

- **Every thread the invoker raised gets a row, never a subset** -- "no action" is itself an
  outcome they are approving. Same shape as the thread-action rows at
  [6a](gates.md#6a-show-the-slate): identifier, location, `RESOLVE` / `REPLY` /
  `UNRESOLVE` / `CHAT`, and a one-line reason.
- **An unresolve gets its own yes**, flagged explicitly rather than sitting as one row among
  many under the one-liner's confirmation. Reopening someone's thread is never implied by
  approving the line.


## The bar an aspect has to clear

Google's static-analysis platform admits a check into code review only if fewer than
**10% of its findings are "effective false positives"** -- where a finding counts as
one if *the developer took no positive action after seeing it*, whether or not the
finding was technically correct. That definition is the useful part: it makes noise
measurable without arguing about correctness.

Apply it to aspects. On a later round, when you can see what the author actually did:

- **A finding the author acted on** -- fixed, or answered substantively -- counts.
- **A finding they ignored, or closed without comment**, does not, even if you still
  think it was right.
- **An aspect below the bar is too noisy, and the fix is upstream** in its document or
  its prune bar, not in the walk. Say so rather than quietly pruning harder every
  round to hide it.

Two things this is not. It is not a reason to post fewer 🔴s -- a blocker the author
argues with is a finding that worked. And it is not a score to report to the author;
it is for tuning the aspects.
