---
name: pr-lifecycle
description: Maintains a full 00-06 audit trail (via ai-sdlc-artifacts service) across a PR's entire lifecycle — dispatch, ticket, plan, implementation, CI, simplify cleanup, deployed QA gate, AI code review, and a final QA pass on the reviewed commit — delegating QA to pr-qa and code review to pr-prepare.
allowed-tools: Bash(git:*), Bash(gh:*), Bash(make:*), Bash(cat:~/.*), Bash(curl:*), Bash(source:~/.*), Bash(mktemp:*), Bash(printf:*), Bash(read:*), Bash(cp:*), Bash(jq:*)
metadata:
  owner: jeffrudnick-wk
  version: "2.8.1"
---

# Skill: pr-lifecycle

Maintains the full audit trail described in the "AI Audit Trail for PRs" proposal — dispatch, ticket snapshot, plan (+ optional plan-review), implementation log, CI result, simplify pass, deployed QA, code review, and final QA — for engineers working in a local session rather than through the ai-sdlc-dev/Mastra pipeline ("Mode 2" in the proposal). This skill is "Mode 1, extended": `/pr-prepare` alone only ever covered step 05 (code review); this covers the rest, calling `/pr-qa` for deployed QA and `/pr-prepare` for code review.

**Order:** CI → simplify → **QA gate** (Step 6: don't spend review rounds on code that doesn't work) → **sync with `{default_branch}`** (Step 6.9: merge + test before the review cycle, whose last round is the Opus deep pass) → **code review** (Step 7) → **sync with `{default_branch}`** again (Step 7.4) → **final QA** (Step 7.5: review fixes land after the gate, so the commit marked ready is re-verified; a no-op if review changed nothing) → Finalization (README + cost, then `/pr-description-sync`, then undraft).

Audit artifacts are stored in the **ai-sdlc-artifacts service** (S3/DynamoDB), not committed to git. No `ai-sdlc/` directory in the repo.

## Invocation

`/pr-lifecycle`

