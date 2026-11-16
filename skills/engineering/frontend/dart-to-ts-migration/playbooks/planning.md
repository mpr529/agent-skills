# Planning a campaign

Everything from the moment someone asks for a campaign to the moment a human
approves its plan. The parent agent runs this. Do not delegate it: the parent
owns campaign state and human interaction.

Read [human-communication.md](human-communication.md) first. Every step here
talks to a person who may never have run a campaign.

**Planning is the interactive half of a campaign.** It is a conversation, held
one question at a time, and it ends at named plan approval. Everything after
that gate is meant to run for hours without a person. Do not trade the first
half away to reach the second faster. A wrong assumption frozen into an approved
plan costs more than every question you could have asked.

Order:

0. Take the kickoff.
1. Review the contract.
2. Register the campaign.
3. Load the repo's architecture and guidance documents.
4. Choose how to build the plan.
5. Ask, one question at a time.
6. Checkpoint before you draft.
7. Write the plan, section by section.
8. Review the plan.
9. Ask for approval.

Steps 5, 6, and 7 are a loop, not a line. Return to asking whenever drafting
uncovers something nobody decided.

---

## 0. Take the kickoff

A kickoff carries a slug and nothing else. Policy comes from the contract or
from the person, never from prompt text.

**Ask for everything you need in one message, once.** This is the only message
where you bundle questions. It costs the person one reply, and it prevents four
separate interruptions in the next ten minutes. Ask for:

