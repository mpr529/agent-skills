# The campaign contract

The campaign contract is one JSON file that holds every repo-specific value a
migration campaign needs. It lives at:

```text
.agents/work/campaigns/dart-to-typescript/config.json
```

Every key has a built-in default. Four of those defaults are placeholders that
you must replace. You change only the values that differ for your repo.

## How to change it

You have two ways to change the contract.

**Let the agent do it.** When you start a campaign, the agent shows you the
contract in plain language and asks whether it is correct. If you say no, it
walks through the keys you want to change, then writes the file and commits it.
This is the normal path, and it is why you do not have to read this page to get
started.

**Edit the file yourself.** Copy the example and edit it:

```bash
mkdir -p .agents/work/campaigns/dart-to-typescript
cp <skill-dir>/reference/campaign.config.example.json \
  .agents/work/campaigns/dart-to-typescript/config.json
```

Then check your work:

```bash
python3 <skill-dir>/scripts/check_campaign_contract.py
```

The checker looks for unresolved placeholders, reviewer values that are not a
handle, a question limit that is not a whole number, branches that do not
exist, and paths that are not there. It warns about document lists that are not
set yet, and about keys that no longer do anything. It does not run your build
commands.

## Two things stop a campaign

The agent refuses to start a campaign in two cases, whatever else you tell it.

**A value still holds a placeholder.** Four built-in defaults ship as
placeholders: `commands.setup`, `commands.generate`, `commands.tsCheck`, and
`oracle.location`. No default can know your repo's build targets or where its
browser tests live. A campaign that starts with one of these fails later with a
confusing shell error.

**Nobody can be asked to review.** When a reviewer key is null, the agent asks
the person who started the campaign. If it cannot find that person's GitHub
handle, it asks for it once, in the kickoff message, and does not start until
it has one. Without a handle, nobody can be asked to approve a plan or help
with a blocker.

---

## `campaignRoot`

**Controls** where campaign state files live. Each campaign gets its own
directory under this path, named after its slug.

**Default** `.agents/work/items/dart-to-typescript`

**Change it when** your repo keeps agent state somewhere else.

**In the campaign** the agent creates `<campaignRoot>/<slug>/` and writes
`WORK.md`, `MIGRATION.md`, `RUN.md`, `DECISIONS.md`, and `REVIEW.md` there. The
validator scans this path.

---

## `branches`

### `branches.defaultBranch`

**Controls** the protected branch a campaign starts from and compares against.

**Default** `master`

**Change it when** your repo uses `main` or another name.

**In the campaign** the agent creates its campaign branch from this branch and
never pushes to it. `branches.prBase` follows this value unless you set
`prBase` yourself.

### `branches.campaignPrefix`

**Controls** the name of the branch a campaign runs on. The campaign's slug is
appended to it.

**Default** `integration/dart-to-ts/`

**Change it when** your repo has a branch naming convention that this would
violate.

**In the campaign** the agent creates and pushes
`<campaignPrefix><slug>`, for example
`integration/dart-to-ts/accessibility-tags`, and records it in `RUN.md` as
`branch:`.

### `branches.prBase`

**Controls** the branch the campaign's draft pull request opens against.

**Default** follows `branches.defaultBranch`.

**Change it when** your team deliberately stacks campaigns on a long-lived
integration branch. This is unusual, and it has a cost: a PR against a branch
your CI does not build gets no build results and no test results.

**In the campaign** the agent opens one draft PR against this branch. The plan's
changed-path check also uses it as the diff base. If this differs from
`defaultBranch`, the plan reviewer raises a finding that a human must
acknowledge before approval. The campaign is not blocked, but the choice is
recorded.

---

## `reviewers`

### `reviewers.planApproval`

**Controls** who the agent asks for every campaign decision: approving the
plan, settling a review finding the agent cannot repair, and approving final
readiness.

**Default** `null`, which means the person who starts the campaign. The agent
records that person's GitHub handle in `WORK.md` as `Directed by`. With null,
the person who directs the campaign approves their own plan.

**Change it when** your repo needs a second person to approve. Set the handle
of the person or team who must approve every campaign in this repo, whoever
starts it.

**In the campaign** when a cycle ends needing a human decision, the agent
requests review from this handle on the campaign pull request and stops. Only a
technical blocker goes elsewhere, to `reviewers.blocked`.

### `reviewers.blocked`

**Controls** who the agent escalates a blocker to.