Stateful and idempotent — call it as many times as you want, at any point in a PR's life. Each call inspects what already exists in the service and the current git/PR state, then runs every step whose prerequisites are already satisfied, one after another, in the same invocation — the same way `/pr-prepare` runs its entire configured round cycle in one call rather than stopping after each round. It only stops when it hits a step whose prerequisite work genuinely hasn't happened yet (the plan hasn't been discussed, the implementation hasn't been committed, CI hasn't finished) — it does not skip ahead or fabricate a step to keep going.

Operates on the current branch's PR. Run from the repo working directory.

---

## Audit stages

Stages stored in the service for each PR (using `post_artifact`/`get_artifact` helpers defined in Setup):

```
README                          ← cross-step status table (see Finalization)
00-dispatch                     ← repo, workflow, PR, branch, timestamp
00-last-conflict-resolution     ← SHA of the commit that resolved the most recent merge-conflict episode (see Step 0, item 6); absent if no episode has resolved yet
01-ticket                       ← Jira ticket snapshot (or "no linked ticket")
02-clarification-needed         ← written if ticket lacks required external info (optional)
02-dev-plan                     ← implementation plan
02-plan-review-N                ← plan review round N findings (optional, see Step 3 config)
02-design-review                ← human design sign-off before agentic rounds begin (when plan_review_rounds > 0)
02-plan-approved                ← human sign-off on the hardened plan before implementation starts
03-implement                    ← implementation log
04-ci                           ← CI result
04.5-simplify                   ← comment/complexity cleanup pass before code review
06-qa-plan                      ← deployed-QA check plan (written by /pr-qa)
06-qa-round-N                   ← deployed-QA result (by /pr-qa, or legacy qa_deploy_cmd); gating round in Step 6, final round after review in Step 7.5
05-review-round-N               ← written by /pr-prepare (AI code review)
07-cost                         ← cost by group (core / quality gates / audit recording; skill development excluded) from cost-report.py (see Usage and cost)
```

**Verbosity rule:** every artifact must be scannable in under a minute. Apply this as a hard constraint, not a suggestion:
- Plans (`02-dev-plan`): use the template headings with short bullets, no prose paragraphs — except the one `## Summary` paragraph (≤ 5 sentences) at the top. Each bullet ≤ 15 words. If a decision needs explanation, one sentence max.
- Plan review findings (`02-plan-review-N`): one line per finding — `[SEVERITY] area: what's wrong`. No explaining what was checked, no quoting the plan back.
- Implementation logs (`03-implement`): one bullet per file — name, then a 5-10 word fragment describing what changed. No narrating the design; the plan document holds that.
- CI logs (`04-ci`): outcome, SHA, timestamp, and failures only. No step-by-step recounting of what passed.
- Simplify logs (`04.5-simplify`): one bullet per finding, file:line format.
- QA round notes (`06-qa-round-N`): findings as short bullets, 2-3 sentence summary. No retelling what features were tested unless it's a novel finding.

Before uploading any artifact, re-read it and cut any line that (a) narrates what the code does, (b) restates the ticket or plan, or (c) wouldn't confuse a future reader if removed.

## Author attribution

Every artifact this skill writes from model work (`02-dev-plan`, `02-plan-review-N`, and the verifiers inside it) opens, right under the title, with three lines:

```markdown
**Model:** {exact model id or name that did the work, e.g. claude-opus-5-5}
**Reviewer role:** {two sentences max: what this author/reviewer focuses on and what it deliberately ignores}
**Usage:** {tokens} tokens, {N} tool calls, {duration}
```

- `02-dev-plan`: Model = the model that drafted it (the session model if documented from conversation, else the Opus drafter). Role example: "Architect drafting from the ticket and code only. Focuses on approach, interfaces, and test plan; does not judge its own plan's risks."
- `02-plan-review-N`: Model = the critic's model; add a `**Verifiers:** {model} ×{count}` line (or `none — LOWs only`). Role example: "Fresh adversarial critic with no session history. Looks for missing edge cases, underspecified interfaces, risky assumptions, and test gaps; does not redesign the plan."
- Report the model actually used (the `model` passed to the Agent call, or the session model), never a guess; if unknown, write `unknown`.
- `**Usage:**` comes from the Agent tool's completion usage (`subagent_tokens`, `tool_uses`, `duration_ms`; format duration as `1m 42s`). For a verifier set, sum the agents. Never estimate; write `unknown` for any figure not reported. When the orchestrator session did the work itself (e.g. documenting a plan from conversation), take usage from the session transcript instead — see "Usage and cost" — and append `(estimated, transcript slice)`. Never write `unknown` when a session transcript exists: run `refresh_cost` (below) and cite `07-cost`, or slice the transcript to that step's window.
- Include the model in the README plan/review row link text where there's room, e.g. `[review 2 (sonnet)](…)`.

## Usage and cost

Record resource use so the audit shows what the lifecycle cost. Never invent figures. `07-cost` is generated by `$SKILL_DIR/cost-report.py` (stdlib only; its rules are documented at the top of the file); do not hand-assemble it.

**Groups.** Everything done in the session for the PR counts in the PR total, in one of three groups (mixed responses are split, see below). That includes QA test PRs, consuming-repo checks, description syncs, QA notes and memory notes.

| Group | Covers |
|-------|--------|
| Core work | dispatch analysis, Jira ticket, plan drafting, implementation, CI, PR description |
| Quality gates | plan review + verifiers, `/simplify`, code-review agents, inline (skeptic) reviews, fixes for review or QA findings, `/pr-qa` |
| Audit recording | `ai-sdlc-artifacts` uploads, README rewrites, usage/cost tracking (transcript reads, `fetch-prices.py`, `cost-report.py`, `07-cost`) |

**Skill development is excluded.** Editing or syncing the skills themselves (`~/.claude/skills`, `~/.claude/commands`, agent-skills PRs, `cost-report.py`) and the agents that do it are not work for this PR. They get no group or table in `07-cost`, only a one-line footnote with their approximate total.

**Audit overhead means Audit recording only.** Never label quality gates as overhead; they would run without the audit trail. Report it as a dollar figure and as a % of the PR total (core + quality + audit).

- **Sources.** Orchestrator: the session transcript `~/.claude/projects/<project>/<session>.jsonl` (`<project>` is the cwd with `/` and `.` replaced by `-`; newest `.jsonl` is the current session). Subagents: `<session>/subagents/agent-<id>.jsonl` with sibling `agent-<id>.meta.json` (`description`, `model`). Each API response counts once (dedupe by `message.id` / `requestId`; a response is logged once per content block). Agent completion stats give one combined token total that cannot be priced; use them only for an artifact `**Usage:**` line when transcripts are unavailable (split `unknown`, never guessed).
- **Orchestrator split (estimate).** Each assistant response is classified from its own tool calls (artifact POSTs, transcript reads and pricing scripts -> audit; review/QA skills and review agents -> quality; edits under `~/.claude/skills` / `~/.claude/commands` and agent-skills syncs -> skill development, excluded); calls with no rule take the group of the latest user prompt. Mixed responses are split in proportion to each group's tool-input size (`--mixed dominant` gives the whole response to the largest group, ties to non-audit). The section is labeled "estimate".
- **Subagents** are assigned by `description`. Subagent transcripts log `output_tokens` at stream start, so output is estimated from visible content size at the session's observed tokens/char (`--subagent-output recorded` disables this).
- **Overrides.** Session-specific misreads go in a JSON file (`prompt_overrides`, `turn_overrides`, `agent_overrides`, `stages`; schema in the script header). `stages` maps README rows to time windows and agent-description regexes, which fills the per-row `Tokens` / `Est. cost` cells.
- **Rows from `/pr-prepare` and `/pr-qa`** already carry `Tokens` / `Est. cost` cells. Finalization keeps them unless they conflict with `07-cost`, in which case `07-cost` wins. Rows that cannot be mapped to turns or agents get a one-line pointer to `07-cost` instead of `unknown`. **README cells always hold real figures** (e.g. `412k` / `$0.38`), never a pointer like "see 07" for a row that did work: build the `stages` overrides yourself for every row written so far (window = previous row's last artifact POST to this row's POST; `agents` = regexes over the subagent descriptions for that step) before calling `refresh_cost`, and reuse the file across refreshes. The pointer is only for a row whose work genuinely cannot be windowed.

### `07-cost`

**Track as you go.** Cost is recorded continuously, not only at the end: every step that updates the README ends by calling `refresh_cost` (defined in Setup), which regenerates `07-cost` and rewrites the README `Total:` line. That includes the stop points at human gates (design review, plan approval), so a reviewer opening the trail mid-cycle sees cost to date. Interim figures are labeled `interim`; Finalization posts the last refresh and marks the total final. Each refresh is itself Audit recording cost (a few cents); that is expected and reported as audit overhead.

The generation commands (run by `refresh_cost`; POST overwrites):

```bash
SESSION=$(ls -t ~/.claude/projects/<project>/*.jsonl | head -1)
printf '%s' "$CARD" > "$TMP/card.json"
python3 "$SKILL_DIR/cost-report.py" --session "$SESSION" --rates "$TMP/card.json" \
  --title "{TICKET}" [--overrides "$TMP/overrides.json"] > "$TMP/07-cost.md"
python3 "$SKILL_DIR/cost-report.py" ... --json   # per-group totals + per-row stages for the README
post_artifact 07-cost "$(<"$TMP/07-cost.md")"    # $TMP = any scratch dir
```

The output has: By group (tokens, cost, share), the **Audit overhead (Audit recording only): $X, P% of the PR total** line, the orchestrator split (estimate), subagents, per README row, the attribution rules used, and the skill-development footnote. Check `--verbose` (per-response TSV on stderr) when a group looks wrong, and add an override rather than editing numbers by hand.

- **Dollar cost:** tokens × price / 1e6. Prices come from, in order: (1) `model_prices` in user config (per model id: `input`, `output`, `cache_read`, `cache_write`), (2) the shared daily rate card (below). A model with no price in either gets tokens only and `n/a` cost; never use remembered prices. Label dollars `list price, {tier}, rates as of {as_of}`; they ignore enterprise discounts and provisioned throughput.

### Daily rate card

A shared artifact holds public AWS Bedrock list rates so every lifecycle run in a day reuses one fetch: `repo=_shared`, `pr=0` (the service requires a numeric PR; 0 is the reserved shared slot), `stage={YYYY-MM-DD}` (UTC date). At setup (after helpers are defined), before any cost math:

```bash
TODAY=$(date -u +%F)
CARD=$(curl -sf "$BASE_URL/artifacts/_shared/0/$TODAY" -H "Authorization: Bearer $API_KEY") || CARD=""
if [ -z "$CARD" ]; then
  CARD=$(python3 "$SKILL_DIR/fetch-prices.py" "${price_region:-us-east-1}" 2>/dev/null) && \
    jq -Rs --arg s "$TODAY" '{repo:"_shared",pr:"0",stage:$s,content:.,contentType:"application/json"}' <<<"$CARD" \
    | curl -s -X POST "$BASE_URL/artifacts" -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" -d @- >/dev/null
fi
```

- If today's card is missing and the fetch fails, look back (up to 7 days of `_shared/0/{date}`) for the newest card and label rates with its `as_of`; if none, report tokens only. A price problem never blocks the lifecycle.
- `fetch-prices.py` reads the public AWS Price List (no credentials) and writes per-model `standard` and `global` tiers with `input`, `output`, `cache_read`, `cache_write_5m`, `cache_write_1h` (USD per 1M tokens). Look a full model id up by longest slug prefix (`claude-opus-5-5` for `claude-opus-5-5-…`). Only models with a complete rate set appear; others are unpriced.
- Tier is `price_tier` (default `standard`, the higher regional rate, so estimates err high). Cache writes are priced per the transcript's `cache_creation` split (`ephemeral_5m` / `ephemeral_1h`); `--cache-write 5m` forces the 5m rate.
- Two runs racing to post the same day's card is harmless (latest wins).
- The group split is an estimate; `cost-report.py` says so and lists its rules. Fix commits made in response to review or QA findings count as Quality gates, not core.

## README links

Every README status row links to the stage artifact(s) it summarizes, so a reader can click straight from the table to the step. The per-stage page URL is `{artifacts_base_url}/{repo}/{pr}/{stage}` (the bare `{artifacts_base_url}/{repo}/{pr}` page lists all stages).

- Link the first column's label: `| [00 — Dispatch]({artifacts_base_url}/{repo}/{pr}/00-dispatch) | — | ✅ |`.
- A row backed by several stages links each one in the first column, e.g. `[02 — Plan](…/02-dev-plan) · [review 1](…/02-plan-review-1) · [approved](…/02-plan-approved)`.
- Per-round rows link their own round: `[05 — Code Review 2](…/05-review-round-2)`, `[06 — QA Round 1](…/06-qa-round-1)`.
- Build links only for stages that exist (check `list_stages`); N/A and pending rows stay unlinked.
- Whenever this skill rewrites the README (any "update README" step), re-link every row it touches, including `05` rows that `/pr-prepare` appended unlinked. Never change a row's status text while doing so.

## Configuration

Config is layered so the skill works on any repo:

1. **User config** — `~/.claude/skills/pr-lifecycle/pr-lifecycle.yml`, copied from `pr-lifecycle.example.yml`. Holds settings that follow *you* across repos: artifacts service, Jira and Slack access, default caps.
2. **Repo config** (optional) — `.claude/pr-lifecycle.yml` at the target repo's root, committed so teammates share it. Copy from `pr-lifecycle.repo.example.yml`. Holds settings that belong to *the repo*: QA runner/paths/services, merge-gate checks, plan-review depth.

Repo config overrides user config key-by-key (shallow merge). **User-only keys** — `artifacts_*`, `jira_*`, `slack_*`, `model_prices` — are ignored if they appear in a repo file (warn once): a committed file must not redirect your credentials or notifications.

```bash
SKILL_DIR=$(dirname "$(find ~/.claude/skills -name "pr-lifecycle.example.yml" 2>/dev/null | head -1)")
cp -n "$SKILL_DIR/pr-lifecycle.example.yml" "$SKILL_DIR/pr-lifecycle.yml"   # first run only

CONFIG_JSON=$(python3 - "$SKILL_DIR/pr-lifecycle.yml" "$(git rev-parse --show-toplevel)/.claude/pr-lifecycle.yml" <<'EOF'
import json, os, re, sys, yaml
user_path, repo_path = sys.argv[1], sys.argv[2]
cfg = yaml.safe_load(open(user_path)) or {}
if os.path.exists(repo_path):
    repo = yaml.safe_load(open(repo_path)) or {}
    ignored = [k for k in repo if re.match(r'(artifacts|jira|slack)_|model_prices$', k)]
    if ignored:
        print(f"warning: ignoring user-only keys in {repo_path}: {', '.join(ignored)}", file=sys.stderr)
    cfg.update({k: v for k, v in repo.items() if k not in ignored})
print(json.dumps(cfg))
EOF
)
# Read values with jq, e.g.: jq -r '.plan_review_rounds // 0' <<<"$CONFIG_JSON"
```

If the user config is missing, stop and tell the user to create it from the example — there are no silent defaults for Jira/Slack access. A missing repo config is normal: every repo-scoped key falls back to its default (which means no deployed QA — Step 6 is skipped).

**User-scoped keys** (user config only):
- `artifacts_base_url` — base URL of the ai-sdlc-artifacts service
- `artifacts_api_key_source` — path to file containing `API_KEY=...` (expand `~` to `$HOME`)
- `jira_base`, `jira_token_env` — same Jira access pattern as the `jira-ticket` skill, for step 01.
- `model_prices` (optional) — USD per million tokens, keyed by model id, each with `input`, `output`, `cache_read`, `cache_write`; overrides the daily rate card per model (e.g. negotiated rates). See the example config.
- `price_tier` (optional, default `standard`; or `global`) and `price_region` (default `us-east-1`) — which public Bedrock rate set the daily rate card uses.
- `slack_notifications`, `slack_channel`, `slack_token_env`, `slack_token_source` — same shape as `pr-prepare`'s config; if enabled, this skill posts its own dispatch/ticket/plan/implement/CI updates as separate top-level messages and never injects into `/pr-prepare`'s own review-cycle thread (see Step 7).

**Repo-scoped keys** (normally in repo config; a value in user config acts as your personal default for repos that don't set it — keep QA keys *out* of user config, since QA paths and services are never portable across repos):
- `plan_review_rounds` (default: `0`, max: `10`) — how many plan-critique rounds to run in step 02 before implementation starts. `0` skips plan review entirely (fine for most PRs). Setting to `10` is the recommended max — early stop fires automatically when a round produces no MED+ findings.
- `max_ci_fix_attempts` (default: `2`) — hard cap on genuine fix-and-recheck cycles in Step 5 when CI fails on this PR's own changes. Once exhausted, stop trying and record the failure honestly in `04-ci` rather than looping — see Step 5.
- `merge_gate_checks` (optional list of check names, default: `[]`) — CI checks that only gate the final merge (e.g. `gha-security`'s `security +1` requirement, `Semgrep OSS` code scanning). Their failures are recorded in `04-ci` but don't block the lifecycle or consume `max_ci_fix_attempts` — see Step 5.
- `max_merge_conflict_attempts` (default: `2`) — hard cap on genuine merge-and-resolve cycles in Step 0 when the PR has a real merge conflict against `{default_branch}`. Once exhausted (or a conflict is too ambiguous to resolve mechanically), stop and report which files need a human rather than guessing — see Step 0, item 6.
- `qa_runner` (optional, `pr-qa`) — delegate Step 6 to the `pr-qa` skill (Bender deploy, SHA verification, regression + PR-specific HTTP checks). Preferred over `qa_deploy_cmd`.
- `qa_services` (optional list) — overrides `pr-qa`'s deploy targets; passed as `service=`. Usually unnecessary: pr-qa reads the same repo's `.claude/pr-qa.yml`.
- `qa_paths` (optional list of fnmatch globs) — Step 6 runs only if the PR changes a matching file; empty/missing = every PR (when a QA runner is configured).
- `qa_exempt_paths` (optional list of globs, default `["**/*.md", "docs/**"]`) — commits touching only these don't make an approved QA round stale.
- `qa_deploy_cmd` (optional string, legacy) — shell command to deploy the branch (e.g. `wk build --push && wk deploy`), run verbatim. Used only when `qa_runner` isn't set.
- `qa_smoke_tests` (optional list of shell commands, legacy) — run after `qa_deploy_cmd`; each must exit 0. If empty, deploy success alone is recorded.

Record the config sources in `00-dispatch` (`**Config:** user + repo` or `user only`) so a reader knows which settings applied.

After loading config, initialize service access and define helpers (used throughout all steps):

```bash
BASE_URL="$artifacts_base_url"
API_KEY=$(grep '^API_KEY=' "$(eval echo $artifacts_api_key_source)" | cut -d= -f2)
REPO=$(gh repo view --json name -q '.name')

post_artifact() {
  local stage="$1" content="$2"
  curl -s -X POST "$BASE_URL/artifacts" \
    -H "Authorization: Bearer $API_KEY" \
    -H "Content-Type: application/json" \
    -d "{\"repo\":\"$REPO\",\"pr\":\"$PR_NUMBER\",\"stage\":\"$stage\",\"content\":$(jq -Rs . <<<"$content"),\"contentType\":\"text/markdown\"}" \
    | jq -r 'if .ok then "ok" else "error: \(.error)" end'
}

# Returns the stage's raw markdown body (not JSON) — use the output directly, don't pipe through jq.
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

stage_exists() {
  list_stages | grep -q "^$1$"
}

# Regenerate 07-cost and the README Total line. Call as the LAST action of every step that
# updates the README. Needs $CARD (daily rate card, see "Daily rate card"), $SESSION (newest
# session .jsonl), $TICKET, $TMP (scratch dir). A price or report failure never blocks the step.
refresh_cost() {
  printf '%s' "$CARD" > "$TMP/card.json"
  python3 "$SKILL_DIR/cost-report.py" --session "$SESSION" --rates "$TMP/card.json" \
    --title "$TICKET" ${COST_OVERRIDES:+--overrides "$COST_OVERRIDES"} > "$TMP/07-cost.md" 2>/dev/null || return 0
  post_artifact 07-cost "$(<"$TMP/07-cost.md")" >/dev/null
  # Then: read "By group" totals (or --json), replace the README `Total:` line (append `interim`
  # until Finalization), and fill the `Tokens` / `Est. cost` cells of every row written so far.
}
```

**Cost tracking state** (needed by `refresh_cost`): once per invocation, after the rate card is loaded, set `TICKET` (Jira key or PR title), `SESSION=$(ls -t ~/.claude/projects/<project>/*.jsonl | head -1)`, `TMP=$(mktemp -d)`, and `SKILL_DIR`. Resumed invocations re-derive these; nothing is stored between runs except the posted `07-cost`.

**Slack posting pattern** (used by every step below when `slack_notifications` is enabled): load the token with `source {slack_token_source}`, then post a top-level message (never a reply into `/pr-prepare`'s own thread) using the same shape `/pr-prepare` uses for its own start announcement:
```bash
curl -s -X POST https://slack.com/api/chat.postMessage \
  -H "Authorization: Bearer ${!slack_token_env}" \
  -H "Content-Type: application/json" \
  -d "{\"channel\": \"{slack_channel}\", \"text\": \"{step-specific one-line summary}\"}"
```
If the post fails, continue without Slack — note it at the end but don't abort the step.

---

## Step 0 — identify the PR and determine current step

1. `git branch --show-current` → branch name
2. `read -r OWNER REPO DEFAULT_BRANCH <<< "$(gh repo view --json owner,name,defaultBranchRef -q '[.owner.login, .name, .defaultBranchRef.name] | join(" ")')"` → owner, repo, and `{default_branch}` (used later for merge-base-scoped diffs) in one call, split into three separate variables — robust regardless of the remote URL's scheme (SSH vs HTTPS parse differently, and `{default_branch}` isn't derivable from the remote URL at all).
3. `gh pr list --head <branch> --state all --json number,title,url,state,isDraft` → PR number, title, URL, state, draft status. `--state all` (not `--state open`, unlike `/pr-prepare`'s equivalent step) is deliberate — it's what lets item 4 below detect and stop on a MERGED/CLOSED PR — but it means a branch with an old closed/merged PR and a newer open one returns multiple results: if so, prefer the `OPEN` one; if none are open, take the most recently updated.
4. If no PR exists at all (draft or otherwise), stop and tell the user to open one first — even a draft PR is fine, since `00-dispatch` records the PR number and URL. If a PR exists but its `state` is `MERGED` or `CLOSED`, also stop — this skill only operates on an open PR; a merged/closed branch has nothing left to audit and pushing new commits to it or calling `gh pr ready` on it would be meaningless at best.

Set `PR_NUMBER` to the PR number (string, used in all service calls).

5. **Draft enforcement:** if the `00-dispatch` stage doesn't exist yet (the audit trail hasn't started) and the PR is not already a draft, convert it to draft now: `gh pr ready {N} --undo` — **unless** any `05-review-round-*` stages already exist in the service (i.e. `/pr-prepare` already ran against this PR before `pr-lifecycle` did, as happens when bootstrapping steps 00–04/06 retroactively onto an already-reviewed PR). In that case the PR has already gone through real review; converting it back to draft now would be actively wrong, not safe — leave draft status untouched and let Finalization's `gh pr ready` (a no-op if it's already not a draft) be the only thing that touches it. If the audit trail already exists in full (resuming mid-cycle), also don't touch draft status here either way. Converting to draft isn't supported on every plan/repo configuration — if the command errors, note it and proceed anyway rather than blocking the whole lifecycle on it.
6. **Merge-conflict check:** `gh pr view {N} --json mergeable,mergeStateStatus`. Only `mergeable` gates this logic — `mergeStateStatus` is fetched for context only (e.g. it can read `BLOCKED` for reasons unrelated to conflicts, like a missing required review; don't treat that as a conflict signal).
   - If the command itself fails (network/API error), retry once; if it still fails, stop and report rather than guessing at the merge state — silently proceeding here risks the exact stuck-CI-wait scenario this check exists to prevent.
   - If `mergeable` is `UNKNOWN` (GitHub computes it asynchronously and often hasn't finished right after a push), treat it the same as Step 5's "no checks reported yet" case — it's still pending, not "no conflict." Unlike Step 5, there's no single blocking `--watch` equivalent for `mergeable`; if your environment provides a background polling primitive, use it to wrap repeated `gh pr view {N} --json mergeable` calls until `mergeable` is no longer `UNKNOWN`, otherwise stop here and tell the user to re-invoke once GitHub finishes computing mergeability. Don't guess by proceeding as if there's no conflict.
   - If `mergeable` is `CONFLICTING`, resolve it now, before doing anything else — a conflicting PR's CI checks are frequently stale, delayed, or entirely absent until the conflict is resolved, so proceeding to any other step (especially Step 5's CI wait) risks getting stuck waiting on a signal that may never arrive or never meant anything. This is a direct continuation of implementation work, the same way a CI failure gets fixed, not a separate concern:
     - Cap this at `max_merge_conflict_attempts` in config (default: `2`), counted **per episode** (one episode = one continuous run of resolution attempts against a single detected conflict; a later, separate conflict starts a fresh count). Derive `{K}` first, before touching git, since the merge command itself needs to carry the tagged message:
       - Find this episode's anchor: if the `00-last-conflict-resolution` stage exists in the service **and** its recorded SHA is still an ancestor of `HEAD` (`git merge-base --is-ancestor {SHA} HEAD`), use that SHA as the anchor. If the stage doesn't exist, or the recorded SHA is no longer an ancestor of `HEAD` (e.g. the branch was rebased or force-pushed since), treat the anchor as unset and count from the start of history instead — the same fall-back-to-a-safe-default principle Step 4 applies for its own unreachable-anchor case (Step 4's specific fallback is `git merge-base origin/{default_branch} HEAD`; the mechanism here differs because the anchor itself is a different kind of reference, but the intent — never trust a SHA that isn't actually an ancestor of `HEAD` — is the same).
       - `git log --oneline {ANCHOR_SHA}..HEAD` (or `git log --oneline HEAD` if the anchor is unset) `| grep -oE 'merge: resolve conflicts with .* \(attempt [0-9]+\) for PR #{N}' | grep -oE 'attempt [0-9]+' | grep -oE '[0-9]+' | sort -n | tail -1` — take the highest existing attempt number in that range and add 1, or use `1` if none exists. (Do not use "commits since `03-implement`'s commit, or `HEAD` if that file doesn't exist yet" as the anchor instead — counting commits since `HEAD` is always zero at the moment it's computed, so that approach always yields `{K}=1` and never actually enforces the cap; and counting from the start of history with no anchor at all would wrongly inherit attempt numbers from an earlier, already-resolved episode.)
     - Capture the pre-merge commit first — `PRE_MERGE_SHA=$(git rev-parse HEAD)` — so a failed attempt can be cleanly undone below.
     - `git fetch origin {default_branch} && git merge origin/{default_branch} -m "merge: resolve conflicts with {default_branch} (attempt {K}) for PR #{N}"`. Passing `-m` up front matters: if the merge succeeds without conflicts, git auto-commits immediately using that message; if it stops on conflicts instead, git preserves the same message in `MERGE_MSG` for the follow-up `git commit` below. Without this, a clean auto-merge would commit with git's own default message before there's any later step left to tag it, silently dropping the attempt tag entirely.
     - If there are conflicts, resolve each conflicted file by understanding what *both* sides actually intended — read the surrounding code and, if it's not obvious from context alone, the commit that introduced the other side's change. Never blindly keep "ours" or "theirs" wholesale, and never resolve a conflict by discarding the other side's work without understanding why it's there.
     - Run the project's local test command (e.g. `make test`, or whatever the target repo's own convention is) before committing. A syntactically-resolved conflict can still be semantically wrong — e.g. two unrelated changes touching the same function, where a naive resolution silently drops one side's actual behavior even though the merge itself has no conflict markers left.
     - **If tests fail:** this attempt failed — do not commit or push the merge. Back out to a clean state: `git merge --abort` if still mid-conflict, or `git reset --hard {PRE_MERGE_SHA}` if it had already auto-committed cleanly. The failed attempt still needs to be visible to the next attempt's `{K}` derivation even though nothing meaningful was pushed, so record it with an empty commit (mirroring Step 5's `--allow-empty` pattern for attempts that don't naturally touch a tracked file): `git commit --allow-empty -m "merge: resolve conflicts with {default_branch} (attempt {K}) for PR #{N} — tests failed, reverted"` and push. Then retry from the top of this bullet (re-fetching `{default_branch}`, which may have moved) if attempts remain, or stop per the cap below if exhausted.
     - **If tests pass:** commit now (`git commit`, no `-m` needed — it reuses the message already set on `git merge` above) if conflicts required manual resolution; if the merge succeeded automatically with no conflicts, it's already committed. Push.
     - Once this episode's conflict is fully resolved (a passing attempt was pushed, and this attempt's `gh pr view {N} --json mergeable` no longer reports `CONFLICTING`), record the boundary for future episodes: if the `00-dispatch` stage already exists in the service, POST the resolving commit's SHA to the `00-last-conflict-resolution` stage. If the stage doesn't exist yet, skip this — do not bootstrap the audit trail here. A pre-bootstrap conflict is provably this PR's very first episode (Step 0 fully gates Step 1, so bootstrap can't already have happened without this conflict having already cleared), so there's no earlier boundary to lose from *this* episode specifically; Step 1 will bootstrap on this same pass and backfill this episode's resolution SHA as part of its own bootstrap (see Step 1) so the next episode still starts with a correct anchor.
     - If conflicts remain after that many genuine attempts, or a conflict is genuinely ambiguous (both sides plausibly correct — this needs a product/design call, not a mechanical merge), stop and clearly report which files/hunks need a human. Don't guess at a resolution you're not confident in just to keep the pipeline moving.
7. Extract the Jira key from the PR title (`PROJ-NNN:` prefix) or branch name, if present.
8. Check which stages exist in the service via `list_stages`, and inspect the repo/PR state described in each step below to determine the next incomplete step. Run that step, then immediately re-check whether the *following* step's prerequisites are now satisfied — keep advancing through steps in the same invocation until one genuinely can't proceed (a real blocker needing human input: the plan hasn't been discussed, the code hasn't been written, QA needs a real human/browser pass), then stop and report what was done and what's blocking the next step. CI still pending is a *soft* blocker, not a hard one — see Step 5 for autonomously waiting it out where your environment supports that.

---

## Step 1 (stage: `00-dispatch`) — bootstrap

Runs if the `00-dispatch` stage doesn't exist yet in the service.

POST the dispatch artifact:

```markdown
# Dispatch — {JIRA-KEY or PR title}

**Repository:** {repo}
**Workflow:** manual (pr-lifecycle, Claude Code local session)
**PR:** #{N} ({url})
**Branch:** {branch}
**Timestamp:** {ISO-8601 UTC now}
**Config:** {user + repo (`.claude/pr-lifecycle.yml`) / user only}
```

Also POST the initial `README` stage:

```markdown
# AI-SDLC Audit Trail — {JIRA-KEY or PR title}

This is the decision log for this PR's lifecycle, maintained by the
pr-lifecycle skill. Each numbered stage represents one step; 05-review-round-N
stages are written by /pr-prepare.

| Step | Skill | Status | Tokens | Est. cost |
|------|-------|--------|--------|-----------|
| [00 — Dispatch]({artifacts_base_url}/{repo}/{pr}/00-dispatch) | — | ✅ | — | — |
```

The README also carries a `Total: ~${Y} (est., PR total = core + quality gates + audit recording; audit overhead ~${A}, {P}%; skill development excluded) — [07 — Cost]({artifacts_base_url}/{repo}/{pr}/07-cost)` line below the table (tokens only when no price is available from `model_prices` or the daily rate card; `unknown` if nothing was reported), written the first time a step after bootstrap updates the README and refreshed by `refresh_cost` at every later step (marked `interim` until Finalization).

The table has two trailing per-row columns, `Tokens` and `Est. cost`, filled by `refresh_cost` as each row is written, from `cost-report.py --json` `stages` (one README row = its stage agents plus orchestrator turns in its window; a row that did model work always shows its real tokens and cost, built from `stages` overrides (never "see 07"); only a row that maps to no turns or agents gets a one-line pointer to `07-cost`; `—` when a step used no model, `unknown` when not reported, `n/a` cost when no price is available). Per-row values must match `07-cost`; they need not sum to the `Total:` line (turns outside any row window, such as audit recording, are only in `07-cost`). The first three columns stay as below (rows link per "README links" above) so `/pr-prepare`'s own `| 05 — Code Review {N} | {SKILL_NAME} | {verdict} |` rows (Step 7) fit directly — no reformatting needed when it appends its own rows (GFM renders the missing trailing cells blank; the next `refresh_cost` fills them for the `05` rows from `05-review-round-N` usage lines).

**Backfill a pre-bootstrap conflict-resolution boundary, if any:** the `00-dispatch` stage not existing yet doesn't mean no merge conflict has ever been resolved on this branch — Step 0 item 6 can resolve a conflict before this step ever runs, and it deliberately doesn't POST `00-last-conflict-resolution` itself (see item 6). Check for that now: `git log --oneline HEAD | grep -oE 'merge: resolve conflicts with .* \(attempt [0-9]+\) for PR #{N}'` — if any match, take the one closest to `HEAD` (the first line, since `git log` lists newest-first) and POST its commit SHA to the `00-last-conflict-resolution` stage. If no match, skip this stage — its absence is what tells item 6 there's no prior episode to anchor against. Without this backfill, the *next* conflict episode (the first one after bootstrap) would find no marker and wrongly inherit this pre-bootstrap episode's attempt count.

No git commits for these artifacts — all writes go to the service only.

---

## Step 2 (stage: `01-ticket`) — ticket snapshot

Runs if `00-dispatch` exists but `01-ticket` doesn't.

If no Jira key was found when extracting it in Step 0, POST:

```markdown
# Ticket: none

No Jira ticket linked to this PR (no `PROJ-NNN:` prefix found in the PR title or branch name).
```

Otherwise, fetch the ticket with bearer auth against `jira_base` from config, using the token named by `jira_token_env`:
```bash
curl -s -H "Authorization: Bearer ${!jira_token_env}" "{jira_base}/rest/api/2/issue/{KEY}"
```
and POST:

```markdown
# Ticket: {KEY}

**Repository:** {repo}

Ticket: {KEY}
Type: {issuetype}
Status: {status}
Priority: {priority}
Components: {components, comma-separated}
Labels: {labels, comma-separated}

Summary: {summary}

Description:
{description, raw}

Comments:
{each comment as "--- Comment by {author} ({timestamp}) ---\n{body}"}
```

Update README stage (fetch current content, append `| [01 — Ticket](…/01-ticket) | — | ✅ |`, POST back), then `refresh_cost`.

---

## Step 3 (stages: `02-clarification-needed` optional, `02-dev-plan`, optionally `02-plan-review-N`) — clarification gate + plan

Runs if `01-ticket` exists but `02-dev-plan` doesn't.

### Clarification gate

Before writing any plan, assess whether the ticket contains enough *external* information for a correct implementation. External information means facts that cannot be discovered by reading the codebase: table schemas and column mappings for data migrations, API contracts or request/response shapes for external service integrations, field-level details about a data source being replaced, or behavioral specs that are genuinely ambiguous. Do **not** flag:
- Anything the engineer can discover by reading the code (existing patterns, file structure, test conventions)
- Standard decisions the engineer makes using judgment (error handling, logging strategy, test approach)
- Minor implementation details with a reasonable default

If information is missing, POST `02-clarification-needed`:

```markdown
# Clarification Needed — {JIRA-KEY}

## Missing information
1. {specific question whose answer is required before a correct plan can be written}
2. {…}

## How to resume
Update the Jira ticket ({JIRA-KEY}) with the above, then re-run `/pr-lifecycle`.
```

Tell the user exactly what's needed and stop — do not proceed to plan writing.

**Resume after ticket update:** if `02-clarification-needed` already exists (a prior run flagged it), re-fetch the current ticket from Jira and re-assess. If the gate now passes, proceed to plan writing (leave `02-clarification-needed` in place as a record — it documents what was clarified). If still insufficient, overwrite the stage with remaining questions and stop again.

### Value gate

Before writing any plan, answer one mandatory question: **does this capability already exist in the codebase?** Search for existing implementations — grep for function names, check adjacent files, look at recent commits touching related areas. Document the answer in a `## Value gate` section at the top of `02-dev-plan`:

```markdown
## Value gate
{Does this capability exist? Where? What gap does this PR fill that isn't already covered?}
```

If the capability already exists and this PR would duplicate it, stop and tell the user — don't write a plan for something the codebase already does.

### Plan

Once the value gate passes, write the implementation plan. Two cases:

- **Plan already exists in conversation** (e.g. from an `EnterPlanMode` session or prior design discussion): document it as understood — the current session captures what was already decided. Do not reinvent or second-guess it here; that's what the agentic review rounds are for.
- **No plan has been discussed yet**: spawn a fresh **Opus** agent (`model: "opus"`) and pass it the full ticket content, the codebase context most relevant to the ticket (key files, recent related commits), and the value gate result. Instruct it to draft an implementation plan covering approach, files to change, key decisions, out-of-scope items, and test plan. The agent must have no access to this session's conversation history — it drafts from the ticket and code only. Incorporate its output as the plan content. The design review gate (below) is then where the engineer reads and refines the Opus-drafted plan before agentic critique begins.

POST `02-dev-plan`:

```markdown
# Implementation Plan: {JIRA-KEY or PR title}

**Model:** {drafting model}
**Reviewer role:** {two sentences per "Author attribution"}

## Summary
{One paragraph, ≤ 5 sentences, for a reviewer who hasn't read the ticket: the problem and its evidence, what this PR changes, and the main trade-off or caveat.}

## Value gate
## Approach
## Files to change
## Key decisions
## Out of scope
## Test plan
```

**If `plan_review_rounds` in config is `0` (default):** skip plan review and design review gate, update the README stage, run `refresh_cost`, and stop here.

**If `plan_review_rounds` > 0 and `02-design-review` doesn't exist yet:** POST a stub, run `refresh_cost` (so the reviewer sees cost to date), and stop:

```markdown
# Design Review — Pending

Plan draft written. Review the plan via the service browser UI, then re-run `/pr-lifecycle` —
you'll be asked for any design input before agentic review rounds begin.
```

Tell the user to review `02-dev-plan` and re-run when ready.

**On re-run when `02-design-review` stub exists:** present a one-paragraph summary of the plan's approach and key design decisions. Use `AskUserQuestion` to ask: "Any design changes before agentic review begins?" with options:
- `Looks good — start review rounds`: overwrite `02-design-review` with a confirmation record and immediately proceed to the agentic review rounds below.
- `I want to revise the plan first`: stop and tell the user to re-run after revising. On next invocation the stub still exists, so the design review gate fires again — they can keep iterating until they're satisfied, then select "Looks good."

```markdown
# Design Review

**Reviewed by:** {user from git config}
**Timestamp:** {ISO-8601 UTC}
**Changes requested:** {none / see plan revisions in git log since initial plan commit}
```

**If `plan_review_rounds` > 0 and `02-design-review` shows confirmation:** proceed to agentic review rounds below. Each round uses two different models to eliminate shared blind spots — the same model reviewing its own output is the worst case for confirmation bias.

1. Determine the current round number `{R}` by counting existing `02-plan-review-*` stages + 1. If it exceeds `plan_review_rounds`, all rounds are done — proceed to README update and stop.

2. **Spawn a fresh Sonnet agent** (`model: "sonnet"`) with the full content of `02-dev-plan` and instruct it to critique the plan across four angles. Sonnet critiques because Opus drafted — a different model avoids the same blind spots the author would have. The agent must be started fresh (not a fork) — no access to this session's conversation history avoids anchoring bias from the plan's authoring context. Collect the agent's structured findings (severity + area + one-line description each):
   - **Missing edge cases:** inputs or states the plan doesn't account for (e.g. empty collections, concurrent callers, failure mid-migration)
   - **Underspecified interfaces:** places where "write a function to do X" leaves the contract (args, errors, return values, ownership) ambiguous enough that two engineers would implement it differently
   - **Risky assumptions:** things the plan treats as settled that could reasonably be wrong or change (external service behavior, schema guarantee, policy assumption)
   - **Test coverage gaps:** behavior the plan introduces that has no corresponding test plan entry

3. **Adversarially verify each HIGH and MED finding** by spawning a fresh **Opus** agent (`model: "opus"`) per finding. Opus verifies because Sonnet critiqued — the alternating model pairing eliminates shared blind spots at each stage. Pass each agent: the specific finding, the relevant plan section, and the question "Is this a real gap or a false positive? What evidence in the plan supports or refutes it?" Only findings that survive verification go into the review stage as confirmed. LOW findings skip verification and pass through directly (not worth the cost).

4. POST `02-plan-review-{R}` with confirmed findings only:

   ```markdown
   # Plan Review Round {R}

   **Model:** {critic model}
   **Verifiers:** {verifier model} ×{count} | none — LOWs only
   **Reviewer role:** {two sentences: what this critic focuses on and ignores}

   ## Findings
   - [{SEVERITY}] {area or file}: {one-line finding}
   - …

   ## Verification
   - [{SEVERITY}] {area}: {verifier agent result — confirmed / false positive, one line}

   ## Verdict
   {Approved / Needs revision (MED+ findings)}
   ```

   The `## Verification` section lists every HIGH and MED finding with its Opus verifier's result. The orchestrator checking findings itself does not count as verification; if a verifier was not spawned, say so in the section and treat the round as unverified (it may not be used to reach `Approved`).

   Keep findings tight — one line each, no prose paragraphs. Severity is `HIGH`, `MED`, or `LOW`. `Approved` means no MED+ findings (there may still be LOW findings). `Needs revision` means one or more MED or HIGH findings. If there's nothing to flag, say "No findings — plan is implementation-ready."

5. **If verdict is `Approved` (no MED+ findings):** resolve every LOW finding before the gate: update `02-dev-plan` (POST it) and list each change in a `## Resolution` section on the review stage. A LOW may be skipped only with a one-line reason in `## Resolution` (e.g. out of scope, already covered); silently ignoring one is not allowed. Fixing LOWs does not trigger another round (they are low-risk), so go straight to the README update and the gate. Check if `02-plan-more-reviews-requested` stage exists. If it does, DELETE it (by POSTing an empty marker or overwriting with tombstone content — the service doesn't have a delete endpoint, so POST an empty-ish tombstone noting "deleted"). **If the marker was present:** do not stop — proceed to round R+1 (the human explicitly requested this extra round). **Otherwise (normal early stop):** stop the review cycle — do not run round R+1. Proceed to README update and the human approval gate.

6. **If verdict is `Needs revision` (MED+ findings present):** revise `02-dev-plan` (POST overwrite) to address every MED+ finding **and every LOW finding from the same round** (a LOW may be skipped only with a one-line reason in `## Resolution`), then update `02-plan-review-{R}` with a `## Resolution` section before finaling it:

   ```markdown
   ## Resolution
   - [{FINDING}] {one-line description of what changed in the plan}
   - …

   **Verdict after revision: Revised — round {R+1} required**
   ```

   A `## Resolution` section never turns the round's verdict into `Approved`. Only a later round that returns no MED+ findings can.

   Then go back to step 1 with R+1 — the next round critiques the *revised* plan, not the original. A round that resolves a MED+ finding always triggers another round, because the revision itself could introduce new issues. This continues until either a round produces no MED+ findings (early stop, item 4) or `plan_review_rounds` is exhausted (hard cap).

After all `plan_review_rounds` are exhausted (or a round is `Approved` with no MED+ findings — early stop): update the README stage (add a linked row for each `02-plan-review-*` stage) and run `refresh_cost`.

**Gate precondition (hard rule):** do not run the human approval gate unless the latest `02-plan-review-N` has verdict `Approved` (no MED+ findings, all verified) or `plan_review_rounds` is exhausted. If the latest round has MED+ findings, or its Resolution says another round is required, run the next round. The agent may not judge remaining findings "implementation-level" or "good enough" to skip rounds; only the human can, via the gate's `Approve` choice after the precondition holds.

**Human approval gate:** if `plan_review_rounds` > 0 and `02-plan-approved` does not yet exist, POST a stub, run `refresh_cost`, and stop:

```markdown
# Plan Approval — Pending

Plan review complete. Review `02-dev-plan` and all `02-plan-review-*` artifacts
via the service browser UI, then re-run `/pr-lifecycle` to approve or reject.
```

Tell the user exactly which stages to review. Do not proceed to Step 4.

**On re-run when stub exists:** this is the human review moment. Present a one-paragraph summary of the plan's approach, key decisions, and how many review rounds have completed. Use `AskUserQuestion` to ask: "Approve this plan for implementation?" with three options:

- **`Approve`** — overwrite `02-plan-approved` with the approval record and proceed to Step 4.
- **`Run more review rounds`** — POST `02-plan-more-reviews-requested`:
  ```markdown
  # More Review Rounds Requested
  **Timestamp:** {ISO-8601 UTC}
  ```
  Then immediately re-enter the round loop in the same invocation starting at R = existing count + 1. This runs exactly one additional critique round (bypassing the config cap, since the human explicitly requested it). After that round completes the marker is deleted (see item 5 above) and the approval gate fires again — the human can keep selecting this option to accumulate more rounds if desired.
- **`Revise plan first`** — stop and tell the user to re-run after revising the plan (which they'd discuss in conversation and then trigger a re-run). The skill will re-run the review round cycle against the revised plan on next invocation.

If approved, overwrite `02-plan-approved`:

```markdown
# Plan Approval

**Approved by:** {user from git config}
**Timestamp:** {ISO-8601 UTC}
**SHA:** {HEAD commit SHA at time of approval}
```

---

## Step 4 (stage: `03-implement`) — implementation

Runs if `02-dev-plan` exists, all configured plan-review rounds are complete, `02-plan-approved` exists and shows approval (not the pending stub), but `03-implement` doesn't.

**Stale approval check:** before proceeding, fetch `02-plan-approved` from the service and read the `**SHA:**` field, compare it to the current `HEAD`. If they differ, new commits landed after the plan was approved — use `AskUserQuestion` to ask "New commits exist since plan approval — proceed to implementation?" with options `Proceed (plan still valid)` / `Re-review plan first`. If the user chooses to re-review, stop here. This prevents silently implementing a plan that was approved on a different version of the branch. — this skill's own bookkeeping commits (README status updates, etc.) don't count, since a session that just finished Step 3 will have made exactly one such commit and nothing else yet.

Find the plan commit's SHA — `git log --oneline -- {relevant_path} | tail -1 | cut -d' ' -f1` — and diff from there, not from an assumed base. If the branch has since been rebased and that commit is no longer reachable from `HEAD`, fall back to `git merge-base origin/{default_branch} HEAD` instead. Check for real changes: `git diff --stat {PLAN_SHA_OR_MERGE_BASE} HEAD` — this tells you whether implementation commits already exist.

**If implementation commits already exist** (diff is non-empty): skip the coding agent below and proceed directly to writing `03-implement`.

**If no implementation commits exist yet:** spawn a fresh **Sonnet** coding agent (`model: "sonnet"`) with the following context. Sonnet implements because Opus drafted and verified the plan, and the `/pr-prepare` code review checks the result; writing code against a reviewed plan doesn't need Opus-tier reasoning, and Sonnet costs half as much per token:
- Full contents of `02-dev-plan` (fetched from service)
- The PR title, Jira key, and branch name
- The repo's CLAUDE.md (or equivalent project instructions) so the agent understands conventions, test commands, and constraints
- Instruction to: read the plan carefully, explore the relevant code before writing anything, implement every file listed in `## Files to change`, follow the project's existing patterns (check adjacent files), run `make check` and `make test` (or the repo's own equivalent) and fix any failures, then commit with a conventional message referencing the Jira key (e.g. `feat: PROJ-123 add service auth primitives`)

The agent must **not** short-circuit: it reads the actual code before writing, runs tests before committing, and only commits when tests pass. It commits its own work — do not re-commit it from this skill. If the agent reports it could not implement cleanly (tests failing, ambiguous plan section, missing information), stop and surface the agent's specific blocker to the user rather than proceeding.

Once the agent commits (or implementation commits already existed), check the diff again to confirm non-empty. POST `03-implement`:

```markdown
# Implementation — {JIRA-KEY or PR title}

## Changes
{one bullet per file changed, from `git diff --stat {PLAN_SHA_OR_MERGE_BASE} HEAD`, with a one-line description of what changed and why}

## Verification
{what was run locally to confirm correctness — make check/test output, manual testing notes}
```

Update README stage, run `refresh_cost`. Push (code changes only — no audit files in git).

---

## Step 5 (stage: `04-ci`) — CI result

Runs if `03-implement` exists but `04-ci` doesn't.

**Resume after a failed-and-exhausted outcome:** if `04-ci` already exists showing `**Outcome:** failed`, fetch it from the service and check the `**SHA:**` field. If a human has since pushed a real fix since that SHA (`git diff --stat {CI_SHA} HEAD`), re-run this step and overwrite `04-ci` — don't treat the old failed outcome as permanent.

```bash
gh pr checks {N} --json state,bucket 2>&1
```

This can transiently report "no checks reported" (not JSON) in the seconds right after a push, before GitHub has registered any check runs yet — treat that the same as "still pending" and retry after a short wait, not as a parse failure or a hard blocker.

If any check is still pending, this is not the same kind of blocker as "the plan hasn't been discussed" or "the code hasn't been written" — no human action is needed, it will resolve on its own given time. If your environment provides a background polling/watch primitive that can wait on an external condition without blocking the current turn and then resume automatically (e.g. Claude Code's `Monitor` tool, a scheduled callback, an agent framework's async wait primitive), use it to run `gh pr checks {N} --watch` — this blocks and polls to a terminal state on its own, so there's no need to hand-roll a poll loop around the one-shot `--json` form above — then continue this step and the rest of the lifecycle automatically in the same overall run once it exits, the user shouldn't have to remember to come back and re-invoke this. If no such primitive is available in your environment, fall back to stopping here and telling the user to re-invoke once CI completes.

Once all checks report a terminal state and at least one failed:

**Merge-gate checks first:** split failures into merge-gate checks (names listed in `merge_gate_checks`) and everything else. Merge-gate failures never block this step and never consume a fix attempt — they're resolved by humans at merge time (e.g. a security reviewer's `+1`). Record each one in `04-ci`'s `## Merge-gate checks (deferred)` section with a one-line reason (from the check's annotations/summary). If a code-scanning merge-gate check shows alerts introduced by this cycle's own changes, you may still fix them opportunistically when a clean code fix exists (e.g. `psycopg.sql.Identifier` for a dynamic-identifier SQL finding) — but that's optional polish, not a gate. If *only* merge-gate checks failed, the outcome is `passed` — continue to Step 5.5. The rules below apply to the remaining (non-merge-gate) failures.