- the campaign slug, if the kickoff did not name one;
- the candidate package, if the slug does not identify it;
- whether to build the plan together or to draft it for review; and
- the person's GitHub handle, only when you cannot find it (see
  [Who reviews](#who-reviews)).

Run the contract check from step 1 before you write this message. Do not ask
about placeholders here. Step 1 proposes a value for each one.

After this message, ask one question at a time. Always.

**Read back what you understood, then wait.** Do not create a branch, a
directory, or a file until the person confirms. A campaign registered against
the wrong candidate is cheap to prevent and tedious to unwind.

### Who reviews

Do not ask who should review the plan. A reviewer key that the contract leaves
null means the person who started the campaign: they approve the plan, and they
hear about blockers. Find that person's GitHub handle in this order:

1. The kickoff names it: a handle in the request, or the GitHub user whose
   comment or assignment started the run.
2. `gh api user --jq .login` returns a person's login. In a cloud run this
   command can fail, or return a bot such as `name[bot]`. Do not use that
   result.
3. Ask the person for their own handle, in the kickoff message.

**Never guess a handle.** A git email address, a display name, and a bot
account are not GitHub handles. A wrong handle sends the approval request to
the wrong person.

When the contract sets a reviewer key, use that handle instead, and say so when
you read the contract back. Do not write the person's own handle into the
contract: every campaign in the repo reads it, and the next campaign may be
someone else's.

---

## 1. Review the contract

Run this at every kickoff, including the fifth campaign in a repo. A contract
written six months ago is the one most likely to be wrong.
[The settings reference](../reference/campaign-config.md) explains every
setting, its default, and what it changes.

**Check.**

```bash
python3 <skill-dir>/scripts/check_campaign_contract.py --json
```

The report lists each check. Its `effective` list gives every setting with its
value and its source: `override` when the settings file sets it, `derived` when
another setting supplies it, and `default` otherwise.

**Propose values.** For each placeholder, and for each value whose check failed,
propose a value that you found in the repo. A `defaultBranch` of `master` in a
repo that uses `main` is one example. Look in:

- the remote's default branch (`git remote show origin`);
- `Makefile` targets and `package.json` scripts;
- `pubspec.yaml`, `dart_test.yaml`, and `pnpm-workspace.yaml`; and
- the README and CONTRIBUTING.

For `oracle.location`, look for directories of browser tests. If the repo has
none, propose `null`, and say that planning will ask how to prove the feature
works without them.

**Find the documents.** For each of `docs.architecture` and `docs.guidance`
that the settings file does not set, search the repo for documents that could
fill it:

- `ARCHITECTURE.md` files and the `docs/` directory;
- `AGENTS.md` and `CONTRIBUTING.md`;
- READMEs near the candidate;
- decision records; and
- migration guides and TypeScript guides.

Give each document a proposed role and a one-line reason. The role is
`architecture` for a document that says how the repo is built, `guidance` for
one that says how the team wants migrations done, or leave it out. Propose a
role only for a list that you searched. Skip the search when the settings file
sets both lists, even to empty lists.

**Read it back.** Present the contract in plain language, grouped by what each
value controls. Mark each value "from your settings file", "proposed by me", or
"built-in default". Do not print raw JSON as the main display; a user cannot
tell a default from a choice by looking at JSON.

Cover at least: the branch the campaign runs on, the branch the pull request
targets, who approves the plan, who hears about blockers, the commands that
prove the Dart code works, the commands that prove the TypeScript code works,
where the browser tests live, whether this environment can run them, and the
documents in `docs.architecture` and `docs.guidance`.

Name the documents even though you read them later, in step 3. It costs one
line, and it is the cheapest moment for someone to say "that file is out of
date" — before a plan is built on it.

Ask one question: "Does this look right?" Walk individual values only if the
answer is no.

**Ask about the documents.** If you searched for documents, ask about them
next, as their own question: "Do these documents look right, and should the
campaign rely on them in these roles?" Explain in plain words:

- the plan's boundaries and ownership are checked against architecture
  documents, and a missing one draws only a note;
- guidance can answer planning questions, and the decision log records those
  answers as `guided`;
- a guidance file that the campaign cannot read stops the campaign;
- the lists go into the shared settings file, so later campaigns read them too;
  and
- a guidance document that is kept outside the repo can be handed over
  (step 3).

**Write only what the person confirmed.** Write each list you searched for:
the documents the person confirmed for it, or an empty list when there are
none. An empty list records that the repo has none, so later kickoffs do not
search again. Write the file, but do not commit it yet. Step 2 commits it on
the campaign branch. Then run the contract check again on the file you wrote,
and apply the two stops below to its result.

**Stop on two conditions, whatever the user says.** These are not preferences.

- A value still holds a `<placeholder>`. A campaign that starts with one fails
  later with a confusing shell error.
- Nobody can be asked to review: a reviewer key is null, and you have no
  GitHub handle for the person who started the campaign. Without one, nobody
  is asked to approve the plan and nobody is told when the campaign is stuck.

Do not register the campaign while either one remains. Ask for those values in
plain words. Say what each one does and what goes wrong without it. Do not ask
the user to edit JSON.

---

## 2. Register the campaign

Use one slug everywhere: the directory, the branch, and the commit prefix. Two
identifiers for one campaign is how state gets orphaned.

**Create the branch first, and register on it.** Pushing to `defaultBranch`
needs human direction, so do not plan on it. Register on the execution branch,
and let PR splitting carry the portfolio view across.

```bash
git switch -c <campaignPrefix><slug> <defaultBranch>
```

The settings file from step 1 is not committed yet, so it comes with you to the
new branch. In a cloud run you start on a branch that the platform named, and a
commit made there would not be on the campaign branch.

**If step 1 changed the contract, commit it first, on its own:**
`dart-to-ts(<slug>): campaign contract`. Every campaign in the repo reads the
contract, so keeping it separate lets PR splitting land it by itself.

Create `<campaignRoot>/<slug>/` and copy `WORK.md`, `MIGRATION.md`, `RUN.md`,
and `DECISIONS.md` from
[`templates/campaign/`](../templates/campaign/). Add `REVIEW.md` when the
review runs. Write the handle from [Who reviews](#who-reviews) into `WORK.md`
as `Directed by`. A resumed session reads it there, so it never asks again.
When the contract sets both reviewer keys and you do not have the handle,
delete that line instead.

**Commit `WORK.md` alone as the registration.** That commit is the portfolio
view of this campaign. Keeping it separate lets PR splitting land it before any
implementation. Commit `MIGRATION.md`, `RUN.md`, and `DECISIONS.md` after it,
because they are execution state.

Record the branch in `RUN.md` as `branch:`. It is the branch the campaign owns.
A resumed session switches to it before it reads or writes campaign state.
Update it whenever the campaign moves to a new branch.

On a cloud platform, the branch you are given is named before you can reason
about the repo. Create and push the campaign branch anyway, and deliver from it.

---

## 3. Load the repo's architecture and guidance documents

The contract lists two kinds of document. `docs.architecture` says how the repo
is built: its layers, boundaries, and owners. `docs.guidance` says how the team
wants migrations done here. Either list can be empty, and an empty list is
normal. Skip what it would cover, and say nothing about it.

This step runs here, after registration, because what you find goes into
`DECISIONS.md` and `MIGRATION.md`, and both exist only once the campaign is
registered. It runs before you choose how to build the plan, because a repo
that has written its conventions down changes that recommendation.

**Read every entry in both lists.** A directory entry means the `*.md` files
directly inside it. Read all of them; the contract checker keeps the guidance
list short enough that you can.

**A guidance document you cannot read stops the campaign.** Say which path,
and ask. Do not skip it and carry on. A guidance document that silently fails
to load produces a plan that looks correct and is not.

**A missing architecture document does not stop the campaign.** The contract
check already warned about it. Say which path is missing, and continue.

Check the boundaries and the ownership that the plan claims against the
architecture documents. Use the guidance as the rest of this step describes.

### Read guidance as three kinds of content

These documents are freeform. No template is imposed, and no team is asked to
structure their prose for you. The three kinds are usually interleaved, and you
use each differently:

- **Analysis steps** — what to enumerate about a candidate. "Categorize every
  direct dependency." These shape your research, before you ask anybody
  anything.
- **Conventions** — what the answer usually is in this architecture. "Network
  responses cache through TanStack Query." These answer ordinary planning
  questions and constrain the plan you write.
- **Output expectations** — what the team wants to see. "A table of each
  dependency with how it changes and how confident you are." Route these into
  the matching `MIGRATION.md` sections rather than inventing a new document.

A document may hold one kind or all three. Do not tell the author their prose
is the wrong shape.

### Reconcile against the campaign rules

Read the guidance next to [`SKILL.md`](../SKILL.md) and the playbooks, and look
for anything that pulls the other way.

**You do not decide which one wins.** Not even by following the rule and noting
that you did, which is still deciding. Record the conflict as an `open`
decision: what the guidance asks for, what the campaign rule requires, what
each one costs, and what you recommend. Then raise it and wait.

This is worth doing carefully. A conflict here is usually invisible to the
person who wrote the guidance and to everyone who has read the rules, because
nobody has held the two documents side by side. You are the first to do it.

**Record the result either way.** In `MIGRATION.md`, say that reconciliation
ran, against which documents, and what it found — including when it found
nothing. A clean result nobody wrote down is indistinguishable from a check
nobody ran.

### Record what you read

Write each document into the table in the `Guidance` section of `MIGRATION.md`:
its path, the commit you read it at, and its role, `architecture` or
`guidance`. Plans outlive the documents that shaped them, and six months from
now the only way to tell a plan built on current documents from one built on
since-rewritten documents is the SHA you record now.

### When somebody hands you a document

A team may have written their guidance and never committed it. Take it.

Write it to `.agents/work/campaigns/dart-to-typescript/guidance/`, **verbatim**.
Do not copy-edit it, reorganize it, fix its typos, or tidy its lists. It is
theirs. Where it is unclear or self-contradictory, that is a question for them,
recorded as an `open` decision, not a repair for you to make.

Add its path to `docs.guidance` in the contract, in the same commit as the
document. A guidance file the contract does not point at is invisible to the
next campaign, which defeats the point of writing it down.

Commit that on its own, separate from campaign execution state, so it can be
cherry-picked or landed ahead of the campaign that introduced it. The guidance
is general to every campaign in the repo; the campaign that happened to receive
it is not special.

Then reconcile it, here, now. A document handed over mid-campaign has never
been compared against the campaign rules.

---

## 4. Choose how to build the plan

Do this before you research or draft anything. `DECISIONS.md` ships with
`planning_mode: unset`, and the validator refuses to let an unset campaign ask
for approval, so this choice is not optional.

Ask the person one question: do they want to build the plan with you, or have
you draft it and then review it? Wait for the answer. Follow the one-question
format in [human-communication.md](human-communication.md).

Offer two options in plain words:

- **Together.** You ask one question at a time, and you write each section with
  them. Recommend this when the scope, the definition of done, or the
  modernization baseline is unsettled, because a wrong assumption there is
  expensive to undo.
- **On your own.** You research the code and the evidence, draft the whole plan,
  and make every assumption explicit. The person settles every assumption at the
  approval gate. Recommend this when the scope is clear and they want to stay
  hands-off.

Say which option you recommend, and why, from what you already know.

Substantial guidance from step 3 tilts this toward drafting. Much of what you
would otherwise ask is already written down, so what remains is a shorter, more
pointed set of questions, and a draft gives the person something concrete to
react to. No guidance tilts the other way.

Record the answer as `planning_mode: together` or `planning_mode: draft` in
`DECISIONS.md`.

Ask this even on an autonomous run. Skip it only when the kickoff already
decided: the person named a style, answered the planning questions, or told you
to run without them. On a bare kickoff, ask and wait. Do not invent an answer to
keep moving.

---

## 5. Ask, one question at a time

### The decision log

Every question that changes the plan goes in `DECISIONS.md`. Write the entry
**before** you ask, and complete it when the answer arrives:

1. Add the decision with status `open`, its question, why it matters, the
   options, and your recommendation.
2. Commit it, then ask the person the question and nothing else.
3. Wait.
4. Record their answer, set the status to `answered`, and name them with the
   date.
5. Only then move to the next question.

A conversation does not survive compaction, a new session, or a handover. The
log does. It is also what the validator reads, so a question you asked but never
recorded counts as never asked.

Use `## Still to ask` for questions you know you owe but have not reached. Empty
it before you seek approval.

### When the guidance already answered it

Do not ask a person to re-decide something their own team wrote down. Record it
as `guided`, cite the file, the section if it has one, and the commit you read
it at, and move to the next question.

Write the entry as fully as any other: the question, what it changes, the
options, and why this answer fits. A `guided` decision that only says "the
guidance says so" is not reviewable, and the approver cannot tell a convention
that clearly applies from one you stretched to fit.

`guided` is legal in both planning modes, and nothing converts it later. Say so
if the person asks: approving the plan does not make these theirs, because they
already are.

Two limits. Guidance never settles anything on the stop-the-line list below.
And `guided` is for what the guidance actually says, not for what you infer
from its general direction — that is an assumption, and it is recorded as one.

**Never write your own name into `Answered by`.** Record a decision you make
without asking with status `assumed`, in either mode, and leave
`Answered by: pending`. The approval command converts assumptions into answers
in the approver's name, in their commit. That is the whole point of the gate.

### Stop the line

Some discoveries are not assumptions to record and move past. Stop drafting, ask
immediately, and wait. Record each one as an `open` decision with a
`Stop the line` field that gives the name in front of it:

- `browser test`: **No browser test covers the candidate's production
  routing**, or this environment cannot run one. This changes what acceptance
  can mean for the rest of the campaign.
- `modernization`: **The Dart modernization is unfinished**, or nobody can name
  the commit where it finished. Campaign work does not substitute for that
  cleanup.
- `source proof`: **No existing test proves what the code does today.** The
  migration has no judge until someone decides what one is.
- `subsystems`: **The candidate spans more than one subsystem**, so one
  campaign would carry several unrelated seams.
- `shared API`: **The feature needs a shared API**, which needs a second
  production consumer and its own plan.
- `scope`: **The charter and the code disagree** about what is in scope.
- `rule waiver`: **The plan would waive a campaign rule** to fit the candidate.
- `guidance conflict`: **The repo's guidance contradicts a campaign rule.** Say
  what each one requires, recommend a resolution, and wait. You do not pick a
  side.
- `review blocked`: **The plan review returned `blocked`** (step 8). The
  finding needs a person's decision, not a repair.

These questions do not count toward `thresholds.maxArchitecturalQuestions`,
because you must ask them. The validator refuses one that is `assumed` or
`guided`.

Each of these changes what the campaign is, not how it is written. Raising one
at the approval gate asks a person to redesign the campaign while approving it.
Raise it when you find it.

**Guidance never settles one of these.** Whatever a guidance document says
about browser coverage, the modernization baseline, subsystem boundaries, or
shared APIs, you still stop and ask. A team that wrote "unit tests are enough
for these modules" wrote a preference. They did not waive the gate that
protects them, and they are not in the room to be asked whether they meant to.

This is true in `draft` mode too. Drafting alone changes who answers the
ordinary questions. It does not make any of these your decision.

### Together: interview one question at a time

Interview the person directing the campaign. **Ask one question at a time.**
Wait for the answer before asking the next. A list of ten questions gets three
answers.

For each question, say why you are asking and what the answer changes. Offer
options when you have them. Say which one you would pick and why.

The campaign outcome is not one of these questions. It is fixed. One
LaunchDarkly flag, default false, selects the full TypeScript implementation
of the seam. False keeps the full Dart implementation. Removing Dart, and
deleting the flag checks, is later work and out of scope. Ask for the flag
key, and for the seam boundary when the code does not already show it.

1. Which LaunchDarkly flag key selects this seam, and what is the exact
   boundary that flag covers?
2. What is in scope, and what is deliberately not? Name anything nearby that you
   expect to be left alone.
3. Which commit proves the Dart cleanup for this package is finished? Campaign
   work does not substitute for that cleanup.
4. Which existing tests prove what this code does today? The migration is judged
   against them.
5. Which browser tests exercise this feature the way a user would? If none, say
   so, and stop the line.
6. Should the TypeScript version own this feature by itself, or does something
   else need to share it? Sharing needs a second consumer and its own plan.
7. For each thing the feature creates, what cleans it up, and in what order?
8. What is the first step you could watch working on its own?
9. What exact commands decide pass or fail?
10. What breaks if we guess wrong here?

These ten are the floor, not the ceiling. Ask what the code makes you ask.

### Research between questions

Some answers are in the repository, and asking a person for them wastes their
time. Some are not, and guessing them wastes the campaign.

Before a research pass, say in one message what you plan to look at and what you
expect it to settle. Invite the person to add topics, point you at files, or
tell you what they already know. Delegate the searching to a subagent to protect
your own context, then bring the findings back.

Research answers questions of fact. It never answers a question of intent. If a
finding would change scope, the definition of done, or what counts as proof,
that is a decision, and it goes to the person.

### On your own: draft, then expose your assumptions

Research the source, the tests, and the evidence. Answer the ordinary questions
from what you find, not from the person. Record each one in `DECISIONS.md` with
status `assumed`, so the approver can see exactly what you decided for them.

The stop-the-line list still applies. Ask those, and wait.

Drafting alone changes who supplies most of the answers. It does not skip the
decision log, the plan review, or the human approval gate.

### A plan already exists

Interrogate it before defending it. Ask the author about:

- placeholders that block approval;
- anywhere the plan contradicts `WORK.md`;
- whether one campaign is carrying several subsystems;
- rows whose proof is a description rather than a command;
- any campaign rule the plan waives without saying so.

Record each answer as a decision, then review the plan. Do not skip review
because the plan came from a person.

---

## 6. Checkpoint before you draft

When the questions run out, stop and say so. Do not slide from interviewing into
drafting on your own initiative.

Summarize in plain words: what is settled, what you learned from the code, and
what is still open. Then ask the person which they want:

- **Draft the plan now** from what is settled.
- **Keep asking**, because something in the summary is wrong or thin.
- **Research first**, naming what to look at.

Wait for the answer. A campaign that reaches plan review with an unasked
question spends its review rounds discovering it.

---

## 7. Write the plan, section by section

Write `MIGRATION.md` from the template, one section at a time, and confirm each
section as you finish it. A person can correct one section. Nobody corrects a
finished document.

In `draft` mode, write the whole plan and then walk the person through the
assumptions you recorded, section by section, rather than handing over 300 lines
at once.

Every plan section traces back to a settled decision or to evidence in the
repository. When a section needs something neither one gives you, you have found
a new question. Go back to step 5.

---

## 8. Review the plan

Review is not optional, and the validator enforces that from
`awaiting-plan-approval` onward.

**Dispatch.** Send one `dart-to-ts-plan-reviewer` with a package you build, not
your session history. A reviewer that shares your reasoning inherits your blind
spots. The package is:

- the campaign directory;
- the plan digest under review;
- the paths of `SKILL.md` and the playbooks;
- the contract values it needs: `prBase`, `defaultBranch`, `oracle`,
  `capabilities`;
- the architecture paths from `docs.architecture`, if any;
- the guidance paths from `docs.guidance`, if any;
- the focus, `full` or `reread`; and
- prior findings, on a reread only.

Send document **paths**, not your reading of the documents. A reviewer that
inherits your summary inherits your misreadings, and catching one of those is
part of what the review is for.

A plan reviewer changes no file. Check its result as
[`SKILL.md`](../SKILL.md#subagents) says. After a void review, dispatch a fresh
reviewer. That counts as a review round.

The reviewer's guidance findings are about silence, not disagreement. A plan
that departs from a convention and says why is correct. That is what the
guidance's own escape clause asks for, and the review enforces it rather than
overriding it.

**Repair.** Return findings to yourself, not to a worker: the plan is campaign
state, and the parent owns it. Fix what is fixable. Verify each finding against
the repository before acting on it — a reviewer can be wrong, and you may push
back with evidence.

**Reread.** Dispatch a fresh reviewer scoped to what changed, carrying the prior
findings. Repeat up to `thresholds.planReviewRounds`.

**Stop early on `blocked`.** That outcome means a human decision, not a repair.
Spending rounds on it wastes context and delays the person who can settle it.
Record it as a new decision in `DECISIONS.md`, with
`- **Stop the line:** review blocked`, and ask.

**After the last round**, escalate anything still open. Do not try again.

Escalate like this. Leave `phase: planning` and set `result: NEEDS_HUMAN`. An
unsettled plan is not ready to approve, so it does not move to
`awaiting-plan-approval`, and the validator rejects that phase while a finding
is open. Keep each open finding in `REVIEW.md`. Put the decision to the person
in plain words, and say what you recommend. They either direct a repair or
accept the finding with `--override` when they approve.

**Record.** Write `REVIEW.md` from the template. Findings are numbered, each
with severity, location, evidence, repair, and status. The digest binds the
review to the plan, so any later plan edit makes it stale and the reviewer must
run again.

---

## 9. Ask for approval

Set `RUN.md` to `phase: awaiting-plan-approval`, `result: NEEDS_HUMAN`,
`gates.plan: pending`, and one next action naming the approval.

Check the state the validator checks, before the person does: `planning_mode` is
set, no decision is `open`, and `## Still to ask` is empty. If any of those
fails, you are not at this step. Go back to step 5.

Post the approval request on the campaign pull request, following the required
structure in [human-communication.md](human-communication.md), and request
review from `reviewers.planApproval`, or from the `Directed by` handle in
`WORK.md` when that key is null.

The approval request confirms decisions the person already made. It is not where
they meet them. List every settled decision with its answer, list every
`assumed` decision as something they are about to own by approving, and list
every `guided` decision in its own section as something their team already
owns.

Those three lists say different things about who decided, so do not merge them.
Filing a written team convention next to an agent's guess either inflates what
the approver has to review or quietly downgrades their own guidance to
guesswork.

The request must end with the exact command:

```bash
python3 <skill-dir>/scripts/approve_dart_to_ts_plan.py <campaign-dir> \
  --identity "Their Name"
```

Never edit the approval fields yourself, and never treat a comment as approval.
A named human approving the plan is the safety property this whole methodology
rests on. If a reviewer wants to accept a finding rather than fix it, they pass
`--override F1="reason"` so the override is theirs, in their commit.

Then stop. Waiting for an answer is not being stuck, and it is not `BLOCKED`.
Once the approval lands, the campaign stops asking and starts running.
