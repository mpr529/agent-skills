---
name: pr-prepare
description: Runs a structured multi-round pre-review cycle before sending a PR for external review. Each round invokes a review skill, applies fixes for findings, and uploads an audit artifact to the ai-sdlc-artifacts service — so external reviewers can see exactly what was caught and addressed before they look at the code.
allowed-tools: Bash(git:*), Bash(gh:*), Bash(make:*), Bash(cat:~/.*), Bash(curl:*), Bash(jq:*), Bash(grep:*)
metadata:
  owner: jeffrudnick-wk
  version: "2.5.5"
---

# Skill: pr-prepare

Runs a structured multi-round pre-review cycle before sending a PR for external review. Rounds are defined in `rounds.yml` (see `rounds.example.yml` to get started). Fixes are applied between each round. Audit artifacts are stored in the **ai-sdlc-artifacts service** — no audit files committed to git.

## Invocation

Invoke via your tool's skill mechanism (`/pr-prepare` in Claude Code, `@pr-prepare` or the skill picker in Cursor, etc.).

Optional argument: `extra` — runs additional gate rounds on top of a completed cycle to review new commits pushed after the cycle finished. Rounds append to the existing audit trail. `max_rounds` applies fresh per `extra` invocation (not cumulative with the prior cycle).

Operates on the current branch's PR. Run from the repo working directory.

## Portability

