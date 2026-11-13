---
name: pr-plan
description: Drafts or revises a reviewable implementation plan (the `03-dev-plan` audit stage) for a ticket or PR. Puts the few calls a human must make first, as numbered decisions with defaults, then a script-generated scope-facts table (files, size, protected paths, shared code, dependencies, network writes), then risks, with tagged reference sections after. Lints the result and writes it to a local file. Use when pr-lifecycle reaches its plan step, when asked to write, draft, redo or revise an implementation plan or dev plan, or to turn plan-review findings into a revised plan.
allowed-tools: Bash(git:*), Bash(python3:*), Bash(find:*), Bash(mktemp:*), Bash(ls:*), Bash(grep:*), Bash(cp:*)
metadata:
  owner: jeffrudnick-wk
  version: "1.1.1"
---

# Skill: pr-plan

**Portability.** Works in Claude Code, Cursor and other Agent-Skills tools. `allowed-tools` is a Claude Code permission hint. The only sub-agent is the optional **planner** role (Step 2). The scripts need Python 3 and git; `scope_facts.py` also needs PyYAML when the repo has a `.claude/pr-plan.yml`.

**What it does and doesn't.** It writes `03-dev-plan.md` to a local directory and prints the path. It never POSTs anything and needs no artifacts credentials: pr-lifecycle Step 3 is the only writer of the `03-dev-plan` stage, and it also owns the clarification gate, design review, plan-review rounds and approval. Standalone, the file is simply the plan.

**Invocation.** `pr-plan [draft|revise <file>] [base=<branch>] [planner_model=<m>] [out=<dir>]`
- `draft` (default): write a new plan from the ticket.
- `revise <file>`: rewrite an existing plan file (fetched by the caller from the service) to address review findings or human feedback in this conversation.
- `base=`: the branch the PR merges into, for the scope facts. Omitted: the `origin/HEAD` target.
- `planner_model=`: model for the planner sub-agent (pr-lifecycle passes `agent_models.planner`). Omitted: your tool's default.
- `out=`: directory for the output file. Omitted: a fresh `mktemp -d` (or the session scratchpad).

An unknown argument, or a `revise` file that is missing or unreadable: stop and ask the user. Don't guess.

## Setup

```bash
find_skill_dir() { for b in .claude/skills .cursor/skills .agents/skills "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.agents/skills"; do [ -d "$b/$1" ] && { echo "$b/$1"; return; }; done; }
SKILL_DIR=$(find_skill_dir pr-plan)
```

If empty, stop: the skill isn't installed in a known location. Shell state may not carry between Bash calls; re-run these two lines in any call that uses `$SKILL_DIR`. Run everything from the target repo's working directory.

In the commands below, `$OUT` is the output directory and `$BASE` the `base=` value (empty when none was given; an empty `--base` means the `origin/HEAD` target). Set both in the same call, since shell state may not carry over.

## Step 1 — value gate (draft only)

Answer one question before planning: **does this capability already exist in the codebase?** Grep for the function or feature names, read adjacent files, look at recent commits in the area. Record the answer, with the command or file that shows it, under `## Value gate`. If the PR would duplicate something that exists, stop and tell the user; don't write a plan.

**Reuse check.** Also list the existing mechanisms next to this change (scripts, skills, helpers, test fixtures) and, under `## Value gate`, say which the plan reuses. Build a parallel one only with a one-line reason. "We have never done X" is a claim to check: grep for the mechanism, not just the feature.

## Step 2 — draft

- **The plan was already worked out in this conversation** (plan mode, a design discussion): write it down as decided. Don't reinvent it; review rounds are for that.
- **Nothing has been discussed:** run the **planner** role (a fresh sub-agent on `planner_model`, with no access to this conversation). Give it the ticket, the most relevant files and recent commits, the value-gate result, and the format below. It drafts from the ticket and code only. With no sub-agent facility, do this pass yourself, reading only those inputs.

Write the result to `$OUT/03-dev-plan.md` in the format below.

## The format

Readers act on the top block and skim the rest. The top must say what needs a human call; everything a reviewer only has to check or look up goes in tagged sections after it.

```markdown
# Implementation Plan: {JIRA-KEY or PR title}

**Model:** {drafting model id}
Ticket: {KEY} | Repo: {owner/repo} (PR #{N}) | {one line on how long the top block takes to read}

## Review these first
{One line: how many calls are needed; approving without comment accepts each Default.}

- [ ] **D1. {the call, as a short statement}** {context, one or two sentences} *Default: {what happens if approved as is}.*

## Scope facts
<!-- scope-facts:begin -->
<!-- scope-facts:end -->

## Risks and assumptions
- **Risk:** {what could go wrong}. Mitigation: {…}
- **Assumption:** {…}

## Open questions
{None, or questions only the human can answer}

---

## [DECIDE] Summary
{One paragraph, ≤ 5 sentences, for someone who hasn't read the ticket: the problem and its evidence, what this PR changes, the main trade-off.}

## Value gate
{Step 1's answer and the evidence. Then: existing mechanisms considered, which this plan reuses, and a one-line reason for any parallel one.}

## [CHECK] Approach
## [CHECK] Files to change
- `path/to/file.ext`: new | changed, what and why in a few words.
## [CHECK] Out of scope
## [REFERENCE] Edge-case rules
## [REFERENCE] Test plan

---
**Reviewer role:** {two sentences max: what the author focuses on and what it deliberately ignores}
**Usage:** {tokens} tokens, {N} tool calls, {duration} | unknown
```

