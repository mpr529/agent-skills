# Dart to TypeScript Migration

An opt-in marketplace plugin that packages Workiva's Dart-to-TypeScript
migration "campaign" methodology for Cursor.

A campaign moves one Dart package to TypeScript, with evidence at every step and
two points where a human decides. The agent proves what the Dart code does
today, writes a plan, has that plan independently reviewed, asks you to approve
it, then implements it one observable slice at a time.

The campaign is finished when one LaunchDarkly flag can switch that package's
seam between the full TypeScript implementation and the full Dart
implementation. The flag defaults to off, so Dart still runs everywhere that
does not opt in. A lower environment can turn the flag on and try the
TypeScript code. Removing the Dart code, and removing the flag checks from
the TypeScript code and from the functional tests, comes after that trial. It
is not part of the campaign.

**Planning is a conversation. Everything after it is not.** Until you approve
the plan, the agent asks you only the questions that matter most: by default,
at most 10 about the code and the migration design. It answers the rest from
the code and your team's guidance, and it shows you each of those answers as
an assumption that you can overturn. It writes every question, answer, and
assumption into the campaign's decision log, so nothing is decided twice and
nothing is quietly guessed. Once you approve, it runs for hours without you and
stops only at the next gate.

You do not need to learn the methodology to run a campaign. The agent asks you
what it needs, in plain language. [`reference/glossary.md`](glossary.md)
explains every term if you want it.

## Start a campaign

Enable the plugin, then paste this:

```text
/dart-to-ts-migration

Campaign slug: accessibility-tags
```

That is the whole prompt. The agent replies with everything it needs to start,
in one message: the repo settings for you to confirm, whether to build the plan
with you or to draft it for you to review, and how many questions it may ask
you. After you reply, it researches the code, asks its questions in as few
messages as it can, has the plan reviewed, and then asks you to approve it.

If you would rather not be involved until the end, say so and it drafts the plan
alone. It still records every answer it made for you, and approving the plan
makes those answers yours.

A guidance document is the best way to get better assumptions and fewer
questions. Write down how your team migrates code, and list it in the repo
settings as guidance or paste it into the kickoff.

You approve the plan, and you hear about anything that blocks the campaign,
unless the repo settings name someone else. The agent finds your GitHub handle
itself, and asks for it only when it cannot.

### Resume a campaign

```text
/dart-to-ts-migration

Resume the accessibility-tags campaign.
```

### Change a repo setting

Settings live in a file, not in the prompt, so they survive between runs and are
reviewable. Ask for the change in plain words:

```text
/dart-to-ts-migration

Change the campaign settings: open campaign pull requests against
integration/dart-to-ts-base instead of master, and route blockers to
someone-else-wf.
```

The agent shows you what would change, explains what it affects, and commits the
file. See [`reference/campaign-config.md`](campaign-config.md) for
every setting and what it does.

### Steer a campaign

```text
/dart-to-ts-migration

For the accessibility-tags campaign: leave the table-properties panel out of
scope for now, and run the browser tests locally rather than waiting for CI.
```

## Status

Version 0.7.0. The methodology, the campaign machinery, and the repo-agnostic
settings contract all ship here. Repo-specific details live behind that
contract.

## What it provides

- **Skill** — `dart-to-ts-migration`: the campaign orchestrator that advances a
  migration through source proof, planning, plan review, implementation,
  independent review, verification, and two human gates. `SKILL.md` also
  states the campaign rules: branch layout, campaign state, the definition of
  done, and how the parent agent checks each subagent result.
  - `playbooks/planning.md` — the interactive half: settings review, the
    planning questions and the question limit, plan authoring, plan review,
    and approval.
  - `playbooks/delivery.md` — session continuation, the end-of-cycle checklist,
    CI triage, and what to do at each outcome.
  - `playbooks/human-communication.md` — how the agent writes when it addresses
    a person.
  - `playbooks/` also covers build commands, source contracts, interop and
    lifecycle seams, state relocation, and UI slices.
- **Agents**
  - `dart-to-ts-plan-reviewer` — adversarial read-only review of a plan, before
    a human is asked to approve it.
  - `dart-to-ts-migration-worker` — owns one observable migration outcome.
  - `dart-to-ts-migration-reviewer` — read-only, adversarial review of changed
    code.