This skill works in Claude Code, Cursor and other Agent-Skills tools. Tool-specific parts are limited to: the `allowed-tools` frontmatter line (Claude Code only; other tools ignore it), the skill-invocation syntax, and the optional usage stats in the artifact (`unknown` when your tool does not report them). Review rounds are run by the review skills named in `rounds.yml`; the optional `agent_models:` key there maps roles (`reviewer`) to model names (empty = tool default). If your tool has no sub-agent facility, run each review step yourself sequentially in a fresh pass, re-reading only the diff and the artifact, and keep the independence rule (the reviewer must not see the implementer's reasoning). Config (`rounds.yml`) lives in this skill's install directory (`$SKILL_DIR`, resolved below).

---

## First-time setup

`rounds.yml` must live in the same directory as this skill (alongside `rounds.example.yml`). Resolve that directory (project install dirs first, then user dirs; `-d` follows symlinks), then copy the example:

```bash
SKILL_DIR=; for b in .claude/skills .cursor/skills .agents/skills "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.agents/skills"; do [ -d "$b/pr-prepare" ] && { SKILL_DIR="$b/pr-prepare"; break; }; done; true
cp "$SKILL_DIR/rounds.example.yml" "$SKILL_DIR/rounds.yml"
```

Then open `$SKILL_DIR/rounds.yml` and replace the placeholder skill names with review skills available in your environment.

---

## Artifact format

Every review round uploads an `08-review-round-NN` stage (zero-padded, e.g. `08-review-round-01`). Keep it tight — a human reviewer should be able to scan the whole artifact in 15 seconds. The format is:

**Legacy stage names.** Trails started before the lifecycle renumbering store review rounds as `05-review-round-NN` (and their README rows as `05 — Code Review {N}`). Read both prefixes everywhere stages are listed or resumed, write new rounds as `08-review-round-NN`, never rename old stages, and treat a legacy row as the same step when placing the new row. Both prefixes number rounds in one sequence.

```markdown
# Review Round {N}

**Model:** {exact model id of the reviewing agent, or the session model if run inline; `unknown` if not reported}
**Reviewer role:** {two sentences max: what this reviewer focuses on and what it deliberately ignores}
**Usage:** {tokens} tokens, {N} tool calls, {duration} (or `unknown`)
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

Each Fixed/Deferred bullet is a single line, ~20 words total. Name the defect and the fix — skip the reasoning that led you there, the mechanism of why it's a bug, and hypothetical failure scenarios; that belongs in the underlying review skill's own output, not the committed artifact. Write the artifact yourself; don't paste or lightly trim raw finding text.

**Severity tags** must be uppercase and exactly one of `[CRITICAL]`, `[MAJOR]`, `[MINOR]`, at the start of the bullet (`- [CRITICAL] ...`). The final-gate check greps for these literally, so the review skill's output must use them and the artifact must preserve them.

`{file}:{line}` is the common case. If a finding isn't tied to a single line — a cross-file inconsistency, or something missing entirely — name the file or component and drop the line number.

`**Usage:**` is optional and comes from your tool's sub-agent/skill completion stats if it reports them (e.g. Claude Code's `subagent_tokens`, `tool_uses`, `duration_ms`; format duration as `1m 42s`). If unavailable, write `**Usage:** unknown` (or `unknown` for any single figure not reported) — never estimate, and never fail a step for lack of usage data. For a round run inline in the orchestrator, write `(inline, see 07-cost orchestrator line)`.

The `description` in the **Skill:** line comes from `rounds.yml`. It's what lets a reviewer unfamiliar with the skill calibrate how thorough the review was.

**Scope rule:** Fix all findings the review flags, including MINOR. Only add a finding to Deferred if it is genuinely out of scope for this PR (e.g., tracked in a separate ticket, requires a larger refactor). Do not refactor surrounding code or add features.

## Artifact storage — how the audit trail works

Artifacts are stored in the ai-sdlc-artifacts service, not committed to git. Each round follows this sequence:

1. **POST stub** to service (`Approved: TBD`, `Fix commit: TBD`) — crash-safety checkpoint. If the session is interrupted after this, resume logic detects the TBD state and re-runs the skill.
2. **POST full content** to service — overwrites stub with complete findings (replaces the old `git commit --amend` pattern).
3. **Apply fixes** → `git commit` → `git push` — code changes only. No audit files in git.
4. **POST updated artifact** to service — replaces `Fix commit: TBD` with the real hash.

If there are no findings in a round, step 3 is skipped and `Fix commit: n/a — no fixes needed` is set in step 2.

**Service helper** (available throughout — define these once at the start after loading config). `post_artifact` returns non-zero on any failure; callers must check it and stop (or retry) rather than carrying on with an unrecorded round:
```bash
post_artifact() {
  local stage="$1" content="$2"
  local resp
  resp=$(curl -fsS -X POST "$BASE_URL/artifacts" \
    -H "Authorization: Bearer $API_KEY" \
    -H "Content-Type: application/json" \
    -d "{\"repo\":\"$REPO\",\"pr\":\"$PR_NUMBER\",\"stage\":\"$stage\",\"content\":$(jq -Rs . <<<"$content"),\"contentType\":\"text/markdown\"}") \
    || { echo "error: POST $stage failed" >&2; return 1; }
  jq -e '.ok' <<<"$resp" >/dev/null \
    || { echo "error: $(jq -r '.error // "unknown"' <<<"$resp")" >&2; return 1; }
}

get_artifact() {
  local stage="$1"
  curl -s "$BASE_URL/artifacts/$REPO/$PR_NUMBER/$stage" \
    -H "Authorization: Bearer $API_KEY"
}

list_stages() {
  curl -s "$BASE_URL/artifacts/$REPO/$PR_NUMBER" \
    -H "Authorization: Bearer $API_KEY" \
    | jq -r '.artifacts[].stage' 2>/dev/null
}
```

---

## Setup

### Step 0 — load rounds config

Locate and read `rounds.yml` from the skill installation directory (the same lookup loop as in First-time setup):
```bash
SKILL_DIR=; for b in .claude/skills .cursor/skills .agents/skills "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.agents/skills"; do [ -d "$b/pr-prepare" ] && { SKILL_DIR="$b/pr-prepare"; break; }; done; true
ROUNDS_YML="$SKILL_DIR/rounds.yml"
cat "$ROUNDS_YML" 2>/dev/null
```

If the file is missing, stop and tell the user to create it from `rounds.example.yml` (see First-time setup) — there are no built-in defaults since review skill names vary by team.

Validate before proceeding:
- `rounds` list must be present and non-empty.
- Each entry must have both `skill` (non-empty string) and `description` (non-empty string) — stop with a clear error identifying which entry is malformed rather than proceeding with broken config.
- `background` is optional (defaults to `false`).
- `sync_before` is optional (defaults to `false`): merge the PR's base branch before this round runs. See "Sync before round" under Rounds.

Load:
- The `rounds` list (skill name, description, background flag, sync_before flag for each round)
- `slack_notifications` (default: `false` if absent)
- `slack_channel`, `slack_token_env`, `slack_token_source` (only used if notifications enabled)
- `artifacts_base_url` — base URL of the ai-sdlc-artifacts service
- `artifacts_api_key_source` — path to file containing `API_KEY=...` (expand `~` to `$HOME`)
- `require_clean_gate` (default: `false`)
- `max_rounds` (default: `10`)
- `gate_pool` (optional list)
- `agent_models` (optional map of role -> model name, e.g. `reviewer`; empty or absent = tool default). Use it to pick the model for the reviewing step where your tool lets the invoker choose one; otherwise rely on the review skill's own configuration. Record the model actually used in `**Model:**`.

After loading config, initialize service access:
```bash
BASE_URL="$artifacts_base_url"
V="$artifacts_api_key_source"
case "$V" in "~") V="$HOME";; "~/"*) V="$HOME/${V#??}";; esac
key_file=$V
API_KEY=$(grep '^API_KEY=' "$key_file" | cut -d= -f2-)
REPO=$(gh repo view --json name -q '.name')   # slug only (no owner): the service keys on repo name
```

Also note whether the skill was invoked with the `extra` argument.

### Step 1 — identify the PR

1. `git branch --show-current` → branch name
2. `gh pr list --head <branch> --state open --json number,title,url` → PR number and title
3. If no open PR exists, stop — the branch needs a PR before this skill can run.

Set `PR_NUMBER` to the PR number (string, for service calls).

### Step 2 — set up audit trail

Check what stages already exist in the service:
```bash
EXISTING_STAGES=$(list_stages)
```

**If no stages exist (empty or error):** fresh start. POST the initial README to the service:

```markdown
# AI-SDLC Audit Trail — {JIRA-KEY or PR title}

