# Posting: bodies, sign-offs, identifiers

Read this **before opening Gate 2**, not at step 7 -- the walk shows each comment exactly
as it would post, so the label format, the identifier rule and the `_Blocks:_` rule are
needed before the walk, not after it.

## Output shape

**The sign-offs stay separate; the review that carries them does not.** Code review's is
the `APPROVE` event, QA's is the string `QA +1`, security's is the string `security +1` -- two
different mechanisms, orthogonal, so [one review carries all
three](#how-each-sign-off-is-actually-expressed). Each keeps its own bar and can be
granted or withheld independently.

So the body needs an aspect dimension that a single-aspect review does not:

- **One verdict line per aspect**, each naming its aspect, so a reader can tell which
  sign-off each sentence is about. **Verdict lines carry results and blockers only** --
  never the literal `QA +1` or `security +1` strings; those live in the
  [Sign-offs table](#sign-offs-come-first).
- **One occurrence of each sign-off string per review body** -- one `QA +1`, one
  `security +1`, each in its aspect's **GRANTED** table row when earned. Do not repeat
  either string in a verdict line, the footer, a fold, or an earlier comment you edit.
  Code review has no string to duplicate; its sign-off is the `APPROVE` event plus the
  table row.

  **This is not a rule about the PR.** Several `QA +1`s across a PR is the normal, correct
  state: a sign-off covers the commit it was given against, so a push that invalidates one
  requires a new one, and every round that earns it adds another. The rule stops *one*
  sign-off looking like several; it does not cap how many rounds sign off.
- **Aspect-specific content sits with its aspect's verdict.** QA's evidence table is
  QA's; it does not become shared furniture.

### How each sign-off is actually expressed

The three sign-offs use two different mechanisms, and they are orthogonal -- which is
what makes one review carry all of them:

| Sign-off | Granted by | Notes |
|---|---|---|
| **Code review** | **The GitHub `APPROVE` event itself** | There is no marker string. The approval *is* the sign-off, and it is unambiguously about the code review aspect even when the body also carries the other two |
| **QA** | The literal string **`QA +1`** in the body | Counts whether the body belongs to an approval or a plain comment |
| **Security review** | The literal string **`security +1`** in the body | Same -- it does not need to ride on an approval |

So a single `APPROVE` review can grant all three at once: the event grants code review,
and the two strings grant QA and security. Nothing about combining forces a choice.

**The event follows the consent ledger.** `APPROVE` when the invoker granted the code
review sign-off at [Gate 2](gates.md#6e-the-closing-gate-approvals-and-post-or-inquire), `COMMENT` otherwise --
the grant is the approval, so there is no separate approve-or-comment question. Do not
`REQUEST_CHANGES` unless the invoker asked for that verdict, because the merge decision is
theirs. On your own PR `COMMENT` is the only thing
GitHub accepts, which is why you can never self-grant a code review sign-off.

**There is a fourth form, and it is the one to recognize rather than to use.** An
approval whose body contains **`+10`** is a team convention meaning *both* a code review
and a QA sign-off in one stroke.

You will not post it -- see below -- but you must **read** it, because a `+10` from
someone else means QA on this PR is already signed off, and that changes what is worth
running:

| Reading the PR, this means | Consequence |
|---|---|
| `+10` from another reviewer | Code review **and** QA are already covered. Ask before running QA again; never ask about code review, since a second approval is the norm |
| `+10` from you, on an earlier round | Both were yours. On a re-review, default to re-running both -- they are the two the push dismissed |
| Its author holds the QA context | Same [routing hint](../SKILL.md#claim-the-aspect-before-running-it) as the QA label: a follow-up round is cheapest for them, so offer to hand it back |

**These are not matched by reading, and the reasons are here because this is the reference.**
`scan-pr` does the matching at setup and reports which convention it found; what follows is
what it is matching and why each near-miss is a near-miss.

- **`+10` does not contain `QA +1`.** A naive search for `+1` matches inside `+10`, so a scan
  that conflates them will either miss a QA sign-off or invent one.
- **`+1 security` is not a security sign-off, however much it looks like one.** InfoSec's own
  documentation offers it as an accepted form, but Raven matches `security` *then* `+1`, so
  the reversed form is invisible to the tool while reading as granted to a person. If a PR
  carries one, the security review is **not** signed off and the label is still live -- say
  so rather than reading it as coverage, and expect the author to believe otherwise.
- **A marker that is not a bare whitespace-delimited token is unread**, per
  [the tokenization rule below](#security-1-is-read-by-a-tool-so-its-rules-are-exact). Same
  consequence on someone else's PR as on your own: present to a reader, absent to the tool.

**Post the explicit form instead: an approval plus `QA +1` in QA's GRANTED table row.** It
grants exactly the same two sign-offs, and it is better on three counts -- it says *which*
aspects were signed off rather than encoding it in a number, it keeps the
one-occurrence-per-string counting rule meaningful, and a combined review already carries
a Sign-offs table and a verdict line per aspect, so the information has somewhere to live.
`+10` exists because a terse convention is useful when there is no structured body; this
skill has one.

Two more consequences worth being precise about:

- **An approval grants the code review sign-off and nothing else** -- unless it carries
  `QA +1`, `security +1`, or `+10`. It never implies them on its own. Only offer the code review
  sign-off when code review actually ran and has no 🔴 of its own outstanding.
- **A `COMMENT` review can still carry `QA +1` and `security +1` in the Sign-offs table.**
  Withholding the approval does not withhold the others, which is exactly the
  blocker-plus-sign-off shape below -- and here the event does the disambiguating for you,
  because it says code review is not signed off while the table grants the other two.

### A granted security marker does not unblock the merge on its own

**The scan has to run again, and nothing you post triggers it.** `gha-security` runs on
`pull_request` only -- there is no `issue_comment` or `pull_request_review` trigger, and
GitHub rulesets do not support one. So the moment after you post the marker, the check is
still red, `Merge Requirements Unmet` is still set, and the author is still blocked.

**This is the pass's actual deliverable, so finish it:** offer to re-run the workflow, or
hand over the rerun link the scanner puts in its own audit comment. One line, in the closing
message:

> `security +1` posted. `gha-security` won't notice until it re-runs — want me to kick it,
> or will you?

Two things this is not. It is not [the CI re-run machinery](ci-reds.md), which is scoped to a
red check QA is reasoning about -- this check is *supposed* to be red and re-running it is
how it goes green. And it is not optional politeness: a pass that reports a granted sign-off
while leaving the merge blocked has reported success for something that did not happen.

**Verify rather than assume it went green.** Team membership is cached for 24 hours, so a
recently-added reviewer's marker is ignored until the cache expires -- which looks exactly
like a marker that was written wrongly.

### The `QA +1` bar has a second clause, and it is the one that does the work

*"No 🔴 outstanding that this aspect raised"* is necessary and not sufficient. The other
clause:

> **The PR's core claim is covered by a test committed on the branch** -- not by one QA wrote
> and ran.

**Withhold the `QA +1` until a test covering the core claim is committed.** A PR whose central
behavior is verified only by a local run has shipped a fix plus a promise: the next refactor
reopens the bug with every check green. **This is the one place a strong local result argues
against a `+1`** -- the more decisively QA's test went red on base, the more clearly it shows
a real regression risk that nothing on the branch is watching.

The two clauses interlock: a gap on the core claim is
[🔴 by construction](aspects/qa-review.md#7-draft-each-finding-as-a-terse-labeled-pair), so it
holds the sign-off through the first clause as well. If you find yourself with a 🟡 core-claim
gap, the severity is wrong, not the bar.

> [!IMPORTANT]
> **The invoker may override it at Gate 2, with a stated reason that posts.** Every other bar
> in this skill is walkable and this one is no different -- they own the sign-off. What is not
> allowed is overriding it silently:
>
> - **Raise it explicitly** rather than letting a `+1` appear over an uncommitted core-claim
>   test. *"The concurrent-refresh case is verified only by my scratch test — that normally
>   holds the `+1`. Override, or hold it until they commit one?"*
> - **An accepted override downgrades the finding to 🟡, and the downgrade is visible.** It has
>   to: the first clause is *"no 🔴 outstanding that this aspect raised"*, so leaving the gap at
>   🔴 posts a **GRANTED** — QA +1 row above a comment reading `_Blocks: my QA sign-off._` --
>   a review that contradicts itself on its most consequential line. After a genuine override
>   blocks no sign-off, so 🟡 is the accurate tier and
>   [the existing normalization](workflow.md#5-reconcile) already covers the mechanics.
>
>   **This is not the suppressed-marker case and does not weaken it.** Suppression is a
>   *capability* limit -- nobody on this pass can grant the sign-off -- and demoting a 🔴 on
>   that basis is forbidden, because the blocker outlives the pass. An override is a *judgment*
>   by the person who can grant it. Those are different, and only the second changes what the
>   finding blocks.
> - **The reason goes on QA's verdict line, unfolded**, in the invoker's terms:
>   `Core-claim coverage rests on a local test; committing it is TD-003.` A reader has
>   to be able to see that the strongest clause was waived. The `QA +1` string itself
>   stays in the GRANTED table row only.
> - **It is its own yes.** [The fast path](gates.md#6c-the-fast-path-is-the-invokers-to-invoke) cannot blanket-approve
>   it, exactly as it cannot blanket-approve the sign-off itself.

### A blocker from one aspect does not sink another aspect's sign-off

This is the one thing combining genuinely complicates, and it needs saying plainly
because it contradicts the single-aspect bar as literally written. That bar is *"no 🔴
outstanding; a blocking finding and a sign-off **in the same review** contradict each
other"* -- which held when every 🔴 in a QA review was QA's. Now a code review 🔴
can appear in the same review whose leading Sign-offs table grants the QA sign-off.

**The bar becomes per aspect: no 🔴 outstanding *that this aspect raised*.** A code
review blocker does not hold the `QA +1`, because QA vouches for observed behavior and
the code review blocks on the code. That answer has not changed -- what changed is that
"different reviews" is no longer available as the reason, so attribution has to carry it:

- **Every 🔴 carries its `_Blocks:_` line.** Already mandatory once more than one aspect
  ran; in a combined review it is the only thing distinguishing whose sign-off is held.
- **Each verdict line owns its own blockers**, and says so. *"Not approving — TD-001 is a
  panic on the empty path"* next to *"all four toggles verified"* is coherent, and the
  `COMMENT` event corroborates the first half. The same two sentences with no aspect
  named read as self-contradiction.
- **Raise it at Gate 2 rather than discovering it at post.** A pass that will post a
  blocker and a sign-off together is worth one sentence of confirmation, because it is
  the shape most likely to look wrong to the author.

> [!IMPORTANT]
> **Those three are guided mode's, and [auto mode](../SKILL.md#explicit-auto-mode-activation)
> replaces the first two.** No 🔴 carries a `_Blocks:_` line there at all
> ([the rule below](#which-sign-offs-a-comment-blocks)), and an auto verdict line
> **states aspect results and code blockers as facts, never a first-person sign-off posture.**
> Write *"AUTO-001 is a panic on the empty path; three toggles unverified"*, not *"Not approving"*,
> *"withholding the QA sign-off"*, or *"cannot sign off until this lands"*. Each of those
> reports a decision the invoker never made, because no human was at any gate to make it --
> so the phrasing that reads as honest attribution in a guided review fabricates one here.
> The Sign-offs table carries the withheld status; the verdict line carries the findings.

### Who can grant which sign-off

| Sign-off | Self-grant | On your own PR |
|---|---|---|
| Code review approval | Forbidden by GitHub | Event is `COMMENT` |
| `QA +1` | **Repo-dependent** | Detect the setting if discoverable, else ask; **default to withholding** |
| `security +1` | **Never** -- the tooling discards a marker from anyone who authored a commit on the PR | Always suppress |

**`security +1` has a second gate the other two do not: who you are.** It counts only from
a trained security reviewer on the tooling's list, and a marker from anyone else is ignored
-- so the pass must know the invoker's status before it drafts one. [Settled at
setup](security-selection.md#can-the-invoker-grant-the-sign-off-at-all), checked against
`security-reviewers-p`, asked once if that is inconclusive, then remembered.

An untrained invoker still gets a full security review; they just get no marker. Say that
once, in the closing message -- **not on the PR**, where "I'm not qualified to sign this
off" is noise the author cannot act on.

> [!IMPORTANT]
> **When in doubt, withhold the marker and keep the work.** The failure modes are not
> symmetric. Posting a sign-off the tooling ignores puts a satisfied-looking
> requirement on the PR that is not satisfied -- a false claim. Withholding one the
> repo would have accepted is friction and nothing more.
>
> The withheld case still posts the evidence table and the verdict. Only the literal
> `QA +1` string is held back -- the Sign-offs table shows **WITHHELD** and names why,
> without writing the marker -- and it stays one occurrence per body when granted.

A self-run security review is **advisory only** and has to say so, or a reviewer
skimming the PR sees a security review and assumes the box is ticked.

Repo-level answers like the self-QA setting are stable and say nothing private about
anyone's code, so record them once and reuse them.

#### `security +1` is read by a tool, so its rules are exact

The other two markers are read by people and by release tooling that is forgiving. This one
is matched by Raven, and five of its rules change what posting has to do:

| Rule | Consequence |
|---|---|
| Matches `security\s*\+1`, **case-insensitively, anywhere in the body** | **Never write the string except to grant.** A sentence saying the sign-off is *withheld* grants it. See below |
| Read from issue comments **only when unedited**, and from reviews only in state `APPROVED` or `COMMENTED` | Grant it in the review body. A `REQUEST_CHANGES` body is never read, and [the in-progress comment](../SKILL.md#post-the-in-progress-comment) gets edited later, so it must never carry it. The unedited rule is **comments only** -- so [the identifier PUT](#the-ones-you-are-posting-get-linked-after-posting) is safe on a review body carrying the marker |
| Must postdate **every** commit | Commit-scoped by construction -- more strictly than an approval, which persists until dismissed |
| Discarded if the granter authored any commit on the PR | The self-grant rule, and it is mechanical rather than conventional |
| `gha-security` stays red until it re-runs, and **nothing you post triggers it** | [Offer the re-run](#a-granted-security-marker-does-not-unblock-the-merge-on-its-own). Otherwise a correctly granted sign-off reads as having failed, and the merge stays blocked |

> [!WARNING]
> **A trained reviewer cannot mention the marker in passing.** Because the match is
> case-insensitive and unanchored, any comment of theirs containing the phrase grants the
> sign-off -- including *"this needs a `security +1` from someone else"*. Raven goes green,
> Rosie clears the merge block, and nothing was reviewed. **The failure is silent and it
> points the wrong way**, which is why the one-occurrence rule is mechanical here and not
> just a style rule.
>
> In any text that could reach the PR, write *"the security sign-off"* or *"the marker"*.

**Detecting the self-QA setting: say what you actually observed.** The available
evidence is usually merged PRs carrying the author's own `QA +1`, and that shows the
merge *was not blocked* -- which is not the same claim as the release tooling counting
a self-QA. It is also consistent with nobody having enforced it.

Report it as what it is -- *"three of your PRs merged on your own `QA +1`, so it is at
least not blocked here"* -- rather than as *"self-QA is accepted."* Good enough to
proceed on, and the distinction is what stops a withheld-by-default rule from being
quietly overturned by weak evidence. If the only evidence is a single PR, or the
release tooling configuration is not in the repo, **withhold and ask.**

### On your own change, default to not posting

The point is to fix things, not to document that you found them. A review listing 25
findings you have already fixed is noise your reviewers have to read. Treat the
curation walk as the deliverable and **offer** posting rather than defaulting to it.
The no-review choice is **Do not post a review; retract or delete the in-progress
comment so it no longer says a review is coming** — not a pointer, not a new comment,
and not "I'm done reviewing."

Sign-off markers are suppressed or conditional per the table above.

**This default is guided mode's and does not survive
[auto mode](../SKILL.md#explicit-auto-mode-activation)**, which posts on the invoker's own PR
like any other: there is no walk to hand them instead, so the review is the only record the
pass leaves. Nothing is granted on that review in any case, so the suppression rules above
have nothing to bite on.

### Severity, and the aspect label

**Three tiers, and they supersede the scales in both single-aspect skills.**
Full definitions in [the contract](aspect-contract.md#severity); the short form:

**🔴 🟡 🔵, highest to lowest** -- which is also colour order. That is the sort
order everywhere a slate, a
table, or a walk is severity-ranked.

| | Tier | Blocks? |
|---|---|---|
| 🔴 | Blocking | **Yes** -- a sign-off you would otherwise grant |
| 🟡 | Non-blocking | No. Worth acting on, now or in a follow-up; the author may decline. Most real findings land here |
| 🔵 | Info | No. FYI, a question, or a nit; **lowest, because no action is necessarily wanted** |

**Only 🔴 blocks anything.** A reviewer may still withhold a sign-off over a 🟡 or a 🔵 by
naming it at [6f](gates.md#6f-withhold-reasons-then-post). That is a *hold*: it shows only in
the Sign-offs table and changes neither the finding's tier nor its comment. An aspect
proposing 🔴 with an empty `blocks` field gets
corrected to 🟡 -- but `blocks` means *would hold that sign-off, whoever grants it*, so a
sign-off this pass cannot grant is still blockable. **Never demote a 🔴 because the marker
is being withheld**; withholding it is the consequence, not a reason the finding was
weaker. Two consequences elsewhere: the ratchet keeps only 🔴 on unchanged code,
and the `QA +1` bar reads *no 🔴 outstanding in that review* -- 🟡s do not hold it.

**🔵 sits at the bottom because no action is necessarily wanted**, not because it is
unimportant, and it runs in several directions: asking for information -- *"why this?"* --
offering it, like a pre-existing gap the author should know about, and cosmetic nits.
**A comment that asks for a change that matters -- behavior, a missing test, a design to
reconsider -- is 🟡 at least.** The distinction the author reads off the icon is *do I have
to do something*, and 🔵 is the tier where the answer is not necessarily yes, so nothing in
it may need a change.

### Finding identifiers

**Every posted finding carries an identifier -- your initials and a zero-padded number
-- and the label of the comment that opens its thread leads with it:**

```
🔴 **TD-001 · Finding(CR):** Return early when `in` is empty, don't index `in[0]`.
🟡 **TD-002 · Gap(QA):** No CI case covers the empty range list.
```

The identifier is a short handle a human can speak, grep, and put in a commit message:
*"TD-003 fixed, TD-005 is deliberate."* GitHub's own permalinks cannot do that -- they are
opaque numbers nobody says out loud.

**Use initials-IDs in guided mode, `AUTO-` in auto mode -- never `F1`, `F2`, …** Bare
`F`-numbers are not a namespace: two reviewers collide, and they do not say whose
finding it is. Dismissals take the same shape -- a prefix and a number, no letter in
between.

**The initials are the invoker's**, taken from their GitHub handle -- `tomdeering-wf` gives
`TD`. This matches the convention `people/kaitlyn/skills/finding-format.md` established
for `KC-###`, so a PR reviewed by two people might carry `TD-001` and `KC-002`: the
initials identify the reviewer, while the number is unique across the PR.

**Auto mode is the exception.** New findings and dismissals there use the prefix `AUTO`
(`AUTO-001`), never the invoker's initials -- the invoker barely produced them. Numbers
stay PR-wide, so if `TD-001` already exists the next minted id is `AUTO-002`. A match
on an existing thread still adopts that thread's identifier. When the matched thread has
no identifier, mint the next id for that mode and lead the reply with it.

**It does not replace `Finding` / `Suggestion` / `Impact`.** Those words tell the author what
is wrong, what to do, and why it matters. Gap / Defect remain QA's specialized pairs for
now. The label carries identifier, Finding, and aspects -- that is the ceiling.

**The icon stays the first character of the comment.** The identifier lives inside the
label, never on a line above it: two glyphs competing for first position is what makes a
long review unscannable, which is why
[the aspects forbid](aspects/code-review.md#4-severity) anything preceding the icon.

**All of this is the shape of a comment that opens a thread.** A reply into a thread that
already carries the identifier is [a different shape](#a-reply-restates-none-of-this),
because everything above it is one scroll up.

#### Assign them at posting, not on the slate

Findings get identifiers **after curation, as the review is assembled.** Not on the
Gate 2 slate.

The reason is the prune bar. Aspects return everything, you prune to about a dozen, and
curation cuts further -- so identifiers handed out before that produce a posted sequence
like `TD-002, TD-009, TD-014, TD-023`, where every gap is a question the author cannot
answer.

The walk does not need them: it has row numbers, and *"drop row 4"* works because that
conversation is ephemeral. **Print the mapping once before posting** --
`row 1 → TD-001 · row 4 → TD-002 · row 7 → TD-003` -- so the walk stays referenceable
afterwards.

**Dismissals draw from the same sequence as live findings.** They are worth a handle for
the same reason findings are -- *"TD-002 fixed, TD-004 on the dismissed block I disagree
with"* -- and they take the plain initials-number shape, not a `D`-marked variant of it.
Every issue gets a distinct number whether it is posted inline or recorded in the
dismissed block.

#### Initials name the reviewer; numbers are PR-wide

The initials preserve authorship, but they do not create separate counters. If `TD-001`
already exists, Kaitlyn's next issue is `KC-002`, not `KC-001`. Before assigning IDs,
scan every author's inline comments, summary bodies, dismissed blocks, and replies for
initials-number identifiers and continue above the highest numeric suffix.

**What it does not remove is two reviewers raising the same finding twice.** That is the
duplicate the author pays for, and it is worse with identifiers than without, because now
the same defect has two names.

> [!IMPORTANT]
> **First reviewer wins.** A finding keeps the identifier given by the first reviewer to
> raise it. If someone else already raised yours, **reply on their thread and refer to
> their identifier** -- do not mint your own for the same defect.
>
> This is the same action [the pre-post re-read](workflow.md#re-read-the-pr-immediately-before-posting)
> already requires for its own reason: reply, never open a second thread on one line.
> Identifiers make it cheaper to get right and more visible when you get it wrong.

The same cross-author scan also catches duplicates: **read the PR for findings that match
yours, and adopt their identifier when one does.** A matching issue keeps the first
reviewer's identifier; a new issue gets the next PR-wide number with your initials.
When a matching thread has no identifier (common for Bugbot and Copilot), mint the next
id for that mode and lead the reply with it.

Three consequences:

- **The sequence is per PR and never restarts.** A re-review continues above the highest
  number used by any reviewer, so a thread keeps its identifier through every round.
  Recover it by reading the PR rather than storing it -- nothing here keeps durable state
  about the PR.
- **One sequence across reviewers, aspects, live findings, and dismissals.** A merged
  finding spans code review and QA, and every issue draws from the same counter.
- **Reference someone else's finding by their identifier**, as link text once you have the
  URL: `Same as [KC-004](https://github.com/…#discussion_r456)`. Never `[here](url)` -- the
  identifier *is* the anchor.

#### Every reference to a finding is a link, and backticks are not one

**A reference to a finding by identifier renders as a link whose text is the bare
identifier** -- `[TD-001](https://github.com/O/R/pull/9061#discussion_r123)`. Not
`` `TD-001` ``, and not `` [`TD-001`](url) ``.

Backticks are the trap, because everything around an identifier legitimately wears them
-- `merge.go:88`, `spec`, `mergeRanges`. A reference picks them up by proximity, comes out
preformatted, reads as deliberate house style, and is then the one token on the page a
reader cannot click. **A backticked identifier is an unlinked identifier.** Where a URL
exists, spend it.

Which occurrences have a URL is the whole decision:

| Occurrence | Links to |
|---|---|
| A finding **this** review is posting, referenced from the summary body | Its inline comment's `html_url` -- but **only after the POST**, see below |
| A finding of yours from an **earlier round**, referenced anywhere | Its existing comment's `html_url`. Already on the PR, so it links in the first call |
| **Another reviewer's** finding -- `Same as [KC-004](…)` | Their comment's `html_url`. Also already posted, also links in the first call |
| A **dismissal from an earlier round** | The review body carrying it, `#pullrequestreview-<id>`. Say it is a dismissal in the surrounding clause -- the number alone does not distinguish it from a finding |
| **This review's own dismissed block** | **Nothing. Stays backticked** -- no comment exists behind a dismissal |

**The identifier is the anchor, so it is the link text.** Never `[here](url)`, and never
`the [comment](url) for TD-004` -- that is
[the one-word-noun rule](aspects/code-review.md#link-every-reference-to-another-comment-or-thread)
misapplied. An identifier outranks the noun, because it says *which* finding without
the reader hovering.

##### The ones you are posting get linked after posting

A review posts as one request, so the body cannot link to comments that do not exist yet.
Write those references **bare** -- not backticked -- post, collect each new comment's
`html_url`, then `PUT` the body with the identifiers turned into links.

Bare matters because the pre-`PUT` body is what survives if the `PUT` fails: a bare
`TD-001` is one substitution away from a link, where a backticked one has to be found and
unwrapped first.

**The `PUT` reaches the summary body only.** An inline comment that references another
finding in the same review keeps it bare and stays that way -- a second round of `PUT`s
across the comments buys a link the reader is already scrolling past. References from an
inline comment to a finding that *already* exists still link, in the first call, like
everywhere else.

**Commands, the check that catches a missed reference, and the failure mode in
[`posting-to-github.md`](posting-to-github.md#linking-the-identifiers-after-posting)**, read at
step 7. Not repeated here.

#### The label names the aspects that contributed

**Finding** carries which aspect(s) found it -- `Finding(CR):`, `Finding(QA):`,
`Finding(CR,QA):` (and Gap/Defect while QA still uses those first labels). It tells the
author whether one lens or two landed on this.

- **You own the merged set.** Aspects report their own single aspect; when you merge two
  findings, the annotation becomes both, in a stable order: `CR` before `QA` before `SR`.
- **Drop it entirely when only one aspect ran.** `Finding(CR):` on every comment of a
  code-review-only pass is noise.
- **Only on Finding** (or Gap/Defect while those remain). `Suggestion:`, `Impact:`,
  `Repro:`, `Risk:` never carry an aspect tag.
- **The icon still comes first.** The annotation goes inside the label, which leaves the
  priority glyph as the first character of the comment -- the rule that keeps a long
  review scannable.

#### A reply restates none of this

**A reply into a thread that already carries this finding's identifier is the finding
text, then Suggestion and Impact.** No icon, no identifier, no aspect tag -- the thread
supplies all three, one scroll up, and a fourth round that opens
`🔴 **TD-001 · Finding(CR,QA):**` for the fourth time has spent its most prominent line
telling the reader something they were told three rounds ago. **When the matched thread
has no identifier,** mint the next PR-wide id for that mode and lead the reply with it
(`**AUTO-003 ·**` / `**KC-004 ·**`); icon and aspect tag still stay off.

````
Removing the host passthrough exposes that Compose cannot find `jobrunr.env`.

**Suggestion:** Point `env_file` at `compose/configuration/content-management-service/jobrunr.env`, relative to wk-local's base Compose file.

**Impact:** `required: false` silently ignores the missing file, so CI starts CMS without the license and trash remains `PENDING_TRASH`.
````

**Two things return, and each is keyed on a change the reader cannot see any other way:**

| Return it when | What it looks like |
|---|---|
| **The severity moved** | Lead with the new icon and say which way in the first clause: `🔵 Downgrading — the crash is fixed; the retry gap is now cosmetic` |
| **The set `_Blocks:_` names changed** | Restate the whole line: `_Blocks: my approval, my QA sign-off._` -- it now holds a sign-off it did not hold last round |

Both are worth their line precisely because they are rare. **When every reply opens the
same way, the one round that changed something is invisible** -- which is the cost the
repetition was hiding, and the reason dropping it buys more than the two lines it saves:
a round is supposed to read as narrower than the last one.

**The identifier does not come back even when the icon does.** The thread is the
identifier's home for as long as it is open, and that holds on another reviewer's thread
too: you [adopted `KC-004` rather than minting your own](#initials-name-the-reviewer-numbers-are-pr-wide),
and their opening comment is already carrying it. What still links is every reference
*from somewhere else* -- the summary body, a count line, another thread -- because there
the identifier is doing the work of saying which finding.

**This is your trim, not the aspect's omission.** An aspect drafts one comment and does
not know whether thread triage will land it as a reply, so its `draft` arrives icon-first
and correct; cutting the prefix is one of
[the normalizations](workflow.md#5-reconcile) rather than the rewrite
that rule forbids. Do it before Gate 2, so the walk shows the reply as it will actually
post.

### Which sign-offs a comment blocks

On the comment, as a trailing italic line -- that is where the author decides what to
fix:

````
🔴 **TD-001 · Finding(CR,QA):** Return early when `in` is empty, don't index `in[0]`.

**Suggestion:** Empty check at top of `mergeRanges`; none of the three `connections/` callers guarantee a non-empty slice.

**Impact:** `mergeRanges(nil)` panics -- `syncAll` hits it on documents with no linked ranges.

_Blocks: my approval, my QA sign-off._
````

- **Say "my".** The line knows about *your* sign-offs, not the PR's merge state.
  Another reviewer may not be blocked at all, and a bare `_Blocks: code review._`
  reads as authoritative about the PR when it is not.
- **Mandatory on every 🔴 once more than one aspect ran.** When exactly one aspect
  ran, leave it off -- there is nothing to disambiguate and single-aspect output
  should look like it does today.
- **On a reply, only when the set it names changed.** Restating an unchanged
  `_Blocks:_` line is the repetition [a reply drops](#a-reply-restates-none-of-this);
  restating a changed one is the whole reason the line exists.
- **Never on anything below 🔴.** Only 🔴 blocks, so a `_Blocks:_` line on a 🟡 is a
  contradiction, not an emphasis.
- **No aspect tag in front.** The priority icon stays the first character.

**On your own PR, keep the line and change what it says.** You cannot grant any of
them, so `_Blocks: my approval._` is meaningless at best and at worst reads as *the
author withheld approval*. Use:

`_Blocking — fixing before I request review._`

**A security 🔴 gets its own version, because the blocker outlives you.** *"Fixing before I
request review"* is true of an approval you were never going to give yourself; it is wrong
for a marker that **no author can ever grant**, since the next reader has to know a trained
reviewer is still owed. Use:

`_Blocking — needs a security reviewer's sign-off, not mine to give._`

Same on someone else's PR when the invoker is untrained: name what is owed rather than
implying you withheld it.

**The `_Blocking` line earns its place beyond self-discipline:** if review gets requested
before everything is fixed, it tells the next reviewer *already seen, on the list*. Resolve
your own threads once the code addresses them.

**In [auto mode](../SKILL.md#explicit-auto-mode-activation), omit the line from every finding.**
Not just the held contradiction -- every one, at every severity, and none of the guided
substitutes above stands in for it either. The line's whole subject is whose sign-offs are
blocked, and an auto pass holds none: `_Blocks: my approval._` on a review the invoker never
read attributes a withholding to them that they never performed, which is the same failure the
own-PR rule exists to prevent. **There is no replacement phrase**, because every honest one
would be a claim about a sign-off nobody was in a position to give. The severity icon still
carries the importance, and the Sign-offs table already says all three are withheld and why.

### The evidence table

QA reports cell values; **you compute the formatting.** Bold the cells that owe
something: a bold `How` for every value except `CI <TestName>`, a bold `Result` for
`fail`, `flaky (n/m)`, and `not run`, and bold on the verdict rather than on any
provenance annotation (**`fail`**`` @ 8f31c02``).

> [!IMPORTANT]
> The failure mode is asymmetric. **A cell that should be bold and is not reads as
> settled**, which is the direction that misleads. The bolding is mechanical --
> derived from the cell values -- so never ask an aspect to report it, and never skip
> computing it.

**And to security's coverage table**, which is the same kind of object: bold `Not settled`,
`Confirmed`, and `detail routed off-PR`. It sits inside a fold under a granted sign-off,
which is the worst place for an unsettled row to read as a settled one. Also carry through
whose claim an outcome is -- `Ruled out — per invoker, not verified` is a weaker statement
than one the aspect established, and dropping the qualifier turns an assertion into
verification.

#### The summary line may only claim one commit when there is one

`All at `8f2f0be`` is the right form on a first pass, where every row was verified against
the reviewed head. **On a re-review it is usually false**, because
[the evidence ratchet](re-review.md#the-evidence-ratchet) carries rows forward at the commit
they were verified at rather than re-running them. Then the line states the split:

```
Evidence — 21 cases: 20 pass, 0 fail, 1 not run · 11 CI-backed, 9 local, 1 by inspection.
18 at `d4e5f6`, 3 carried from `8f31c02`.
```

- **Never collapse mixed provenance into one sha.** It is the cheapest false claim available
  in this format: the table looks like a fresh full pass, and the thing that would have told
  the author otherwise is the annotation you dropped.
- **A carried row is plain, not bold.** It is a settled `pass`, and bolding every carried row
  on a long-lived PR would make most of the table bold and destroy the mechanism above. The
  sha in the cell carries the disclosure instead.
- **Bold the verdict, never the annotation** -- **`fail`**`` @ 8f31c02``, not
  **`fail @ 8f31c02`**. The sha is provenance; it is not what is unsettled.
- **Name any row carried more than one round on the verdict line**, not only in the table.
  Evidence about a commit four pushes old is something the author should see without opening
  a fold, on the same reasoning that puts every `fail` and `not run` on the verdict line.

#### Past eight rows, fold the settled ones

The table is the deliverable, so it always posts in full -- but "in full" does not mean
"all expanded." A twenty-four-row table pushes everything else out of view, and the
format was tuned for five to ten rows.

**Split it by what the bolding already tells you:**

- **Visible: the summary line, and every row that owes something** -- every `fail`,
  `flaky (n/m)`, `not run`, and `local scratch test` row -- **while that set stays under
  about five.** These are the rows a sign-off has to answer for.
- **Past five, fold them too**, with the counts in the fold's `<summary>` so they are still
  visible. Thirteen unsettled rows in the body defeats the fifteen-line target on its own.
  A nested fold for the settled rows inside the outer one is fine; the no-nesting rule
  applies to the dismissed block, not here.
- **Folded either way: the settled rows.** `pass` on a `CI <TestName>` row is a row nobody
  needs to read; it needs to *exist*, so the count is honest and the coverage is auditable.

> [!IMPORTANT]
> **Whatever gets folded, every `fail` and every `not run` is named on the aspect's verdict
> line.** A summary reading `22 pass, 1 fail, 1 not run` with the fail behind a click is the
> [bolding asymmetry](#the-evidence-table) one level up: the body reads as settled while
> something is not, and on a review that granted a `QA +1` it reads as swept aside.
>
> One clause each is enough -- *"the Dart absent-field case fails, which is inherent to
> null-safe generation"*. If a red result was judged not worth acting on, that judgment is
> the single most valuable thing in the table and it belongs where the author sees it
> without opening anything.

```
Evidence — 24 cases: 22 pass, 0 fail, 2 not run · 13 CI-backed, 8 local scratch, 1 by
inspection. All at `8f2f0be`.

| Behavior | From | How | Result |
|---|---|---|---|
| Full stall end-to-end through real SQS | PR | **not run** — needs localstack SQS | **not run** |
| ...the other rows that owe something...  |

<details><summary>13 settled rows — CI-backed, all passing</summary>

...the pass/CI rows...

</details>
```

**The summary line must still account for every row**, folded or not. It is the only
place the totals appear, and a count that does not match what is in the two tables is
worse than a long table.

#### A check still running does not hold the sign-off

**`not run — pending CI` is a legitimate row under a granted QA sign-off.** Note pending CI
on QA's verdict line -- the conventional wording -- and grant the sign-off in the table:

```
| QA | **GRANTED** — QA +1 |

QA: all four toggles verified (pending CI — acceptance suite still running).
```

The reason this is honest rather than optimistic is that **the release tooling refuses the
merge if a cited check subsequently fails.** The sign-off is not claiming the check passed;
it is claiming everything QA verified, and deferring the rest to a gate that will actually
hold. Withholding the sign-off for a check the tooling already enforces buys nothing and costs
the author a round trip.

**This satisfies [the QA bar](aspects/qa-review.md#evidence-is-not-coverage) rather than
bending it.** That bar wants every
testable claim in the stated intent to have a *passing* row, and a matrix that plans to
settle a case via `CI <TestName>` has not settled it while the check is queued. Read the
clause as asking whether the claim is *covered by something that will hold* -- a committed
test whose check gates the merge qualifies, whether or not it has finished yet. The clause
exists to stop a `+1` resting on an untested claim, and a queued check is not that.

**It is also not the conditional sign-off the skill forbids.** *"QA sign-off once the migration
cases are covered"* claims something not yet true. A **GRANTED** — QA +1 row with *(pending CI)*
on the verdict line claims what was verified and names what is outstanding -- which is
scope, and scope has always been allowed.

**This is not a general excuse for an unrun row, and the distinction is the whole rule:**

| Row | Holds the `+1`? |
|---|---|
| A check that **exists, is queued or running, and gates the merge** | **No.** Cite it and sign off |
| A case nobody attempted -- needs an environment, needs the invoker, ran out of time | **Yes**, until it is attempted or excused. Nothing will catch this one later |
| A case **CI does not cover at all** | **Yes.** That is a Gap, not a pending check. "CI probably covers it" is not pending, it is unverified |

So: name the specific check, confirm it gates the merge, and never launder an unattempted
case into `pending` because a check with a similar name happens to be running.

**The reason a `not run` row was not run belongs in its cell, not in a paragraph below
the table.** A cell reading `**not run** — needs localstack SQS and a run-batch fixture`
is complete; a paragraph restating it is the body prose
[the body order forbids](#body-order). Same for a `local scratch test` row and its ask:
the ask is an inline comment, and the cell points at it.

### The considered-and-dismissed block

One collapsed block in the summary body, holding what was weighed and not pressed:

`````
<details><summary>Considered and not pressing — 4 items</summary>

- `TD-004` `merge.go:88` 🟡 (`spec`) — retry on 429; the existing 5xx retry absorbs the observed cases
- `TD-005` `sync.go:140` 🟡 (`answered`) — held pending the `mergeRanges` refactor thread
- `TD-006` `ranges.go:20` 🔵 (`preexist`) — pre-existing nil path, not from this change
- `TD-007` `doc.go` 🔵 (`wontfix`) — naming inconsistency, author's call

</details>
`````

Making the record **visible** is what solves the problem rather than relocating it.
Nothing has to be stored anywhere: it travels with the PR, any later session can
fetch it, and it inherits the review's `Commit:` line, so every entry carries the
commit it was judged against for free.

**It is not a list of everything omitted:**

| Why it was omitted | On the block? |
|---|---|
| Considered, judged acceptable or not worth doing | **Yes.** The author benefits from knowing it was weighed |
| The finding was wrong | **No.** A false positive is noise, and listing several makes the review look sloppier than saying nothing |
| Irrelevant, out of scope, not worth the author's attention | **No** |

**Default the bucket by severity** rather than adding a question per row: an omitted
🔴 or 🟡 is a block entry unless it was simply wrong; an omitted 🔵 is not. Ask
only when the default looks wrong.

**Name the reason with a code**, from the set `people/kaitlyn/skills/finding-format.md`
established -- `wrong`, `dup`, `answered`, `preexist`, `noscope`, `spec`, `fixed`,
`wontfix`. It makes the block greppable and it forces the distinction the buckets above
depend on: `wrong` never appears on the block, because a false positive is noise. The
other seven are all legitimate entries.

```
- `TD-004` `merge.go:88` 🟡 (`spec`) — retry on 429; the existing 5xx retry absorbs the observed cases
- `TD-005` `ranges.go:20` 🔵 (`preexist`) — pre-existing nil path, not from this change
```

Five rules keep it from bloating the review:

- **Always last, directly above the footer.** Least actionable content, furthest from
  the verdict.
- **Never merged with the non-inline findings fold.** Those are live and want action;
  burying them among dismissals is worse than carrying an extra fold.
- **One line per entry** -- identifier, location, icon, reason in a clause. No Finding/Suggestion/Impact structure,
  no nested folds. **If an entry needs a paragraph it was not a dismissal, it was a
  finding.**
- **Each review carries only its own round's dismissals**, never a cumulative
  restatement. A later session reconstructs the record by reading the earlier reviews.
- **Past roughly eight entries, raise it during curation instead of posting it.** A
  round that dismissed a dozen findings is telling you the aspects were too noisy, and
  that fix is upstream.

**Contingent findings live here too.** "Held pending the `mergeRanges` thread" is an
honest, useful line, and it stops a contingent finding resurfacing in round 2 from
reading as drift -- it was on the record all along.

**It does not overlap the coverage fold.** Coverage says *this area was examined and
nothing was wrong*; the block says *this specific finding was weighed and dropped*. An
item that could sit in either goes in coverage, which is shorter and less pointed.

#### Invoker inquiries in coverage, evidence, and the footer

A terminal inquiry outcome records in existing artifacts — never in a fourth content fold
or a timeline comment.

```
Invoker inquiry `IQ-1` — batch callers bypassing `authorizeScope`: ruled out in the coverage fold; read `BatchService` and all three call sites, which enter through `authorizeScope`.
```

- A `clear` CR or scoped inquiry contributes one clause like the example to the
  existing coverage fold.
- A `finding` outcome does not repeat its conclusion in coverage; the finding is
  the result.
- A selected QA inclusion is represented by its evidence row.
- A selected SR inclusion is represented by its row in the **complete** validated
  threat-model `## COVERAGE` table (stored table replaced with the worker's returned
  complete version).
- A `not-settled` **selected-aspect** row stays bold and makes that aspect's
  sign-off ineligible under the existing bar — **code approval** for CR, **`QA +1`**
  for QA, and the **security marker** for SR — in the coverage/evidence row, footer,
  and closing gate.
- A `not-settled` scoped inquiry remains visibly unsettled but blocks no unselected
  aspect sign-off.
- Inquiry text containing security-sensitive withheld detail follows the narrower
  security disclosure rule.

Inside the existing footer fold, add an `**Inquiries:**` line only when at least
one inquiry ran:

```
**Inquiries:** `IQ-1` CR clear · `IQ-2` security scoped, clear (no security-review or sign-off claim)
```

A scoped inquiry does not mean the aspect ran. Keep `**Aspects:**` unchanged and
authoritative for full aspects. This is a footer line, not a fourth content fold and
not a timeline comment.

#### Reading someone else's block

The one mechanism here that suppresses *other reviewers'* duplicate findings rather
than your own drift.

| Rule | Why |
|---|---|
| **Read it to avoid re-deriving, not to defer** | A dismissal is someone's judgment, not settled fact. If you would raise it anyway, raise it |
| **Reference their entry when you disagree** | Otherwise it reads as not having read the page |
| **Raising something *you* dismissed needs the unresolve bar** | Say so, and say what changed |
| **Coverage is partial** | Only reviewers running this skill have one, so absence means nothing at all |

### Sign-offs come first

The review body opens with an unfolded **Sign-offs** table -- the first unfolded content,
before any aspect verdict line:

| Aspect | Status |
|---|---|
| Code review | **WITHHELD — TD-001 blocks approval** |
| QA | **GRANTED** — QA +1 |

Security review is skipped for this post — no Sign-offs row, no verdict line (see footer).

Every aspect **in this posting moment** gets a row — and only those aspects. An aspect
held entirely or skipped for this pass **omits its Sign-offs table row** as well as its
verdict line, findings, and sections. Status is visibly **GRANTED** or **WITHHELD**,
followed by a short reason when withheld. The table must agree with the [consent
ledger](gates.md#6e-the-closing-gate-approvals-and-post-or-inquire) from Gate 2 -- or, in auto mode, with the
locked all-`no` ledger that stands in for it, since there was no Gate 2 to record one.

An eligible, otherwise clean sign-off the invoker left unticked posts with **the reason they
gave at [6f](gates.md#6f-withhold-reasons-then-post)** -- never a bare **WITHHELD**, and never
a line that only says it was not selected, which tells the author nothing about how to earn it:

| Reason given | The row reads |
|---|---|
| Findings | `**WITHHELD** — would like TD-003 (timeout is hard-coded) and TD-005 (log level should be debug) addressed first` |
| A note | `**WITHHELD** — *Reviewer's note:* We forgot to test the empty case.` |
| Both | The findings sentence, then the note |

Write the identifiers bare, as everywhere else: [`link`](#the-ones-you-are-posting-get-linked-after-posting)
turns them into links. Each identifier is followed by its slate title, lower-cased and short.
**The note is the invoker's own words, verbatim** except for an escaped `|`. It is their voice
on the page, so do not tidy it. **A hold is not a block**: the findings it names keep their
tier and their comments, no `_Blocks:_` line is added to them, and the comment says nothing
about the hold -- this table is the one place it appears.

An unticked box without **Post or continue**, an empty submit, a question, or an ambiguous
reply remains `undecided` and cannot reach this table or publication.
Capability limits, blockers, and ineligibility continue to use their specific
marker-free reasons.

In [auto mode](../SKILL.md#explicit-auto-mode-activation) every aspect in the posting moment
posts as **WITHHELD — auto mode (informational)** instead, with no per-aspect variation:
the reason is not a blocker and not a decline but the fact that the pass was never eligible
to grant, having had no human at any gate. For the same reason nothing in that review carries
the uncurated disclosure suffix or the footer line that defines it — those record a human
waiver, and no human waived anything. The marker-free rule below applies with full force: a
withheld auto row naming a literal marker grants it exactly as a guided one would.

> [!WARNING]
> **A withheld explanation that names a literal marker performs the grant it denies.** Raven
> matches `security\s*\+1` case-insensitively anywhere in the body; the same risk applies to
> `QA +1`. **WITHHELD** rows and verdict lines use only *"the QA sign-off"* or *"the security
> sign-off"* — never the literal strings.

Literal marker strings appear only in `GRANTED` rows -- exactly once each, in the QA
and Security rows when granted. Never in `WITHHELD` rows, never on aspect verdict lines,
never in folds or the footer.

> [!WARNING]
> **Bold the status word only and leave the marker bare, because a backticked marker is an
> unread marker.** Before Rosie runs the QA or security pattern at all, it splits the body on
> whitespace and requires a token that is *exactly* one of its approval words -- `+1`,
> `**+1**`, `qa+1`, and a dozen more. Any markup touching the `+1` changes the token and the
> merge requirement never sees the sign-off:
>
> | Granted cell | Token Rosie sees | Read? |
> |---|---|---|
> | `**GRANTED** — QA +1` | `+1` | **yes** |
> | ``**GRANTED — `QA +1`**`` | `` +1`** `` | no |
> | `**GRANTED — QA +1**` | `+1**` | no |
>
> So the marker sits **outside** the bold span, with a space either side -- the closing table
> pipe needs its space too, since `+1\|` is not a token either. Same shape for security.
>
> **The approval path is why this is easy to miss.** An `APPROVE`-event body skips the token
> gate, so a backticked marker is read there and ignored on every `COMMENT`-event review --
> which is every QA-only pass and every self-review. Observed on `Workiva/skaardb#76148`: two
> automerge attempts refused with `'QA Review' is False` while a granted QA row sat on the PR,
> and the sign-off counted only once a bare `QA +1` was posted as a second comment.

Aspect verdict lines carry results and blockers only. Code review's grant is the `APPROVE`
event plus its **GRANTED** row, not a body string.

### Body order

Definitive, top to bottom:

1. **The Sign-offs table**, unfolded -- every aspect at this posting moment as **GRANTED**
   or **WITHHELD**, with literal markers only in granted rows
2. **One verdict line per aspect**, in aspect order -- code review, QA, security -- each
   naming its aspect and owning its own blockers. No leading icon. **No `QA +1` or
   `security +1` strings** -- those live only in the table. Code review has no string:
   its line states the verdict, and the `APPROVE` event is the sign-off. In auto mode the
   line states results and blockers only, with
   [no sign-off posture](#a-blocker-from-one-aspect-does-not-sink-another-aspects-sign-off).
   **If the PR description asked reviewers to check something specific, answer it here**,
   on whichever aspect settled it. It is the highest-value line in the review, because it
   is the one thing the author actually asked for. **A verdict answering a real question may
   run to two or three sentences; what it may not become is a section.**
3. **QA's evidence table**, directly under QA's verdict line -- summary line visible,
   [settled rows folded past eight](#past-eight-rows-fold-the-settled-ones). It is QA's
   deliverable, so it sits with QA's verdict rather than among the shared folds
4. Count line, carrying the curation attestation when it applies
5. Thread actions line -- on a re-review, when
   [the pre-post re-read](workflow.md#re-read-the-pr-immediately-before-posting) changed something,
   and when the pass suggested taking a thread to a live conversation.
   *"Dropped my duplicate of `@reviewer-a`'s finding and moved the evidence to their
   thread"* is **one line**. It is bookkeeping the author benefits from seeing, not an
   explanation that needs a paragraph
6. Non-inline findings fold -- live, wants action
7. Coverage fold -- what was examined
8. Considered-and-dismissed block -- weighed and dropped
9. Horizontal rule, then the footer fold

Items 6 through 8 run most-actionable to least, which is the ordering rule that
generalizes if more folds appear.

> [!IMPORTANT]
> **That list is exhaustive. There is no slot for a free-floating paragraph.**
> The failure mode is writing a good, true, well-reasoned paragraph and dropping it into
> the body because it does not fit anywhere else -- and four of those turn a review into
> something nobody reads. Every one of them was worth *saying*; none of them was worth
> the author's unfolded attention.
>
> If prose does not map to a numbered item above, it goes in a fold or it goes. Three
> tests, in order:
>
> | Ask | If yes |
> |---|---|
> | Does the table cell or the inline comment already carry this? | **Cut it.** Do not restate a cell's reason or an inline comment's ask in the body -- the same rule that already forbids re-raising a finding there |
> | Does the author have to act on it? | It is a finding. Post it as one |
> | Is it reasoning behind a judgment? | Fold it, into coverage or the dismissed block |
>
> **Target the body at about fourteen visible lines**, folds counted as one line each — the
> Sign-offs table counts as one line regardless of how many rows it has. **The metric is
> visible lines, not bytes.** A good combined review runs to eight thousand characters with
> eight of them visible; do not "fix" that by deleting fold content. A Sign-offs table, one
> verdict per posted aspect, a count line, a summary line, and four fold summaries is a
> review someone reads in twenty seconds and expands where they care.

**Three content folds is the ceiling** -- items 6 through 8. The footer fold and the
evidence table's settled-rows fold sit outside that count, because neither competes for the
author's attention: one is provenance, the other is an audit trail. If a fourth content
fold ever competes for space, cut the one furthest down.

### The footer

**Write the legend from [the three-tier scale](#severity-and-the-aspect-label), not from
the single-aspect skills' footers.** Theirs carry a fourth glyph and different wording, so
the inherited line mislabels the scale this pass uses:

```
**Legend:** 🔴 blocking · 🟡 non-blocking · 🔵 info — no action necessarily required
**Findings:** finding IDs are references you can quote · visible lines are `Finding` / `Suggestion` / `Impact` · Gap/Defect still used by QA · `(CR)` code review, `(QA)` QA, `(SR)` security review
```

**The `Findings:` line exists because `(CR,QA)` is opaque to the author.** The `Aspects:`
line below names the aspects in words but never connects them to the parenthetical, and an
author meeting `Finding(CR,QA):` for the first time has to guess. One line in a fold, and
the only genuinely undecodable token in the format is gone.

Then one line beyond what the single-aspect skills carry:

```
**Aspects:** code review · QA · security review (skipped — no security-sensitive mechanism touched)
```

**When audit ran**, say so on a `**Tooling:**` line (or Aspects), e.g.
`audit on`, per [`intensifiers.md`](intensifiers.md#closing--footer).


With aspects conditional, the author otherwise cannot tell whether one was considered
and declined or is still coming, and that ambiguity costs them a wait. Four states, and
each needs to be distinguishable:

| State | Footer |
|---|---|
| Ran, posted | `QA` |
| Not applicable | `QA (skipped — docs only)` |
| Selected, held out of this review -- more is coming | `QA (in progress)` |
| Selected, failed | `QA (not run — subagent failed)` |
| Selected, resume failed, fresh dispatch ran | `<aspect> (execute re-dispatched — resume failed)`, or `<aspect> (drafts from a fresh worker — resume failed)` -- any aspect, e.g. `security review (execute re-dispatched — resume failed)` |
| Covered, but not by this pass | `security review (not in this pass — signed off separately)` |
| **Ran, but cannot grant the marker** | `security review (ran — sign-off still needed from a security reviewer)` |
| **Ran, marker withheld over a 🔴** | `security review (ran — sign-off withheld, see TD-002)` |

That last state is security's alone, and it is the one the author most needs. The review
happened and found what it found; the merge is still blocked until someone trained signs
off. `security review` on its own would tell them the opposite.

`(in progress)` is what makes a review that [holds an aspect out](#posting-only-part-of-the-pass)
honest. Without it the author cannot tell a partial pass from a finished one.

#### The `Context:` line carries what the review did not have, as well as what it did

It already names the ticket, the branch and the repo's conventions file. When setup found
one of [the inputs thin](setup.md#1d-thin-inputs-are-derived-around-and-then-said-out-loud)
-- no intent stated in the description, no ticket or no acceptance criteria, no documented
testing steps -- **the same line says which, and what the pass did instead:**

```
**Context:** LK-15361 (no acceptance criteria — cases derived from the description and the diff) · branch `LK-15361-merge-empty-ranges` · repo `AGENTS.md`
**Context:** no ticket key found — reviewed against the PR description alone · branch `add-range-merge` · repo `AGENTS.md`
**Context:** LK-15361 · description does not state the intent — reviewed against intent derived from the diff · branch `LK-15361-merge-empty-ranges`
```

**This is the only place a thin input is mentioned, and it is deliberately not a finding.**
No icon, no identifier, no `Ask`; it is not in the count line and it never becomes an
inline comment. All three are common enough that raising them would put a 🔵 on half the
PRs this skill sees, and the author cannot act on any of them for the change already in
front of you. **What they can do is not do it again, and spare the next reviewer** -- and
in third-party mode this line is the only part of the pass that reaches them at all.

**Say what the pass did, not what the author should have done.** *"cases derived from the
description and the diff"* is a statement about the review; *"the ticket should have had
acceptance criteria"* is a complaint, and it is the form that teaches an author to stop
reading footers.

**On a re-review it states whatever is true this round.** If the author filled the gap, the
clause simply drops -- which is the cheapest acknowledgement available and the reason this
never needs a thread to close.

### Posting only part of the pass

**This section is guided mode's.** It answers what happens when a *human walk* left findings
unreached, and every row below assumes one was underway. [Auto mode has no walk to leave
anything unreached](auto-mode.md#reconcile-prune-audit) -- audit is the curation substitute,
it runs on the full post-prune slate, and every survivor posts. **An aspect is never held in
auto mode merely because there was no human walk over it**; the audited survivor set *is* the
walked/curated set for that pass, and the "unwalked findings nobody waived" row below does
not apply to it.

The unit that gets held is now **an aspect**, not an artifact, and what posts is one
review covering whatever is left:

| Situation | Behavior |
|---|---|
| Every finding for an aspect is walked -- or the invoker waived the walk over the rest ([the fast path](gates.md#6c-the-fast-path-is-the-invokers-to-invoke)) | It goes in this review, the waived findings carrying [the disclosure](posting-to-github.md#the-uncurated-disclosure-suffix) |
| An aspect has unwalked findings nobody waived | **Hold that aspect entirely** — omit its Sign-offs table row, verdict line, findings, and its sections. Never post a subset of an aspect and let the count line imply it is complete. **The disclosure suffix is not an alternative to this**: it records a waiver and cannot manufacture one |
| Every aspect is held | Post nothing. There is no review to make |
| QA's table has unwalked rows, or a standing question is unanswered | **WITHHELD** in the Sign-offs table; no `QA +1` string. QA's verdict line and evidence table can still post |
| QA's only outstanding rows are [checks still running](#a-check-still-running-does-not-hold-the-sign-off) | **GRANTED** in the table with the bare marker; cite pending CI on the verdict line |

Three rules on top:

- **Say what is being held and why**, in one line, before posting anything. *"Posting
  code review; holding QA -- four rows unwalked."* An aspect that silently vanishes reads
  as one that failed, which is a worse claim than an honest hold.
- **A held aspect shows as `(in progress)` in the `Aspects:` footer** -- because from the
  author's side more is coming.
- **A held aspect is not a draft to resume blind.** The delta may move. Re-entering it
  next session re-reads the review state first, like any re-review -- and its findings
  join the *next* review rather than being retrofitted into this one.
