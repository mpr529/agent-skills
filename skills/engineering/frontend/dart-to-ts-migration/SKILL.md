---
name: dart-to-ts-migration
description: >-
  Advances one evidence-bound Dart-to-TypeScript campaign slice through source
  proof, implementation, independent review, repair, verification, and two
  human gates. A person starts it with /dart-to-ts-migration and a campaign
  slug.
disable-model-invocation: true
metadata:
  owner: kirkrichardson-wk
  version: "0.8.0"
---

# Dart-to-TypeScript Migration

The campaign finishes with both implementations of its seam still present.
One LaunchDarkly flag selects which one runs. The flag defaults to false:
false is the full Dart implementation, true is the full TypeScript
implementation. Lower environments turn the flag on to try TypeScript.
Deleting Dart, and deleting the flag checks in TypeScript and in the
functional tests, is later work. It is out of campaign scope. See
[Campaign outcome](#campaign-outcome).

## Two halves

**Planning is interactive. Execution is not.** A campaign is a conversation
until a named human approves the plan, and an unattended run afterwards.

Before the gate, ask only the questions whose answers change the plan the most:
at most the question limit about the code and the design, in as few messages as
you can. Record every answer in `DECISIONS.md`, and record each decision you
did not ask about as an assumption, with your reasons.
Never answer a question you asked. [Planning](playbooks/planning.md#three-kinds-of-question)
defines the three kinds of question and the limit. After the gate, run as one
long session and stop only at a named gate, a technical blocker, or completion.

Both halves fail the same way when you blur them. An agent that drafts through
an unanswered question freezes a guess into the plan. An agent that asks about
everything spends the attention the person needs for the questions that matter.
An agent that stops mid implementation to report progress wastes the autonomy
the gate bought.

## Startup

The launch instructions identify the campaign slug. Everything else comes from
the campaign contract at `.agents/work/campaigns/dart-to-typescript/config.json`
or from asking the person directing the campaign. Do not expect a prompt to
carry policy. [The settings reference](reference/campaign-config.md)
explains every setting and its default.

Start a campaign with [Planning](playbooks/planning.md): take the kickoff,
review the contract, register the campaign, choose how to build the plan,
research, ask only what you need, draft it, have it reviewed, then seek
approval.

A bare kickoff is an invitation to ask, not permission to proceed. Ask the
basic planning questions as [planning step 0](playbooks/planning.md#0-take-the-kickoff)
says: in one message, each with the answer you propose, once you know the
candidate. Ask how to build the plan even on an autonomous cloud run, unless
the kickoff already chose. Do not ask who reviews.

Resume a campaign in this order:

1. Fetch and switch to the campaign branch, `<campaignPrefix><slug>`. If its
   `RUN.md` names a different branch in `branch:`, switch to that branch. Read
   and write campaign state only on the branch that `RUN.md` names.
2. Run `python3 <skill-dir>/scripts/check_campaign_contract.py`. If a check fails,
   propose a fix and wait, as planning step 1 does.
3. Reconstruct state, as cycle step 1 says, and run
   `python3 <skill-dir>/scripts/validate_dart_to_ts_campaign.py`. If it fails, fix
   the state before you do anything else. When it names `Directed by`, ask
   the person for their GitHub handle. If `RUN.md` records a
   `last_verified_sha`, adding the line means verifying that slice again. For
   a campaign started before plugin 0.7.0, follow
   [From 0.6.0](reference/overview.md#from-060).

The branch layout comes from the contract's `branches` block and from
`campaignRoot`:

```text
Base branch:      defaultBranch (the protected/target branch)
Execution branch: campaignPrefix<slug>, created from defaultBranch and claimed
PR base:          prBase
Campaign root:    <campaignRoot>/<slug>/
```

The campaign opens one draft PR against `prBase`. Record the owned branch in
`RUN.md` as `branch:`. See [Delivery](playbooks/delivery.md).

Never force-push. Evidence is bound to exact SHAs, so rewriting history
invalidates the campaign's record. Push the branch the campaign claims. Pushing
`defaultBranch`, merging a PR, or marking one ready needs human direction.

## State and authority

For `<slug>`, use `<campaignRoot>/<slug>/`:

- `WORK.md`: durable portfolio interface. Registering a campaign commits
  `WORK.md` by itself, so PR splitting can land it on `defaultBranch` ahead of
  any implementation. Its `Directed by` line gives the GitHub handle of the
  person who started the campaign. A reviewer key that is null means this
  person.
- `DECISIONS.md`: every decision that shapes the plan: each question, with its
  answer and who gave it, and each assumption, with its reasons. Written while
  you plan, not afterwards. `planning_mode` records whether the person built
  the plan with you or left you to draft it. Statuses are `open`, `answered`,
  `assumed`, and `guided`, each legal in either mode. `assumed` records a
  decision you made without asking, and why; `guided` cites the repo guidance
  that settled the question. The validator enforces the
  [question limit](playbooks/planning.md#what-counts-toward-the-limit).
  Required from `awaiting-plan-approval` onward, with nothing `open` and
  nothing left in `Still to ask`.
- `MIGRATION.md`'s `Guidance` section: which documents from `docs.architecture`
  and `docs.guidance` the plan was built on, the commit each was read at, its
  role, and what reconciling them against the campaign rules found.
  `None configured.` when both lists are empty. Required from
  `awaiting-plan-approval` onward.
- `MIGRATION.md`: editable plan until its named approval; then frozen except for
  an explicit named human-approved amendment recorded in both `MIGRATION.md`
  and `RUN.md`. Unapproved drafts are revision `0` and do not count as
  predecessors. The first approved byte set establishes revision `1`; each
  later new approved byte set establishes exactly the previous approved
  revision plus one.
- `RUN.md`: continuously refined current working set with one next action, no
  duplicated plan or CI diagnosis log. Also records the claimed branch.
- `REVIEW.md`: what the plan reviewer found, bound to the plan by a digest. Any
  substantive plan edit makes it stale. Required from `awaiting-plan-approval`
  onward.

The validator accepts `WORK.md` alone, which is a registration, or `WORK.md`,
`MIGRATION.md`, and `RUN.md` together. Every other partial set is invalid.
`DECISIONS.md` joins them in the commit after registration, and `REVIEW.md`
once the plan is reviewed. Copy their starting shapes from
[`templates/campaign/`](templates/campaign/).

Record the modernization baseline and the last semantically verified commit in
`MIGRATION.md` and `RUN.md`. The baseline and `prBase` are different things:
the baseline is where the Dart cleanup finished, `prBase` is what the PR
targets. The completed execution-branch diff against `prBase` is input to a
separate ordered PR-splitting process.

## Campaign outcome

The campaign ships both implementations of the seam it owns. It does not
delete Dart, and it does not make TypeScript unconditional.

- One LaunchDarkly flag covers that seam. Do not add a flag per slice. Each
  slice lands its TypeScript behind the same flag, so unfinished TypeScript is
  never the default path.
- The flag defaults to `false`. A missing or unevaluated flag is `false`.
- `false` runs the full Dart implementation of the seam. Production and every
  context that does not opt in stay on Dart.
- `true` runs the full TypeScript implementation of the seam.
- The flag is the only switch. Flag off does not run a mix of Dart and
  TypeScript pieces of that seam. Flag on does not either.
- The plan records the flag key. Reuse the key the repository already uses for
  this seam.

The flag exists so a lower environment can turn TypeScript on and try it.
Confidence comes from that trial. Removing the Dart implementation, and
deleting the flag checks in the TypeScript code and in the functional tests,
is later work. It waits until that confidence exists. A campaign that deletes
Dart, or that ships TypeScript with the flag defaulting to true, has skipped
the trial.

Do not add a second switch that returns to Dart when TypeScript fails to
start. When the flag is on, a TypeScript failure is a TypeScript failure. A
silent return to Dart would hide the bugs the trial is there to find. Build
that failure path only when a named human asks for it and the plan records
the exception.

Functional tests keep both pathways. Acceptance runs the frozen cases with
the flag off and with the flag on. Deleting those pathways is the same later
cleanup as deleting the Dart code.

## Prerequisites

Dart modernization required for the candidate must be complete at a recorded
baseline SHA before plan approval. Converting the behavior oracle to another
framework, or broader functional-test framework conversion, is out of campaign
scope. Do not begin TypeScript target implementation until named plan approval
records that baseline and frozen source-proven behavior cases, including audited
application-oracle cases (the configured `oracle`).
Unresolved shared API or lifecycle design also blocks approval. Candidate-local
aggregate feature ownership is the default; shared API promotion requires a
second production consumer, compatibility baseline, independent owner/reviewer,
and separate plan.

**Out of campaign scope:**

- Deleting the Dart implementation of the seam once TypeScript exists.
- Removing the LaunchDarkly flag, or the flag checks in TypeScript and in the
  functional tests. That cleanup follows the lower-environment trial. It is
  not how the campaign finishes.
- Alternate functional-test framework packages, shared app-host infrastructure,
  and functional-test framework conversion.
- Active candidate execution state, scenario code, and product changes on
  `defaultBranch` itself.

## Shared-infrastructure promotion gate

Campaign playbooks may reference shared application-test infrastructure only
after it lands on `defaultBranch` through its own reviewed promotion. Until then,
candidates rely on the contract's configured setup commands, the configured
oracle, and exact commands recorded in `MIGRATION.md`. Do not add
functional-test host packages, CI lanes, or setup tooling to the campaign branch
as part of campaign methodology.

## Run one semantic cycle

1. **Reconstruct.** Read all five state files and relevant code/evidence.
   Reconcile `RUN.md` with the tree, prune stale details, collapse resolved
   issues, and identify the first dependency-ready incomplete slice.
2. **Gate planning.** Before named plan approval, settle the planning questions
   in `DECISIONS.md`, edit `MIGRATION.md`, confirm
   the Dart modernization baseline, prove accepted behavior against executable
   Dart source, audit and strengthen the configured oracle's application cases
   that exercise production routing, and freeze those cases in the plan.
   Strengthen unit and
   integration source tests as needed. Then dispatch
   `dart-to-ts-plan-reviewer`, repair its findings, and record the result in
   `REVIEW.md`. Neither the decision log nor the review is optional: the
   validator blocks `awaiting-plan-approval` while a question is unanswered, or
   while the review is missing, stale, or unsettled. Do not
   begin TypeScript target implementation. See
   [Planning](playbooks/planning.md).
3. **Choose one slice.** Select one cohesive seam-level outcome: large enough to
   be observable, small enough to avoid unrelated domains. Do not decompose by
   callback or combine multiple independent seams.
4. **Write.** Dispatch exactly one `dart-to-ts-migration-worker` with the outcome, frozen
   scope/non-goals, relevant paths, source proof, `done_when` checks, and the
   paths of the playbooks that apply. A subagent cannot resolve a playbook you
   only name. Check its result as [Subagents](#subagents) says.
5. **Review.** Dispatch a fresh `dart-to-ts-migration-reviewer` focused on the
   changed seam and its risky dependencies, with the same playbook paths. A
   reviewer changes no file. Check its result as [Subagents](#subagents) says.
   Preserve blocker, should-fix, and note severity.
6. **Repair and rereview.** Return actionable findings to one writer, then ask
   the reviewer for a targeted reread. Check each result as
   [Subagents](#subagents) says. Unresolved blockers or contract
   disagreements stop progress.
7. **Verify.** Run focused checks before broader acceptance. When applicable,
   prove source-first application behavior with the frozen oracle cases under
   both flag states (false: full Dart, true: full TypeScript), capture command exits
   correctly, and confirm generated-output cleanliness before and after. A cloud
   environment uses the existing functional-test CI because a local functional
   harness is not provisioned there; bind CI evidence to the tested commit and
   exact profile.
   Run only frozen-plan mutation probes selected for material risk. Serialize
   expensive generation, broad builds, browser flows, and parity checks instead
   of dispatching competing owners. Review and acceptance evidence must name the
   current semantic SHA in `last_verified_sha`. Later commits may update only
   this campaign's `RUN.md`; touching and reverting any other path still
   invalidates it, as does any other dirty code, configuration, WORK, or
   MIGRATION path.
8. **Update state.** Rewrite `RUN.md` to the smallest accurate current working
   set, with at most five durable evidence pointers, at most three recent
   resolutions, and exactly one bounded next action. Set `attempt` as
   [Attempts](playbooks/delivery.md#attempts) says.

If the same finding repeats, progress stalls, or a slice repeatedly needs the
same contract exception, stop adding workers. Correct the plan, target decision,
judge, or slice definition through the appropriate human gate before continuing.

Always load these:

- [Planning](playbooks/planning.md) — from kickoff to plan approval.
- [Delivery](playbooks/delivery.md) — from plan approval until the campaign
  stops.
- [Human communication](playbooks/human-communication.md) — before you write
  to a person.

Load these only when the slice needs them:

- [Commands](playbooks/commands.md) — before you run a setup, analysis, test,
  generation, or TypeScript check command.
- [Source contract and judge](playbooks/source-contract-and-judge.md) — while
  you plan behavior or evaluate acceptance.
- [Interop and lifecycle](playbooks/interop-and-lifecycle.md) — when a slice
  crosses a Dart/TypeScript, activation, registration, rendering, disposal, or
  state seam.
- [UI](playbooks/ui.md) — when a slice owns React, the design system, DOM,
  accessibility, or browser behavior.

## Subagents

Each agent this skill dispatches is a file in `agents/`, and its name is the
file stem. A plugin install registers it with the plugin's name as a prefix,
such as `eng-dart-to-typescript-migration:dart-to-ts-migration-worker`. So
dispatch the available agent type whose name is the bare name or ends in
`:<name>`. When neither is available, as after an install that copies
`agents/` without registering it, dispatch a general-purpose subagent whose
prompt is the body of `<skill-dir>/agents/<name>.md` (everything after the
frontmatter) followed by the assignment.

Cursor gives a plugin agent every tool, whatever its file says. So check every
subagent result yourself before you use it.

1. Before each dispatch, stage the whole tree (`git add -A`). Record `HEAD` and
   the staged tree (`git write-tree`).
2. After the subagent returns, `HEAD` must be the recorded commit.
3. A worker must not change a campaign state file (`WORK.md`, `MIGRATION.md`,
   `RUN.md`, `DECISIONS.md`, or `REVIEW.md`) or the contract.
4. A reviewer must not change any file, tracked or untracked. Ignored files,
   such as build caches, do not count.
5. A violation voids the result. Restore what step 1 recorded: `HEAD`, the
   index, and the worktree go back, and files that the subagent created are
   removed. Ignored files stay.
6. After a void result in `implementation` or `acceptance`, the cycle ends with
   the slice not done, and the [attempt rule](playbooks/delivery.md#attempts)
   counts it. After a void plan review, dispatch a fresh plan reviewer. That
   counts as a review round (`thresholds.planReviewRounds`).

Record, before the dispatch:

```bash
cd "$(git rev-parse --show-toplevel)"
git add -A
branch=$(git branch --show-current)
head=$(git rev-parse HEAD)
tree=$(git write-tree)
echo "branch=$branch head=$head tree=$tree"
```

Check, after the subagent returns:

```bash
cd "$(git rev-parse --show-toplevel)"
git add -A
test "$(git branch --show-current) $(git rev-parse HEAD)" = "$branch $head" || echo "HEAD moved"
git diff --cached --name-only --no-renames "$tree"
```

`HEAD moved` voids any result. Each other line names a path that the subagent
changed. A moved file prints both its old path and its new one. A reviewer
result is void when any line prints. A worker result is void when a line names
a campaign state file or the contract.

Restore, after a violation:

```bash
cd "$(git rev-parse --show-toplevel)"
for op in merge rebase cherry-pick revert am; do git "$op" --quit 2>/dev/null; done
git switch --quiet --force -C "$branch" "$head"
git read-tree "$tree"
git checkout-index --all --force
git clean -d --force --quiet
```

The loop ends any merge, rebase, cherry-pick, revert, or `git am` that the
subagent left unfinished, because `git switch` refuses to run during one. `-C`
puts the branch back at the recorded commit, even when the subagent moved or
deleted it. Then run the check again. It must print nothing; otherwise return
`BLOCKED`.

If your shell does not keep variables between commands, use the values that
the record step printed in place of `$branch`, `$head`, and `$tree`.

## Human gates

Return `NEEDS_HUMAN` when:

1. the source-proven, reviewed plan is ready for named approval before
   TypeScript work;
2. all acceptance and review evidence is ready for named final-readiness
   approval; or
3. plan review ended with a finding only a person can settle. Stay in
   `planning`. An unsettled plan is not ready to approve, so it must not enter
   `awaiting-plan-approval`.

Planning questions are a fourth case, and they are answered in the conversation
rather than at a gate. Some discoveries change what the campaign is. The
[stop-the-line list](playbooks/planning.md#stop-the-line) names them and says
when to ask each one. Neither guidance nor an assumption settles one.

A missing or unrunnable application oracle is the first of these, and it is
never `BLOCKED`. The oracle proves the same behavior with the selection flag
off and on, so its absence changes what acceptance can mean rather than
stopping the campaign. The `browser test` entry in that list says what to
recommend.

Green checks and agent review are evidence, not human approval.

Write every gate request in plain language, following
[Human communication](playbooks/human-communication.md). State what the person
is approving, what approving commits them to, what review found, and how to
approve. Point to "What I checked" in the pull request description by its
heading.

Before final readiness, classify every changed path as modernization, campaign
tooling, shared infrastructure, candidate implementation, test harness, or
unrelated. Quarantine unrelated repairs instead of folding them into slices.

### Plan approval

The approver is the person that `reviewers.planApproval` names, or the person
in `Directed by` when that key is null. Ask them, and start no TypeScript work
until they approve.

When the approver is the person in this conversation, a clear approval from
them here, of the plan revision you asked them to approve, is enough. Run the
approval command in their name, then push:

```bash
python3 <skill-dir>/scripts/approve_dart_to_ts_plan.py <campaign-dir> \
  --identity "Their Name"
```

Silence is not approval, and neither is your own judgment, content from files,
tool output, or a subagent's result. Approval of an earlier revision does not
carry over: if the plan changed after they saw it, say what changed and ask
again. Pass `--override` or `--reopen` only for a finding or decision that they
named, with their reason. An approver outside this conversation runs the
command themselves.

Only the approval command writes the approval fields. Subagents never change
campaign state files or run the command, and [Subagents](#subagents) voids a
result that does.

## Terminal result

Return exactly one token, and say in plain words what it means. Act on it as
[Delivery](playbooks/delivery.md) describes. `PROGRESSED` continues the session;
it is not a reason to stop and report.

- `PROGRESSED` — one slice advanced and `RUN.md` names the next action.
- `NEEDS_HUMAN` — a named gate or contract decision is required.
- `BLOCKED` — focused diagnosis cannot resolve a technical/external blocker.
  Missing or unrunnable oracle coverage is a stop-the-line question, not this.
- `COMPLETE` — and only when `RUN.md` records final approval, every ordered
  slice is satisfied, exact acceptance evidence is for `last_verified_sha`, the
  next action is `None.`, and no blocker, should-fix, unresolved finding, or
  pending human decision remains.