Pre-review cycle run before external review. Review rounds are appended as they complete.

| Round | Skill | Verdict |
|-------|-------|---------|
```

Extract the Jira key from the PR title (e.g., `PROJ-NNN:` prefix) or branch name if present.

**If stages exist:** find the highest `08-review-round-NN` stage (or legacy `05-review-round-NN`; take the highest NN across both prefixes) and check its state to determine where to resume:

- If the artifact contains `**Approved:** TBD` (stub), the session was interrupted before Step B ran — re-run the skill, then proceed directly to Step B to POST the full findings (no new stub needed).
- If `**Approved:**` is set but `**Fix commit:** TBD` remains, check whether a fix commit already exists:
  ```bash
  git log --oneline -10 | grep "fix: address.*round {N}"
  ```
  If a matching commit exists, the session was interrupted after the fix commit — POST the updated artifact with the commit's hash. If no matching commit, apply fixes first then update.
- If the artifact is complete (both `**Approved:**` and `**Fix commit:**` are set), resume from round N+1. If N+1 exceeds the configured rounds, treat it as a gate re-run.

**Extra-round mode** (`extra` argument): if the README stage (from service) contains `**Cycle result:**` and the skill was invoked with `extra`, check for new commits since the last fix commit:
```bash
# Read all round artifacts from service and find the last real fix commit hash
LAST_FIX=$(for s in $(list_stages | grep -E '^(05|08)-review-round-'); do
  get_artifact "$s" | grep '^\*\*Fix commit:\*\*' | grep -v 'n/a\|TBD' | awk '{print $NF}'
done | tail -1)
git log ${LAST_FIX}..HEAD --oneline
```
If no new commits exist, tell the user there is nothing new to review and stop. If new commits exist, start at round N+1 using the gate skill. Apply `require_clean_gate` as normal, cap at `max_rounds` new rounds for this invocation.

When the extra cycle completes, POST an updated README with:
```markdown
**Extra rounds run:** {COUNT} (rounds {START}–{END}) | **Fix commits:** {hashes}

**Cycle result:** Ready for external review — all findings fixed including extra rounds.
```

### Step 3 — Slack: announce start (optional)

Skip if `slack_notifications: false`.

If enabled:
```bash
source {slack_token_source} 2>/dev/null || true
curl -s -X POST https://slack.com/api/chat.postMessage \
  -H "Authorization: Bearer ${!slack_token_env}" \
  -H "Content-Type: application/json" \
  -d "{\"channel\": \"{slack_channel}\", \"text\": \"🔄 *PR #${PR_NUMBER} review cycle starting*\n<${PR_URL}|${PR_TITLE}>\nRounds: {ROUND_SUMMARY} (with fixes between each)\"}"
