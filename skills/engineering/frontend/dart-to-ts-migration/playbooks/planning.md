# Planning a campaign

Everything from the moment someone asks for a campaign to the moment a human
approves its plan. The parent agent runs this. Do not delegate it: the parent
owns campaign state and human interaction.

Read [human-communication.md](human-communication.md) first. Every step here
talks to a person who may never have run a campaign.

**Planning is the interactive half of a campaign.** It ends at named plan
approval. Everything after that gate is meant to run for hours without a
person. Do not trade the first half away to reach the second faster. A wrong
assumption frozen into an approved plan costs more than the question that would
have caught it.

**The person's attention is the scarcest input planning has.** Every question
spends some of it, and a person who gets fifty questions stops reading them.
Ask only the questions whose answers change the plan the most. Settle the rest
from the code and the guidance, and record each one as an assumption that the
person can overturn at approval.

## Two kinds of question

Every question you put to a person while planning is one of two kinds.

**Basic planning questions** are about how the campaign runs, not about the
code: which campaign and candidate, whether the contract and its documents are
right, whether to build the plan together or to draft it, and the question
limit. Ask them all in the kickoff message, each with the answer you propose
(step 0). They do not count toward the limit, and they do not go in the
decision log. Do not ask who reviews the plan. [Who reviews](#who-reviews)
says how to find out.

**Architectural questions** are about the code and the migration design: where
the seam starts and ends, what is in scope, what proves the code works today,
what cleans up what the feature creates, and which slice comes first. Until
the plan is first approved, the question limit caps them, 10 by default. Step 5
says how to choose them, and [What counts toward the limit](#what-counts-toward-the-limit)
says how to count them and where the limit comes from.

A stop-the-line question is an architectural question that you must always
ask, so it does not count toward the limit. See [Stop the line](#stop-the-line).

A limit of `0` means that you ask no architectural questions. You still ask
every stop-the-line question, and you record every other decision as an
assumption.

Order:

0. Take the kickoff.
1. Review the contract.
2. Register the campaign.
3. Load the repo's architecture and guidance documents.
4. Choose how to build the plan.
5. Research, then choose your questions.
6. Ask, and record the answers.
7. Write the plan.
8. Review the plan.
9. Ask for approval.

Steps 5, 6, and 7 can loop. When drafting uncovers a decision nobody made, go
back to step 5.

---

## 0. Take the kickoff

A kickoff carries a slug and nothing else. Policy comes from the contract or
from the person, never from prompt text.

**Ask the basic planning questions in one message.** It costs the person one
reply, and it prevents several separate interruptions in the next ten minutes. Do the work of step 1 first: run the contract check, propose values,
and find the documents. Then send one message that covers:

- what you understood: the campaign slug and the candidate package;
- the contract, read back as step 1 describes, with its documents;
- whether to build the plan together or to draft it for review, with your
  recommendation (step 4);
- the question limit, and how to change it (see
  [The question limit](#the-question-limit)); and
- the person's GitHub handle, only when you cannot find it (see
  [Who reviews](#who-reviews)).

Propose an answer for each one, so that the person can confirm all of them in
one reply. End the message with one question: "Does this look right?"

When the kickoff names no candidate and the slug does not identify one, ask for
the candidate first, by itself. Step 1 searches near the candidate, so the rest
of the message depends on that answer.

**Then wait.** Do not create a branch, a directory, or a file until the person
confirms. A campaign registered against the wrong candidate is cheap to prevent
and tedious to unwind.

### Who reviews

Do not ask who should review the plan. A reviewer key that the contract leaves
null means the person who started the campaign: they approve the plan, and they
hear about blockers. Find that person's GitHub handle in this order:

1. The kickoff names it: a handle in the request, or the GitHub user whose
   comment or assignment started the run.
2. `gh api user --jq 'select(.type == "User") | .login'` prints a person's
   login. It prints nothing for a bot, and in a cloud run it can fail. Use no
   other command: `gh auth status` can name an app rather than a person.
3. Ask the person for their own handle, in the kickoff message.

**Never guess a handle.** A git email address, a display name, and a bot
account are not GitHub handles. A wrong handle sends the approval request to
the wrong person. Show the handle you found in the kickoff read-back, so the
person can correct it in the same reply.

When the contract sets a reviewer key, use that handle instead, and say so when
you read the contract back. Do not write the person's own handle into the
contract: every campaign in the repo reads it, and the next campaign may be
someone else's.

### The question limit

Tell the person the limit in plain words, and say that they can change it. For
example:

> I will ask at most 10 questions about the code and the migration design. For
> a complex migration, a higher limit can mean fewer code changes after the
> migration. To make my assumptions more accurate and need fewer questions,
> point me to a guidance document about how your team migrates code.

Use the limit from the contract check. When `docs.guidance` already lists
documents, say that you will use them instead of asking for one. A number the
person chooses changes this campaign only: write it as `question_limit` in the
front matter of `DECISIONS.md` in step 2. The repo default changes only when a
person edits the contract.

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
where the browser tests live, whether this environment can run them, the
documents in `docs.architecture` and `docs.guidance`, and the question limit.

Name the documents even though you read them later, in step 3. It costs one
line, and it is the cheapest moment for someone to say "that file is out of
date" — before a plan is built on it.

The read-back goes in the kickoff message, which asks one question: "Does this
look right?" Walk individual values only if the answer is no.

**Explain the documents.** If you searched for documents, give each one with
its proposed role in the read-back, and explain in plain words:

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
[`templates/campaign/`](../templates/campaign/). Delete the example decisions
from `DECISIONS.md`. Add `REVIEW.md` when the review runs. Write the handle from [Who reviews](#who-reviews) into `WORK.md`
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
registered. It runs before you research or ask anything, because guidance
settles questions that you would otherwise ask.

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
decision marked `- **Stop the line:** guidance conflict`: what the guidance
asks for, what the campaign rule requires, what each one costs, and what you
recommend. Then raise it and wait.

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
theirs. Where it is unclear or contradicts itself, do not repair it. Settle
what it means as step 5 says: record your reading as an assumption, or ask.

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

`DECISIONS.md` ships with `planning_mode: unset`, and the validator refuses to
let an unset campaign ask for approval, so this choice is not optional. Ask it
in the kickoff message, with your recommendation. Record the answer as
`planning_mode: together` or `planning_mode: draft` in `DECISIONS.md`.

Offer two options in plain words:

- **Together.** You ask your questions before you write the plan, and you show
  the person the draft before it is reviewed. Recommend this when the scope,
  the definition of done, or the modernization baseline is unsettled, because a
  wrong assumption there is expensive to undo.
- **On your own.** You research the code and the evidence, draft the whole plan,
  and ask only what you cannot responsibly assume. The person settles every
  assumption at the approval gate. Recommend this when the scope is clear and
  they want to stay hands-off.

Say which option you recommend, and why, from what you already know. The
question limit is the same in both modes. Drafting alone usually needs fewer
questions than the limit allows.

A contract that lists guidance tilts this toward drafting. Much of what you
would otherwise ask is already written down, so what remains is a shorter, more
pointed set of questions, and a draft gives the person something concrete to
react to. No guidance tilts the other way.

Ask this even on an autonomous run. Skip it only when the kickoff already
decided: the person named a style, answered the planning questions, or told you
to run without them. On a bare kickoff, ask and wait. Do not invent an answer to
keep moving.

---

## 5. Research, then choose your questions

### The decision log

Every decision that changes the plan goes in `DECISIONS.md`: each question you
ask, and each decision you make without asking. A conversation does not survive
compaction, a new session, or a handover. The log does. It is also what the
validator reads, so a question you asked but never recorded counts as never
asked.

Use `## Still to ask` for questions you know you owe but have not reached. Empty
it before you seek approval.

### Research first

Some answers are in the repository, and asking a person for them wastes their
time. Read the source, the tests, the evidence, and the guidance before you
choose a single question. Delegate the searching to a subagent to protect your
own context, then bring the findings back.

Research answers questions of fact. It never answers a question of intent. If a
finding would change scope, the definition of done, or what counts as proof,
that is a decision. Ask it, or record it as an assumption that the person will
see.

### What every plan settles

The campaign outcome is fixed, so it is not a question. One LaunchDarkly flag,
default false, selects the full TypeScript implementation of the seam. False
keeps the full Dart implementation. Removing Dart, and deleting the flag checks,
is later work and out of scope.

Every plan settles the decisions below. Each one is a candidate question, not a
question you must ask:

1. Which LaunchDarkly flag key selects this seam, and what exact boundary that
   flag covers.
2. What is in scope, and what is deliberately not.
3. Which commit proves that the Dart cleanup for this package is finished.
4. Which existing tests prove what this code does today.
5. Which browser tests exercise this feature the way a user would.
6. Whether the TypeScript version owns this feature by itself, or something
   else needs to share it.
7. For each thing the feature creates, what cleans it up, and in what order.
8. Which first step you could watch working on its own.
9. Which exact commands decide pass or fail.

Settle each one from the evidence when you can. The code may also raise
decisions that this list does not name. Treat those the same way.

When the evidence for 3, 4, or 5 comes up empty, or 6 needs a shared API, the
decision becomes a stop-the-line question. Ask it whatever the limit says.

### Choose what to ask

Rank every decision that the evidence does not settle. Rank first by the cost
of a wrong assumption: how much of the plan, the code, or the acceptance must
change if you guess wrong and somebody finds out after approval. Break a tie by
how uncertain you are. A decision that is expensive to get wrong and that the
code cannot answer goes to the top. A decision that is cheap to reverse, or that
the code answers with confidence, goes to the bottom.

Ask from the top of the list, and ask no more than
`thresholds.maxArchitecturalQuestions` questions. Ask fewer when fewer are
worth asking. In `draft` mode, ask only what you cannot responsibly assume.

Record every other decision as `assumed`. Write the entry as fully as a
question: the question, why it matters, and the options. In `Recommendation`,
say what you chose, the evidence for it, and why a wrong guess is cheap enough
not to ask. The approver reads these entries to decide what to overturn, and an
assumption with no reasons cannot be reviewed.

**The limit is a ceiling, not a target.** Questions left in the limit are not a
reason to ask more.

### What counts toward the limit

The limit is `question_limit` in the front matter of `DECISIONS.md`, or the
contract's `thresholds.maxArchitecturalQuestions` when the log sets none. Until
the plan is first approved, each `open` or `answered` decision in the log is
one question, however you phrased it:

- Two decisions in one sentence are two questions.
- A follow-up that clarifies the same decision is not a new question. Keep it in
  the same entry.
- A basic planning question does not count, and it does not go in the log.
- A stop-the-line question does not count. Mark it
  `- **Stop the line:** <name>`, with a name from the list in step 6.
- A decision that the person made without being asked does not count, for
  example a correction to one of your assumptions. Record it as `answered`,
  add `- **Raised by:** <their name>`, and name the same person in
  `Answered by`.
- A decision that the approver sent back does not count. Only the approval
  command writes its `- **Reopened:** <name>, <date> - <reason>` line.
- Nothing counts once the plan is first approved, so an amendment asks what
  the change needs. The approval command records that approval as
  `first_approved` in the log. Never write it yourself.

The validator refuses any other value in those fields. While the plan has never
been approved, it also refuses a log that counts more questions than the limit.
Run it before you commit the log or send the questions.

**Never mark a question you asked as `assumed`.** Never change an answer that
the person gave, and never mark a decision `Raised by` to make room in the
limit. The plan reviewer reads the log's history for each of these. When you
need more questions than the limit allows, record the rest as assumptions. Only
the person can raise the limit.

### When the guidance already answered it

Do not ask a person to re-decide something their own team wrote down. Record it
as `guided`, cite the file, the section if it has one, and the commit you read
it at, and move to the next decision. A `guided` decision does not count toward
the limit.

Write the entry as fully as any other: the question, what it changes, the
options, and why this answer fits. A `guided` decision that only says "the
guidance says so" is not reviewable, and the approver cannot tell a convention
that clearly applies from one you stretched to fit.

`guided` is legal in both planning modes, and nothing converts it later. Say so
if the person asks: approving the plan does not make these theirs, because they
already are.

Two limits. Guidance never settles anything on the stop-the-line list in step
6. And `guided` is for what the guidance actually says, not for what you infer
from its general direction — that is an assumption, and it is recorded as one.

**Never write your own name into `Answered by`.** Record a decision you make
without asking with status `assumed`, in either mode, and leave
`Answered by: pending`. The approval command converts assumptions into answers
in the approver's name, in their commit. That is the whole point of the gate.

### A plan already exists

Interrogate it before defending it. Check it for:

- placeholders that block approval;
- anywhere the plan contradicts `WORK.md`;
- whether one campaign is carrying several subsystems;
- rows whose proof is a description rather than a command;
- any campaign rule the plan waives without saying so.

Several subsystems and a waived rule are stop-the-line questions. Rank the rest
with the other decisions, under the same limit. Record each decision, then
review the plan. Do not skip review because the plan came from a person.

---

## 6. Ask, and record the answers

### Ask in as few messages as you can

1. Write each question into `DECISIONS.md` as an `open` decision: the question,
   why it matters, the options, and your recommendation.
2. Run the validator on the log, and commit it only when it passes.
3. Send the questions in one message, numbered, the highest value first. Follow
   the format in [human-communication.md](human-communication.md#asking-a-question).
   Tell the person that "use your recommendation" is an answer.
4. Wait.
5. Record each answer, set its status to `answered`, and name the person with
   the date. "Use your recommendation" answers the question with your
   recommendation, in their name.

Hold back a question whose options depend on an earlier answer. Ask it in a
later message, when you have that answer. It counts the same as the others.

When the person skips a question, ask it again in your next message. It does
not count twice. Silence is not an answer.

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
Raise it when you find it. When you also have questions waiting to be asked,
send them in the same message.

**Guidance never settles one of these.** Whatever a guidance document says
about browser coverage, the modernization baseline, subsystem boundaries, or
shared APIs, you still stop and ask. A team that wrote "unit tests are enough
for these modules" wrote a preference. They did not waive the gate that
protects them, and they are not in the room to be asked whether they meant to.

This is true in `draft` mode too. Drafting alone changes who answers the
ordinary questions. It does not make any of these your decision.

---

## 7. Write the plan

Write `MIGRATION.md` from the template. Every plan section traces back to an
answered decision, a recorded assumption, guidance, or evidence in the
repository. When a section needs something that none of them gives you, you
have found a new decision. Go back to step 5: record it as an assumption, or
ask it if it outranks the decisions you assumed and the limit has room.

**Show the draft once.** In `together` mode, send the person one message that
summarizes the plan, a few lines for each section, with the assumptions that
would cost the most if wrong first. Do not paste the plan itself. End with
"Does this look right?" and wait. Record each correction as a decision the
person made without being asked: `answered`, and `Raised by` them. In `draft`
mode, do not wait for the person here: the approval
request shows them every assumption.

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
  `capabilities`, and `thresholds.maxArchitecturalQuestions`;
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
they meet them. List every settled decision with its answer. List every
`assumed` decision as something they are about to own by approving, with the
ones that would cost the most if wrong first. List every `guided` decision in
its own section as something their team already owns.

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
