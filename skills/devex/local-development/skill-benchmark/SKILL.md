---
name: skill-benchmark
description: Run two skill/workflow variants as separate background sessions, N runs each, and compare real usage metrics (cost, tokens, time) plus blind-judged quality. Uses one fixed script for launching, metrics, judging and the report — agents never touch JSON.
metadata:
  owner: ryancolvard-wk
  version: "4.5.0"
---

# Benchmark

Run two variants of a skill, workflow, or agent configuration as **separate background Claude Code sessions**, each in its own fresh workspace (a git worktree at the same commit, or a plain scratch dir for non-code skills), repeated N times. Cost and tokens come from the runtime's own records; quality comes from an optional blind judge. Everything that touches JSON lives in one script:

```
BENCH=~/.claude/skills/skill-benchmark/scripts/bench.py
```

| Subcommand | Purpose |
|---|---|
| `setup <dir> ...` | Pin task, models, expected skill/agent, base commit, Claude Code version, N runs |
| `launch <dir> [--run k\|all]` | Create a workspace per variant/run (detached worktree at the base commit, or a seeded scratch dir) and start a `claude --bg` session in it |
| `status <dir>` | One JSON line: state of every session (+ judge), and `all_done` |
| `collect <dir> [--run k\|all] [--narrate <model>\|--no-narrate]` | Stop finished sessions (flushes the cost record), harvest outputs, capture diffs, validate runs, write metrics and each run's `agents.md` |
| `judge <dir> [--model opus]` | Launch a blind judge over every valid A/B pair (X/Y labels, randomized per run) |
| `report <dir>` | Write `report.md`: median (min–max) per metric, noise-aware winners, judge scores, excluded runs |
| `cleanup <dir>` | Stop sessions and remove the benchmark workspaces |

## Parameters

Parse from the user's input; ask if the two variants or the task aren't clear.

- **task** (required): what both variants do.
- **variant_a / variant_b** (required): what differs — skill version, model, agent type, prompt approach.
- **runs** (default 3): runs per variant. One run is noise; say so if the user insists on 1.
- **model**: pin it for both variants even when it's not the variable (default to the current session's model).
- **models** (optional sweep): run the whole A/B comparison once per model, e.g. `opus,sonnet`. Use when the change could behave differently per model (prompt wording, instruction density, agent delegation). Multiplies sessions by the number of models.
- **judge** (default yes for code/plan deliverables): blind quality scoring.
- **narrate** (default on, Haiku): an LLM-written walkthrough of each run's agent handoffs (~$0.01–0.05 per run; Sonnet ~3–5× that). Override with `--narrate <model>`, or skip with `--no-narrate`. The diagram and per-agent log are always produced and cost nothing.

- **workspace** (default `worktree`): `worktree` for skills that change a repo; `dir` for skills that don't need one (writing, research, planning from fixtures). See Preflight.
- **rubric** (optional): judge dimensions as a file, one `name: description` per line. Defaults: worktree → correctness, code_quality, plan_fidelity, merge_readiness; dir → correctness, completeness, quality, task_fidelity. Write a custom one whenever the defaults don't fit the deliverable.
- **side effects**: outward-facing tools (git push, gh PR/issue writes, GitHub/Jira/Confluence/Slack writes) are denied by default via `--disallowedTools`, sub-agents included. Add patterns with `--deny`; drop the defaults only with `--allow-side-effects` when the skill's point is the side effect, and confirm with the user first.
- **changed** (strongly recommended): which component(s) actually differ — sub-agent types (`architect`, `reviewer`, …) and/or `main`. If the user doesn't say, diff the two skill/agent directories and propose the list.

**Comparing two versions of the same skill:** they need distinct names, e.g. copy the old one to `~/.claude/skills/<name>-legacy/` (see `dev-team-legacy`). Otherwise neither the session nor the validator can tell them apart.

## Instructions

### Step 1: Preflight

