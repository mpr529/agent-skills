# Using skill-creator to validate a skill before contributing

This walkthrough explains how to use `@skills/devex/local-development/general-skill-creator/SKILL.md` to test and improve a skill before submitting it to this repository.
This Workiva-maintained skill is derived from Anthropic's `skill-creator` and adapted for Workiva's local development workflows.

The skill is also published in the Workiva AI Marketplace as the **Skill Authoring** plugin (`eng-skill-authoring`). Install that plugin to use `general-skill-creator` in any repository without referencing this checkout.

`CONTRIBUTING.md` requires that skills be "developed and validated outside this repository" with "repeatable value in real workflows." `skill-creator` is the recommended way to do that validation rigorously.

---

## What skill-creator does

`skill-creator` gives you a structured loop for iterating on a skill:

1. Write a draft skill
2. Run a small set of test prompts — once *with* the skill and once *without* (baseline)
3. Review the outputs side by side and grade them against assertions
4. Improve the skill based on what you find
5. Repeat until the skill consistently beats the baseline

The key artifact is the **eval viewer** — a browser UI that lets you compare outputs, read assertion grades, and leave feedback. When the skill is ready, you can also run a description optimizer that improves triggering accuracy.

---

## When to use it

Use `skill-creator` any time you are:

- Writing a new skill for this repository
- Improving an existing skill that has received bug reports or feedback
- Unsure whether a skill is actually helping compared to a model answering on its own

Every new or changed skill in this repository requires committed evals in `evals/evals.json`, and `skill-creator` is the recommended way to build and iterate on them.

---

## Step-by-step walkthrough