- **Scripts**
  - `check_campaign_contract.py` — is this repo's settings file usable?
  - `validate_dart_to_ts_campaign.py` — is this campaign's state coherent?
  - `approve_dart_to_ts_plan.py` — a human approves a plan.
- **Templates** — blank `WORK.md`, `MIGRATION.md`, `RUN.md`, `DECISIONS.md`, and
  `REVIEW.md`.

## Install

The Workiva AI Marketplace publishes this skill as the
`eng-dart-to-typescript-migration` plugin, generated from Workiva/agent-skills.
It is listed for Cursor, and the generated Claude Code marketplace also lists
it with `defaultEnabled: false`, so it stays off in Claude Code until someone
enables it. To change the skill, follow `CONTRIBUTING.md` in
Workiva/agent-skills. Its tests live in that repository's
`tests/dart-to-ts-migration/` directory and run with
`python3 -m pytest tests/dart-to-ts-migration`.

## Known limitations

**Plan approval is not enforced against the agent.**
`<skill-dir>/scripts/approve_dart_to_ts_plan.py` records a named person's
approval of a migration plan and commits it, but nothing stops an agent from
running it itself, and `--identity` is free text. An agent could approve its
own plan and start the unattended run that follows. **What to do:** run the
approval command yourself, in your own terminal, only after you have read the
plan, and never ask the agent to run it. Before a campaign continues past the
plan gate, find the approval commit
(`dart-to-ts(<slug>): approve migration plan revision N`) and confirm you ran
it. The commit author is whatever git identity the session uses, so a commit
authored by `cursoragent` was not made by a person, and a commit under your own
name only counts if you ran the command (check the session transcript). If you
did not approve, do not let the campaign continue: revert that commit and
approve the plan yourself. Reviewers of a campaign pull request should check
the same thing. Changing this behavior requires a reviewed change to this
skill's files.

**The same gap applies to two more things.** (1)
`approve_dart_to_ts_plan.py` also accepts `--override ID="reason"`, which marks
a plan-review finding (blocker or should-fix) as overridden, and when it
approves it rewrites every decision the agent marked `assumed` as an answer
from the named person ("accepted at plan approval"). Both are recorded under
whatever `--identity` was typed, in the same approval commit, and the validator
accepts any non-empty identity; it does not check who authored the approval
commit. When you check the approval commit, read its changes to `REVIEW.md` and
`DECISIONS.md` as well as `MIGRATION.md`: an override or an "accepted at plan
approval" line is yours only if you ran the command. (2) Final-readiness
approval has no helper and no approval commit. The `Final approval` block in
`RUN.md` is accepted when `Identity` is filled in (not `pending`), `Date` is a
valid date, `Decision` is `approved`, and `Approved SHA` equals
`last_verified_sha`, so an agent can write it. Before you merge or mark a
campaign pull request ready, check who wrote that block and do not rely on its
identity field.

## Adopt this in your repo

Skill-relative paths start from this skill's directory, shown as `<skill-dir>`.

### 1. Enable the plugin

In Cursor, install **Dart to TypeScript Migration** from your team marketplace
under **Settings → Plugins**.

### 2. Let the agent set up the repo settings

Start a campaign. The agent reads the settings, shows them to you in plain
language, and asks for anything missing. It stops if a setting still holds a
placeholder, or if it has nobody to ask for approval, because a campaign that
starts without those fails later in a confusing way.

To check or edit the file yourself instead:

```bash
python3 <skill-dir>/scripts/check_campaign_contract.py
```

```bash
mkdir -p .agents/work/campaigns/dart-to-typescript
cp <skill-dir>/reference/campaign.config.example.json \
  .agents/work/campaigns/dart-to-typescript/config.json
```

[`reference/campaign-config.md`](campaign-config.md) documents every
setting: what it controls, its default, when to change it, and what changes in
the campaign.

### 3. Work on a campaign branch

The agent creates `integration/dart-to-ts/<slug>` from your default branch,
records that branch in the campaign's `RUN.md`, and opens one draft pull request
against the configured PR base, which defaults to your default branch.

### 4. Wire the validator into CI

Add the state validator to your pull-request checks so invalid campaign state
fails the build. See
[`reference/ci-integration.md`](ci-integration.md) for a GitHub
Actions example, exit codes, and how the repo root is resolved.

## Upgrading

### From 0.6.0

