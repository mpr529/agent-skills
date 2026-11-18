# Running and delivering a campaign

How the parent agent keeps going, what it does at the end of each cycle, how it
reads CI, and what it does when a cycle ends.

None of this belongs in a kickoff prompt. Prompt text is unreviewed, changes run
to run, and is invisible to the validator. This file is versioned and testable.

---

## Keep going

**This starts at named plan approval.** Before that gate, the campaign is a
conversation: you ask your questions, you wait, and waiting is the correct
behavior. See [planning.md](planning.md). Nothing in this section licenses
drafting past an unanswered question.

After the gate, run as one long session. Continue until the campaign reaches
`NEEDS_HUMAN`, `BLOCKED`, or `COMPLETE`.

`PROGRESSED` is not a stopping point. It means one slice advanced. Persist the
verified state, select the next dependency-ready slice, and continue in the same
session. Do not stop to report routine progress.

Compaction is not a stopping point either. After the context is compacted,
rebuild the campaign from `WORK.md`, `MIGRATION.md`, `RUN.md`, `DECISIONS.md`,
`REVIEW.md`, the tree, and durable evidence, then continue. `DECISIONS.md` is
where the conversation went, so read it before you ask anything twice.

Protect your own context by delegating:

- source discovery and focused research to a subagent;
- every bounded product edit to exactly one `dart-to-ts-migration-worker`;
- adversarial review to a fresh `dart-to-ts-migration-reviewer` after every
  semantic edit;
- plan review to `dart-to-ts-plan-reviewer`; and
- focused CI investigation when a failure needs digging.

Never run two writers on overlapping scope. You own campaign state, slice
selection, delegation, evidence, git, verification, and reading CI. You do not
write product code.

---

## Passing the repo's guidance to a worker

When the contract lists guidance in `docs.guidance`, every worker assignment
carries those **paths**. The worker reads them itself. Summarizing them for it
would put your reading of a convention into code you did not write, and it would
cost you context you need for campaign state.

**Check for drift before each dispatch.** The plan's `Guidance` section records
the commit each document was read at. Compare that against the file now. A
guidance document that changed after plan approval is a plan-affecting change:
the plan was reviewed and approved against what the document used to say. Record
it as a new decision and ask. Do not let a worker quietly absorb a convention
the approved plan never saw.

The precedence is fixed and worth stating in the assignment: **the approved plan
wins** over a convention that disagrees with it, because the plan was reviewed
and approved and the guidance was one of its inputs.

---

## Branches and the pull request

The campaign branches from `defaultBranch` and runs on `<campaignPrefix><slug>`.
Record that branch in `RUN.md` as `branch:`.

One campaign has one draft pull request, and it opens against `prBase` from the
contract, which defaults to `defaultBranch`. **Never infer the base from the
branch you happen to be on.** A pull request against a branch your CI does not
build collects no build results and no test results, which makes every
verification claim unprovable.

The modernization baseline and the pull request base are different things. The
baseline is the commit where the Dart cleanup finished. The base is the branch
the pull request targets. A campaign that treats them as one ends up comparing
its changes against the wrong branch.

On a cloud platform, the branch you are handed is named before you can reason
about the repository. Create and push the campaign branch anyway, and deliver
from it. Push the branch the campaign claims. Never force-push. Evidence is
bound to exact SHAs, so rewriting history invalidates the campaign's record.
Pushing `defaultBranch`, merging a pull request, or marking one ready needs
human direction.

---

## End of each semantic cycle

Nine steps, in order.

1. Read the whole diff. Remove anything unrelated to this slice.
2. Run the checks the slice requires.
3. Rewrite `RUN.md` to the smallest accurate current state, with exactly one
   next action. Set `attempt` as [Attempts](#attempts) says.
4. Validate campaign state:
   `python3 <skill-dir>/scripts/validate_dart_to_ts_campaign.py`
5. Commit coherent work as `dart-to-ts(<slug>): <observable outcome>`. Describe
   what now works, not which files changed.
6. Fetch, and confirm the branch's remote has not moved. If it has, stop and
   reconcile before doing anything else.
7. Push the claimed branch, without force.
8. Create or update the campaign's single draft pull request against `prBase`.
9. Read the resulting CI and record durable evidence.

---

## Attempts

`attempt` in `RUN.md` numbers the current cycle on `current_slice`. It counts
only in `implementation` and `acceptance`. Plan approval sets it to `1`.

- When a cycle finishes its slice, select the next slice and set `attempt: 1`.
- When a cycle ends with the slice not done, add one. A void subagent result
  counts as not done.
- A slice gets `thresholds.continueMaxAttempts` cycles. Past that, the validator
  rejects `PROGRESSED`. Stop the slice instead:
  - `BLOCKED`, for a technical or external cause; or
  - `NEEDS_HUMAN`, back in `planning`, when the plan, a decision, or the judge
    is the cause. The plan returns to draft, and a named human approves the
    amendment.

---

## CI is evidence, not a verdict

Read a failure before reacting to it.

- **Continue** when work you deliberately left incomplete explains the failure.
- **Repair** a failure that breaks behavior you already verified, or that blocks
  the slice you are on.
- **Leave alone** failures unrelated to this campaign. Quarantine them rather
  than folding a fix into a slice.

Do not wait idly for a broad CI run when other slices can proceed. Do not claim
something is verified until the required checks pass for that exact commit.

If CI cannot express a case the plan requires, return `NEEDS_HUMAN` and ask for
a local run. Do not weaken what acceptance means to fit what CI can do.

Whether you may run the browser tests yourself comes from the contract, at
`capabilities.localApplicationRun`. When it is false, ask instead of assuming.

---

## When a cycle ends

Report in plain language, not as a token. See
[human-communication.md](human-communication.md).

**`PROGRESSED`** — select the next dependency-ready slice and continue in this
session.

**`NEEDS_HUMAN`** — push the state that contains the request, post the decision
request on the campaign pull request, request review from
`reviewers.planApproval`, then stop.

**`BLOCKED`** — push the blocker and any recovery state, request review from
`reviewers.blocked`, then stop.

When that key is null, request review from the `Directed by` handle in
`WORK.md` instead: the person who started the campaign.

Whichever handle gets the request, check who opened the pull request first
(`gh pr view --json author`). GitHub refuses a review request to the pull
request's author, so when that is the reviewer, @-mention them in your comment
instead, and tell them in the conversation. You may also assign the pull
request to them. When you cannot write to GitHub, for example because `gh` is
read-only, give the request in the conversation instead, with the pull request
link and the reviewer's handle.

A missing or unrunnable application oracle is never `BLOCKED`. Return
`NEEDS_HUMAN` and ask the person, as the CI note above requires. During
planning, ask it as [Stop the line](planning.md#stop-the-line) says, never in
the approval request. Do not weaken acceptance to fit what the environment can
run, and do not stop the campaign over a decision a person owns.

**`COMPLETE`** — push the final verified state and stop, leaving the branch and
the draft pull request intact for human review and later splitting into
reviewable pull requests. Complete means the selection flag defaults to false,
false runs the full Dart implementation, true runs the full TypeScript
implementation, and both the Dart code and the flag checks are still present.

Also stop when:

- campaign state does not validate;
- the branch's remote moved unexpectedly; or
- the same finding keeps coming back. Repetition means the plan, the target
  decision, the judge, or the slice definition is wrong. Correct it through the
  right human gate rather than adding another worker.