**Default** `null`, which means the person who starts the campaign, as
recorded in `WORK.md`. With null, the person who directs the campaign handles
its blockers too.

**Change it when** blockers in this repo go to a named escalation contact,
such as a platform team.

**In the campaign** when the agent cannot resolve a technical or external
blocker, it requests review from this handle and stops.

---

## `capabilities`

### `capabilities.localApplicationRun`

**Controls** whether this environment can run the browser tests locally.

**Default** `false`

**Change it when** the agent has access to a local application harness, such as
`wk local`.

**In the campaign** when `true`, the agent runs the routed application flow
itself and records the result as evidence. When `false`, the same situation
stops the campaign and asks you to run it. Setting this correctly is what keeps
the agent from either pretending it ran something or stopping when it did not
need to.

---

## `thresholds`

### `thresholds.continueMaxAttempts`

**Controls** how many cycles one slice may take during implementation and
acceptance before the campaign stops and asks.

**Default** `3`

**Change it when** repeated attempts are wasting time, or stopping too soon.

**In the campaign** the `attempt` counter in `RUN.md` is compared against this.
The validator rejects progress past the limit, so the slice stops. It is marked
blocked for a technical cause, or it goes back to planning for a person to
decide.

### `thresholds.planReviewRounds`

**Controls** how many repair rounds a plan gets before unresolved findings go to
a human.

**Default** `3`

**Change it when** review is finding too little to justify the rounds, or
plans need more passes.

**In the campaign** the plan reviewer returns findings, the agent repairs them,
and the reviewer rereads. After this many rounds, anything still unresolved is
escalated to you instead of tried again.

### `thresholds.maxArchitecturalQuestions`

