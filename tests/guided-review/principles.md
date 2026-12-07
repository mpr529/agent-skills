# `guided-review` principles

> [!NOTE]
> **Walked entry by entry with Tom on 2026-08-12 and 2026-08-13.** Drafted by reading the
> skill and its history back, then corrected by the person whose judgment it records — three
> entries were wrong as drafted (P7, P11 and P6's rationale), two were widened, and five
> entries came out of the failure modes in the appendix. **No entry is inferred any more**;
> every `Source:` line now reads near-verbatim or confirmed.

**IDs are permanent identities, not rankings.** `P14` is not less important than `P2`; it was
written later. Reading order lives in the section headings, exactly as `invariants.md` uses
its `A`–`G` sections — so a reference to `P11` in a commit message from last week still points
at the entry it meant. **New principles append as `P20`+ into whichever section fits**, and
nothing renumbers.

**What this is.** What the skill is *for*, and why it is shaped the way it is. It exists so a
future change can be checked against something other than taste: read the principle, ask
whether the change contradicts it, and if it does, either drop the change or change the
principle on purpose.

**What it is not.** Not what the skill does — that is `SKILL.md`. Not what must not change —
that is [`invariants.md`](invariants.md). Not how to
edit safely — that is [`editing.md`](editing.md). Those three are
downstream of this one: an invariant is a principle that acquired a test, and an editing rule
is a lesson about protecting them.

**The rule for entries.** Every principle states **what would contradict it**. A goal you
cannot violate is decoration — "reviews should be thorough" survives any change, so it
constrains nothing. If you add an entry and cannot write its contradiction line, it is
probably not a principle.

**Where rationale lives.** Reasoning that changes what the *executing* agent does stays in
`SKILL.md`, where that agent reads it. Reasoning that only changes what an *editor* decides
belongs here. That split is invariant A3 applied to this file.

---

## Why this exists

### P1. Review has to scale the way writing code now does, so the burden it puts on humans is what to minimise

**AI made code production scale. Review did not, and it is now the bottleneck.** That is why
this skill exists and why it is allowed to be expensive: the scarce resource is human
attention, on both sides, and machine time is spent freely to buy it back.

So the pass optimises for **maximum usefulness to author and reviewer alike, at minimum human
burden** — and burden is measured in things a person pays: the number of review cycles, the
resulting code churn, and how much someone has to read before they can act. Three sign-offs
run one after another means each late finding costs a full round *for every aspect*, because
every one of them is dismissed by the next push. That is one instance of the general rule,
not the rule itself.

**Both invocation modes serve this, from different ends** — see
[P7](#p7-both-invocation-modes-are-first-class-the-author-self-reviewing-and-a-reviewer-reviewing-someone-else).
Self-review spends the author's machine time to protect reviewers'; third-party review spends
the reviewer's to protect the author's rounds. The cost model is the same either way, which is
why P1 names no single beneficiary.

**Contradicted by:** optimising the pass's own token cost at the expense of a human round ·
measuring success by findings produced rather than burden removed · running aspects
sequentially to save tokens · holding a finding for a later round because this one is nearly
assembled · **adding to what a layer must read without saying what it cost.**

> [!NOTE]
> The last clause used to read *"a change that adds reading for anyone without removing at
> least as much."* That fires on every addition, including the P19 feature this document
> asked for — and a clause that fires on everything constrains as little as one that fires on
> nothing. The obligation is to **price the change and let the invoker judge it**, not to hold
> the byte count flat; `check.py` reports the delta to each layer's footprint and deliberately
> does not fail on it (A8).

*Source: `SKILL.md` overview for the round-cost argument; the scaling premise and the
both-sides framing confirmed by Tom, 2026-08-12.*

### P14. Human factors are where review fails, and the author-side ones are in scope

Review rarely fails for want of analysis. It fails because a PR arrives without a self-review,
without a useful ticket or description, without testing steps — and then it wastes reviewers'
time, or does not attract a review at all.

**So the inputs a review needs are the skill's business, not someone else's.** Setup reads the
description first and treats the stated intent as the standard every aspect reviews against;
it hunts the ticket, and the documented testing steps in both places. A PR that cannot be
reviewed cheaply is a problem the pass owns.

**In self-review mode this is the whole job**, because FR1–FR6 are what the author is about to
inflict on a reviewer and the pass is the last chance to catch it: still churning (FR1), too
large (FR2), unrelated changes (FR3), a description that does not match the diff (FR4), never
self-reviewed (FR5), obvious CI reds (FR6). **Finding a bug is not the only value of a
self-review pass — arriving reviewable is.**

**This is the author's whole side of
[P16](#p16-nobody-shifts-their-own-burden-onto-anybody-else), and it is stated here rather than
there** because here is where the pass can act on it. P16 keeps FR7 — answering what was
raised — because that is thread lifecycle rather than hand-off quality, and it is the mirror of
an obligation P16 puts on the reviewer.

**Contradicted by:** treating a missing description, ticket or testing steps as out of scope ·
reviewing the diff without the stated intent to review it against · producing findings that a
better description would have preempted · a self-review pass that reports only code findings
while the change is unreviewable for one of the reasons above · staying silent about a red
check, an unrelated change, or a description that does not match the diff.

*Source: confirmed by Tom, 2026-08-12. Pairs with [P15](#p15-the-form-of-the-review-is-part-of-its-quality),
which covers the reviewer-side failures, and with
[P16](#p16-nobody-shifts-their-own-burden-onto-anybody-else), which is the obligation behind
both.*

> [!NOTE]
> **Decided 2026-08-12, built 2026-08-13.** Kept here because the reasoning is about what
> the skill is *for*; the rule itself is `setup.md` §1d and
> [F7](invariants.md#f-posting).
>
> `setup.md` tolerated weak inputs — a ticket with no acceptance criteria was logged as
> "Common… **Not a review comment**", noted at the setup stop and no further. In self-review
> mode that is sufficient, because the invoker *is* the author and the setup stop reaches
> them. In third-party mode ([P7](#p7-both-invocation-modes-are-first-class-the-author-self-reviewing-and-a-reviewer-reviewing-someone-else))
> the author never heard it, so the input stayed weak for the next reviewer too.
>
> The change was therefore narrower than "make it a finding": **weak author-side inputs
> reach the author once, on the channel the setup stop does not already cover.** Three
> placements were open, and the two that were rejected are worth keeping:
>
> | Placement | Verdict |
> |---|---|
> | **A review comment** | **Rejected.** All three inputs are *common*, so this puts a 🔵 on a large share of PRs — [FA1](#author-side--my-goal-is-to-fix-the-important-things-and-get-my-change-shipped) and [P15](#p15-the-form-of-the-review-is-part-of-its-quality) — and dilutes the scale [P11](#p11-severity-is-how-the-reviewer-communicates-importance-and-the-strength-of-the-ask) depends on. The author also cannot act on it for the change in front of them |
> | **The coverage map** | **Rejected.** It was a Gate-1 artifact about what *will* be covered, and it was offered rather than certain, so conditioning this on an unrelated yes is how a rule ends up not firing. It no longer exists: [F3](invariants.md#f-posting) pins Gate 1 to posting nothing |
> | **The footer's `Context:` line** | **Chosen.** It already carries what the review rested on, it already receives the no-ticket case, it is folded, and it costs no severity tier — [P18](#p18-the-review-record-is-a-living-body-of-knowledge-and-negative-results-are-results) on existence, [P15](#p15-the-form-of-the-review-is-part-of-its-quality) on placement. It had been referenced by `setup.md` and specified nowhere, which is the [F3](invariants.md#f-posting) shape and was fixed at the same time |
>
> **Self-review keeps the setup stop and gains one thing:** the gap is presented as *still
> fixable*, because the author is present and the PR is not yet in front of a reviewer. That
> is P14's own claim that arriving reviewable is the deliverable, and it is the half no
> posted footer can do.

## What a good review looks like

### P25. A withheld sign-off says why, and saying why is cheap

> **If a sign-off is withheld, a reason must be given. Otherwise the author does not know how
> to earn that sign-off in the future, and may be confused about the severity of the
> findings.**

A review that shows only 🔵s and still withholds the approval leaves the author with two bad
readings. Either the reviewer held back over nothing, or the tiers mean something other than
they say. Both cost a round, because the author has to ask, and both erode
[P11](#p11-severity-is-how-the-reviewer-communicates-importance-and-the-strength-of-the-ask):
a scale the author cannot read off is no longer communicating.

**The reason may be findings, the reviewer's own words, or both. It never has to be a change
of severity.** Reviewers rarely promote something informational or minor to blocking, even
when they would like it addressed now, so a design that makes escalation the only way to
explain a withhold gets an unexplained withhold instead. A hold sits beside the scale, not on
it.

**The other half is the reviewer's burden, which [P1](#p1-review-has-to-scale-the-way-writing-code-now-does-so-the-burden-it-puts-on-humans-is-what-to-minimise)
puts on the same footing.** The obligation lands at the end of a long pass. If giving a reason
is laborious, it gets skipped or answered with filler, so the reason has to come from things
already on screen, and nothing the reviewer gave can be lost to a change of mind.

**Contradicted by:** a WITHHELD row with no reason, or with a reason that only says a box went
unticked · making promotion to 🔴 the way to explain a withhold · a hold that silently changes
a finding's tier or comment · asking for reasons before the reviewer knows posting depends on
them · losing reasons the reviewer already gave · a held finding dropped by the next round's
ratchet while the sign-off is still withheld.

*Source: stated by Tom, 2026-12-07, in the design walk that built the withhold-reasons prompt,
including the observation about reviewers' reluctance to escalate. Covers FA15.*

### P15. The form of the review is part of its quality

The reviewer-side failure is the mirror of P14's: several rounds of long, detailed review; a
body too long for the author to read and act on; findings the reviewer never curated or
validated. Each wastes the author's time, or buries the findings that mattered.

**A finding the author cannot find is a finding that was not made.** So the output is curated
— the invoker stands behind every comment that ships — priority-triaged so the ordering does
the author's thinking for them, and terse on the surface with the detail behind folds.

**Terseness is about the surface, not about the content.** Useful detail is never elided; it
is **collapsed by default**, so reading it is opt-in and its existence does not detract from
high-level understanding. That is how this coexists with
[FA6](#author-side--my-goal-is-to-fix-the-important-things-and-get-my-change-shipped) — a
review that cites what it considered *and* stays short is not a contradiction, it is a fold.
The two failures are symmetric: detail dumped into the body costs the author reading time,
and detail cut entirely costs them the ability to check the reviewer's work.

**Contradicted by:** posting everything found · a flat list with no severity ordering ·
detail unfolded into the body · **detail dropped rather than folded** · treating volume as
evidence of thoroughness · passing a finding through without validating it.

*Source: confirmed by Tom, 2026-08-12, including the fold resolution — "useful detail should
not be elided, but it should be collapsed by default so that reading it is opt-in and does not
detract from high-level understanding." This is what the prune bar, the noise bar and the
reporting ratchet are all in service of — they were mechanisms in search of a stated goal.*

### P11. Severity is how the reviewer communicates importance and the strength of the ask

**It is a message to a reader, not a machine-readable gate.** Severity tells the author and
the other reviewers two things at once:

- **How much this matters**, so the most critical items can be dealt with first. Without it
  the reader has to do the triage the reviewer already did and did not share (FA2).
- **What kind of ask it is** — a definite ask, a nice-to-have the reviewer will not insist on,
  or a nitpick anyone is free to ignore. An author who cannot tell which of those they are
  looking at has to negotiate every comment (FA5).

**Choosing it well is the reviewer's responsibility**, part of the curation P15 requires and
of the attribution P5 describes. An uncalibrated scale is not a small sin: it transfers the
whole prioritisation problem back to the reader, which is
[P16](#p16-nobody-shifts-their-own-burden-onto-anybody-else) with extra steps, and it makes
every other comment in the review harder to read.

**Blocking is a consequence of the top of the scale, not the definition of the scale.**
Something that must be addressed blocks a sign-off — that is why a 🔴 raised against something
that need not be addressed is corrected down: it was overstating importance, and the
correction is about the message rather than about the gate. Reading the relationship the other
way round, and treating severity as *only* a sign-off gate, loses the two jobs above.

**What it is still not:** a proxy for how much the comment cost to write, how much work the
fix is, or how confident the aspect is. That is why the draft/sketch split had to stop keying
on severity — 🟡 is where QA's Gaps live and a Gap *is* the deliverable — and it is the
clearest instance of [M6](editing.md#m6-do-not-use-an-existing-axis-as-a-proxy-for-a-new-one).

**Contradicted by:** using severity as a proxy for effort, confidence or draft cost · a
severity that survives a merge lower than it entered · a blocker downgraded because nobody
present can grant the thing it blocks · a review whose comments are all one tier · leaving the
author to work out whether a comment is an ask or an observation.

*Source: confirmed and corrected by Tom, 2026-08-13. My draft had it as "does this block a
sign-off, and nothing else", which mistook the consequence for the definition — his framing is
that severity indicates the level of importance of a comment, to help the author and fellow
reviewers prioritise and to say whether something is a definite ask, a suggestion that will
not be insisted on, or a nitpick free to ignore.*

### P17. The pass has to be something the author can believe will end

Every other principle is a claim about one review. This one is about the series.

**When rounds keep arriving with new findings, the author stops believing the process
terminates** — no matter what they change or how they respond, there is always another round.
What erodes is not their patience but the working relationship and the social capital between
two people who have to keep doing this, and it is spent long before anyone says so.

So the number of cycles is not merely a cost to minimise ([P1](#p1-review-has-to-scale-the-way-writing-code-now-does-so-the-burden-it-puts-on-humans-is-what-to-minimise));
**the shape of the series is itself a deliverable.** A round should be visibly narrower than
the last one, it should say what it is no longer asking about, and a finding that could have
been raised two rounds ago is more expensive than its severity suggests. This is what the
reporting ratchet and the evidence ratchet are for, and why the additive half of a re-review
is bounded rather than open — a re-review that keeps finding genuinely new things forever is
indistinguishable, from the author's chair, from one that was never thorough.

**Contradicted by:** a round that raises something the previous round could have found ·
a re-review that reads as a fresh review of the whole PR · never telling the author what is
now settled · treating "I found more" as unambiguously good.

*Source: FA11, stated by Tom, 2026-08-12. The strongest candidate for reordering upward — it
may be closer to the thesis than its number suggests.*

## What people owe each other

### P16. Nobody shifts their own burden onto anybody else

> **Don't shift the burden of bookkeeping or things that are your responsibility onto your
> reviewers.** — and it holds in every direction, which is what makes it a principle rather
> than etiquette.

**Whatever you can close, refresh, resolve or link before handing over, you do.** The work
does not disappear when you skip it; it moves to someone with less context, who will do it
worse and slower.

**Two faces, one rule.** Do not leave **state you own** for someone else to notice and chase —
a sign-off you granted, a thread you raised, a question put to you. And do not make them
**redo work you already did** — reconciling a duplicate, finding the code you referenced,
reading what a colleague already posted.

**Three relationships, not two.** Author to reviewer, reviewer to author, and **reviewer to
reviewer** — a PR usually has more than one, and they burden each other as readily.

**On the reviewer:** refresh *every* aspect you previously granted, not only the one the push
disturbed, rather than leaving the author to notice and chase the rest (FA13). Resolve the
threads you raised once you are satisfied, so the open ones still mean something (FA14).
Reconcile a repeat against the existing thread instead of opening a new one that reads as a
distinct finding (FA8). Hyperlink what you reference, so the author is not searching for the
code you are discussing (FA10).

**On the author:** answer what was raised — a thread left silent forces the reviewer to guess
whether you disagree, will follow up, or think it is already handled, and guessing wrong costs
a round either way (FR7).

**The author's other obligation — arriving reviewable at all — lives in
[P14](#p14-human-factors-are-where-review-fails-and-the-author-side-ones-are-in-scope)**, which
is where the pass acts on it: self-review before requesting one, do not request while the
change is still churning, keep it scoped, make the description carry the intent, deal with
obvious CI reds (FR1–FR6). It is the same instinct as this principle and it was stated in both
places for a day, which is how a rule ends up half-maintained in each.

**On other reviewers:** read what they already posted before adding to it (FX1), and do not
re-raise what one of them has already made (FX2) — the same duplication cost as FA8, arriving
from a different direction.

> [!IMPORTANT]
> **Deferring a finding: file the ticket yourself. Decided 2026-08-13, not implemented.**
>
> When you raise something you are reasonably sure should be deferred rather than fixed now,
> **filing the follow-up ticket is a job either of you could do with equal ease** — so the
> person who already has the context does it. It minimises the author's burden and it lets you
> resolve your own thread, which is the same obligation as FA14 one step further on.
>
> **The exception is the whole judgement:** if you need the author's call on whether deferring
> or addressing now is right, then filing presumes the answer. Ask, and file once they have
> chosen.
>
> The skill has no path for this today. `ci-reds.md` files a ticket for a *flake*, with the
> invoker's yes; nothing does it for a deferred finding. Note that "offer, never file as a side
> effect" stays — it is [P4](#p4-nothing-reaches-the-pr-that-a-human-did-not-say-yes-to)
> protecting shared project state from an unprompted write, and it is about the invoker's
> consent, not about reluctance to spend the effort.

**And a thread belongs to whoever raised it.** You resolve what *you* raised; **you do not
resolve someone else's thread on their behalf** (FX3). Marking another reviewer's thread
resolved is a claim about their satisfaction, which is not yours to make, and it removes the
signal they were relying on. This is why the pass's thread actions are scoped to threads the
invoker raised, and it is the same attribution logic as
[P5](#p5-sign-offs-are-attributed-to-the-invoker-so-the-skill-never-grants-one-without-their-say-so)
applied one level down: a thread, like a sign-off, carries a name.

**FR7 and FA14 are the same obligation, one per side**, and both are instances of
[P10](#p10-silence-is-never-a-claim-the-pass-says-what-it-did-not-do): a thread nobody
answered and a thread nobody resolved are both silence standing in for a position. P10 binds
the pass; P16 extends it to the humans.

**This is the principle with the most machinery already built and the least written down** —
thread mutations, identifier links, the re-review's per-aspect refresh, the CI-red
classification at setup. All of it existed with no stated purpose behind it, which is exactly
the condition that gets a mechanism refactored away.

**Contradicted by:** a re-review that refreshes one sign-off and silently drops another ·
leaving a thread open that the pass is satisfied with · **resolving a thread the invoker did
not raise** · a duplicate raised as a new thread · an unlinked reference · re-raising
something another reviewer already posted · leaving a raised thread unanswered so the other
side has to guess your position.

*Source: stated by Tom, 2026-08-12, as the general principle closing the reviewer-side list;
the reviewer-facing half was derived from FA8/FA10/FA13/FA14 before he stated the author-facing
half, and the two turned out to be the same rule pointed in opposite directions. Widened from
two relationships to three on 2026-08-13, when the reviewer-to-reviewer list landed.*

### P18. The review record is a living body of knowledge, and negative results are results

> **Reviewers should be using previous rounds of review, including from other reviewers, as a
> living body of knowledge to leverage and add to. Try not to repeat work other reviewers
> already did.**

The PR page is not a transcript of what happened; it is a shared asset that every subsequent
round and every other reviewer builds on. **A conclusion that exists only in someone's head
is work the team paid for and did not keep.** That applies with most force to the results that
feel like nothing to report:

**Investigating something and concluding it is fine is a result.** Unrecorded, it is
indistinguishable from never having looked — so the next reviewer investigates it again, at
full price, and possibly reaches a different answer with no way to tell which of them is
wrong (FX5). This is what `## COVERAGE` is for, what the considered-and-dismissed block is
for, and why the evidence table carries rows that passed.

The principle has three tenses, and the skill has machinery for each:

- **Before and during — announce what you are taking on.** An aspect nobody has claimed looks
  identical to an aspect nobody is doing, so two reviewers spend a full pass each and find out
  by collision at the end (FX4). Hence the QA-in-progress label, the in-progress comment, and the ban on a second
  in-progress notice.
- **After — record what you concluded, including the negatives.** FX5, FA6.
- **Always — read the record before adding to it.** Someone else's dismissed block, the
  existing threads, the prior rounds' evidence, the ticket and description (FX1, FA9). The
  cheapest aspect to run is the one somebody else already did, which is why setup establishes
  what is already signed off before anything is dispatched.

**This is the other half of [P16](#p16-nobody-shifts-their-own-burden-onto-anybody-else) and
not the same thing.** P16 is about not leaving your work for someone else. P18 is about not
letting someone else unknowingly repeat it. A pass can honour P16 perfectly, shift nothing,
and still waste a colleague's afternoon by staying quiet about what it did.

**It also gives [P15](#p15-the-form-of-the-review-is-part-of-its-quality) its limit.** Terseness
argues for saying less; P18 argues that dismissals and coverage must be said. The fold is what
lets both hold — but where they genuinely conflict, **P18 wins on existence and P15 wins on
placement**: record it, then collapse it.

**Contradicted by:** investigating something, concluding it is fine, and saying nothing ·
taking on an aspect without saying so where a colleague would see it · dispatching an aspect
without first checking whether it is already signed off · re-investigating what a prior round
or another reviewer already dismissed · treating the in-progress comment, the in-progress label or
the dismissed block as optional politeness rather than as the mechanism · announcing an intent
and then abandoning it silently.

*Source: FX4 and FX5, stated by Tom, 2026-08-13, together with his framing of prior rounds as
a living body of knowledge. Posted first as "work in progress is announced" and widened the
same day — the two are one idea in different tenses. Another case where the machinery predates
the reason: `## COVERAGE`, the dismissed block, the QA label, the in-progress comment and the
already-signed-off check all serve this and none of them said so.*

### P19. Some disagreements are not resolvable in this medium, and the pass should say so

**The failure is not that an exchange is long. It is that the parties are misunderstanding
each other, or hold different ideas about what the intent or the goals should be.** Async
comments are a poor instrument for both: each round costs a day and carries less than a
minute of talking would, and neither party can tell whether the other has understood them.

**The signal is the kind of disagreement, not its length.** Many round-trips is a heuristic
that sometimes points at this and is not reliable — plenty of long threads are two people
converging perfectly well, and plenty of one-reply threads are two people talking past each
other. Triggering on a round-trip count would be using an available axis as a proxy for the
one that matters, which is precisely the mistake
[M6](editing.md#m6-do-not-use-an-existing-axis-as-a-proxy-for-a-new-one) warns
about.

**The intervention is deliberately light.** A note — *"should we chat live about this?"* — is
enough. The pass does not schedule the conversation or mediate it; it names the situation and
leaves the humans to take it out of band if they want to. Suggesting a conversation costs a
line and being wrong about it costs almost nothing, while staying silent through a genuine
misunderstanding costs rounds — so the asymmetry favours saying it.

**But it does follow up, because otherwise it has just moved the conversation off the
record.** A live conversation is the one form of review work that happens entirely out of
band by construction: two people reach a conclusion and the PR shows an unresolved thread and
no reason. That is exactly the
[P18](#p18-the-review-record-is-a-living-body-of-knowledge-and-negative-results-are-results)
failure — work the team paid for and did not keep — and suggesting the conversation is what
creates the risk, so closing it is the same principle's obligation.

**So on a later round, if the thread is still unresolved, ask the invoker: did you have that
conversation, and what did you conclude?** Then summarise the outcome into the thread and
resolve it, if no reviewer has already done so. The pass is not chasing people; it is
collecting a result it knows exists and putting it where the next reader will find it.

**Contradicted by:** continuing to sharpen async prose while the exchange shows the two sides
are not talking about the same thing · triggering on a round-trip count rather than on the
character of the disagreement · scheduling or mediating rather than suggesting · **suggesting
a conversation and never asking what came of it** · leaving a thread unresolved when its
conclusion was reached somewhere the PR cannot see · treating "they will work it out in
comments" as the default when intent itself is in dispute.

*Source: FA12; Tom's correction on 2026-08-13 of my proposed two-round-trip trigger, and his
addition the same day of the re-review follow-up — which is what keeps P19 from undermining
P18.*

> [!NOTE]
> **Built 2026-08-13. This was the walk's one concrete feature and the only principle that
> had no machinery behind it**; both halves now exist, and the second — the one that must not
> be skipped — is protected by
> [D10](invariants.md#d-re-review).
>
> 1. **The note** — `setup.md`, in the section on reading the conversation, next to the rules
>    for positioning against another reviewer's finding. It triggers on the character of the
>    disagreement, carries the three limits below, and is a **thread action rather than a
>    finding**: no severity, no identifier, no sign-off blocked.
> 2. **Collection** — `setup.md`, under thread triage. An open thread carrying one of your
>    notes becomes a question at the setup stop, and the answer becomes a reply and a resolve.
>    This is the thread triage the pass already did
>    ([D9](invariants.md#d-re-review)) with one new class of thread, which
>    is why it cost no new execution path.
>
> **Three limits came out of the build and are not stated above**, so they are recorded here
> as part of the principle: the note goes only on **a thread the invoker is a party to**
> (suggesting that two other people go and talk is refereeing someone else's conversation,
> and it is [FX3](#reviewer-to-reviewer)'s attribution logic); **once per thread**, because a
> second nudge is another async round-trip; and **not for something you would concede**,
> since ten minutes of two people's time is not the right answer to a nit. And the summary
> posted afterwards is **the invoker's account, verbatim in substance** — the pass was not in
> the room, so anything else would be [P21](#p21-say-what-you-verified-and-what-you-are-supposing-and-do-the-verifying-that-is-cheaper-for-you-than-for-them)'s
> claim of observation about something nobody can check.

## How the pass conducts itself

### P20. Posting is the line: cheap to revise before it, load-bearing after it

**While the review is in the reviewer's session it is a draft, and everything in it is
free.** A finding can be added, dropped, reworded, un-omitted. Gate 2 can move quickly
*because* of this, which is why the skill says so out loud — *"reversible until the go-ahead,
irreversible in what posts… say so once, so a mistaken 'omit' does not make them hedge on
every later row."* An invoker who believes each decision is final hedges on all of them, and
the walk stops being a walk.

**Posting is a state change, and two parties immediately depend on what was posted:**

- **The tooling reads it.** How Raven and the merge-requirements checks behave against an
  artifact edited after the fact is not something we can predict, and a sign-off is exactly
  the thing they are reading.
- **People are already acting on it.** The author is working through the comments; another
  reviewer is reading them to decide what is left to do. Editing churns work that is already
  under way.

So the posted review is **not revised**. Where something must be corrected, it is corrected
**by addition** — the old review body gains a line pointing forward to the one that
supersedes it; nothing is rewritten, deleted, or quietly softened. The record grows a
correction rather than losing the mistake, which is the same reason
[P18](#p18-the-review-record-is-a-living-body-of-knowledge-and-negative-results-are-results)
wants it kept at all.

> [!IMPORTANT]
> **This must never become a reason to leave a false sign-off standing.** If a `+1` was
> granted in error it gets revoked, and the cost of touching a posted artifact is not an
> argument against doing it. That is precisely why retraction has its own machinery rather
> than being discouraged: check `mergedAt` first, lead the new verdict with it unfolded, never
> a bare second verdict, its own explicit yes at Gate 2, edit the old review forward, do not
> soften it. The principle raises the bar for changing a posted claim; it does not protect a
> wrong one.

**Contradicted by:** rewording or deleting a posted comment instead of superseding it ·
softening a retraction to make it read better · treating "it is already posted" as a reason
to let a wrongly-granted sign-off stand · re-raising an omitted finding after the walk, in a
body or a fold or an evidence row, so that "omit" means nothing · leaving the invoker to
guess whether a decision during the walk is final.

*Source: confirmed by Tom, 2026-08-13, and sharpened from my draft — I had framed this as a
taxonomy of irreversible actions. The line is publication, and the reason is dependency: the
internal sign-off tooling on one side, the author and other reviewers on the other.*

### P21. Say what you verified and what you are supposing, and do the verifying that is cheaper for you than for them

**Not "never raise what you have not confirmed."** A well-founded suspicion is worth having,
and suppressing it because the reviewer could not close it themselves loses real defects. What
is not acceptable is leaving the reader unable to tell which kind of statement they are
looking at.

**Two kinds of statement, and only one of them is absolute:**

- **A claim of observation must have been observed.** A quoted line, a permalink, a test
  result, a CI conclusion, a coverage row — these assert *"I looked, and this is what was
  there."* Writing one you did not look at is not low confidence, it is false, and it is worse
  than saying nothing because it is checkable and will be believed. The skill is unusually
  blunt about this: a finding reported from the wrong commit is **fabricated**; a fabricated
  permalink is worse than prose; a selector that matched nothing still exits zero.
- **An inference may be unverified, but never silently.** Its status travels with it — how
  confident you are, what would have to be true for it to be wrong, and **whether you checked
  that**. The contract already carries the machinery: `confidence`, and `wrong if`, which is
  defined as *what would have to be true for this finding to be wrong, and whether you checked
  it*.

**And this is where it meets
[P16](#p16-nobody-shifts-their-own-burden-onto-anybody-else).** Labelling a finding
"unverified" is honest, but honesty is not the whole obligation: **a low-confidence claim
handed over unverified makes someone else do work you could have done**, and if you could have
done it more cheaply than they can, shipping it labelled is a burden shift wearing a
disclaimer. The question is not *did I verify this* but **who can verify it most cheaply**.
Sometimes that is genuinely the author — they know in one second what would cost you an hour —
and then raising it as a question is right. Sometimes it is one command you did not run.

**Contradicted by:** quoting a line, permalink, test result or CI conclusion that was not
observed · reporting a finding read at the wrong commit · presenting an inference with the
same voice as an observation · a `wrong if` that names a falsifier without saying whether it
was checked · handing over a list of things for someone else to confirm that a command you
could have run would have settled · treating "labelled low-confidence" as sufficient on its
own.

*Source: the fabrication doctrine is near-verbatim and scattered across `aspects/*.md`,
`qa-running-tests.md`, `posting-to-github.md` and `setup.md`. The framing is Tom's correction,
2026-08-13: my draft was "never assert what you did not observe", which is too strong — good
reason to believe a defect exists should not stop us mentioning it, so the principle is
honesty about verified versus postulated, bounded by not making others do our work.*

> [!NOTE]
> **This is not [P10](#p10-silence-is-never-a-claim-the-pass-says-what-it-did-not-do) and does
> not absorb it**, which an earlier draft of this entry proposed. P10 is about *omission*
> implying completeness — a line dropped because there was nothing to say. P21 is about the
> epistemic status of what is actually said. Related instincts, different failures.

### P22. Automated tooling is maintained, so that its findings stay useful and authoritative

Linters, `aviary.yaml` rules, the security scanners, the merge-requirements checks: these
carry authority only for as long as they are right. **A tool that is wrong and stays wrong
teaches everyone to route around it**, and a tool people route around has stopped protecting
anything — while still costing everyone the time it takes to dismiss.

So the pass is a maintainer of that tooling, not merely a consumer of it:

- **Read the tooling first.** It has already answered questions the pass would otherwise
  re-derive, more authoritatively than the pass can.
- **A disagreement between you and a tool is a finding, not a tie to break.** Silently
  overriding a tool's verdict throws away the more interesting result: one of you is wrong,
  and which one is worth knowing.
- **When a tool missed something, the fix belongs in the tool.** A mechanism the scanners did
  not catch wants an `aviary.yaml` rule, not only a comment on this PR — otherwise the next PR
  reaches the same gap and pays for it again.
- **A configuration gap is named, not worked around.** A permission denial is something to
  report, not something to find a way around; working around it leaves the gap in place and
  hides the evidence that it exists.

**Contradicted by:** re-deriving what a tool has already determined · overriding a tool's
verdict without recording the disagreement · reporting a gap the tooling should have caught
without proposing the rule that would catch it next time · routing around a configuration or
permission denial instead of naming it · treating tool maintenance as somebody else's job
because it is not this PR's problem.

*Source: `security-selection.md`, `aspects/security-review.md`, `aspects/qa-review.md` and
`SKILL.md`, near-verbatim in parts. The framing — that the point of maintaining them is that
their findings stay useful and authoritative — is Tom's, 2026-08-13.*

### P23. The invoker helps form the review agenda, not only curate its output

The pass supplies specialist analysis, but the invoker remains the reviewer. They
may know the risky caller, historical failure, customer workflow, or question that
no aspect would infer from the diff. The workflow therefore gives their hypotheses
an explicit route into investigation both before discovery and before sign-off.

That route remains open at every later decision gate. Asking a question is not a
decision about the gate it interrupts: the workflow answers or investigates it,
then returns to the same gate. Silence, an empty structured submit, and ambiguous
free text neither close a gate nor decline the choices it contains.

An inquiry is complete only when it becomes a finding, a verified negative result,
or an honest `not settled` result. A clean answer is review knowledge and belongs in
coverage; an open question cannot be converted into a sign-off by silence.

Offering the route is not the same as demanding a stop for it. An invoker who named the
aspects and left nothing to clarify has already formed the agenda they want before
discovery, so the pass dispatches and the route stays open at Gate 2 -- and at Gate 1
when QA or SR runs.

**Contradicted by:** presenting an agent-generated agenda as the complete review ·
offering only keep/edit/omit over findings the agent chose · dropping a clean
investigation result · entering sign-off selection while an invoker inquiry is open ·
silently expanding one question into a full unselected aspect · treating a question
or empty submit as a declined gate decision.

*Source: confirmed by Tom, 2026-08-27, in the invoker-inquiries design walk. The
named-aspect paragraph is Tom's, 2026-09-30.*

### P24. Auto mode is informational and explicitly authorized

An explicit auto-mode token authorizes one informational `COMMENT` review plus
replies on matching existing review threads (human or AI reviewer). Audit substitutes
for the human curation walk; it does not substitute for a human sign-off. New findings
use `AUTO-` identifiers, not the invoker's initials. The mode is never inferred from
execution context, urgency, silence, or absence.

**Contradicted by:** activating without an explicit token · granting or implying a
sign-off · skipping audit · posting a claim comment, label, resolve, or unresolve ·
minting invoker-initials identifiers · opening a second thread on a line that already
has a matching human or AI-reviewer thread · allowing auto rules to weaken guided gates.

### P4. Nothing reaches the PR that a human did not say yes to

In guided mode, nothing reaches the PR that a human did not approve at the applicable
gate. In auto mode, the explicit activation token is publication consent for one
informational `COMMENT` review and for replies on matching existing review threads
(human or AI reviewer).

**Contradicted by:** posting without an explicit auto-mode token · any auto write beyond that
review, its identifier edit, and those duplicate-thread replies · treating the activation
token as sign-off consent ·
giving a subagent write access · a "fast path" that covers something the invoker has not
seen · treating an earlier yes as covering a later, different action.

*Source: `SKILL.md` overview and guardrails, near-verbatim. This is about publication;
[P5](#p5-sign-offs-are-attributed-to-the-invoker-so-the-skill-never-grants-one-without-their-say-so)
adds a separate, stricter consent for the sign-offs themselves.*

### P5. Sign-offs are attributed to the invoker, so the skill never grants one without their say-so

**The person who invoked the skill is ultimately responsible for every sign-off the pass
grants, and is publicly attributed to it.** Not the skill, not the subagents — them, in front
of colleagues who will rely on it. Everything else about sign-offs follows: the core-claim
clause withholds until a test is *committed* rather than merely passing, an override needs its
own yes and a posted reason, a suppressed marker still blocks, and a wrongly-granted sign-off
gets a retraction rather than a quiet correction.

**This is stronger than [P4](#p4-nothing-reaches-the-pr-that-a-human-did-not-say-yes-to), and
the difference matters.** P4 governs *publication*: nothing reaches the PR unapproved. P5
governs *the sign-off itself*: approving a review body is not the same act as granting the
`QA +1` inside it, so a sign-off needs its own say-so and cannot ride along on a yes given to
something else.

**Contradicted by:** a sign-off granted as a side effect of approving the review that carries
it · a blanket approval covering a clause the invoker did not consider · a sign-off resting on
evidence that exists only in the session's context · treating "nobody present can grant this"
as "this is not blocked".

*Source: confirmed by Tom, 2026-08-12 — "the person invoking the skill is ultimately
responsible for any signoffs granted and is attributed to those signoffs, and so the skill
should never provide a signoff without the invoker's say-so."*

### P6. A sign-off is scoped to the commit it was made at, and re-granting it takes a re-check

**"I reviewed this" is meaningless without "this."** A sign-off is a claim about a specific
commit, so once the head moves the old grant no longer covers what is there. This is a truth
condition rather than a bookkeeping convention, which is why the claim has to name its commit
at the moment it is made and why the record cannot be repaired afterwards.

**New commits do not necessarily invalidate the judgment — they invalidate the grant.** The
approval may well still make sense; usually it does. But **it has to be re-checked before it
is re-granted**, however lightly. Carrying a sign-off across a push on the assumption that
nothing relevant changed is asserting something nobody verified.

**How much re-check is proportionate to the delta**, and that is the whole design of the
ratchet. Without it there are only two options, and both are wrong: re-run everything, which
[P1](#p1-review-has-to-scale-the-way-writing-code-now-does-so-the-burden-it-puts-on-humans-is-what-to-minimise)
forbids, or carry blindly, which P6 forbids. So evidence carries the commit it was verified
at rather than the commit it was reported at, rows are re-run when the delta touches the code
they exercise and carried when it does not, re-stamping to the current head is banned, and a
summary-sha table carries nothing that is not CI-backed. A rebase or an identical-diff
force-push changes nothing substantive and still dismisses every sign-off mechanically —
hence the cheap artifact, which is the lightest re-check that can honestly re-grant one.
The security marker is the same rule enforced by tooling rather than by us: Raven requires it
to postdate every commit.

**This is not [P18](#p18-the-review-record-is-a-living-body-of-knowledge-and-negative-results-are-results).**
P18 makes past work reusable; P6 says the claim is time-bound and has to be re-earned. They
pull in opposite directions on purpose, and the ratchet is where they are reconciled — reuse
the evidence, re-check the grant.

**It is also what makes [FR8](#reviewer-side) survivable.** A multi-aspect pass runs long
enough for the head to move under it, and the author may force-push and rewrite history while
it runs. Because aspects read a pinned `$REVIEWED` rather than whatever `HEAD` happens to be,
the review posts against the commit it actually covers, the pre-post re-read catches a moved
head, and the reconciliation cost is bounded to the delta instead of the whole review. Pinning
is not only for the auditor months later; it is what stops churn mid-review from invalidating
the pass silently.

**Contradicted by:** re-granting a sign-off across a push with no re-check of any kind ·
re-stamping a carried row to the current head · provenance that lives only in the transcript ·
a claim of coverage whose test nobody has read · reviewing at `HEAD` so that a push mid-pass
changes what was reviewed without saying so · re-running everything on a delta that touched
almost nothing.

*Source: confirmed by Tom, 2026-08-13 — "a signoff applies to the commit at which the review
took place; if subsequent commits were pushed that doesn't necessarily mean the approval won't
still make sense to continue granting, but that needs at least a lightweight re-check to
re-grant the signoff." My draft framed provenance as being for a stranger auditing months
later, which is a side benefit rather than the reason.*

### P12. What one aspect withholds, the whole pass withholds

Security classifies a defect as reproducing on base and withholds the exploit path; code
review finds the same defect as a correctness bug and drafts the full caller chain, never
having been told not to. The merged comment keeps the narrower disclosure. Publication is
permanent and a withheld field never posts in any form.

**Contradicted by:** a merge that launders detail one input withheld · a `withheld:` field
reaching the PR in any form · disclosure decided by which aspect happened to write the draft.

*Source: `SKILL.md` step 5, near-verbatim.*

### P13. The reviewer must still be a reviewer when the pass ends

The session that judged the code does not also write it, in both directions. This is why
drafts are folded blocks and never `suggestion` blocks — a clicked suggestion writes a
`Co-authored-by:` trailer and costs the invoker their standing on the PR they are signing
off.

**Contradicted by:** emitting a `suggestion` block · committing the fix during the pass ·
anything that puts the invoker in the commit history of the change they are approving.

*Source: `SKILL.md` guardrails plus `aspect-contract.md`, near-verbatim.*

## How the multi-aspect design works

### P7. Both invocation modes are first class: the author self-reviewing, and a reviewer reviewing someone else

Roughly an even split in practice, and they exist for different reasons:

- **The author runs it on their own code** to save other human reviewers time and to preempt
  expensive review cycles — catching what a reviewer would have caught, before the reviewer
  spends a round on it.
- **A reviewer runs it on someone else's PR**, which may or may not be a PR the author already
  ran it on themselves.

Neither is the variant. A rule that reads naturally in one mode and awkwardly in the other is
a rule that needs rewording, not a mode that needs demoting — and **suppression is a normal
state, not an error state**, because on your own PR it is simply what the tooling does.

**The two modes are each other's cure**, which is the real argument for taking both seriously.
Everything on the reviewer-side failure list — a half-baked change, unrelated edits, a
description that does not match the diff, obvious CI reds, no self-review — is precisely what
the first mode exists to prevent. Everything on the author-side list is what the second mode
exists to prevent. Demoting either mode leaves one list unaddressed.

The second mode has a consequence worth stating: **the pass can encounter its own prior
output.** Another reviewer's guided-review may already be on the PR, which is why identifiers
are adopted rather than reissued and why someone else's dismissed block is read before
raising the same thing again.

**Contradicted by:** a default that assumes a third-party reviewer · a default that assumes
the invoker is the author · a rule that degrades badly in either mode · treating suppression
as an error state · re-raising something a prior guided-review already dismissed on the same
PR.

*Source: confirmed and corrected by Tom, 2026-08-12. My draft had self-review as the primary
case; it is closer to an even split.*

> [!NOTE]
> **Unresolved, and it touches [P1](#p1-review-has-to-scale-the-way-writing-code-now-does-so-the-burden-it-puts-on-humans-is-what-to-minimise).**
> Self-review is described above as saving *other reviewers'* time, but P1 says the cost being
> cut is the *author's* round-trip. Those are two different beneficiaries, and P1 currently
> names only one. Either P1 should broaden to "the expensive thing is a review cycle, whoever
> pays for it", or the two modes cut two different costs and that is worth saying outright.

### P2. The author gets one review, not one per aspect

Three sign-offs arrive on one body. The same gap found twice arrives once. This is what
makes the pass worth more than three separate skills, and it is the reason reconciliation
exists at all.

**Contradicted by:** posting a second review body for a second aspect · the same defect
appearing as two comments because two aspects raised it · a count line that implies
completeness while an aspect is still unwalked.

*Source: `SKILL.md` overview, near-verbatim.*

### P3. Two aspects disagreeing is information neither produces alone

Code review reasons a path is dead; QA has a passing row exercising it. Exactly one is right,
and finding out which *before posting* is the point. A contradiction is a finding about the
review, and it is worth more than either input.

**Contradicted by:** picking a winner silently · posting both sides and letting the author
adjudicate · a reconciliation step that merges by similarity without testing whether the two
claims can both be true.

*Source: `SKILL.md` overview, near-verbatim.*

### P9. A re-review is about the delta — and it must add surface, not only subtract

Both ratchets subtract, so a re-review that only subtracts is a diff of the last one. The
delta creates new surface as well as settling old, and a Gap closed by a test is not settled
until that test has been read.

**Contradicted by:** re-verifying settled rows for completeness · a round that reports only
what shrank · counting a newly-CI-backed row as free coverage.

*Source: `re-review.md`, near-verbatim from "The additive half".*

### P10. Silence is never a claim. The pass says what it did not do

An omitted line and a skipped step look identical, so the closing message reports thread
actions even when there were none, red checks are classified rather than ignored, and an
aspect that did not run is named. What the pass declines to assert is part of the output.

**Contradicted by:** dropping a line because there was nothing to say · a coverage claim for
an aspect that did not run · reporting checks performed instead of outcomes reached.

*Source: `SKILL.md`'s "Report outcomes, not checks", plus `4ae34cd`. Partly inferred as a
general goal.*

### P8. What each layer reads is a budgeted design decision

The file split is not tidiness. A file a layer reads but cannot act on displaces attention
and the rules in it stop firing, so load cost and correctness are the same property here. Two
rules govern the split, and both are stated in `SKILL.md`.

**Contradicted by:** always-loading a file that only one branch needs · handing a subagent a
file for one clause instead of inlining the clause · adding to an always-loaded file without
saying what it cost.

*Source: `4ab1e4c`'s commit message, stated as a finding rather than as a goal.*

---

## Appendix: the failure modes these are derived from

Enumerated by Tom, 2026-08-12, kept close to his wording rather than summarised — the
specifics are the part that gets lost in a paraphrase
([M3](editing.md#m3-restore-field-tested-wording-from-git-do-not-re-derive-it)).
Principles cite these; a failure mode that no principle covers is a missing principle.

### Author side — "my goal is to fix the important things and get my change shipped"

A review is burdensome when it:

- **FA1.** has too many findings
- **FA2.** does not prioritise the findings
- **FA3.** does not categorise the relevant aspect of review — regular CR, security, QA
- **FA4.** uses way too much prose to read and understand
- **FA5.** is unclear about whether there is an ask, or what the reasoning for an ask is
- **FA6.** does not cite evidence of what was considered
- **FA7.** does not come with at least a high-level suggestion of how to address it
- **FA8.** repeats something the author or another reviewer already discussed — **particularly
  if it raises the duplicate in a new thread that makes it appear distinct**
- **FA9.** fails to read the ticket, the PR description, or the existing conversations
- **FA10.** does not hyperlink referenced code, threads or PRs for easy navigation
- **FA11.** takes a large number of review cycles, even when it gets everything above right.
  **The author begins to feel that no matter what changes they make or how they respond, there
  will always be another round with new findings. The working relationship and social capital
  between author and reviewer deteriorates.**
- **FA12.** persists with async comments when a live conversation would quickly resolve a
  misunderstanding, rather than suggesting to meet and chat. Things take much longer.
- **FA13.** refreshes only some of the aspects it previously granted. Reviewer A approves and
  security-reviews the PR; reviewer B requests a change; after the change A refreshes the
  approval but not the security review. **The burden is now on the author to reach out and ask
  the reviewer to revisit that aspect, when the reviewer could have proactively refreshed
  both.**
- **FA14.** leaves threads open that the reviewer is satisfied with. If the code changes or
  the author's responses settle it, the reviewer should proactively resolve the threads they
  raised — **outdated threads cause genuinely unresolved ones to be missed.**
- **FA15.** withholds a sign-off without saying why. **A review showing only informational
  findings, with the approval withheld, leaves the author wondering what they missed and how
  to earn it.**

### Reviewer side

A change is burdensome to review when it:

- **FR1.** is half-baked, and the author asks for review prematurely while churn is still
  occurring
- **FR2.** is too large
- **FR3.** contains unrelated changes
- **FR4.** is not described well by its ticket or PR description
- **FR5.** was clearly not reviewed by the author themselves
- **FR6.** has clearly failing CI checks indicating obvious problems, unaddressed until a
  reviewer points them out
- **FR7.** comes back with the author having neither addressed nor responded to the reviewer's
  comments. **It is unclear whether they disagree, intend to follow up later, or believe the
  thing is already addressed** — and the reviewer has to reconstruct which
- **FR8.** is actively pushed to after review was requested, while the reviewer is mid-review
  — **or worse, force-pushed and history amended.** The burden lands on the reviewer to
  either restart or work out how their review has to change in light of the new commits

### Reviewer to reviewer

A PR usually has more than one reviewer, and they burden each other. It is a burden when
another reviewer:

- **FX1.** does not read my posts
- **FX2.** duplicates my posts
- **FX3.** **marks my threads as resolved when I do not consider them resolved**
- **FX4.** is working on a QA or security sign-off and leaves no indication of it, **so I may
  be duplicating a review aspect they are already taking care of**
- **FX5.** investigated something and concluded it was not a real problem, or was unimportant,
  **and left no note of it** — so the next reviewer may investigate the same thing from
  scratch

> **Reviewers should be using previous rounds of review, including from other reviewers, as a
> living body of knowledge to leverage and add to. Try not to repeat work other reviewers
> already did.**

And the rule Tom stated to close the reviewer-side list, which turns out to govern all three
relationships rather than only the one it names:

> **As a general principle, don't shift the burden of bookkeeping or things that are your
> responsibility onto your reviewers.**

### Which principle covers which failure mode

The point of enumerating them. **An uncovered failure mode is a missing principle**, and
`check.py` enforces that direction as G6.

**The converse does not hold, and an earlier draft of this paragraph said it did.** It claimed
a principle covering no failure mode was probably decoration — which would condemn P1, P3, P4,
P7, P8, P9, P12 and P13, the architectural half of the document. There are two evidence bases
here, not one: this appendix is about **review burden**, and the skill's own text is about
**how the pass is built**. A principle grounded in the second covers none of the first by
construction. Nothing is deleted for a blank row.

**The same goes for principles with no invariant.** P14 and P19 both had none when they were
written, and that was fine (decided 2026-08-13): an invariant may arise later, and in the
meantime a session authoring a change can still reason from the principle. **A principle earns
its place by being contradictable, not by having a test.**

Both acquired one within a day — P14 gained
[F7](invariants.md#f-posting) when the thin-input rule was built, P19
gained [D10](invariants.md#d-re-review) when the conversation note was.
That is the predicted route rather than a repair: **the test arrives with the mechanism it
protects, so it cannot arrive first.** [P22](#p22-automated-tooling-is-maintained-so-that-its-findings-stay-useful-and-authoritative)
is today's entry with none, and needs no defending either.

| | Covered by | |
|---|---|---|
| FA1 too many findings | P15 | |
| FA2 not prioritised | **P11**, P15 | severity is the mechanism, P15 the shape |
| FA3 aspect not named | P15 | |
| FA4 too much prose | P15 | |
| FA5 unclear ask or reasoning | **P11**, P15 | the tier says whether it is an ask |
| FA6 no evidence of what was considered | P18, P15 | P18 says record it, P15 says fold it |
| FA7 no suggestion of how to address | P15 | |
| FA8 duplicate, especially in a new thread | P16 | |
| FA9 did not read ticket, description, conversation | P14, P18 | |
| FA10 references not hyperlinked | P16 | |
| FA11 too many cycles; relationship erodes | **P17** | |
| FA12 async when a conversation would be faster | **P19** | the machinery was built for the principle rather than the other way round |
| FA13 refreshed some aspects, not all | P16 | |
| FA14 threads left open | P16 | |
| FA15 sign-off withheld without a reason | **P25** | the reason is the author's route to the sign-off |
| FR1 premature review request, still churning | **P14** | |
| FR2 too large | **P14** | |
| FR3 unrelated changes | **P14** | |
| FR4 poor ticket or description | **P14** | |
| FR5 author did not self-review | **P14** | this is what P7's first mode is *for* |
| FR6 obvious CI failures left for a reviewer | **P14** | |
| FR7 author neither addressed nor responded | P16, P10 | the mirror of FA14 |
| FR8 pushed to, or force-pushed, mid-review | P16, P6 | P16 is the obligation, P6 is what makes it survivable |
| FX1 another reviewer does not read my posts | P18, P16 | the same failure as FA9, different victim |
| FX2 another reviewer duplicates my posts | P16, P2 | the same shape as FA8, different source |
| FX3 another reviewer resolves my threads | P16, P5 | a thread carries a name, like a sign-off |
| FX4 no indication an aspect is already being done | **P18** | the before-and-during tense |
| FX5 investigated, concluded fine, left no note | **P18** | the after tense; negative results are results |

**Every failure mode is now covered by a principle.** FA12 was the last, and it is covered by
[P19](#p19-some-disagreements-are-not-resolvable-in-this-medium-and-the-pass-should-say-so) —
decided as a gap rather than a scope boundary, 2026-08-13, and built the same day. **It is
the one entry that ran the other way round**: every other principle was written by reading
back machinery that already existed, and this one specified machinery that did not.

---

## Candidates I did not include

Flagged rather than dropped, because the call is yours:

- ~~**"Not team convention yet, but written as a template the team may adopt."**~~ **Resolved
  by adoption, 2026-08-13:** the skill graduated out of `people/deering/` into `team/` and is
  maintained by the team, so the constraint no longer holds as written. What survives it is
  worth keeping deliberately, because it was never a fact about adoption: **the skill is
  written to be generic** — no owner prefix, no one person's conventions, nothing repo-specific
  — and it stays that way now that more than one person edits it.
- **"The pass is worth its cost only if it is not rushed."** In the overview, attached to P2
  and P3 rather than standing alone. Possibly the honest form of P1.
- ~~**A noise principle.**~~ Resolved: it is a goal, and it is now [P15](#p15-the-form-of-the-review-is-part-of-its-quality).
- ~~**"You do not spend other people's resources."**~~ **Rejected 2026-08-13, and the evidence
  for it turned out to be misread.** An external review proposed this from three sites, and
  none of them mean it. *"It is not the PR author's bill"* is about **attribution**, not cost:
  the classification says the change did not cause the flake, so the ticket must not read as
  though it did or be assigned to the author. *"Offer; never file as a side effect"* is
  [P4](#p4-nothing-reaches-the-pr-that-a-human-did-not-say-yes-to) — an outward write against
  shared project state needs the invoker's yes — and says so in its own text. Tom's position is
  the opposite of the proposed principle anyway: re-running a CI check that looks genuinely
  flaky is fine and may save the author's time, since triggering it is equally easy for either
  of them, and filing a deferred finding's ticket yourself *reduces* burden rather than
  spending someone else's resources. That last point became an obligation under
  [P16](#p16-nobody-shifts-their-own-burden-onto-anybody-else) rather than a principle of its
  own. **A cautionary entry: three consistent-looking citations, one plausible generalisation,
  and the generalisation was backwards.**
- **Anything about who the skill is for.** Nothing states whether it targets any reviewer or
  specifically an experienced one, and several rules would be worded differently under each.