```

Save the returned `ts` for threading follow-up messages. If the post fails, continue without Slack.

---

## Rounds

For each round N from 1 to the total number of rounds, using the skill name and description from config:

### Step A — run the skill

**Sync before round:** if this round has `sync_before: true` and its `08-review-round-NN` stub (or legacy `05-`) does not exist yet (a resumed round already ran), bring the branch up to date with its base first, so the round reviews the merged result. A branch can be green alone and still break once merged with master; a stronger, more expensive round should not spend its review on a stale tree.

1. `git fetch origin {base}` (`{base}` is the PR's base branch, from `gh pr view --json baseRefName`). If `git merge-base --is-ancestor origin/{base} HEAD` succeeds, the branch is up to date: continue to the skill below.
2. `PRE_MERGE_SHA=$(git rev-parse HEAD)`, then `git merge origin/{base} -m "merge: sync with {base} before review round {N} for PR #{PR}"`. If it conflicts, resolve each file by understanding what both sides intended (never blanket ours/theirs); if a conflict is ambiguous, stop and report the files rather than guessing.
3. Run the repo's local test command (`make test` or its convention) on the merged tree before pushing. If tests fail, do not push (`git merge --abort`, or `git reset --hard {PRE_MERGE_SHA}` if it already auto-committed). Then decide where the failure lives: if this PR's code or tests are wrong against the new `{base}`, fix it and re-run; if `{base}` itself is red (confirm by running the same tests on a clean checkout of `origin/{base}`), stop and report that instead of fixing someone else's breakage in this PR.
4. Push, and wait for CI on the merge commit (`gh pr checks --watch`, or repeated `gh pr checks`) before starting the round. Record in the round's artifact summary that a sync happened and which commit it produced.

Invoke the configured skill via your tool's skill mechanism (`/name` in Claude Code, `@name` or skill picker in Cursor, etc.), passing the PR number as the argument if applicable.

**If your tool cannot invoke the skill, or has no sub-agent facility,** run the review yourself, one round at a time, using exactly these steps. The point is that the reviewer sees the PR as an outside reader would, not through your memory of writing it, so each round re-reads its inputs instead of relying on earlier context:

1. Fetch the diff fresh: `gh pr diff {PR}` (or `git diff origin/{base}...HEAD`). Do not reuse a diff or file contents you read earlier in the session.
2. If this is not round 1, fetch the previous round's artifact with `get_artifact` and read its `### Fixed` and `### Deferred` sections. Do not rely on what you remember fixing.
3. Open the configured review skill's `SKILL.md` and follow it against that diff, using only the diff, the previous artifact and files the diff touches. Do not use the implementer's reasoning, plan or earlier review output from this session (the independence rule).
4. Write the findings out, then continue to the stub below.

If the skill runner reports that the skill is not found or not installed, stop immediately and tell the user to verify the skill name in `rounds.yml` matches an installed skill — do not write an artifact for an unrun round.

