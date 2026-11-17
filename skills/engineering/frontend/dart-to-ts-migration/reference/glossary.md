# Glossary

Campaign words, in plain language. Written for someone who has never run a
campaign.

If the agent uses a word from this list without explaining it, that is a bug.
Ask it to say what it means.

## The big ones

**Campaign** — one migration project: move one Dart package to TypeScript,
from start to finish. A campaign has its own branch, its own plan, and its own
pull request. It is finished when one LaunchDarkly flag can select the full
TypeScript implementation of that package's seam, the flag defaults to off,
and the full Dart implementation still runs when the flag is off. Deleting
Dart, and deleting the flag, comes later, after a lower environment has tried
the TypeScript path.

**Candidate** — a Dart package that could be migrated. A campaign migrates one
candidate.

**Slug** — the campaign's short name. It is used in the directory, the branch,
and the commit messages, so a campaign has exactly one.

**Slice** — one step of the migration that you can watch working on its own. A
slice is big enough to be observable and small enough to review.

**Semantic cycle** — one round of work: pick a slice, write it, have it
reviewed, test it, and record what happened.

## Proof and testing

**Source proof** — running the Dart tests that already exist, to establish what
the code does today. The TypeScript version is judged against that, not against
what anyone remembers.

**Source contract** — the written list of behaviors the TypeScript version must
match. It is the first slice of every campaign.

**Disposition** — what happens to each behavior: move it to TypeScript, keep it
in Dart, or delete it.

**Oracle**, or **application oracle** — the browser test that proves the feature
still works for a real user, through the real interface. It is the strongest
evidence a campaign has.

**Judge** — whichever test decides pass or fail for a behavior.

**Paired-native** — Dart and TypeScript each have their own tests for the same
behavior. The tests are separate, so they can drift.

**Shared oracle** — one set of test cases that both Dart and TypeScript run, and
both must produce the same result. Stronger than paired-native, and rarer.

**Mutation probe** — deliberately break something to confirm the tests catch it.
A test that passes when the code is broken is not proof.

**Durable evidence** — proof that survives the session: a recorded test run, a
CI result, a commit. Not "I checked it".

## The plan

**The plan** — `MIGRATION.md`. What the campaign will do, in order, and what
will count as done.

**Charter** — `WORK.md`. Why the campaign exists, what is in scope, and what
finishing means. A human owns it.

**Freeze** — write something into the plan so it cannot change without a new
approval.

**Named approval** — a specific person approves, by name and date, in writing.
Not a thumbs-up, and never the agent.

**Plan revision** — approved plans are numbered. Changing an approved plan
creates the next revision and needs another approval.

**Amendment** — a change to a plan that was already approved.

**Modernization baseline** — the commit where the Dart cleanup work for this
package was finished. Campaign work does not substitute for that cleanup.

**Decision log** — `DECISIONS.md`. Every decision that shapes the plan: each
question the agent asked you while planning, with your answer and the date, and
each decision it made without asking, with its reasons. It exists so a decision
is made once, and so the next session can tell a settled question from one
nobody asked.

**Planning mode** — how the plan gets built. `together` means the agent asks
its questions before it writes the plan, and shows you the draft before review.
`draft` means it researches, writes the plan alone, and asks only what it cannot
responsibly assume. In both modes, it marks every answer it made for you as an
assumption.

**Basic planning question** — a question about how the campaign runs, not about
the code: whether the settings are right, which documents to use, how to build
the plan, and how many architectural questions the agent may ask. The agent
asks them in one message, with the answer it proposes for each.

**Architectural question** — a question about the code and the migration
design, such as where the seam starts and ends. Before you approve the plan,
the agent asks at most 10 of these, unless the repo settings or your kickoff
set another limit. It asks the ones that would cost the most if it guessed
wrong.

**Stop-the-line question** — a discovery that changes what the campaign is,
such as a feature that no browser test covers. The agent always asks it, with
its other questions when it can, and it never counts toward the limit.