- If the failure is clearly caused by this PR's own recent changes (not flaky infra, not a pre-existing failure unrelated to this branch), it's reasonable to fix it and push, then re-check CI on the new commit — this is a direct continuation of Step 4's implementation work, not separate from it.
- Cap this at `max_ci_fix_attempts` in config (default: `2`) **per failure episode** — an episode starts when `03-implement` is first written or `04-ci` is (re)written after a resumed failure (see "Resume after a failed-and-exhausted outcome" above), and ends when CI passes. Each attempt is: diagnose the actual failure (read the check's annotations/logs, don't guess), apply a fix, push, wait for the new commit's CI to complete. Commit each attempt's fix with a message that includes the attempt number, e.g. `fix: CI attempt {K} for PR #{N} — {short description}` — this skill is stateless across separate invocations (a session may end mid-cycle), so the attempt count must be derived from git history, not held in memory: find the current episode's anchor SHA — if `04-ci` already exists in the service, anchor to the fix commit hash recorded in it (the `**SHA:**` field); otherwise, anchor to `03-implement`'s corresponding implementation commit by looking for `fix: CI attempt` commits in `git log --oneline HEAD` and using the first one found, or falling back to `git merge-base origin/{default_branch} HEAD` if none exist yet — then count matching commits since that anchor (`git log --oneline {ANCHOR_SHA}..HEAD | grep -c 'fix: CI attempt'`) — that count is how many attempts already happened *this episode*, so the new attempt's `{K}` is that count plus one (first attempt is `CI attempt 1`, not `0`). Anchoring at the most recent `04-ci` POST means each new episode (a fresh failure after a prior one was resolved) starts its own count instead of inheriting exhausted attempts from an unrelated earlier failure.