If the skill has `background: true`, it runs asynchronously — wait for it to complete (task notification, or poll your tool's task status) before continuing to Step B. In a tool without background execution, treat it as a normal foreground run.

**Repo context check (background skills only):** Verify the findings reference this PR and repo — not a different project. If the findings clearly describe a different codebase, POST an inconclusive stub (`**Approved:** n/a — wrong repo context`, `**Fix commit:** n/a — wrong repo context`) and re-run the round.

As soon as the skill completes and the repo context check passes, POST a minimal stub to the service — before reading, analyzing, or acting on the findings:

```bash
post_artifact "08-review-round-$(printf '%02d' $N)" "# Review Round $N

**Model:** {model}
**Reviewer role:** {role}
**Usage:** unknown
**Skill:** {skill-name} — \"{description}\"
**Approved:** TBD
**Fix commit:** TBD" || exit 1
```

This is the crash-safety checkpoint. If the POST fails, stop: without the stub, a crash is not recoverable.

### Step B — POST full artifact

Now read and analyze the findings. Build the full artifact content:
- Keep the `**Model:**`, `**Reviewer role:**` lines from the stub, and replace `**Usage:** unknown` with the real figures from the skill's completion stats (per the artifact format; `unknown` for any not reported).
- Fill in `**Approved:**`, `### Fixed`, `### Deferred`, and `### Summary`.
- If fixes are needed, keep `Fix commit: TBD`; if no findings, set `Fix commit: n/a — no fixes needed`.
- Rewrite each finding down to the artifact format's one-line budget.

POST the full content to overwrite the stub:
```bash
post_artifact "08-review-round-$(printf '%02d' $N)" "$FULL_CONTENT" || exit 1
```

Do NOT push any git changes yet — Step C handles that.

### Step C — apply fixes

If any findings exist (CRITICAL, MAJOR, or MINOR):
1. Apply fixes. Run `make check` after each file touched.
2. Run `make test` to confirm nothing broken.
3. Commit: `git commit -m "fix: address {SKILL_NAME} round {N} findings"` — list the specific issues in the commit body.
4. `git push`
5. Get the commit hash: `FIX_HASH=$(git rev-parse --short HEAD)`
6. POST updated artifact replacing `Fix commit: TBD` with `$FIX_HASH`:
   ```bash
   UPDATED=$(get_artifact "08-review-round-$(printf '%02d' $N)" | sed "s/\*\*Fix commit:\*\* TBD/**Fix commit:** $FIX_HASH/")
   # Never POST empty/error content over a good artifact
   if [ -n "$UPDATED" ] && grep -q "^\*\*Fix commit:\*\* $FIX_HASH" <<<"$UPDATED"; then
     post_artifact "08-review-round-$(printf '%02d' $N)" "$UPDATED" || exit 1
   else
     echo "could not read round artifact; not overwriting" >&2; exit 1
   fi
   ```

Fix all findings — CRITICAL, MAJOR, and MINOR — in a single commit. Only defer a finding if it is genuinely out of scope.

If no findings: nothing to commit or push; Step B already set `Fix commit: n/a — no fixes needed`.

### Step D — Slack reply (optional) + README update

If `slack_notifications` is enabled, thread under Step 3's message:
```
Round {N} ({SKILL_NAME}): ✅ PASS (no CRITICAL/MAJOR) / ❌ FAIL (CRITICAL/MAJOR found) — {fixed} fixed, {deferred} deferred
```

Fetch the current README from the service, add a row for this round, and POST it back. The row is labelled `08 — Code Review {N}` so review rounds line up with the stage numbering:

```
| 08 — Code Review {N} | {SKILL_NAME} | ✅ Approved (no CRITICAL/MAJOR) / 🔧 Fixed N, deferred M | {tokens} | n/a |
```

🔧 means findings were fixed (not a failure); ✅ means no CRITICAL/MAJOR findings (MINOR-only fixes still show 🔧 with their count but pass the gate). If the lifecycle README's table has trailing `Tokens` / `Est. cost` columns, fill them: tokens from the round's `**Usage:**` line, cost `n/a` unless the model is priced. These are placeholders: the end-of-run cost refresh replaces both cells with the round's windowed figures from the transcript (orchestrator turns plus subagents started during the round). If the table has only 3 columns, emit just the first three cells and leave the rest blank.

Place it after the last existing `| 08 — Code Review` row; if there is none, after the last `| 07` row (e.g. `07 — QA Round 1`) or, failing that, the last `| 06` row (`06 — CI`); if neither exists, at the end of the table. Never put it below the table's footer lines (`**Cycle result:**` etc.). If a row for the same round already exists (re-run after a crash), replace it instead of adding a second.

---

## Final gate (last round only)

After completing Step D for the last configured round, check the termination condition. Determine severity by reading the round's artifact from the service and checking `### Fixed` for CRITICAL/MAJOR. Tags must be uppercase `- [CRITICAL]` / `- [MAJOR]` (see Artifact format); the review skill's output must use them. Only `### Fixed` counts: CRITICAL/MAJOR bullets in `### Deferred` are out of scope for this PR and do not trigger a re-run.

```bash
NEEDS_RERUN=0
if get_artifact "08-review-round-$(printf '%02d' $N)" | tr -d '\r' | \
   awk '/^### Fixed[[:space:]]*$/{f=1;next} /^### /{f=0} f' | \
   grep -qE '^- \[(CRITICAL|MAJOR)\]'; then
  NEEDS_RERUN=1
fi
```

Use `$NEEDS_RERUN` for the checks below.

**If `require_clean_gate: true`** and `NEEDS_RERUN=1`:
- If already at `max_rounds`, stop and treat as "residual findings" — do not re-run. Record `**Max rounds ({max_rounds}) reached without clean gate pass.**` in the README finalization block.
- Otherwise pick the next gate skill (randomly from `gate_pool` if configured, else last configured round's skill) and run it as round N+1.
- Keep re-running until a round passes with zero CRITICAL or MAJOR findings, or `max_rounds` is reached. MINOR-only rounds end the loop.

**If `require_clean_gate: false`** or the gate passed cleanly: finalize.

Before writing the summary line, derive fix commit hashes by reading each round artifact from the service:
```bash
for s in $(list_stages | grep -E '^(05|08)-review-round-'); do
  get_artifact "$s" | grep '^\*\*Fix commit:\*\*' | grep -v 'n/a\|TBD' | awk '{print $NF}'
done
```

Fetch the README, append the finalization block, and POST it. The `**Cycle result:**` line is what resume and `extra` mode use to tell a finished cycle from a crashed one, so always write it, including the "Residual findings" result when `max_rounds` is hit:
```markdown
**Cycle result:** Ready for external review / Residual findings — see round {N}.

{if max_rounds hit:} **Max rounds ({max_rounds}) reached without clean gate pass.**

**Rounds run:** {TOTAL} | **Fix commits:** {COUNT} ({hashes})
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

## Cost refresh (end of run)

Cost tracking is built into pr-lifecycle, not optional there, and this skill keeps it current. As the last action of every run, **always, including when pr-lifecycle invoked you** (there is no skip), look for pr-lifecycle with the same lookup loop as in First-time setup, using `PL_DIR` and `pr-lifecycle`. An empty `PL_DIR` means pr-lifecycle is not installed. Never hardcode a `~/.claude/skills` path (it breaks Cursor and `.agents` installs). Your first command for this refresh must be exactly this (do not `ls`, `cd` or `cat` a literal skills path, even if you know where pr-lifecycle is installed):

```bash
PL_DIR=; for b in .claude/skills .cursor/skills .agents/skills "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.agents/skills"; do [ -d "$b/pr-lifecycle" ] && { PL_DIR="$b/pr-lifecycle"; break; }; done; true
```

- **Found:** run the one command (literal values; add `--ticket "{TICKET}"` if the Jira key is known): `python3 "$PL_DIR/refresh-cost.py" --refresh --repo {repo} --pr {pr}`. It regenerates `09-cost` and the README `Total:` line and cells, records `unknown` with a reason when it can't compute cost (e.g. no usage source found), never fails, and prints a final `Cost: ...` line. The refresh is idempotent: it recomputes totals from the full transcript/usage source and POSTs `09-cost` as an overwrite, so running it here and again from pr-lifecycle's own refresh never double counts.
- **Not found, or the refresh fails:** never block or fail the run. Say so in the final output as `Cost: unknown (pr-lifecycle not installed)` or `Cost: unknown (refresh failed: {short error})`.

Always end the final output with one `Cost:` line: the README `Total:` figure after the refresh, or the `unknown (...)` form above. Never omit it, and make it the very last line: write nothing after it.

---

## Notes

- **Lint/test command**: uses `make check` and `make test` as defaults.
- **Slack threading**: all follow-up messages go as thread replies under the Step 3 message.
- **Resuming**: if the cycle was partially run, start from the next missing round. Re-read `rounds.yml` on resume to pick up config changes.
- **Artifact size**: keep artifacts scannable (under 1 minute to read). The service accepts up to 50 MB but brevity is the point.
- **`require_clean_gate`**: when `true`, the final gate re-runs after each round that found a CRITICAL or MAJOR, until a round passes with zero CRITICAL/MAJOR findings. MINOR findings are always fixed but don't trigger another re-run alone. `max_rounds` is the hard cap across the full cycle.
- **Clean tree**: no audit files are committed, so `git status` should show only your code changes; the audit trail lives in the service.
- **Browser UI**: artifacts are browsable at `{artifacts_base_url}/{repo}/{pr}` (the older `/ui/{repo}/{pr}` form still works but now 302-redirects to this) — share this link with reviewers.
- **`allowed-tools`**: Claude Code only; other tools may ignore it.
- **`allowed-tools` glob semantics**: in Claude Code's tool permission system, `*` in an `allowed-tools` pattern crosses path separators. So `Bash(cat:~/.*)`  permits `cat` on any path starting with `~/.`, including deep paths like `~/.claude/skills/pr-prepare/rounds.yml` or `~/.cursor/skills/pr-prepare/rounds.yml`.