**Controls** the repo's default for the most architectural questions the
planner may ask you before a plan is first approved: questions about the code
and the migration design, such as where the seam starts and ends.
[Planning](../playbooks/planning.md#what-counts-toward-the-limit) says what
counts.

**Default** `10`

**Change it when** migrations in this repo are complex enough that a wrong
assumption is expensive. A higher limit can mean more questions before the
plan and fewer code changes after the migration. A lower limit keeps planning
quiet, and `0` means the planner asks only the stop-the-line questions. A
guidance document is the best way to improve accuracy and get fewer questions:
write down how your team migrates code, and list it in `docs.guidance` or
paste it into the kickoff.

**In the campaign** the kickoff tells you the limit. A number you choose there
applies to that campaign only, as `question_limit` in its `DECISIONS.md`. The
planner researches first, ranks what it could not settle by the cost of a
wrong assumption, and asks only the top questions, up to the limit. It records
every other decision in `DECISIONS.md` as an assumption, with its reasons, and
you can overturn any of them at plan approval. The validator enforces the
limit. The value must be a whole number of `0` or more.

---

## `commands`

These are the exact commands the campaign runs. Give the real command for your
repo, including any directory change it needs.

### `commands.setup`

**Controls** the command that prepares a working tree.

**Default** `<setup-command>` — **a placeholder you must replace.**

**In the campaign** the agent runs this before work that needs dependencies
installed or generated code present.

### `commands.jsbindings`

**Controls** the command that builds the JavaScript bindings.

**Default** none. Most repos have no bindings to build, so leaving this unset
is normal and does not stop a campaign.

**Change it when** your repo generates interop bindings that a campaign command
consumes.

**In the campaign** the agent runs this only for work that consumes those
bindings, never as part of routine setup.

### `commands.analyze`

**Controls** the Dart static analysis command.

**Default** `dart run dart_dev analyze`

**In the campaign** part of the checks a slice must pass.

### `commands.test`

**Controls** the Dart test command.

**Default** `dart run dart_dev test`

**In the campaign** this is how the agent proves what the Dart code does today,
before anything moves to TypeScript.

### `commands.generate`

**Controls** the code generation command.

**Default** `<generate-command>` — **a placeholder you must replace.**

**In the campaign** the agent runs this and compares generated output before and
after a change, so generated churn does not hide in a slice.

### `commands.tsCheck`

**Controls** the TypeScript package check command.

**Default** `pnpm -F <ts-package> run check` — **a placeholder you must
replace.**

**In the campaign** this is how the agent proves the TypeScript version works.

---

## `docs`

Documents the campaign reads, grouped by the role that reads them. Each entry
is a path to a file, or to a directory, which expands to the `*.md` files
directly inside it, sorted by name and not searched recursively.

> **Moved.** This list used to be `candidates.architectureDocs`. Since plugin
> 0.6.0 the old spelling does nothing, and the contract checker warns while a
> contract still sets it. Move the list here, then delete the old key.

### `docs.architecture`

**Controls** which documents say how your repo is built: its layers,
boundaries, and owners.

**Default** none. The list is empty unless you set it. When it is not set, the
kickoff proposes documents that it finds and asks you to confirm them.

**Change it when** your architecture notes move, or someone writes a new one.

**In the campaign** the parent agent checks the plan's boundaries and ownership
against these while planning, and gives their paths to the plan reviewer. An
entry that is not there draws a warning, not a stop.

### `docs.guidance`

**Controls** which of your own documents the campaign agents read.

**Default** none. The list is empty unless you set it, and an empty list is a
perfectly normal contract.

**Change it when** your team has written down how migrations should be done in
this repo, and you want the agent to know it without somebody repeating it in
every campaign.

**In the campaign** the parent agent reads every entry while planning, the
migration worker reads them while writing TypeScript, and the plan reviewer
reads them when it reviews the plan. Unlike `docs.architecture`, a configured
entry that is not there **stops the campaign**. A convention that silently
fails to apply produces a plan that looks correct and is not.

Three rules govern what guidance can do:

- **It informs; it never decides.** Guidance can settle an ordinary planning
  question without interrupting you. It can never settle a discovery that
  changes what the campaign is, and it can never override a campaign rule.
  When guidance and a campaign rule disagree, the agent says so, recommends a
  resolution, and waits for you.
- **It is cited.** An answer that came from guidance is recorded in
  `DECISIONS.md` with status `guided` and the file it came from, and the plan
  records which guidance it was built on and at which commit.
- **It may be departed from, but not silently.** A plan that takes a different
  approach and says why is fine. A plan that departs without saying so is a
  review finding.

#### What goes in a guidance document

Nothing is required. There is no template, and freeform prose is expected,
because the point is that you write down what you already know in your own
words. In practice these documents tend to hold three kinds of content, and it
helps the agent when all three are present:

- **Analysis steps** — what to enumerate about a candidate before planning it.
  "Categorize every direct dependency." "List the public API this subpackage
  exposes."
- **Conventions** — what the answer usually is in this architecture. "Network
  responses cache through TanStack Query." "An event the action depends on
  should be injected, not emitted."
- **Output expectations** — what you want to see in the plan. "A table of each
  dependency with how it changes and how confident you are."

Write conventions as defaults rather than laws, and say so. The agent is
expected to depart from one when the code calls for it, and to name the
departure in the plan when it does.

Keep the list short. Every campaign reads all of it, so a handful of focused
documents beats a shelf of them. The contract checker warns above ten files.

---

## `designSystem`

### `designSystem.name` and `designSystem.package`

**Controls** the design system the TypeScript code should use.

**Defaults** `Unify` and `@workiva/unify`

**Change it when** your repo targets a different design system.

**In the campaign** new TypeScript UI is built with this, and the plan records
any accepted visual differences.

### `designSystem.legacy`

**Controls** the old design system the Dart code uses, if there is one.

**Default** none.

**Change it when** the Dart code still uses a design system that the migration
moves away from.

**In the campaign** a UI slice stops at the plan gate when its surface still
needs to move from this design system to `designSystem.name`, because
modernizing the Dart side comes first.

---

## `oracle`

The oracle is the test that proves the feature still works for a real user,
through the real interface. It is the strongest evidence a campaign has, which
is why the plan freezes specific oracle cases before any TypeScript work starts.

### `oracle.kind`

**Controls** which browser test framework the oracle uses.

**Default** `puppeteer`

**Change it when** your browser tests use something else.

**In the campaign** this tells the agent what kind of cases to look for.
Converting these tests to a different framework is not campaign work.

### `oracle.location`

**Controls** where those browser tests live. This may be a path or a package
name found anywhere in the repo.

**Default** `<browser-test-location>` — **a placeholder you must replace.** Set
it to `null` when the repo has no browser tests. Planning then asks how to
prove the feature works without them.

**In the campaign** before a plan can be approved, the agent audits the cases
here that exercise the feature through the LaunchDarkly selection flag, and
freezes them in the plan. During acceptance it runs them with the flag off
(full Dart) and with the flag on (full TypeScript). The flag checks in these
tests stay. Deleting them is later work, after a lower environment has tried
the TypeScript path.