**GitHub code-scanning failures specifically** (Semgrep OSS via GitHub Advanced Security, CodeQL, etc.) are a distinct case from a normal test/lint failure — they run through GitHub's Code Scanning API, separate from any repo-owned lint/security Action, and don't always honor inline suppression comments (`# nosemgrep`, `# noqa`) the way the repo's own tooling does. Before spending a fix attempt on a code rewrite, check whether this is a known false positive with existing precedent in the same codebase:

```bash
# Find the current PR's open alerts for the failed rule (PR-specific analysis lives
# under refs/pull/{N}/merge, not the branch ref)
gh api "repos/{owner}/{repo}/code-scanning/alerts?ref=refs/pull/{N}/merge&per_page=100" \
  --jq '.[] | select(.state=="open") | "\(.number) \(.rule.id) \(.most_recent_instance.location.path):\(.most_recent_instance.location.start_line)"'

# Check whether the same rule has an accepted false-positive dismissal elsewhere
gh api "repos/{owner}/{repo}/code-scanning/alerts?per_page=100" --paginate \
  --jq '.[] | select(.rule.id=="{rule_id}" and .state=="dismissed") | "\(.number) \(.dismissed_reason) \(.most_recent_instance.location.path):\(.most_recent_instance.location.start_line)"'
```