**Assumption** — a decision the agent made without asking you, recorded with the
evidence and its reasons. Approving the plan makes each assumption yours.

**Guidance** — your team's own writing about how migrations should be done in
this repository: the patterns to use, what replaces an event or a store, how an
interop seam is normally shaped. Optional, freeform, and listed in the contract
under `docs.guidance`. The agent reads it while planning, and workers read it
while writing TypeScript.

**Guided decision** — a question the agent did not ask you, because your
guidance already answered it. The decision records the answer and cites the file
it came from. Approving does not make it yours, because it already is. If one is
wrong, you send it back rather than approving around it.

**Reopening** — sending a guided or assumed decision back to be answered. It
returns the decision to `open` and refuses the approval, on the record, with
your reason.

**Plan review** — an independent agent reads the plan and reports what is wrong
before a human is asked to approve it. Its findings live in `REVIEW.md`.

**Finding** — one problem the reviewer found. It is a `blocker` (the plan cannot
go to a human), a `should-fix` (the plan would mislead whoever implements it),
or a `note` (worth knowing).

**Override** — a named human accepts a finding instead of fixing it, with a
reason, on the record.

## Code and structure

**Seam** — the place where Dart and TypeScript meet. The campaign's flag
selects the whole seam, not a piece of it.

**Interop** — the code that lets Dart and TypeScript call each other.

**Routing** — which version actually runs: the Dart one or the TypeScript one.
In this campaign, routing is the LaunchDarkly flag.

**Selection flag** — the one LaunchDarkly flag for the campaign seam. It
defaults to false. False runs the full Dart implementation. True runs the full
TypeScript implementation. A missing flag is false. The plan records the flag
key. There is one flag for the seam, not one flag per slice.

**Fallback** — going back to the Dart version when the TypeScript version fails
to start. This campaign does not build that path. When the flag is on, a
TypeScript failure stays a TypeScript failure. Build a fallback only when a
named person asks for it and the plan records that exception.

**Aggregate feature** — one object in TypeScript that owns the whole feature, so
there is exactly one thing to create and one thing to clean up.

**Lifecycle ownership** — who creates each thing, who cleans it up, and in what
order.

**Candidate-local** — the code lives with the package being migrated, rather
than in shared code. This is the default.

**Promotion** — moving code from candidate-local into shared code. It needs a
second real consumer and its own plan.

**Quarantine** — moving an unrelated fix out of the campaign, so the campaign's
diff stays about the migration.

## State and process

**Campaign state** — the five files that describe a campaign: `WORK.md`,
`MIGRATION.md`, `RUN.md`, `DECISIONS.md`, and `REVIEW.md`.

**Contract** — the settings for one repository, in
`.agents/work/campaigns/dart-to-typescript/config.json`. See
[campaign-config.md](campaign-config.md).

**Branch claim** — the branch a campaign says it owns, recorded in `RUN.md`.
The agent reads and writes campaign state only on that branch.

**Semantic SHA**, or `last_verified_sha` — the exact commit the evidence applies
to. If anything else changes afterwards, the evidence no longer holds.

**Gate** — a point where a human must approve. There are two: the plan, and
final readiness.

**Phase** — where the campaign is: `planning`, `awaiting-plan-approval`,
`implementation`, `acceptance`, `awaiting-final-approval`, `complete`, or
`blocked`.

**Dependency-ready** — a slice whose prerequisites are finished, so it can be
worked on now.

**Portfolio** — the list of all campaigns in the repository.

## What the agent reports

**`PROGRESSED`** — one slice moved forward. Work continues.

**`NEEDS_HUMAN`** — a decision is needed from a person. Work has stopped.

**`BLOCKED`** — something is stuck that the agent cannot resolve. Work has
stopped.

**`COMPLETE`** — the campaign is finished and approved.
