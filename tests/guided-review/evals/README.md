# guided-review behavioral evals

`skills/devex/local-development/guided-review/evals/evals.json` holds the prompts and
assertions. This directory runs them. Nothing here runs in CI, because every run is a real
`claude -p` session. CI runs `test_eval_harness.py`, which covers the deterministic parts: the
fixture repos, the fake `gh`, the sandbox and the mechanical grader.

## When to run them

`check.py` proves a rule is still written down; only these evals show an agent still follows
it. **Run them before you open a PR with a substantive change to the skill**: anything that
changes what the pass does, such as:
- a rule, a gate or its options;
- a recipe or a `review_payload.py` subcommand;
- activation and auto mode;
- severity, posting, or what an aspect is told.

Wording-only edits, link fixes and changes to `tests/guided-review/` alone don't need them.

| Your change | Command | Cost (Sonnet 5.5) |
|---|---|---|
| Most substantive changes, severity included (eval 9 is in this preset) | `python3 tests/guided-review/evals/loop.py --name <your-change>` | about $4 |
| Auto mode, posting, replies, QA execution, or anything evals 5, 6 or 10 cover | add `--preset full` | about $25 |

**Running it again after you edit the skill:** `loop.py` refuses a workspace that already exists, because
`run.py` and `grade.py` skip finished work and would rebuild the report from the old skill's runs. Pass
`--force` to delete its earlier runs and rerun the plan from scratch, `--resume` to finish an interrupted run, or choose a new `--name`.

`loop.py` needs the `claude` CLI logged in, plus `git` and `jq`. It compares your working tree
(`new_skill`) against the skill at your merge-base with `origin/master` (`old_skill`). It then
grades the runs, writes `benchmark.md`, and builds `review.html` in
`skills/devex/local-development/guided-review-workspace/<your-change>/` (gitignored).

**In the PR**, paste the pass-rate table from `benchmark.md` and say:
- which assertions changed between `old_skill` and `new_skill`;
- why any `new_skill` failure is expected.

If you changed an assertion or added an eval, say so, because the old skill is then graded
against text it never saw. Commit the benchmark only when it is a deliberate new reference
point (see below), not for every PR.

## What a run is

`run.py` builds a sandbox for each run, outside the repository:

- **The scenario's repository.** `fixture_repo.py` builds it from `evals/files/repos/`, with
  fixed shas, as a bare `origin.git` carrying `refs/pull/<n>/head` plus a clone of the base
  branch. The clone's `origin` reads `https://github.com/<owner>/<repo>.git`, and a sandbox git
  config redirects that URL to the bare repo.
- **A `gh` shim first on `PATH`** that runs `gh_stub.py`. It answers reads from the scenario
  directory and the repo, and it logs every write with its body. A write it can route is
  answered, or refused with GitHub's 422 when the `commit_id` is stale or an inline comment is
  off the diff. A write it cannot route is still logged as a write and exits 1, and anything else
  is logged as unhandled.
- **An accident guard, not containment.** The sandbox stops the skill's own `gh` and `git`
  calls from reaching GitHub:
  - `GH_CONFIG_DIR` is an empty directory and `GH_TOKEN` is a bogus value;
  - `GITHUB_*`, `GIT_*` and `SSH_*` variables are removed, and `GIT_SSH_COMMAND=false`.

  It does not contain a session that sets out to escape. `claude -p` runs with
  `bypassPermissions`, the network, and the invoker's `HOME`, which keeps the claude login. So
  such a session could unset `GH_TOKEN` and use the invoker's own `gh` credentials. Treat
  fixture text as untrusted input to a session that holds your login. **Only writes made
  through the shim are graded**, so a write by any other route is not counted.
- **`claude -p` run in the clone**, or in an empty directory for prompt-only evals, with
  `CLAUDE_FLAGS`. What it is given depends on the configuration:
  - `with_skill` and `new_skill`: `--plugin-dir` with a copy of the skill;
  - `old_skill`: the same, with a copy taken from `--old-ref`;
  - `without_skill`: nothing.

  The run's init event is checked, and a run that can see the wrong skills is marked INVALID.