If a precedent exists (same rule, same class of finding — e.g. a dynamic-identifier SQL composition pattern already accepted as safe elsewhere), dismiss the new alert(s) the same way, citing the precedent alert number directly in the comment. Write the comment text to a file first and pass it with `-F field=@file` rather than interpolating it inline into a `-f field="..."` string — a backtick or `$()` in the generated text gets interpreted as bash command substitution inline, silently corrupting the comment:

```bash
TMPFILE=$(mktemp)
printf '%s' "{why it's safe here}, matching the same accepted precedent as alert #{precedent_number} ({path}:{line})." > "$TMPFILE"
gh api -X PATCH "repos/{owner}/{repo}/code-scanning/alerts/{number}" \
  -f state=dismissed \
  -f dismissed_reason="false positive" \
  -F dismissed_comment=@"$TMPFILE"
```

This counts as one `max_ci_fix_attempts` attempt, same as a code fix — it's not a way to bypass the cap, it's a legitimate alternate resolution when the finding is genuinely a false positive with a real precedent, not a rubber stamp for anything CI complains about. Never dismiss a finding with no precedent, or one you haven't verified is actually safe — that's suppressing a real issue, not fixing a scanner quirk. A dismissal doesn't touch any tracked file on its own, so it's invisible to the git-log-based attempt counter above unless you make it visible: commit an empty or trivial marker tagged the same way, e.g. `git commit --allow-empty -m "fix: CI attempt {K} for PR #{N} — dismissed alert #{number} as false positive"`, so dismissal-only cycles are counted identically to code fixes.

