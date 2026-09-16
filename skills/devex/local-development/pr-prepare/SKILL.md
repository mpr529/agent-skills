---
name: pr-prepare
description: Runs a structured multi-round pre-review cycle before sending a PR for external review. Each round invokes a review skill, applies fixes for findings, and commits an audit artifact — so external reviewers can see exactly what was caught and addressed before they look at the code.
allowed-tools: Bash(git:*), Bash(gh:*), Bash(make:*), Bash(cat:~/.*), Bash(curl:*)
metadata:
  owner: jeffrudnick-wk
  version: "1.0.0"
---

# Skill: pr-prepare

Runs a structured multi-round pre-review cycle before sending a PR for external review. Rounds are defined in `rounds.yml` (see `rounds.example.yml` to get started). Fixes are applied between each round. Creates an `{audit_dir}/PR-{N}/` audit trail so reviewers can see what was already caught and fixed before they look at the code.

## Invocation

Invoke as `pr-prepare` using your AI tool's skill runner (e.g. `/pr-prepare` in Claude Code, `@pr-prepare` in Cursor, or equivalent).

Optional argument: `extra` — runs additional gate rounds on top of a completed cycle to review new commits pushed after the cycle finished. Rounds append to the existing audit trail. `max_rounds` applies fresh per `extra` invocation (not cumulative with the prior cycle).

Operates on the current branch's PR. Run from the repo working directory.

---

## First-time setup

`rounds.yml` must live in the same directory as this skill (alongside `rounds.example.yml`). Find that directory using your AI tool's skill path, then copy the example:

```bash
# Claude Code:
SKILL_DIR=$(find ~/.claude/skills -name "rounds.example.yml" -path "*/pr-prepare/*" 2>/dev/null | head -1 | xargs dirname)
# Cursor: check ~/.cursor/rules or your configured rules directory
cp "$SKILL_DIR/rounds.example.yml" "$SKILL_DIR/rounds.yml"
```

Then open `$SKILL_DIR/rounds.yml` and replace the placeholder skill names with review skills available in your environment.

---

## Artifact format

Every review round writes a `05-review-round-NN.md` file, where `NN` is the round number zero-padded to 2 digits (`01`, `02`, `13`, etc.). Keep it tight — a human reviewer should be able to scan the whole file in 15 seconds, not read it. The format is:

```markdown
# Review Round {N}

**Skill:** {skill-name} — "{one-line description of what this skill does and its review methodology}"
**Approved:** {true / false}
**Fix commit:** {hash of the commit that applied fixes, or "n/a — no fixes needed"}

### Fixed
- [{SEVERITY}] {file}:{line} {defect, ~10 words} → {fix, ~10 words}

### Deferred
- [{SEVERITY}] {finding, ~10 words} — {why it's out of scope, ~10 words}

### Summary
{1–2 sentences: net result and whether anything needs human attention. Not a recap of the bullets above.}
```

Each Fixed/Deferred bullet is a single line, ~20 words total. Name the defect and the fix — skip the reasoning that led you there, the mechanism of why it's a bug, and hypothetical failure scenarios; that belongs in the underlying review skill's own output, not the committed artifact. If a Fixed bullet needs a "because" clause to make sense, it's too long — cut it, or move detail out of the `{defect}`/`{fix}` text since the `{file}:{line}` prefix is already carrying its own weight. Write the artifact yourself; don't paste or lightly trim the raw finding text a review skill produced — raw findings are typically written for a different audience (verifying the finding is real) and are too verbose for a scannable index by design.

`{file}:{line}` is the common case. If a finding isn't tied to a single line — a cross-file inconsistency, or something missing entirely — name the file or component it belongs to and drop the line number rather than forcing one.

The `description` in the **Skill:** line comes from `rounds.yml`. It's what lets a reviewer unfamiliar with the skill calibrate how thorough the review was — make it meaningful, but still one line.