Planning now asks one kickoff message of basic questions, then at most
`thresholds.maxArchitecturalQuestions` questions about the code, and records
the rest as assumptions.

Check your settings file:

```bash
python3 <skill-dir>/scripts/check_campaign_contract.py
```

- `thresholds.maxArchitecturalQuestions` is new, and defaults to 10. Until a
  plan's first approval is recorded as `first_approved` in `DECISIONS.md`, the
  validator refuses a decision log that counts more architectural questions
  than the limit.
  - A plan approved under 0.6.0 has no `first_approved`, so its next amendment
    would fail. Add `first_approved: <YYYY-MM-DD>` to the front matter of its
    `DECISIONS.md`, with the date of that approval from `MIGRATION.md`, in a
    commit of its own.
  - A campaign still planning its first plan may also fail. Set
    `question_limit` in its `DECISIONS.md` front matter to the number the
    validator reports, in a commit whose message names you and your reason.
- `reviewers.planApproval` and `reviewers.blocked` now default to `null`, which
  means the person who starts each campaign. 0.6.0 required both, so your file
  already names someone. Keep a handle only when that person reviews every
  campaign in the repo.
- A campaign registered with 0.6.0 has no `Directed by` line in `WORK.md`.
  While a reviewer key is `null`, the validator refuses a campaign that can
  still send a request: one whose `RUN.md` result is not `COMPLETE`. Add the
  line to each, with the GitHub handle of the person who started it. If its
  `RUN.md` records a `last_verified_sha`, the campaign must verify that slice
  again.

### From 0.5.1

No campaign-state migration. Version 0.6.0 removed the hooks, the
campaign-parent rule, and the candidate scanner, and was published for Cursor
only. If you installed 0.5.1 in Claude Code, uninstall that copy. The current
plugin is also listed for Claude Code, off by default (see [Install](#install)).

Check your settings file:

```bash
python3 <skill-dir>/scripts/check_campaign_contract.py
```

- Delete each key that the check reports as removed:
  `branches.cloudPrefix`, `branches.cloudPattern`, `thresholds.loopLimit`,
  `gitNamespace`, and the `candidates` block. They do nothing now. Move a list
  in `candidates.architectureDocs` to `docs.architecture` first.
- Set `commands.setup`, `commands.generate`, and `oracle.location` if the file
  does not set them. Their defaults are now placeholders, which stop a kickoff.
  Set `oracle.location` to `null` when the repo has no browser tests.
- `designSystem.legacy` is no longer a placeholder. Leave it unset when the
  Dart code has no legacy design system to move away from.
- `docs.architecture` now starts empty. The next kickoff proposes documents and
  asks you to confirm them.

### From 0.5.0

No campaign-state migration. The definition of done changed. An approved plan
that does not name one LaunchDarkly flag for its seam, default false, should
be amended before more TypeScript work. False runs the full Dart
implementation. True runs the full TypeScript implementation. Deleting Dart
and the flag checks stays out of the campaign.

### From 0.3.0

Campaigns gained a fifth state file, `DECISIONS.md`, which records every
planning question and its answer. It is required once a campaign asks for plan
approval. A campaign still in planning needs nothing. A campaign already at
`awaiting-plan-approval` or later needs one before it validates again:

```bash
cp <skill-dir>/templates/campaign/DECISIONS.md \
  .agents/work/items/dart-to-typescript/<slug>/
```

Then set `planning_mode`, and write down the questions that were asked and
answered. An empty log with `planning_mode: unset` blocks approval on purpose.

### From 0.1.0

Campaign state moved to version 2: `RUN.md` records the branch the campaign
owns, `REVIEW.md` records what the plan reviewer found, and `DECISIONS.md`
records the planning conversation. Plugin 0.6.0 and later cannot upgrade a
version 1 campaign. Upgrade it with plugin 0.5.1 first:

```bash
python3 <plugin-0.5.1>/scripts/migrate_dart_to_ts_campaign.py \
  .agents/work/items/dart-to-typescript/<slug>
```

`<plugin-0.5.1>` is a copy of this plugin at version 0.5.1.

The upgrade puts the campaign back into planning, because a version 1 campaign
was never reviewed and version 2 requires a review before a human approves a
plan. If the plan was already approved, the upgrade also returns it to draft:
changing an approved plan is an amendment, so a human approves it again. The
earlier approval is preserved in `REVIEW.md` as context.