- If a check is still failing after `max_ci_fix_attempts` genuine attempts (code fixes and/or precedent-backed dismissals), **stop trying** and POST `04-ci` with `**Outcome:** failed`, a `## Failures` section naming what's still failing and what was already tried, and move on — do not keep attempting fixes indefinitely. A stubborn or environment-specific CI failure blocking the entire audit trail forever is worse than an honestly-documented failure a human can look at directly.

Once outcome is determined (passed, or failed-and-exhausted), POST `04-ci`:

```markdown
# CI Result

**Outcome:** {passed / failed}
**PR:** #{N}
**SHA:** {head commit SHA}
**Timestamp:** {ISO-8601 UTC now}
```

If failed, add the `## Failures` section described above. If any merge-gate checks failed, add `## Merge-gate checks (deferred)` — one bullet per check: name, what it needs, and that it's deferred to merge. Update README stage, run `refresh_cost`. Push (code only — no audit files in git).

If outcome is `failed`, do not proceed to Step 5.5 — tell the user CI needs human attention before code review can start.

---

## Step 5.5 (stage: `04.5-simplify`) — comment and complexity cleanup

Runs if `04-ci` exists, CI passed, and `04.5-simplify` doesn't exist yet.

Invoke `/simplify` on the PR diff (`git diff origin/{default_branch}...HEAD`), which runs four parallel cleanup agents (reuse, simplification, efficiency, altitude) and applies the fixes it finds.

