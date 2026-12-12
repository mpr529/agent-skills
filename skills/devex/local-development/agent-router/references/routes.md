# Agent router routes

Catalog SHA-256: `c7094c3091c3af73a58a0fca15dea5cf8ac817b3b5ce53e2fc277694d70b584a`

Closed list of routes. Propose one route ID from this list, or `none` when no route fits.

## ci-investigator

- kind: subagent
- invocation: model
- intent: A subagent that investigates one failing check on a pull request and returns a short root-cause summary.
- not for: Fixing the failure, and checks that pass.
- realizations: cursor `ci-investigator`, claude none

## cursor-guide

- kind: subagent
- invocation: model
- intent: A subagent that answers questions about how Cursor Desktop, the IDE, the CLI, Cloud Agents, Bugbot, and other Cursor features work, from the product documentation.
- not for: Questions about the user's own code or about other tools.
- realizations: cursor `cursor-guide`, claude none

## dart-to-ts-migration

- kind: skill
- invocation: user-only
- intent: Advance one slice of a Dart to TypeScript migration campaign through source proof, implementation, independent review, repair, verification, and two human gates.
- not for: Other language migrations, and TypeScript work with no Dart source.
- command: `/dart-to-ts-migration`
- realizations: cursor `dart-to-ts-migration`, claude `dart-to-ts-migration`

## draft-pr

- kind: skill
- invocation: model
- intent: Open a new draft pull request against master for the current branch, with a formatted title and description.
- not for: Updating the text of a PR that is already up.
- realizations: cursor `draft-pr`, claude `draft-pr`

## explore

- kind: subagent
- invocation: model
- intent: A subagent that searches a codebase quickly. It finds files by pattern, searches for keywords, and answers read-only questions about what is where.
- not for: A guided tour of a whole repository, and any edit.
- realizations: cursor `explore`, claude `Explore`

## general-skill-creator

- kind: skill
- invocation: model
- intent: Create a new agent skill or improve an existing one. Write evals, run benchmarks with variance analysis, and tune the SKILL.md description so it triggers.
- not for: Using a skill that already exists for its normal job.
- realizations: cursor `general-skill-creator`, claude `general-skill-creator`

## guided-review

- kind: skill
- invocation: model
- intent: One guided pass over a change across several aspects at once, such as code review, QA, and security. Reconciles the findings into one slate, walks it with the user, and posts one combined review.
- not for: Answering threads someone already left, and an InfoSec report alone.
- realizations: cursor `guided-review`, claude `guided-review`

## humanify

- kind: skill
- invocation: model
- intent: Rewrite Jira tickets, ADRs, PRDs, and other technical prose that reads as AI-written, so it reads like clear human writing.
- not for: Code or config edits with no prose involved.
- realizations: cursor `humanify`, claude `humanify`

## monitor-ci

- kind: skill
- invocation: model
- intent: Keep watching a branch's builds as they run and repair each breakage as it appears, until everything is green.
- not for: A one-off look at a single red job.
- realizations: cursor `monitor-ci`, claude `monitor-ci`

## pr-description-sync

- kind: skill
- invocation: model
- intent: Rewrite an existing GitHub PR description so it matches the branch's current diff after a rebase, a squash, or more commits.
- not for: Creating a PR from scratch, and replying to reviewers.
- realizations: cursor `pr-description-sync`, claude `pr-description-sync`

## pr-lifecycle

- kind: skill
- invocation: model
- intent: Carry one ticket end to end with a numbered audit trail, from dispatch and plan through implementation, cleanup, deployed QA gate, AI code review, and a final pass on the reviewed commit.
- not for: One isolated step, such as only opening the PR or only answering comments.
- realizations: cursor `pr-lifecycle`, claude `pr-lifecycle`

## pr-prepare

- kind: skill
- invocation: model
- intent: Run several rounds of self-review on your own branch before asking teammates to look. Apply fixes between rounds and upload an audit artifact for each round.
- not for: A single combined pass with posted sign-offs, and deployed testing.
- realizations: cursor `pr-prepare`, claude `pr-prepare`

## pr-qa

- kind: skill
- invocation: model
- intent: Deploy a PR to a free dev service through Bender, confirm the head commit is live, run HTTP checks, and record the QA plan and results.
- not for: Browser testing of front-end UI, and unit tests on a laptop.
- realizations: cursor `pr-qa`, claude `pr-qa`

## pr-review-comments

- kind: skill
- invocation: model
- intent: Triage the review threads on a GitHub PR, fix the valid ones once the user approves, push, and post approved replies. Covers Copilot and CodeRabbit feedback too.
- not for: Reviewing someone else's change from scratch, and failing checks.
- realizations: cursor `pr-review-comments`, claude `pr-review-comments`

## project-intro

- kind: skill
- invocation: model
- intent: Introduce an unfamiliar repository. Describe what the project does, its tech stack, how the folders are laid out, and how to run it locally.
- not for: Finding one file or symbol, and API design guidance.
- realizations: cursor `project-intro`, claude `project-intro`

## resolve-ci-failure

- kind: skill
- invocation: model
- intent: Look at checks that have already failed on GitHub, work out the cause, and push a fix.
- not for: Watching a run that is still going, and a diagnosis with no edits.
- realizations: cursor `resolve-ci-failure`, claude `resolve-ci-failure`

## security-audit

- kind: skill
- invocation: model
- intent: Security+1 pre-analysis of a GitHub PR. Prints a read-only InfoSec report covering Raven findings, secrets, auth, HTTP headers, IAM, supply chain, and workflow scripts.
- not for: General code style feedback, and fixing what it finds.
- realizations: cursor `security-audit`, claude `security-audit`

## workiva-api-design-system

- kind: skill
- invocation: model
- intent: Answer API design questions from the Workiva API Design System pages, such as resource modeling, URL structure, sub-resources, async operations, pagination, and HTTP methods.
- not for: Explaining what an unfamiliar codebase does.
- realizations: cursor `workiva-api-design-system`, claude `workiva-api-design-system`

## workiva-pt-taxonomy

- kind: skill
- invocation: model
- intent: Look up who owns a service, Jira project, or area in the Product and Technology taxonomy, who is on a team, and which team a person is on.
- not for: Questions about code behavior.
- realizations: cursor `workiva-pt-taxonomy`, claude `workiva-pt-taxonomy`