- **Permission mode.** Default is `auto`: the sessions run unattended, and Claude Code's classifier approves routine tool calls and blocks risky ones, so no one-time disclaimer is needed. Verified on a `dev-team-legacy` vs `dev-team` run, where both sessions finished without blocking. Use `--permission-mode bypassPermissions` only if a run stalls as `blocked` on a prompt `auto` won't approve; it skips all checks, so tell the user and get confirmation first, and `--bg` refuses it until they have run `claude --dangerously-skip-permissions` once interactively. `--permission-mode acceptEdits` suits only tasks that need no Bash.
- **Workspace.**
  - `worktree` (default): worktrees are created under `<repo>/.claude/worktrees/`, which must be a trusted workspace (any repo you've used Claude Code in). The base commit defaults to the repo's `HEAD`; pass `--base <ref>` to pin something else.
  - `dir`: each run gets `<scratch-root>/bench-<slug>-<v>-r<k>`, a copy of `--seed` (or empty), with no git. Claude Code trusts a workspace by its git root, so the scratch root (default `~/bench-workspaces`) must be outside any repo and trusted once: have the user run `claude` in it interactively and accept the trust prompt. Until then `launch` fails with "Workspace not trusted" and cleans up after itself.

### Step 2: Decide what to measure

Whole-workflow cost is dominated by run-to-run noise (plan length, review rounds, sub-agent count), so a change to one agent is usually invisible in the total. Pick one mode:

| Mode | When | Flags |
|---|---|---|
| **Focused** | The change is one agent/phase but it needs the real upstream context | full run + `--changed <types>` |
| **Isolated** | The changed agent can run alone given fixed inputs (e.g. a reviewer over a fixed diff, an implementor over a fixed plan) | `--as-agent-a/-b` + `--fixture`, often `--base <branch-with-implementation>` |
| **Whole workflow** | The change affects orchestration itself | neither |

Isolated is the cleanest: both variants get identical inputs, so variance comes only from the changed agent. Focused still reports the changed component's own cost, but a different upstream plan hands it different work. Fixtures usually come from a prior run (e.g. `plan.md` from `$OLD_DIR/variant_a/run_1/`).

### Step 3: Set up

```bash
DIR=~/.claude/benchmarks/$(date +%Y%m%d-%H%M%S)-<slug>
mkdir -p "$DIR"
# Write the task description to $DIR/task.md (plain markdown), then:
python3 $BENCH setup "$DIR" --slug <slug> --task-file "$DIR/task.md" \
  --desc-a "<variant A>" --desc-b "<variant B>" \
  --model <model>            # or --model-a / --model-b when the model is the variable
                             # or --models opus,sonnet to repeat the A/B on each model
  [--skill-a <skill> --skill-b <skill>]   # skill each variant must invoke (run is invalid otherwise)
  [--agent-a <type> --agent-b <type>]     # sub-agent type each variant must spawn
  [--metrics-skill <skill>]               # skill whose metrics.md declares extra metrics
  [--changed <type>[,<type>|main]]        # components that differ; reported first, per component
  [--as-agent-a <name|path.md> --as-agent-b <name|path.md>]  # run the whole session as that agent
  [--agents-a <t,t> --agents-b <t,t>]     # the only sub-agent types a variant may spawn; anything else invalidates the run
  [--fixture <dir>]                       # copied into each workspace as .bench-in/ → {{IN_DIR}}
  [--workspace dir [--scratch-root <dir>] [--seed <dir>]]  # plain scratch dir instead of a worktree
  [--rubric <file>]                       # judge dimensions, `name: description` per line
  [--deny '<pattern>,<pattern>' | --allow-side-effects]
  [--narrate sonnet | --no-narrate]       # per-run narrative is on by default with haiku; collect accepts both too
  [--runs 3] [--repo <path>] [--base <ref>] [--permission-mode auto|bypassPermissions|acceptEdits]
```

`--as-agent` takes a registered agent name or a path to an agent `.md` (e.g. `~/.claude/skills/dev-team-legacy/agents/reviewer.md`). A path is loaded as an inline agent named `bench-<v>-<name>`, so an old copy can't collide with the registered agent of the same name. Its model is the pinned `--model`, not the file's frontmatter. In isolated mode, `main` is the changed component, so pass `--changed main`.

**Model sweep.** `--models` makes one ordinary sub-benchmark per model in `$DIR/model_<model>/`. Write the prompts once in `$DIR/variant_<v>/prompt.md`; every other subcommand takes `$DIR` and fans out (`status` keys sessions as `<model>/<v>_r<k>`). `report` writes each `model_*/report.md` plus a `$DIR/report.md` with one row per model (cost, changed-component cost, wall-clock, judge preference) and a warning when the cost winner flips between models. Compare rows by Δ, not absolute cost. With several models, launch one run at a time (`--run 1`, then `--run 2`, …) to limit rate-limit contention.

### Step 4: Write the variant prompts

Write `$DIR/variant_a/prompt.md` and `$DIR/variant_b/prompt.md`. Each must be **self-contained** (the session has no prior context) and include:

1. The full task description.
2. The variant's configuration: which skill to invoke (e.g. "Use the Skill tool to run `dev-team` with: ..."), which approach to take.
3. "Work in the current directory (a fresh worktree). Commit if appropriate, but do not push or open a PR." In dir mode: "Work in the current directory." The push/PR tools are denied anyway; saying so up front keeps the session from spending turns on them.
4. Inputs from `--fixture` are at `{{IN_DIR}}/` (excluded from the diff).
5. Non-code deliverables (plans, notes) go in `{{OUT_DIR}}/`. The launcher substitutes the path; `collect` copies it into the run dir. Code changes are captured automatically as `changes.diff` (dir mode: every file created or changed outside `.bench-*`, against the seed).

If `--metrics-skill` has a `metrics.md` with metrics that have **no Source**, append (listing only those):

```
Before stopping, write {{OUT_DIR}}/skill_metrics.json tracking these:
{each metric key and description from the skill's metrics.md that has no Source}
Format: {"metric_key": value, ...}
```

Metrics with a Source are counted by `collect` from the transcripts and need nothing in the prompt. `metrics.md` columns: `Metric | Description | Type | Better | Source`. Source expressions (agent types as in the diagram, `main` = lead, `*` = any):

| Source | Counts |
|---|---|
| `msgs:FROM->TO` | SendMessage calls from type FROM to type TO |
| `spawns:FROM->TO` | Agent spawns |
| `turns:FROM->TO` | spawns + messages + one-shot results |
| `instances:TYPE` | instances of TYPE (main excluded) |
| `respawns:TYPE` | instances of a name beyond its first (fresh context instead of messaging the existing one) |

The report's Skill Metrics table marks each row "transcript" or "self-reported"; a self-reported value for a sourced metric is kept as `reported` in `skill_metrics_manifest.json` for comparison.

Add no other instrumentation — the runtime records cost, tokens, and timing.

### Step 5: Launch and wait

```bash
python3 $BENCH launch "$DIR"            # all runs at once
python3 $BENCH launch "$DIR" --run 1    # or one A/B pair at a time, to limit rate-limit contention
```

Each A/B pair launches together so both see the same conditions, with launch order alternating by run. Wait with the Monitor tool (preferred) or ScheduleWakeup, never by polling in your own turns:

```bash
until python3 $BENCH status "$DIR" | grep -q '"all_done": true'; do sleep 60; done
```

If `status` shows a session `blocked`, it is waiting on a permission prompt. Check `claude logs <job_id>`, tell the user, and either have them `claude attach <job_id>` or stop and relaunch with `--permission-mode bypassPermissions`.

### Step 6: Collect, judge, report

```bash
python3 $BENCH collect "$DIR"
python3 $BENCH judge "$DIR" --model opus     # optional; then wait for "judge" in status
python3 $BENCH collect "$DIR"                # picks up the judge's scores
python3 $BENCH report "$DIR"
```

`collect` stops each session first — the cost record is written only when a session exits. Run it only after `status` reports done.

### Step 7: Present the report

Read `$DIR/report.md` and present the headline. With `--changed`, lead with the **Changed Component(s)** section, then cost/time medians, quality verdict, and any **Excluded Runs** with their reasons. Point out where winners are marked `~` (ranges overlap) or `*` (single run) — those are not real wins. Offer `cleanup` once the user has looked at the worktrees.

## How runs are validated

A run is excluded from every aggregate (and listed in the report) if any of these flags fire:

| Flag | Meaning |
|---|---|
| `no_transcript` / `no_cost_state` | Session data missing; it never started or never exited |
| `ended_in_api_error` | Final reply was an API error |
| `skill_not_invoked:<name>` | `--skill-*` was set but the session never invoked that skill |
| `agent_not_spawned:<type>` | `--agent-*` was set but no such sub-agent ran |
| `unexpected_agent:<types>` | `--agents-*` was set and the session spawned a type outside it (e.g. a lead picking a similarly named agent from another variant) |
| `model_mismatch:<models>` | Main session ran on a different model than pinned |
| `skill_changed_since_setup` / `agent_changed_since_setup` | The skill's SKILL.md or the `--as-agent` file changed mid-benchmark |
| `changed_component_absent:<c>` | A `--changed` component never ran in this session |
| `no_output` | No code changes and no deliverables |

## Metrics

**Runtime** (from the session's `cost-state` record and transcripts): total cost, wall-clock (first prompt → last reply across main and sub-agents, so idle time after finishing doesn't count), API time, tool time, input/output/thinking tokens, cache reads/writes, lines added/removed, files changed, sub-agents by type and max depth, API errors, per-model usage. `cost-state` totals include sub-agent spend.

**Per component** (always reported, first when `--changed` is set): each sub-agent type and `main` get an estimated cost, API calls, output tokens, cache writes, and wall-clock. Transcripts give each component's tokens (deduped per message), and the session's real per-model cost is split across them by relative token price (input 1, cache write 1.25/2, cache read 0.1, output 5). Runtime side calls that never reach a transcript (titles, compaction) show as **unattributed**, typically 10–20% on long runs.

**Agent interaction** (always, from transcripts; no model calls): each run gets `agents.md` (and `graph.json`) with
- a Mermaid flowchart: one node per agent **instance**, labeled with its type (`implementor`, `reviewer`, …), its instance name, model, wall-clock, estimated cost, messages received, and per-call context (median/peak, % read from cache). Rectangles are teammates, rounded nodes one-shot sub-agents. A name spawned again shows as `new instance k/n` (fresh context); an existing instance given more work shows `received N msgs`. Edges are labeled with the turns in that direction (`3 turns: spawn + 2 msgs · ~1.1K tok`), including peer-to-peer messages between teammates.
- a Mermaid gantt timeline with one row per instance showing only its active stretches (idle gaps, including time blocked in `Monitor`/`ScheduleWakeup`, are left blank; node labels read `active 14m of 5h38m`). If the lead keeps polling long after the team finishes, the chart is clipped to the working period and a note gives the remaining time, a turns-by-type table, a context-by-type table, and a per-agent log (task, tools used, files edited, skills, who it messaged, last reply).

`report.md` aggregates these across runs: **Turns by Agent Type** (median turns and handoff size per `from → to` pair), **Context by Agent Type** (median/peak per-call context, % read from cache vs newly cached), session **cache hit rate**, inter-agent messages, names re-spawned, and each run's diagram (plus its narrative unless `--no-narrate`) in a collapsible block. Context is input + cache read + cache write per API call; cache reads cost 0.1×, writes 1.25–2×, so a low hit rate on a large context is where spend goes. Handoff sizes are estimated from text length. Narration cost is recorded as `narrate_cost_usd` and kept out of the variant's total.

**Winners**: values are median (min–max). `**A**` = ranges don't overlap; `~A` = medians differ but ranges overlap; `A*` = only one run; `Tie` = medians within 5%. Cache reads, lines, and files changed are reported without a winner.

**Skill-declared**: a skill can ship `metrics.md` next to its `SKILL.md`:

```markdown
| Metric | Description | Type | Better |
|--------|-------------|------|--------|
| review_rounds | Review ↔ fix cycles before approval | number | lower |
| architect_explorations | Research sub-agents spawned | number | none |
```

`Better` is `lower`, `higher`, or `none` (no winner); a missing column means `none`. See `~/.claude/skills/dev-team/metrics.md`.

**Quality** (blind judge): the judge sees the task, each pair's `changes.diff` plus deliverables under randomized X/Y labels, and its starting workspace (the repo at the base commit, or the seed). It scores each rubric dimension 1–5 and picks a preference; `collect` unblinds it. Deliverables can reveal their variant (e.g. a `blackboard.md` only one version writes), so tell the user to spot-check at least one pair. Without a judge, the report has a blank rubric to fill in.

## Examples

```
/skill-benchmark task="Implement TASKPLAT-9999" variant_a="dev-team-legacy" variant_b="dev-team" runs=3
```
→ `--skill-a dev-team-legacy --skill-b dev-team --metrics-skill dev-team --model opus`

```
/skill-benchmark task="Design a plan for adding currentUserPermissions to ReportingReport" variant_a="architect on opus" variant_b="architect on sonnet"
```
→ `--model-a opus --model-b sonnet --agent-a architect --agent-b architect`

```
/skill-benchmark task="Review the TASKPLAT-9999 implementation" variant_a="legacy reviewer" variant_b="new reviewer" changed=reviewer
```
→ isolated: `--base <impl-branch> --as-agent-a ~/.claude/skills/dev-team-legacy/agents/reviewer.md --as-agent-b reviewer --changed main --fixture <dir with plan.md>`

```
/skill-benchmark task="Implement TASKPLAT-9999" variant_a="dev-team-legacy" variant_b="dev-team (new architect)" changed=architect
```
→ focused: `--skill-a dev-team-legacy --skill-b dev-team --changed architect --metrics-skill dev-team`

```
/skill-benchmark task="Plan TASKPLAT-9999" variant_a="architect v1" variant_b="architect v2" models=opus,sonnet changed=architect
```
→ sweep: `--models opus,sonnet --as-agent-a <old architect.md> --as-agent-b architect --changed main --fixture <ticket context>`

```
/skill-benchmark task="Write release notes from the attached changelog" variant_a="release-notes v1" variant_b="release-notes v2"
```
→ dir mode: `--workspace dir --seed <dir with CHANGELOG.md> --rubric <file> --skill-a release-notes-legacy --skill-b release-notes`

## Notes

- Layout: `$DIR/config.json|md`, `variant_<v>/prompt.md`, `variant_<v>/run_<k>/{runtime_metrics.json, changes.diff, agents.md, graph.json, narrative.md, deliverables...}`, `judge/`, `report.md`. Workspaces are `<repo>/.claude/worktrees/bench-<slug>-<v>-r<k>` (dir mode: `<scratch-root>/bench-<slug>-<v>-r<k>`).
- When both variants' agents are installed side by side (e.g. `implementor` and `implementor-edge`), a lead told to "spawn the implementor" may pick either. Pin each variant's set with `--agents-a/-b`, and have skills name `subagent_type` explicitly.
- For long tasks, prefer isolated mode over a whole-workflow run: fewer runs reach a meaningful answer.
- Report format changes belong in `bench.py`, not in agent behavior.
- The v3 scripts are backed up at `~/.claude/backups/benchmark-v3.0/`.