After `/simplify` completes, POST `04.5-simplify`:

```markdown
# Simplify Pass

**PR:** #{N}
**Fix commit:** {SHA of the fix commit, or "n/a — no fixes needed"}
**Timestamp:** {ISO-8601 UTC}

## Fixed
- `{file}:{line}` — {one-line description}

## Skipped
- `{file}:{line}` — {reason skipped}
```

Keep both sections to short bullets. If nothing was found, say "No findings — code is already clean." Update README stage (add `| [04.5 — Simplify](…/04.5-simplify) | simplify | ✅ |`), run `refresh_cost`. Push (code only).

---

## Step 6 (stages: `06-qa-plan`, `06-qa-round-N`) — deployed QA

**Which runner:** if `qa_runner: pr-qa` is set and the `pr-qa` skill is installed, this step delegates to it (preferred). Otherwise, if `qa_deploy_cmd` is set, use the legacy deploy-and-smoke path below. If neither is set (the normal case for a repo with no `.claude/pr-lifecycle.yml`), Step 6 is skipped: add `| 06 — QA | — | N/A (no QA runner configured for this repo) |` to README and proceed to Step 7.

**Does this PR need QA:** if `qa_paths` is set and none of the PR's changed files (`gh pr diff --name-only`) match any glob, write no QA stages, add `| 06 — QA | — | N/A (no qa_paths changes) |` to README and proceed to Step 7. An empty or missing `qa_paths` means every PR gets QA.

**Runs if** `04-ci` exists, CI passed, `04.5-simplify` exists, and the latest *gating* `06-qa-round-N` is missing, failed/inconclusive, or **stale**. Rounds marked `**Exploratory:** true` (run out of lifecycle order, e.g. before simplify) never count as the gate, whatever their result. They still take a round number, and their findings are input to the fixes. Stale means its recorded SHA (the `@ <sha>` in its `**Deploy:**` line, possibly abbreviated — prefix-match) isn't the current PR head *and* some commit since then changes a file outside `qa_exempt_paths` (default: `**/*.md`, `docs/**` — not `qa/**`: a changed check suite has to actually run). If every commit since only touches exempt paths, the round still stands. Record that in README (`… — later commits QA-exempt: {short SHAs}`) and proceed.

### With pr-qa (preferred)

Invoke the `pr-qa` skill for this PR and let it run to completion. It owns `06-qa-plan`, `06-qa-round-N`, its own README row, deploy confirmation, the Bender reservation, and the regression suite. Do not duplicate any of that here. Pass `service=` through only if `qa_services` is set in the merged config; otherwise pr-qa resolves targets from the repo's own `.claude/pr-qa.yml`.

pr-qa asks the user before deploying, so this is a legitimate stop point. It is not a failure: report that QA is waiting on deploy confirmation.

After it returns, read the latest `06-qa-round-N`:
- `**Approved:** true` → proceed to Step 7. List its "Not run" human/cluster checks in the final summary so a person can do them before merge.
- `false` → the findings need code fixes. Apply them, commit, push, wait for CI (Step 5 logic), then invoke pr-qa again, which writes round N+1. Same convergence cap as `require_clean_gate` in `pr-prepare`. Do not proceed to Step 7 until a round is approved.
- `inconclusive` (someone redeployed mid-run, or no target service was free) → stop and report. Don't retry in a loop.

### Legacy: qa_deploy_cmd

Run `qa_deploy_cmd` from config verbatim. Wait for it to complete. If it fails, record the failure and stop — do not proceed to Step 7.

If `qa_smoke_tests` is configured, run each command in sequence. If any exits non-zero, that's a QA failure.

POST `06-qa-round-N` (N = highest existing + 1):

```markdown
# QA Round {N}

**Approved:** {true / false}
**Deploy:** `{qa_deploy_cmd value}` @ {PR head SHA}
**Fix commit:** {hash, or "n/a — no fixes needed"}

### Findings
- [{SEVERITY}] {what failed and what the output showed}

### Summary
{2-3 sentences}
```

Same fix → rerun convergence as above. Update README stage (`| [06 — QA Round {N}](…/06-qa-round-{N}) | deploy_cmd | ✅/❌ |`), run `refresh_cost`. Push (code only).

---

## Sync with `{default_branch}` (procedure used by Steps 6.9 and 7.4 and by Finalization)