Rules, and why (`check_plan.py` in Step 4 enforces the structural ones, but write them right the first time):
- **Line 3 is `**Model:** <id>`**, bold, no bullet, nothing above it but the title and a blank line: downstream plan readers look for it there with an exact pattern. The last lines are `---`, `**Reviewer role:**`, `**Usage:**`. Usage comes from the sub-agent's reported usage; never estimate it: write `unknown`.
- **Review these first** holds only calls a human must make: a contract or interface change, user-visible behavior, a deviation from the ticket, something hard to undo, a cost or security trade-off. At most 6, each `- [ ] **Dn. …** … *Default: …*` in at most 60 words. Fewer than 3 is fine; never pad. With none, write `None; approve to proceed`. A choice a competent reviewer would just check belongs in Approach or Edge-case rules; a buried call is what plan reviewers flag.
- **Tags** go before the heading text: `[DECIDE]` read to decide, `[CHECK]` verify it's right, `[REFERENCE]` look up when needed. No other tags; `## Value gate` is never tagged.
- **Files to change**: every bullet starts with exactly one backticked repo-relative path (a directory ends in `/`); `scope_facts.py` reads these.
- **Bullets** ≤ 15 words each, except D-items and the Summary paragraph. No prose paragraphs elsewhere.
- **Scope facts** are generated, never hand-written (Step 3). `Network writes` is a line-pattern heuristic over added lines (Python `requests`/`httpx`/`session`, Dart/Go/JS `http`/`client`/`dio`/`axios` verbs, `NewRequest("POST"`, `method: 'POST'`, `curl -X`/`-d`, `gh api -X`); `none detected` is not proof of no writes, so name other idioms in Risks. There is no "new behavior in existing commands" row: it can't be derived from a diff, so user-visible behavior changes are D-items. Once a diff exists, declared paths it hasn't reached still count in the Protected, Shared and Dependencies rows, marked `declared`. `Shared code changed` counts files that name a path, so relative imports are never seen: `none detected` in a code repo means set `shared_paths` in `.claude/pr-plan.yml`. `protected_paths` entries ending in `/` match the directory. Facts that need code to exist say `not yet known (no diff)`; leave them.
- **Test plan** groups tests by what they cover, failure-path tests first.

## Step 3 — scope facts

```bash
python3 "$SKILL_DIR/scripts/scope_facts.py" --plan "$OUT/03-dev-plan.md" --base "$BASE" --write
```

It replaces the text between the scope-facts markers with the table and prints it. It reads protected and shared paths from `.claude/pr-plan.yml` on `origin/<base>`, never the PR head (see `pr-plan.repo.example.yml`); paths matching its `ignore_paths` (e.g. eval fixtures) are left out of every row. Exit 2 is bad input (no Files to change list, malformed config, an invalid base name or no `origin/HEAD`): fix the plan if the message points at it, otherwise stop and show the message. A valid base that is not fetched is not an error: the table uses the default config and declared paths, and its Note row says so. Use the table's facts in Risks: a protected path or shared code changed is usually a risk worth one line, and sometimes a D-item.

## Step 4 — lint

```bash
python3 "$SKILL_DIR/scripts/check_plan.py" "$OUT/03-dev-plan.md"
```

Exit 0: go on. Exit 1: it prints one violation per line. Fix them all in one pass, re-run Step 3, then lint again. A second failure: stop, don't hand back the plan, and report the violations. (pr-lifecycle then posts nothing.)

Then confirm the scope-facts table is exactly the script's output, so no hand-edited or stale table goes out:

```bash
python3 "$SKILL_DIR/scripts/scope_facts.py" --plan "$OUT/03-dev-plan.md" --base "$BASE" --check
```

Exit 0: done. Exit 1 (the table was edited after Step 3): re-run Step 3 and both checks once. A second mismatch: stop and report it, as for lint.

## Revise

`revise <file>`: copy the file to `$OUT/03-dev-plan.md` and edit it there.
- Address every finding or request you were given, keeping the format.
- **D-numbers are stable.** Kept items keep their numbers. A removed item leaves a gap (never renumber). A new item takes the next number after the highest ever used in this plan. Reviewers refer to D-numbers across rounds.
- **`simplify`** (asked for by pr-lifecycle after a drift stop, as the word `simplify` in the revise instructions, never as an argument; the instructions also carry the earlier `## Resolution` entries): cut anything that is not needed to implement or review the decisions. Drop edge-case rules, test-plan lines and reference prose that back no D-item or the Approach section, and merge duplicated bullets. Never remove a line that a given `## Resolution` entry cites as the fix for a MED+ finding. Keep D-numbers (stable), `## Value gate`, `## Out of scope` and the Approach. Regenerate the scope facts (Step 3) and list what was removed, one line each, as `Removed: ...` output lines (see Output), so the next critic can be told.
- More than 6 items: move the lowest-impact ones to Risks or Edge-case rules.
- **Legacy plan** (no `## Review these first` or no scope-facts markers): restructure it into the format, pulling the human calls out of Key decisions into Review these first, and add `## Scope facts` with an empty marker pair right after Review these first.
- Change only the text between the markers through Step 3; then run Step 4.

## Output

Print the absolute path of the plan file as the last line: `Plan file: /abs/path/03-dev-plan.md`. After a `simplify` revise, print each removed point as a `Removed: ...` line before that last line. On a stop, print the reason instead and no path.
