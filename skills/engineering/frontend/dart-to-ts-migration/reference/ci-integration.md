# Run the campaign validator in CI

`scripts/validate_dart_to_ts_campaign.py` checks that every campaign's
`WORK.md`, `MIGRATION.md`, `RUN.md`, `DECISIONS.md`, and `REVIEW.md` are
well-formed and
consistent with git history (frontmatter and sections, plan-revision
monotonicity, semantic-SHA ancestry, and final-approval coherence).

It also enforces the two gates that protect a plan on its way to a human. From
`awaiting-plan-approval` onward, a
campaign must carry a `REVIEW.md` that describes the plan as it currently
stands, with no unsettled findings. That is what stops a plan reaching a human
unreviewed. It must also carry a `DECISIONS.md` in which no question is left
open and `planning_mode` is set. That is what stops an agent drafting past a
question nobody answered and freezing the guess into an approved plan.

Two other commands are worth running in CI, though neither is required:

- `scripts/check_campaign_contract.py` fails when the repo's settings file is
  unusable, which catches a broken setup before a campaign burns a cycle on it.
- `scripts/approve_dart_to_ts_plan.py` is run by a person, not by CI.

During a campaign, the agent runs this validator at the end of every cycle. In
CI, run it as a required check so that invalid state **fails closed**. It
returns a non-zero exit code when any campaign state is invalid, which fails the
build.

This guide shows where to place your repo's contract file and how to run the
validator on every pull request.

## 1. Add the repo contract

The validator reads one JSON contract from a fixed path in the target
repo (the `CONFIG_RELPATH` constant in `scripts/campaign_config.py`):

```
.agents/work/campaigns/dart-to-typescript/config.json
```

Copy the shipped example as your starting point and edit the values for your
repo:

```bash
mkdir -p .agents/work/campaigns/dart-to-typescript
cp <skill-dir>/reference/campaign.config.example.json \
  .agents/work/campaigns/dart-to-typescript/config.json
```

The validator does not need the file. It reads only `campaignRoot`,
`branches.prBase`, the two `reviewers` keys, `thresholds.continueMaxAttempts`,
and `thresholds.maxArchitecturalQuestions`, and each one has a built-in default.
While a reviewer key is null, a campaign with a `RUN.md` that is not `COMPLETE`
must give a person's GitHub handle in `Directed by`.
Keys you do set are deep-merged over the defaults; a malformed file is ignored
with a warning and the defaults apply. The `campaignRoot` key tells the
validator which directory to scan (default
`.agents/work/items/dart-to-typescript`). Until the approval command records
`first_approved` in a campaign's `DECISIONS.md`, the validator fails a log that
counts more architectural questions than the limit: the log's own
`question_limit`, or `thresholds.maxArchitecturalQuestions` when it sets none.

Replace `<skill-dir>` with the path to this skill's directory. See
[Get the validator into CI](#3-get-the-validator-into-ci) for how that path is
resolved on a build agent.

## 2. Requirements

- **Python 3.9 or later.** The scripts use only the standard library — no
  `pip install` step is needed.
- **The validator's sibling modules.** `validate_dart_to_ts_campaign.py`
  imports `campaign_config`, `campaign_decisions`, and `campaign_review` from
  its own directory. Keep the four files together.
- **Full git history.** The validator inspects commit history with
  `git log`, `git merge-base`, and `git rev-list`. Check out the complete
  history (for example, `fetch-depth: 0` in GitHub Actions); a shallow clone
  breaks the ancestry checks.

## 3. Get the validator into CI

A CI agent has no installed plugin, so make the plugin's `scripts/` directory
available yourself. Use either approach:

- **Check out the agent-skills repo** next to your repo in the CI job, then point
  at its `skills/engineering/frontend/dart-to-ts-migration/scripts/` directory.
  The agent-skills repo is private, so the checkout needs a token that can read it.
- **Vendor the four files** (`validate_dart_to_ts_campaign.py`,
  `campaign_config.py`, `campaign_decisions.py`, and `campaign_review.py`) into
  a tooling directory in your repo. Keep them as siblings and update them when
  the plugin updates.

Either way, set one variable to the directory that holds the scripts and reuse
it in the run step.

## 4. Run the validator

From anywhere inside the repo's git work tree:

```bash
python3 "<scripts-dir>/validate_dart_to_ts_campaign.py"
```

With no arguments the validator discovers every campaign under `campaignRoot`
and validates each one. Pass explicit directories to check only those:

```bash
python3 "<scripts-dir>/validate_dart_to_ts_campaign.py" \
  .agents/work/items/dart-to-typescript/<slug>
```

## 5. GitHub Actions example

This job checks out the target repo with full history, checks out the
agent-skills repo for the scripts, and runs the validator as a required gate.

```yaml
name: dart-to-ts-campaign
on: [pull_request]

jobs:
  validate-campaign:
    runs-on: ubuntu-latest
    steps:
      - name: Check out the repo (full history)
        uses: actions/checkout@v4
        with:
          fetch-depth: 0

      - name: Check out the migration plugin
        uses: actions/checkout@v4
        with:
          repository: Workiva/agent-skills
          # Pin a reviewed commit, so the scripts this job runs change only
          # when you update the SHA.
          ref: <agent-skills-commit-sha>
          # The agent-skills repo is private. Use a read-only token.
          token: ${{ secrets.AGENT_SKILLS_READ_TOKEN }}
          # Do not leave the token in the checkout whose code runs next.
          persist-credentials: false
          path: .dart-to-ts-plugin

      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Validate campaign state
        env:
          # Resolve the repo root explicitly so it never picks up the nested
          # plugin checkout. See "How the repo root is resolved" below.
          CURSOR_PROJECT_DIR: ${{ github.workspace }}
        run: |
          python3 \
            ".dart-to-ts-plugin/skills/engineering/frontend/dart-to-ts-migration/scripts/validate_dart_to_ts_campaign.py"
```

## 6. Exit codes

| Exit code | Meaning |
|---|---|
| `0` | Every discovered (or named) campaign is valid, **or** no campaign directories exist. Nothing to gate — the check passes. |
| `1` | At least one campaign is invalid, or the repo root could not be resolved. The reason is printed to stderr, prefixed with `ERROR:`. |

Because an empty campaign set exits `0`, you can add this check to every repo
before any campaign starts; it stays green until real campaign state appears.

## 7. How the repo root is resolved

`campaign_config.resolve_root()` finds the target-repo root in this order:

1. `CURSOR_PROJECT_DIR`
2. `git rev-parse --show-toplevel`, run from the current working directory

On most CI agents the variable is not set, so resolution falls back to the git
top level. That is correct only when the process runs from inside the target
repo's work tree. If you check the plugin out as a nested path (as in the
example above), set `CURSOR_PROJECT_DIR` to the target repo root so resolution
never resolves to the plugin checkout by accident.

The resolved root is where the validator looks for both the contract file
(`.agents/work/campaigns/dart-to-typescript/config.json`) and the campaign
directories under `campaignRoot`.