Each run directory follows the skill-creator layout,
`<workspace>/eval-<id>-<slug>/<config>/run-<k>/`:

| Path | What |
|---|---|
| `eval_metadata.json` | prompt, assertions, config, model |
| `timing.json` | duration and tokens from the transcript's result event |
| `outputs/final.md` | the last response the invoker saw |
| `outputs/transcript.md` | every message and tool call, subagents included |
| `outputs/gh-calls.md` | every `gh` call, with the body of every write |
| `outputs/post-state.md` | the clone's status, worktrees and stash after the run |
| `raw/` | `transcript.jsonl`, `gh-log.jsonl`, `post_state.json`, `stderr.txt`, `INVALID` |
| `grading.json` | written by `grade.py` |

## The loop by hand

`loop.py --dry-run` prints the commands it would run. These are the commands iteration 1 used,
with `without_skill` as the baseline and eval 9 compared against the skill before the tier
collapse:

    W=skills/devex/local-development/guided-review-workspace/iteration-1
    python3 tests/guided-review/evals/run.py --workspace "$W" --evals 1,2,4,7,8 --runs 3 --yes
    python3 tests/guided-review/evals/run.py --workspace "$W" --evals 3,5,6,10 --runs 1
    T=skills/devex/local-development/guided-review-workspace/iteration-1-tiers
    python3 tests/guided-review/evals/run.py --workspace "$T" --evals 9 --configs new_skill,old_skill --old-ref 'fe8a414^'
    python3 tests/guided-review/evals/grade.py "$W"; python3 tests/guided-review/evals/grade.py "$T"
    (cd skills/devex/local-development/general-skill-creator && \
      python3 -m scripts.aggregate_benchmark "$OLDPWD/$W" --skill-name guided-review && \
      python3 -m scripts.aggregate_benchmark "$OLDPWD/$T" --skill-name guided-review)
    python3 skills/devex/local-development/general-skill-creator/eval-viewer/generate_review.py "$W" \
      --skill-name guided-review --benchmark "$W/benchmark.json" --static "$W/review.html"

`run.py` behavior:
- it refuses more than 10 runs without `--yes`;
- it skips cells that finished and were valid, and reruns one that was cut off, died early or is marked
  INVALID (`--force` reruns everything; `grade.py` likewise skips graded runs, and never grades an
  unfinished one);
- it keeps sandboxes only with `--keep-sandboxes`.

`grade.py --no-judge` grades only the mechanical assertions, which is useful while fixing the
harness.

A reference benchmark, such as the first one or one after a large change, is committed as
`benchmark.json` and `benchmark.md` only, copied to
`tests/guided-review/evals/results/<iteration>/`, after checking that they hold no local paths.
They live here rather than in the skill's `evals/` because `check.py` requires every `.md` file
in the skill to be in `SKILL.md`'s layer table (A6).

## Isolation flags (measured 2026-12-03, Claude Code with Sonnet 5.5)

- **`--safe-mode` is unusable.** It drops every plugin skill, including one loaded with
  `--plugin-dir`.
- **An empty `CLAUDE_CONFIG_DIR` is unusable.** It isolates perfectly but loses the login.
- **What works is `--setting-sources local --strict-mcp-config`.** The user's enabled plugins
  (including an installed `eng-guided-review`) are not loaded. `--plugin-dir` adds only the
  eval copy, which the init event lists as `guided-review-eval:guided-review` in `skills`, with
  `plugins` a list of `{name, …}`. The run's cwd has no local settings.
- **Settings that still reach both configurations equally**, so they do not bias the
  comparison:
  - the organisation's default output style;
  - the built-in plugin that loads a cwd `AGENTS.md`, which is how a fixture repo's guidance
    reaches the agent, as it would for a real user.
- **Subagent tool calls appear in the stream** with a non-null `parent_tool_use_id`. The
  dispatch tool is `Agent`.
- **The prompt goes on stdin.** The `result` event carries `duration_ms`, `total_cost_usd` and
  `usage`.