This walkthrough follows an actual run of the `add-analytics` skill. That skill is no longer in this repository: it now ships in the Analytics plugin (`wk-analytics`) in the AI Marketplace, maintained in [`Workiva/analytics`](https://github.com/Workiva/analytics). The patterns generalize to any skill; substitute your own skill's name and path.

### 1. Prepare your skill and test cases

Your skill lives in a directory like:

```
skills/<domain>/<area>/<skill-name>/
├── SKILL.md
├── evals/
│   ├── evals.json
│   └── files/         ← input files for test cases
└── references/        ← optional supporting docs
```

`evals/evals.json` holds the test cases. Each one has a prompt (what a user would type), optional input files, and assertions (things that must be true in the output):

```json
{
  "skill_name": "add-analytics",
  "evals": [
    {
      "id": 1,
      "prompt": "Emit an analytic when the user hits the 'Track CTA click' button.",
      "files": ["evals/files/ts_project/"],
      "assertions": [
        "The package.json file has a dependency on the '@workiva/analytics' package",
        "The 'trackCtaClickButton' click handler emits an analytic"
      ]
    }
  ]
}
```

**Write 2–4 test cases** that cover realistic user requests — not textbook examples. Include input files when your skill involves modifying an existing codebase.

### 2. Invoke skill-creator

In Cursor or Claude Code, reference the local skill directly:

```
@skills/devex/local-development/general-skill-creator/SKILL.md
```

Then tell it what you want — for example:

```
Evaluate the test cases for the 'add-analytics' skill
```

`skill-creator` will find your `evals.json`, read your skill, set up a workspace, and run the evaluations.

### 3. What happens during a run

`skill-creator` launches two agents **in parallel** for each test case:

- **with-skill**: reads your `SKILL.md` and completes the task following it
- **without-skill** (baseline): completes the same task with no skill, relying only on general knowledge

Both agents save their outputs to a workspace directory alongside your skill:

```
<skill-name>-workspace/
└── iteration-1/
    └── eval-1-track-cta-click/
        ├── eval_metadata.json
        ├── with_skill/
        │   ├── outputs/       ← modified files produced by the agent
        │   ├── grading.json
        │   └── timing.json
        └── without_skill/
            ├── outputs/
            ├── grading.json
            └── timing.json
```

After the runs complete, `skill-creator` grades each run against your assertions and generates a `benchmark.json` with pass rates, timing, and token usage.

### 4. Review the results in the eval viewer

`skill-creator` opens a browser-based viewer at a local port. It has two tabs:

**Outputs tab** — one test case at a time. For each, you see:
- The prompt
- The with-skill output (rendered inline when possible)
- The without-skill output
- Assertion grades (pass/fail with evidence)
- A feedback text box

Click through each test case. Read the outputs, not just the grades. Leave notes in the feedback box about anything you want changed. When done, click **Submit All Reviews** to save your feedback.

**Benchmark tab** — aggregate stats: pass rate, time, and token usage for each configuration, with per-eval breakdowns.

### 5. Interpret the results

A high pass rate does not always mean the skill is working. After our `add-analytics` run, both configurations scored 2/2 on assertions — but the actual outputs were very different:

| | With skill | Without skill |
|---|---|---|
| Provider pattern | `AmplitudeESMProvider` (correct) | `createAnalytics()` (does not exist) |
| Provider registered | Yes | No |
| Global properties | `organization_id` + `workspace_id` | Missing |
| Feature flags | Stubbed | Not present |

The assertions were too permissive — they passed for any code that added the package and called something named `track`. This is a common failure mode.

**How to tell if your assertions are discriminating:**
- If both configurations pass at the same rate, your assertions are probably not testing what matters
- The grader will flag assertions that pass trivially and suggest alternatives
- Good assertions test correctness and completeness, not just presence

For the `add-analytics` skill, the right assertions would be:

- The `@workiva/analytics` dependency is in the `dependencies` field (not `devDependencies`)
- `AmplitudeESMProvider` or `AmplitudeMFEProvider` is imported and registered
- `setGlobalProperties` is called with `organization_id` and `workspace_id`
- The `trackCtaClickButton` click handler calls `analytics.track()`

### 6. Iterate

After reviewing, tell `skill-creator` what to improve:

```
The assertions aren't strong enough — add checks for provider registration and
global properties. Then run another iteration.
```

`skill-creator` will update your `evals.json`, revise the skill if needed, and rerun — this time showing the previous iteration's output alongside the new one so you can see whether things got better.

Keep iterating until:
- The with-skill run consistently outperforms the baseline
- Your feedback across test cases is mostly empty (nothing to complain about)
- The grader is not flagging assertion gaps

### 7. Optimize the skill description (optional)

The `description` field in your `SKILL.md` frontmatter controls when your agent decides to use the skill. After the skill content is solid, you can run the description optimizer:

```
Run the description optimizer for add-analytics
```

This generates 20 trigger/no-trigger eval queries, lets you review and edit them, then runs an optimization loop that finds the description with the best triggering accuracy on a held-out test set. It shows you a before/after report and writes the best description back to your `SKILL.md`.

---

## Tips from real runs

**Both agents hit permission restrictions.** Sub-agents launched by `skill-creator` may not have Write or Bash permissions depending on your agent settings. If this happens, `skill-creator` will reconstruct the outputs from what the agent described. You can prevent it by allowing those permissions upfront.

**Baseline agents know more than you expect.** Modern coding agents have broad knowledge of popular libraries. For a well-known package, the baseline might produce passable code even without the skill. Your skill needs to add something the model genuinely wouldn't do on its own — internal patterns, required config, non-obvious decisions.

**Start with 2–3 test cases, not 10.** A small set lets you iterate quickly. Expand the test set once the skill is stable and you want confidence it generalizes.

**Read the transcripts, not just the outputs.** The grader reads the execution transcript to understand what the agent did and why. Sometimes an output looks correct but was produced by a different path than the skill intended. The transcript reveals this.

---

## Where to go from here

Once your skill passes evals consistently and the description is optimized, follow [How to Add or Change a Skill](../CONTRIBUTING.md#how-to-add-or-change-a-skill) in `CONTRIBUTING.md` to open a PR. Commit `evals/evals.json` in the skill directory and include your eval results in the PR description.