**Scope rule:** Fix all findings the review flags, including MINOR. Only add a finding to Deferred if it is genuinely out of scope for this PR (e.g., tracked in a separate ticket, requires a larger refactor). Do not refactor surrounding code or add features.

## Commit ordering — how the audit trail works

Each round follows this sequence so that git log is self-documenting:

1. **Write stub artifact** (header + `Fix commit: TBD` placeholder only) and commit immediately — crash safety checkpoint
2. **Amend stub with full findings** — update the artifact with complete Fixed/Deferred/Summary content, amend the commit
3. **Apply fixes** and commit: `fix: address {skill} round {N} findings (see {audit_dir}/PR-{PR}/05-review-round-{NN}.md)`
4. **Update artifact** — replace `TBD` with the actual fix commit hash, commit the update

A reviewer can open `05-review-round-01.md`, see what was found, and follow the `Fix commit` hash directly to the diff. No need to read git log or grep commit messages.

If there are no findings in a round, skip step 3 and set `Fix commit: n/a — no fixes needed` when amending in step 2.

---

## Setup

### Step 0 — load rounds config

Locate and read `rounds.yml` from the skill installation directory. The path varies by tool — find it relative to where this skill file lives:
```bash
# Claude Code:
ROUNDS_YML=$(find ~/.claude/skills -name "rounds.yml" -path "*/pr-prepare/*" 2>/dev/null | head -1)
# Cursor: look in ~/.cursor/rules or your configured rules directory
cat "$ROUNDS_YML" 2>/dev/null
```

If the file is missing (find returns nothing or cat fails), stop and tell the user to create it from `rounds.example.yml` — there are no built-in defaults since review skill names vary by team.

If the file exists, validate before proceeding:
- `rounds` list must be present and non-empty — stop with an error if missing or empty.
- Each entry must have both `skill` (non-empty string) and `description` (non-empty string) — stop with a clear error identifying which entry is malformed rather than proceeding with broken config.
- `background` is optional (defaults to `false`).

Load:
- The `rounds` list (skill name, description, background flag for each round)
- `slack_notifications` (default: `false` if absent)
- `slack_channel`, `slack_token_env`, `slack_token_source` (only used if notifications enabled)
- `audit_dir` (default: `ai-sdlc`) — root directory where `PR-{N}/` audit folders are created; teams may set this to `docs/ai-sdlc` or similar
- `require_clean_gate` (default: `false`) — if `true`, re-run the final gate after any fixes until it passes with zero findings
- `max_rounds` (default: `10`) — hard cap on total rounds run across the entire cycle (configured rounds + any gate re-runs); prevents infinite loops
- `gate_pool` (optional list) — skills to randomly draw from for gate re-runs; if absent, re-runs reuse the last configured round's skill

The last round in the list is always the final gate.

Also note whether the skill was invoked with the `extra` argument — this enables extra-round mode (see Step 2).

### Step 1 — identify the PR

1. `git branch --show-current` → branch name
2. `git remote get-url origin` → derive owner/repo
3. `gh pr list --head <branch> --state open --json number,title,url` → PR number and title
4. If no open PR exists, stop — the branch needs a PR before this skill can run.

### Step 2 — set up audit trail directory

Check if `{audit_dir}/PR-{N}/` already exists:

```bash
ls {audit_dir}/PR-{NUMBER}/ 2>/dev/null
```

**If it does not exist:** create the directory and write an initial README:

```markdown
# AI-SDLC Audit Trail — {JIRA-KEY or PR title}

Pre-review cycle run before external review. Review rounds are appended as they complete.

| Round | Skill | Verdict |
|-------|-------|---------|
```

Extract the Jira key from the PR title (e.g., `PROJ-NNN:` prefix) or branch name if present.

**If it already exists:** find the highest `05-review-round-NN.md` and check its state to determine where to resume:

- If `**Approved:** TBD` (stub-only artifact), the session was interrupted before Step B ran — re-run the skill, then proceed directly to Step B to amend the existing stub with full findings (no new stub commit needed).
- If `**Approved:**` is set but `Fix commit: TBD` remains, the session was interrupted after findings were captured. Before re-applying fixes, check whether a fix commit already exists:
```bash
git log --oneline -10 | grep "fix: address.*round {N}"
```
If a matching commit exists, the session was interrupted after the fix commit but before the artifact update — skip directly to updating the artifact with that commit's hash. If no matching commit exists, apply the fixes first, then update the artifact.
- If the artifact is complete (both `**Approved:**` and `Fix commit:` are set), resume from round N+1. Tell the user which round you're resuming from. If N+1 exceeds the number of configured rounds in `rounds.yml` (meaning gate re-runs were active), treat N+1 as a gate re-run and follow the Final gate section to determine whether to re-run and which skill to select from `gate_pool`.

**Extra-round mode** (`extra` argument): if the audit trail is complete (README has a `**Cycle result:**` line) and the skill was invoked with `extra`, check whether new commits exist since the last fix commit:
```bash
LAST_FIX=$(grep "^\*\*Fix commit:\*\*" {audit_dir}/PR-{PR}/05-review-round-*.md | grep -v "n/a\|TBD" | tail -1 | awk '{print $NF}')
git log ${LAST_FIX}..HEAD --oneline
```
If no new commits exist, tell the user there is nothing new to review and stop. If new commits exist, start at round N+1 using the gate skill (from `gate_pool` if configured, otherwise the last configured round's skill). Apply `require_clean_gate` convergence as normal, but cap extra re-runs at `max_rounds` total new rounds for this invocation (not cumulative with the prior cycle). Append all new rounds to the existing README table — do not reset or archive the prior cycle.

When the extra cycle completes (gate passes cleanly or `max_rounds` new rounds hit), update the README finalization block:
```markdown
**Extra rounds run:** {COUNT} (rounds {START}–{END}) | **Fix commits:** {hashes from extra round artifacts}
**Cycle result:** Ready for external review — all findings fixed including extra rounds.
```
Commit and push the README update: `git commit -m "chore: update audit trail README after extra rounds"`.

### Step 3 — Slack: announce start (optional)

Skip this step entirely if `slack_notifications: false` (or absent — default is disabled).

If enabled, load the token:
```bash
source {slack_token_source} 2>/dev/null || true
```

Build the round summary from the loaded config (e.g., `my-review → my-review → auto-review → my-review`) and post a DM to the configured `slack_channel`. Substitute `MY_SLACK_BOT_TOKEN` with the actual env var name from `slack_token_env` in your `rounds.yml`:
```bash
curl -s -X POST https://slack.com/api/chat.postMessage \
  -H "Authorization: Bearer $MY_SLACK_BOT_TOKEN" \
  -H "Content-Type: application/json" \
  -d "{\"channel\": \"{slack_channel}\", \"text\": \"🔄 *PR #${PR_NUMBER} review cycle starting*\n<${PR_URL}|${PR_TITLE}>\nRounds: {ROUND_SUMMARY} (with fixes between each)\"}"
```

Save the returned `ts` for threading follow-up messages:
```bash
| python3 -c "import sys,json; print(json.load(sys.stdin)['ts'])"
```

If the post fails, continue without Slack — note it at the end but don't abort.

---

## Rounds

For each round N from 1 to the total number of rounds, using the skill name and description from the loaded config:

### Step A — run the skill

Invoke the configured skill using your AI tool's skill runner, passing the PR number as the argument if applicable.

If the skill runner reports that the skill is not found or not installed, stop immediately and tell the user to verify the skill name in `rounds.yml` matches an installed skill — do not write an artifact for an unrun round.

If the skill has `background: true` in the config, it runs asynchronously — wait for it to complete before continuing to Step B.

**Repo context check (background skills only):** Before writing anything, verify the findings reference this PR and repo — not a different project the background agent may have picked up from the environment. Check that the review output mentions the correct repo name or PR number. If the findings clearly describe a different codebase, mark the round as inconclusive (`**Approved:** n/a — wrong repo context`, `**Fix commit:** n/a — wrong repo context`), write and commit the artifact explaining what happened, then re-run the round. Do not apply findings from the wrong repo.

As soon as the skill completes and the repo context check passes, write a minimal stub artifact and commit it immediately — before reading, analyzing, or acting on the findings. The stub only needs the header lines (`# Review Round {N}`, `**Skill:**`, `**Approved:** TBD`, `**Fix commit:** TBD`). This crash-safety commit is step 1 of the commit ordering.

### Step B — fill in and amend the artifact

Now read and analyze the findings. Update `{audit_dir}/PR-{PR}/05-review-round-{NN}.md` with the full artifact content:
- Use the skill's `description` from the config for the `**Skill:**` line.
- Fill in `**Approved:**`, `### Fixed`, `### Deferred`, and `### Summary`.
- If fixes are needed, keep `Fix commit: TBD`; if no findings, set `Fix commit: n/a — no fixes needed`.
- If this is the final gate round, note it in the Summary if residual findings remain.
- Rewrite each finding down to the artifact format's one-line budget (see Artifact format above) — do not transcribe the review skill's own wording. A raw finding's `failure_scenario`/reasoning is there to let you verify it's a real bug; once you've verified it, that reasoning has done its job and doesn't belong in the committed file.

Amend the stub commit with the full content — do NOT create a new commit:
```bash
git add {audit_dir}/PR-{PR}/05-review-round-{NN}.md
git commit --amend --no-edit
```

Do NOT push yet — Step C handles the push.

### Step C — apply fixes

If any findings exist (CRITICAL, MAJOR, or MINOR):
1. Apply fixes. Run `make check` (or your project's lint command) after each file touched.
2. Run `make test` (or your project's test command) to confirm nothing broken.
3. Commit: `git commit -m "fix: address {SKILL_NAME} round {N} findings (see {audit_dir}/PR-{PR}/05-review-round-{NN}.md)"` — list the specific issues fixed in the commit body.
4. `git push`
5. Get the commit hash: `git rev-parse --short HEAD`
6. Update the artifact: replace `Fix commit: TBD` with the actual hash. Commit: `git commit -m "chore: record fix commit in round {N} artifact"`. Push: `git push`.

Fix all findings — CRITICAL, MAJOR, and MINOR — in a single commit for the round. Do not create separate commits per severity level. Only defer a finding (any severity) if it is genuinely out of scope for this PR.

If no findings: Step B already set `Fix commit: n/a — no fixes needed` and amended the commit. Just push: `git push`.

### Step D — Slack reply (optional) + README row

If `slack_notifications` is enabled, thread under Step 3's message:
```
Round {N} ({SKILL_NAME}): ✅ PASS / ❌ FAIL — {fixed} fixed, {deferred} deferred
```

Append a row to the README table:
```
| {N} | {SKILL_NAME} | ✅ Approved / ❌ Fixed N, deferred M |
```

Commit the README update and push:
```bash
git add {audit_dir}/PR-{PR}/README.md
git commit -m "chore: update audit trail README after round {N}"
git push
```

---

## Final gate (last round only)

After completing Step D for the last configured round, check the termination condition. Determine severity by reading the round's own artifact's `### Fixed` section only — a CRITICAL/MAJOR finding intentionally listed under `### Deferred` (out of scope per the Scope rule) must not itself force a re-run:
```bash
sed -n '/^### Fixed$/,/^### /p' {audit_dir}/PR-{PR}/05-review-round-{NN}.md | grep -qE '^- \[CRITICAL\]|^- \[MAJOR\]'
```

**If `require_clean_gate: true`** and this round found any CRITICAL or MAJOR finding (regardless of whether MINORs were also found and fixed):
- Check the total rounds run so far. If already at `max_rounds`, stop and treat as "residual findings" — do not re-run.
- Otherwise, pick the skill for the next gate re-run: if `gate_pool` is configured, randomly select one skill from the list; if absent, reuse the last configured round's skill. Run it as the next round (incrementing N), following Steps A–D as normal.
- Keep re-running until a round passes with zero CRITICAL or MAJOR findings, or the total round count reaches `max_rounds`. A round whose only findings were MINOR (all fixed, per the Scope rule) ends the loop — MINOR findings don't gate completion, only CRITICAL/MAJOR do.
- When `max_rounds` is hit without a clean pass, note it explicitly in the README: `**Max rounds ({max_rounds}) reached without clean gate pass.**`

**If `require_clean_gate: false`** (default) or the gate passed cleanly (zero CRITICAL/MAJOR per the check above): finalize the README with `**Cycle result:** Ready for external review`. Use that check as the finalization signal — not the round's own `**Approved:**` field, which can legitimately be `false` on a passing gate (a MINOR-only round still reports `**Approved:** false` per the reviewing skill's own verdict, but MINOR findings don't block the gate).

Before writing the summary line, derive fix commit hashes by reading each artifact file — do **not** rely on hashes accumulated in memory across rounds (they will be wrong in long sessions):
```bash
grep "^\*\*Fix commit:\*\*" {audit_dir}/PR-{PR}/05-review-round-*.md | grep -v "n/a\|TBD"
```

```markdown
**Cycle result:** Ready for external review / Residual findings — see round {N}.
**Rounds run:** {TOTAL} | **Fix commits:** {COUNT} ({hashes derived from artifacts above})
```

```bash
git add {audit_dir}/PR-{PR}/README.md
git commit -m "chore: finalize audit trail README for PR #{PR}"
git push
```

If `slack_notifications` is enabled, post the final verdict (threaded):

**If approved:**
```
✅ PR #{PR} ready for external review after {N} rounds.
Fixed: {brief list of what changed}
{PR_URL}
```

**If residual findings:**
```
⚠️ PR #{PR} cycle complete — residual findings remain in round {N}.
{brief list of what still needs attention}
{PR_URL}
```

---

## Notes

- **Lint/test command**: the skill uses `make check` and `make test` as defaults. If your project uses different commands, update your local copy of this skill.
- **Slack threading**: all follow-up messages go as thread replies under the Step 3 message, not new DMs.
- **Resuming**: if the cycle was partially run (artifacts exist), start from the next missing round rather than repeating completed rounds. Re-read `rounds.yml` on resume to pick up any config changes.
- **Custom skills**: add any skill to `rounds.yml` with a `description` that tells future readers what methodology it uses. The description is the important part — a reviewer unfamiliar with the skill name needs to be able to calibrate the review from the artifact alone.
- **Round count**: the skill supports any number of rounds (not just 4). The last round is always treated as the final gate.
- **`require_clean_gate`**: when `true`, the final gate re-runs after each round that found a CRITICAL or MAJOR, until a round passes with zero CRITICAL/MAJOR findings. MINOR findings are always fixed when caught (per the Scope rule) but don't by themselves trigger another re-run — a round with only MINOR findings ends the loop. `max_rounds` (default: 10) is the hard cap on total rounds across the full cycle — including configured rounds and gate re-runs — to prevent runaway loops. `gate_pool` optionally lists multiple gate skills to randomly draw from on re-runs, giving each pass a different perspective; if absent, re-runs reuse the last configured round's skill.
- **Commit the audit trail — do not gitignore it**: the audit trail is the point. External reviewers read these files to understand what was already caught and fixed before they look at the code. Adding your `audit_dir` to `.gitignore` defeats the traceability benefit entirely.
- **`allowed-tools` glob semantics**: in Claude Code's tool permission system, `*` in an `allowed-tools` pattern crosses path separators (unlike POSIX shell glob). So `Bash(cat:~/.*)`  permits `cat` on any path starting with `~/.`, including deep paths like `~/.claude/skills/pr-prepare/rounds.yml`. This is intentional — it limits `cat` to user config directories while covering all install paths.