A branch can be green on its own and still break once merged with `{default_branch}` (BAYMAX-239: #318 passed CI on a branch that predated #319, then master went red when both landed). This procedure makes sure the commit that gets reviewed and marked ready is the merged result, not a stale branch.

1. `git fetch origin {default_branch}`. If `git merge-base --is-ancestor origin/{default_branch} HEAD` succeeds, the branch is already up to date: nothing to do, record "already up to date" and return.
2. `git merge origin/{default_branch} -m "merge: sync with {default_branch} before {GATE} for PR #{N}"` where `{GATE}` is the caller's label (`code review`, `final QA`, `ready`). Do not reuse the `merge: resolve conflicts with ...` wording from Step 0 item 6: that text is parsed to count conflict-resolution attempts, and a routine sync must not consume that cap.
3. Conflicts: resolve them exactly as Step 0 item 6 describes (understand both sides, never blanket ours/theirs, stop and report files that need a human if ambiguous, capped by `max_merge_conflict_attempts`).
4. Run the project's local test command (`make test`, or the repo's convention) on the merged tree before pushing. If tests fail, do not push: `git merge --abort`, or `git reset --hard {PRE_MERGE_SHA}` if it already auto-committed. Then decide where the failure lives: if the PR's own code or tests are wrong against the new `{default_branch}`, fix it, commit, and re-run; if `{default_branch}` itself is red (verify by running the same tests on a clean checkout of `origin/{default_branch}`), stop and report that to the user instead of fixing someone else's breakage inside this PR.
5. Push, then wait for CI on the merge commit using Step 5 logic (merge-gate checks stay deferred). A CI failure caused by the merge counts against `max_ci_fix_attempts` like any other.
6. If the merge brought in files outside `qa_exempt_paths`, any gating QA round is now stale by Step 6's rule. That is expected: Step 7.5's final QA re-verifies the merged head, so do not re-run Step 6 here.

---

## Step 6.9 — sync before code review

Runs after Step 6 is done (approved, skipped, or N/A) and before Step 7 starts. Run the "Sync with `{default_branch}`" procedure with `{GATE}` = `code review`. Step 7 delegates to `/pr-prepare`, whose last round is the Opus deep pass, so syncing here means every round, including the Opus one, reviews the merged result. If `{default_branch}` moves while the cycle runs, `/pr-prepare`'s `sync_before: true` on the deep round (set in `rounds.yml`) re-syncs right before the Opus pass, and Step 7.4 catches any later move.

---

## Step 7 (delegates entirely to `/pr-prepare`) — AI code review

Runs if `04-ci` exists, CI passed, `04.5-simplify` exists, Step 6 is either skipped/N/A or shows an approved, non-stale QA round, Step 6.9 has run, and either the `README` stage in the service doesn't yet show `**Cycle result:**` (pr-prepare's own completion marker), or it shows `Residual findings` and new commits exist since the last round's fix commit (see "Resume after Residual findings" below).

Simply invoke the `pr-prepare` skill and let it run to completion (it has its own resume/round logic — do not duplicate any of it here). It writes its own `05-review-round-*` stages and appends its own rows directly to the shared `README` stage's status table. Its row format (`| 05 — Code Review {N} | {SKILL_NAME} | {verdict} |`, placed after the 04.x rows and before 06) is structurally compatible with this skill's own 3-column bootstrap table (Step 1) — no reformatting or interception needed. `/pr-prepare`'s first delegation always finds `00-dispatch` and `README` stages already created (by this skill's Step 1) with zero `05-review-round-*` stages yet — treat that identically to `/pr-prepare`'s own "no stages exist" case (start fresh at round 1), since none of its other resume cases describe pre-existing-but-review-empty stages.

If `slack_notifications` is enabled in this skill's config, do not open a second Slack thread — `/pr-prepare` already manages its own thread for step 05 specifically. This skill's own dispatch/ticket/plan/implement/CI notifications (if any) should go as separate top-level messages, not injected into pr-prepare's thread.

Once `/pr-prepare` completes, fetch the `README` stage and check its `**Cycle result:**` line. If it reads `Residual findings — see round {N}` (its `max_rounds` cap was hit without a clean gate pass), stop here — do not proceed to Finalization. Tell the user the review cycle needs human attention.

**Resume after Residual findings:** if `Residual findings` is present and new commits exist since the last round's fix commit, invoke `/pr-prepare extra` to give it another pass rather than stopping again with the same stale message.

---

## Step 7.4 — sync after code review

Runs after Step 7 completes clean, before Step 7.5, whether or not QA applies to this PR. Run the "Sync with `{default_branch}`" procedure with `{GATE}` = `final QA` (or `ready` if Step 6 was skipped/N/A). Doing it before final QA means the commit QA verifies is the same one that gets marked ready. If the merge pulls in changes that look non-trivial relative to the PR's own files (the same files touched, or tests failing in a way that needed a code fix), stop and ask the user whether to run another `/pr-prepare extra` pass rather than undrafting code the reviewers never saw.

---

## Step 7.5 (stage: `06-qa-round-N`, final) — final QA after code review

Runs after Step 7.4, if Step 6 ran for this PR (not skipped/N/A). Review fixes land *after* the QA gate, so the commit that gets marked ready must be re-verified.

- If the latest gating QA round isn't **stale** (same staleness rule as Step 6: no commit since its SHA touches a non-`qa_exempt_paths` file), there's nothing to do. Add `| 06 — Final QA | — | ✅ not needed (no code changes since round {N}) |` to README and proceed.
- Otherwise invoke the `pr-qa` skill with `final`. It redeploys the current head (asking the user first, as always), re-runs the committed regression suite plus the automated checks from the latest `06-qa-plan` (no new plan), and writes the next `06-qa-round-N` with `**Kind:** final`.
  - Human/cluster checks from the gating round carry over as "not run — carried from round {M}". Exception: re-list one as needing a human if any commit since changed a file its check covers.
- `**Approved:** true` → Finalization. `false` → the review fixes broke something: fix, push, wait for CI (Step 5 logic), then invoke `pr-qa final` again (same convergence cap). **Do not re-run Step 7** unless the fix is non-trivial. If it is, stop and ask the user whether to run another `/pr-prepare extra` pass.
- `inconclusive` → stop and report.

---

## Finalization

Once Step 7 completes with a clean result and Step 7.5 shows final QA approved or not needed, fetch the `README` stage, rewrite its status table to show every step complete, in order (00 through 06 including the final QA row, with 05's row(s) pulled from what `/pr-prepare` already wrote — do not overwrite its rows' status text, just don't leave a gap in the numbering), link every row to its stage(s) per "README links" (this is where `/pr-prepare`'s unlinked `05` rows get linked to `05-review-round-N`), drop the `interim` label from the `Total:` line, and POST it back. Run `refresh_cost` first (see "Usage and cost") so the total is real and final. End the README with the footer as separate paragraphs (blank line between): a `**Result:**` paragraph (e.g. `✅ Ready for external review`; 🔧 in a row means findings were fixed, not a failure) then a `**Cost:**` paragraph (the `Total:` line, with audit overhead as Audit recording only). No git commit needed — the README lives only in the service.

If this step is re-invoked after the lifecycle is already fully complete, `post_artifact` overwrites idempotently — that's expected and harmless; there's nothing left to do.

If `04-ci` lists any `## Merge-gate checks (deferred)`, repeat them in the final report to the user — they still need human action before merge.

**Sync the PR description:** run `/pr-description-sync {N}` after the README and `07-cost` are posted and before undrafting, so the body is re-derived from the final diff (not the plan-time draft) and ends with the Agentic Audit Trail link. If it fails, report that in the final message and continue; a stale description must not block readiness, but say so.

**Last sync before ready:** immediately before `gh pr ready`, run the "Sync with `{default_branch}`" procedure with `{GATE}` = `ready`. Normally it is a no-op (Step 7.4 just ran). If `{default_branch}` moved during final QA, finalization or the description sync, it merges, tests and waits for CI again. Only mark ready once the merged head's CI is green. If that merge touched non-exempt files after final QA, say so in the final report (the merged head was tested and CI-verified but not redeployed).

**Mark the PR ready for review:** `gh pr ready {N}`. This is the only point in the whole lifecycle that undrafts the PR — every automated step (implementation, CI, simplify, AI code review) runs while it's still a draft, so nothing reaches a human reviewer until the pre-review pipeline has passed clean. Human code review, QA, and merge happen on GitHub after this point. If the PR was never a draft to begin with (e.g. it predates this convention, or `pr-lifecycle` was first run mid-cycle on an already-open PR), `gh pr ready` on an already-ready PR is a harmless no-op — don't special-case it.

---

## Notes

- **Advance through every satisfiable step in one invocation.** Only stop at a genuine blocker needing human input (work not yet done, QA needing a real human/browser pass) — CI still pending is a soft blocker your environment may be able to wait out autonomously (see Step 5), not a reason by itself to hand control back to the user. Each step still uses a discrete service POST for crash-safety and a self-documenting trail — but that's a reason to POST separately per step, not a reason to stop and wait for re-invocation between them.
- **Never invent a plan, implementation, or QA pass that didn't actually happen.** Every step's job is to accurately record work that either already happened (in conversation) or is directly checkable (git log, gh pr checks) — not to backfill an artifact that looks complete without the underlying work.
- **`/pr-prepare` owns step 05 completely.** Do not POST `05-review-round-*` stages from this skill, do not duplicate its Slack thread, and do not re-implement its round/gate logic here.
- **Resuming after an interrupted step:** if a stage exists but is incomplete (e.g. a stub without full content), resume filling it in rather than starting over. The same stub-then-overwrite pattern as `/pr-prepare` applies here.
- **Browser UI:** artifacts are browsable at `{artifacts_base_url}/{repo}/{pr}` (the older `/ui/{repo}/{pr}` form still works but now 302-redirects to this) — share this link with reviewers instead of pointing them to git-committed files.
- **No git audit files.** All audit content lives in the service only. Git commits in this skill are exclusively for real code changes (implementation, CI fixes, merge conflict resolutions).
