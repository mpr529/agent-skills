---
name: pr-lifecycle
description: Maintains a full numbered audit trail (via ai-sdlc-artifacts service) across a PR's entire lifecycle — dispatch, ticket, plan, implementation, simplify cleanup, CI, deployed QA gate, AI code review, and a final QA pass on the reviewed commit — delegating QA to pr-qa and code review to pr-prepare.
allowed-tools: Bash(git:*), Bash(gh:*), Bash(make:*), Bash(cat:~/.*), Bash(curl:*), Bash(source:~/.*), Bash(mktemp:*), Bash(printf:*), Bash(read:*), Bash(cp:*), Bash(jq:*), Bash(python3:*), Bash(ls:*), Bash(find:*), Bash(grep:*), Bash(date:*), Bash(cut:*), Bash(head:*), Bash(awk:*)
metadata:
  owner: jeffrudnick-wk
  version: 2.22.3
---

# Skill: pr-lifecycle

**Portability.** Works in Claude Code, Cursor and other Agent-Skills tools.
- Tool-specific bits are optional: `allowed-tools` in the frontmatter is a Claude Code permission hint (other tools may ignore it), sub-agent facilities, per-artifact token-usage figures (cost tracking itself always runs; it reads Claude Code transcripts when present, else Cursor usage when configured, else records `unknown` with a specific reason), and the interactive question/background-wait features. Each has a plain fallback below.
- Sub-agent steps are written as **roles** (planner, plan reviewer, adversarial verifier, implementer). Map roles to models with the optional `agent_models:` key in `pr-lifecycle.yml` (empty = your tool's default model). If your tool has no sub-agent facility, run the step yourself sequentially in a fresh pass, re-reading only the named artifact, and keep the independence rule (a reviewer must never see the author's or implementer's reasoning).
- Config lives under the skill's own install dir (`$SKILL_DIR`, resolved in Configuration), not a fixed `~/.claude` path. The audit-trail store (ai-sdlc-artifacts) is the same in every tool.

Maintains the full audit trail described in the "AI Audit Trail for PRs" proposal — dispatch, ticket snapshot, plan (+ optional plan-review), implementation log, simplify pass, CI result, deployed QA, code review, and final QA — for engineers working in a local session rather than through the ai-sdlc-dev/Mastra pipeline ("Mode 2" in the proposal). This skill is "Mode 1, extended": `/pr-prepare` alone only ever covered step 05 (code review); this covers the rest, calling `/pr-qa` for deployed QA and `/pr-prepare` for code review.

**Order:** implement → simplify (Step 5; it pushes a fix commit, so CI runs on the final code) → CI (Step 6) → **QA gate** (Step 7: don't spend review rounds on code that doesn't work) → **sync with `{default_branch}`** (Step 7.9: merge + test before the review cycle, whose last round is the deep pass) → **code review** (Step 8) → **sync with `{default_branch}`** again (Step 8.4) → **final QA** (Step 8.5: review fixes land after the gate, so the commit marked ready is re-verified; a no-op if review changed nothing) → Finalization (README, then `/pr-description-sync`, then undraft, unless `auto_ready: false` leaves the PR as a draft for a human to undraft).

Audit artifacts are stored in the **ai-sdlc-artifacts service** (S3/DynamoDB), not committed to git. No `ai-sdlc/` directory in the repo.

## Invocation

`/pr-lifecycle` in Claude Code; in other tools invoke the `pr-lifecycle` skill through that tool's skill mechanism (`@pr-lifecycle` or the skill picker in Cursor, etc.). The same goes for every other skill named below (`pr-plan`, `pr-prepare`, `pr-qa`, `pr-description-sync`): they are shown as `/name` for brevity, and each is invoked via your tool's skill mechanism.

Stateful and idempotent — call it as many times as you want, at any point in a PR's life. Each call inspects what already exists in the service and the current git/PR state, then runs every step whose prerequisites are already satisfied, one after another, in the same invocation — the same way `/pr-prepare` runs its entire configured round cycle in one call rather than stopping after each round. It only stops when it hits a step whose prerequisite work genuinely hasn't happened yet (the plan hasn't been discussed, the implementation hasn't been committed) — it does not skip ahead or fabricate a step to keep going. Pending CI or an unresolved `mergeable` is never such a stop: wait it out per "Waiting" below.

Operates on the current branch's PR. Run from the repo working directory.

---

## Audit stages

Stages stored in the service for each PR (using `post_artifact`/`get_artifact` helpers defined in Setup):

```
README                          ← cross-step status table (see Finalization)
00-dispatch                     ← repo, workflow, PR, branch, timestamp
01-ticket                       ← Jira ticket snapshot (or "no linked ticket")
02-product-plan                 ← reserved for a future product-plan step; nothing writes it today
03-clarification-needed         ← written if ticket lacks required external info (optional)
03-dev-plan                     ← implementation plan
03-design-review                ← human design sign-off before agentic rounds begin (when plan_review_rounds > 0)
03-plan-review-N                ← plan review round N findings (optional, see Step 3 config)
03-plan-more-reviews-requested  ← marker: human asked for extra plan-review rounds; its content says `requested` or `deleted` (Step 3)
03-plan-approved                ← plan sign-off before implementation: human (plan_review_rounds > 0) or auto-approval record (0)
04-implement                    ← implementation log
05-simplify                     ← comment/complexity cleanup pass; runs before CI so CI is recorded against the final SHA
06-ci                           ← CI result
07-qa-plan                      ← deployed-QA check plan (written by /pr-qa)
07-qa-round-N                   ← deployed-QA result written by /pr-qa: gating round (Step 7), `**Exploratory:** true` rounds (never the gate), `**Kind:** final` round after review (Step 8.5)
08-review-round-N               ← written by /pr-prepare (AI code review)
09-cost                         ← cost by group (core / quality gates / audit recording; skill development excluded) from cost-report.py; always written, with `unknown` and a reason when cost can't be computed (see Usage and cost)
10-*                            ← reserved for human review; nothing writes it today
```

Numbers follow run order: `00`–`10` match the 11 steps of the lifecycle. `02` and `10` are reserved placeholders, not steps, and nothing writes them.

**Legacy stage names.** Trails started before this numbering use older names. Treat them as the same stages when reading, resuming, checking existence (Step 0 item 5, Steps 3–8.5, Finalization) and linking README rows; write new stages under the new names; never rename or rewrite stored stages. If both names exist for one stage, the new name wins.

| Legacy | Current |
|--------|---------|
| `02-dev-plan`, `02-plan-review-N`, `02-plan-approved`, `02-design-review`, `02-clarification-needed`, `02-plan-more-reviews-requested` | `03-…` (same suffix) |
| `03-implement` | `04-implement` |
| `04.5-simplify` | `05-simplify` |
| `04-ci` | `06-ci` |
| `06-qa-plan`, `06-qa-round-N` | `07-qa-plan`, `07-qa-round-N` |
| `05-review-round-NN` | `08-review-round-NN` |
| `07-cost` | `09-cost` |

README rows on legacy trails keep their old labels; don't relabel them.

**Verbosity rule:** every artifact must be scannable in under a minute. Apply this as a hard constraint, not a suggestion:
- Plans (`03-dev-plan`): the `pr-plan` format — short bullets, no prose paragraphs except the one `## Summary` paragraph (≤ 5 sentences). Each bullet ≤ 15 words, except the `## Review these first` items: up to 6, each `- [ ] **Dn. …** … *Default: …*` and at most 60 words. Fewer than 3 is fine; never pad.
- Plan review findings (`03-plan-review-N`): one line per finding — `[SEVERITY] area: what's wrong`. No explaining what was checked, no quoting the plan back.
- Implementation logs (`04-implement`): one bullet per file — name, then a 5-10 word fragment describing what changed. No narrating the design; the plan document holds that.
- CI logs (`06-ci`): outcome, SHA, timestamp, and failures only. No step-by-step recounting of what passed.
- Simplify logs (`05-simplify`): one bullet per finding, file:line format.
- QA round notes (`07-qa-round-N`): findings as short bullets, 2-3 sentence summary. No retelling what features were tested unless it's a novel finding.

Before uploading any artifact, re-read it and cut any line that (a) narrates what the code does, (b) restates the ticket or plan, or (c) wouldn't confuse a future reader if removed.

## Author attribution

Every artifact this skill writes from model work (`03-dev-plan`, `03-plan-review-N`, and the verifiers inside it) carries three lines. `03-plan-review-N` opens with all three right under the title. `03-dev-plan` (written by `pr-plan`) has `**Model:**` on line 3, right under the title, and `**Reviewer role:**` and `**Usage:**` as its last two lines after a `---` line; plan readers expect the Model line at the top, so nothing goes above it.

```markdown
**Model:** {exact model id or name that did the work, e.g. claude-opus-5-5}
**Reviewer role:** {two sentences max: what this author/reviewer focuses on and what it deliberately ignores}
**Usage:** {tokens} tokens, {N} tool calls, {duration} | unknown
```

- `03-dev-plan`: Model = the model that drafted it (the session model if documented from conversation, else the planner sub-agent's model). Role example: "Architect drafting from the ticket and code only. Focuses on approach, interfaces, and test plan; does not judge its own plan's risks."
- `03-plan-review-N`: Model = the critic's model; add a `**Verifiers:** {model} ×{count}` line (or `none — LOWs only`). Role example: "Fresh adversarial critic with no session history. Looks for missing edge cases, underspecified interfaces, risky assumptions, and test gaps; does not redesign the plan."
- Report the model actually used (the `agent_models` entry or tool default the sub-agent ran on, or the session model), never a guess; if unknown, write `unknown`.
- `**Usage:**` is **optional**. If your tool reports sub-agent usage (in Claude Code: the completion usage `subagent_tokens`, `tool_uses`, `duration_ms`; format duration as `1m 42s`), use it, summing the agents for a verifier set. Never estimate. If no figure is available (no usage reporting, or the orchestrator session did the work itself, e.g. documenting a plan from conversation), write `**Usage:** unknown`. Never fail or block a step for lack of usage data. When the orchestrator session did the work itself and the Claude Code session transcript is available, take usage from it instead — see "Usage and cost".
- Include the model in the README plan/review row link text where there's room, e.g. `[review 2 (<critic model>)](…)`.

## Usage and cost

**Cost tracking is built in and never skipped silently.** `09-cost` is written on every run and refreshed at every step, and a refresh is **idempotent**: it recomputes everything from the full usage source and POSTs `09-cost` as an overwrite, so running `refresh-cost.py --refresh` twice in a row (for example `/pr-prepare` or `/pr-qa` refreshing at the end of their own run, then this skill refreshing right after the step) gives the same result and never double counts. It is also **cumulative, never regressive**: `09-cost` ends with a per-session ledger (`<!-- cost-ledger: … -->`); each `--session` (repeatable, one per Claude Code session that worked on the PR) is repriced and replaces only its own entry, never with a lower figure; sessions not given (e.g. a deleted transcript) keep their recorded cost; a `09-cost` written before the ledger contributes its README `Total:` as a floor; the stage's `PR total (all sessions)` row and the README `Total:` carry the cumulative figure while README row Tokens / Est. cost cells never shrink; and a refresh that can price nothing keeps the recorded figure instead of writing `unknown`. `--allow-decrease` discards the recorded figure and starts over; `--drop-session <id>` (repeatable) removes just one wrongly recorded session (its ledger key, or its file stem when unambiguous) and lowers the total by it, and the same run must still price a `--session`. The usage source is pluggable (`cost-report.py --usage-source`):

| Source | Used when | Cost basis |
|--------|-----------|------------|
| `claude-transcript` | a Claude Code session transcript exists (`~/.claude/projects/...`) with its sub-agent logs | Bedrock list-price estimate (rate card or `model_prices`) |
| `cursor` | no Claude transcript, and Cursor is configured (`cursor_api_key_source` plus a cloud agent id and/or a user email) | Cloud Agent usage: tokens only. Local sessions: Cursor's own `chargedCents`, labeled `Cursor-reported` |

Dollar figures from different bases are never mixed into one number: the `cursor` report has one row per source, each labeled with its basis, and the README `Total:` line lists them separately. Local Cursor sessions are attributed by time window and user only (Cursor's admin events are aggregated hourly and may lag), so they are always labeled `window-attributed, approximate`. When no source works, write `09-cost` anyway via `cost-report.py --unknown-reason "<reason>"`: `Tokens` / `Cost` read `unknown` with an explicit `**Reason:**` line, the README `Tokens` / `Est. cost` cells read `unknown`, the README `Total:` line reads `unknown ({reason})`, and per-artifact `**Usage:**` stays `unknown`. Reasons are specific: `no Claude Code transcript and Cursor not configured`, `Cursor API key not configured`, `Cursor API error: HTTP 401 from /v1/agents/.../usage`, `no rates`, or `script error: <short error>`. Never fail or block a step for lack of cost data, and never leave it unrecorded. Everything else in pr-lifecycle works the same.

Record resource use so the audit shows what the lifecycle cost. Never invent figures. `09-cost` is generated by `$SKILL_DIR/cost-report.py` (stdlib only; its rules are documented at the top of the file); do not hand-assemble it. Cursor usage is fetched by `$SKILL_DIR/fetch-cursor-usage.py` (stdlib only), which writes the normalized JSON `cost-report.py --usage-source cursor` reads.

**Groups.** Everything done in the session for the PR counts in the PR total, in one of three groups (mixed responses are split, see below). That includes QA test PRs, consuming-repo checks, description syncs, QA notes and memory notes.

| Group | Covers |
|-------|--------|
| Core work | dispatch analysis, Jira ticket, plan drafting, implementation, CI, PR description |
| Quality gates | plan review + verifiers, `/simplify`, code-review agents, inline (skeptic) reviews, fixes for review or QA findings, `/pr-qa` |
| Audit recording | `ai-sdlc-artifacts` uploads, README rewrites, usage/cost tracking (transcript reads, `fetch-prices.py`, `cost-report.py`, `09-cost`) |

**Skill development is excluded.** Editing or syncing the skills themselves (`~/.claude/skills`, `~/.claude/commands`, agent-skills PRs, `cost-report.py`) and the agents that do it are not work for this PR. They get no group or table in `09-cost`, only a one-line footnote with their approximate total.

**Audit overhead means Audit recording only.** Never label quality gates as overhead; they would run without the audit trail. Report it as a dollar figure and as a % of the PR total (core + quality + audit).

- **Sources.** Orchestrator: the session transcript `~/.claude/projects/<project>/<session>.jsonl` (`<project>` is the cwd with `/` and `.` replaced by `-`; newest `.jsonl` is the current session). Subagents: `<session>/subagents/agent-<id>.jsonl` with sibling `agent-<id>.meta.json` (`description`, `model`). Each API response counts once (dedupe by `message.id` / `requestId`; a response is logged once per content block). Agent completion stats give one combined token total that cannot be priced; use them only for an artifact `**Usage:**` line when transcripts are unavailable (split `unknown`, never guessed).
- **Orchestrator split (estimate).** Each assistant response is classified from its own tool calls (artifact POSTs, transcript reads and pricing scripts -> audit; review/QA skills and review agents -> quality; edits under `~/.claude/skills` / `~/.claude/commands` and agent-skills syncs -> skill development, excluded); calls with no rule take the group of the latest user prompt. Mixed responses are split in proportion to each group's tool-input size (`--mixed dominant` gives the whole response to the largest group, ties to non-audit). The section is labeled "estimate".
- **Subagents** are assigned by `description`. Subagent transcripts log `output_tokens` at stream start, so output is estimated from visible content size at the session's observed tokens/char (`--subagent-output recorded` disables this).
- **Overrides.** Session-specific misreads go in a JSON file (`prompt_overrides`, `turn_overrides`, `agent_overrides`, `stages`; schema in the script header). `stages` maps README rows to time windows and agent-description regexes, which fills the per-row `Tokens` / `Est. cost` cells. This file is mandatory whenever the source is a Claude Code transcript: write it before the refresh, deriving each window from the `timestamp` fields of the transcript turns (`$SESSION` jsonl) that POSTed the adjacent artifacts, never from the artifact service and never by concluding that "no windows exist". Pass that file as `--overrides` (or export `COST_OVERRIDES`) on every refresh; without a `stages` entry for a row, that row has no figures. Exception: `08 — Code Review {N}` rows (and legacy `05 —`) are windowed automatically from the transcript when the file has no entry for them: each round runs from the end of the previous round (round 1: the first tool call that mentions the PR, or the turn after the last earlier-stage artifact call such as plan, implement or QA, whichever is later) to the last tool call naming its `08-review-round-NN` stage before the next round starts, and subagents count toward the round they started in. Example, one entry per model-work row written so far (`00`, `01`, `06` get none; find each window's timestamps from the transcript turns that POSTed the neighboring stage artifacts): `{"stages": [{"row": "03 — Plan", "from": "2026-10-01T14:03:00", "to": "2026-10-01T14:20:00", "agents": ["^Plan review"]}, {"row": "04 — Implement", "from": "2026-10-01T14:20:01", "to": "2026-10-01T14:35:00", "agents": []}]}`.
- **Rows from `/pr-prepare` and `/pr-qa`** already carry `Tokens` / `Est. cost` cells. Finalization keeps them unless they conflict with `09-cost`, in which case `09-cost` wins. **README `Tokens` / `Est. cost` cells for a row that did model work always hold windowed figures (e.g. `412k` / `$0.38`) or `unknown`; never a pointer such as "see 09-cost" or "see 07", and never blank.** Build the `stages` overrides yourself for every row written so far (window = previous row's last artifact POST to this row's POST; `agents` = regexes over the subagent descriptions for that step) before refreshing, and reuse the file across refreshes. A model-work row that cannot be windowed, meaning no transcript turns fall in its window and no sub-agent matches it, shows `unknown`, not a pointer.

### `09-cost`

**Track as you go.** Cost is recorded continuously, not only at the end: every step that updates the README ends with the **Last action** refresh (the single command defined in Setup), which regenerates `09-cost` and rewrites the README `Total:` line. That includes the stop points at human gates (design review, plan approval), so a reviewer opening the trail mid-cycle sees cost to date. Interim figures are labeled `interim`; Finalization posts the last refresh and marks the total final. Each refresh is itself Audit recording cost (a few cents); that is expected and reported as audit overhead.

The generation commands (all run for you by `refresh-cost.py --refresh`; shown for reference and debugging only, do not hand-run them in a step; POST overwrites):

```bash
SESSION=$(ls -t ~/.claude/projects/<project>/*.jsonl | head -1)
printf '%s' "$CARD" > "$TMP/card.json"
# model_prices from user config, if set, is written to $TMP/model_prices.json (JSON of the same shape)
python3 "$SKILL_DIR/cost-report.py" --session "$SESSION" --rates "$TMP/card.json" [--model-prices "$TMP/model_prices.json"] \
  --title "{TICKET}" [--overrides "$TMP/overrides.json"] > "$TMP/09-cost.md"
python3 "$SKILL_DIR/cost-report.py" ... --json   # per-group totals + per-row stages for the README
python3 "$SKILL_DIR/cost-report.py" --unknown-reason "$reason" --title "{TICKET}" > "$TMP/09-cost.md"   # when cost can't be computed
# Cursor source (no Claude transcript). The key file path travels in the environment, never as an argument:
CURSOR_API_KEY_FILE="$CURSOR_KEY_FILE" python3 "$SKILL_DIR/fetch-cursor-usage.py" [--agent-id "$CURSOR_AGENT_ID"] [--user-email "$CURSOR_USER_EMAIL" --since "$CURSOR_SINCE"] --out "$TMP/cursor.json"
python3 "$SKILL_DIR/cost-report.py" --usage-source cursor --cursor-usage "$TMP/cursor.json" --title "{TICKET}" [--json] > "$TMP/09-cost.md"
post_artifact 09-cost "$(<"$TMP/09-cost.md")"    # $TMP = any scratch dir
```

The output has: By group (tokens, cost, share), the **Audit overhead (Audit recording only): $X, P% of the PR total** line, the orchestrator split (estimate), subagents, per README row, the attribution rules used, and the skill-development footnote. Check `--verbose` (per-response TSV on stderr) when a group looks wrong, and add an override rather than editing numbers by hand.

- **Dollar cost:** tokens × price / 1e6. Prices come from, in order: (1) `model_prices` in user config, passed to `cost-report.py --model-prices` (per model id: `input`, `output`, `cache_read`, `cache_write`), (2) the shared daily rate card (below). A model with no price in either gets tokens only and `n/a` cost; never use remembered prices. Label dollars `list price, {tier}, rates as of {as_of}`; they ignore enterprise discounts and provisioned throughput.

### Daily rate card

A shared artifact holds public AWS Bedrock list rates so every lifecycle run in a day reuses one fetch: `repo=_shared`, `pr=0` (the service requires a numeric PR; 0 is the reserved shared slot), `stage={YYYY-MM-DD}` (UTC date). At setup (after helpers are defined), before any cost math:

```bash
TODAY=$(date -u +%F)
# A card is usable only if every rate is a number in (0, 1000] USD per 1M tokens (see below).
valid_card() { local f rc; f=$(mktemp); cat >"$f"; python3 "$SKILL_DIR/cost-report.py" --check-rates "$f" 2>/dev/null; rc=$?; rm -f "$f"; return $rc; }
CARD=$(curl -sf "$BASE_URL/artifacts/_shared/0/$TODAY" -H "Authorization: Bearer $API_KEY") || CARD=""
[ -n "$CARD" ] && ! valid_card <<<"$CARD" && CARD=""
if [ -z "$CARD" ]; then
  CARD=$(python3 "$SKILL_DIR/fetch-prices.py" "${price_region:-us-east-1}" 2>/dev/null) && \
    jq -Rs --arg s "$TODAY" '{repo:"_shared",pr:"0",stage:$s,content:.,contentType:"application/json"}' <<<"$CARD" \
    | curl -s -X POST "$BASE_URL/artifacts" -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" -d @- >/dev/null
fi
```

- If today's card is missing, invalid, or the fetch fails, look back (up to 7 days of `_shared/0/{date}`) for the newest **valid** card and label rates with its `as_of`; if none and no `model_prices` is configured, `09-cost` is the `unknown` stage with reason `no rates`; with `model_prices`, report tokens for every model and costs only for the listed ones. A price problem never blocks the lifecycle.
- **Sanity check.** Before use, a card must pass `cost-report.py --check-rates <card.json>` (exit 0): it has at least one model, and every rate is a real number with `0 < rate <= 1000` (USD per 1M tokens). One bad value rejects the whole card, so a card edited to zero out or inflate costs is skipped rather than half-trusted. `cost-report.py` applies the same check to the card it is given and falls back to tokens only if it fails (`refresh-cost.py` treats a card that fails the check, with no `model_prices`, as `no rates`).
- `fetch-prices.py` reads the public AWS Price List (no credentials) and writes per-model `standard` and `global` tiers with `input`, `output`, `cache_read`, `cache_write_5m`, `cache_write_1h` (USD per 1M tokens). Look a full model id up by longest slug prefix (`claude-opus-5-5` for `claude-opus-5-5-…`). Only models with a complete rate set appear; others are unpriced.
- Tier is `price_tier` (default `standard`, the higher regional rate, so estimates err high). Cache writes are priced per the transcript's `cache_creation` split (`ephemeral_5m` / `ephemeral_1h`); `--cache-write 5m` forces the 5m rate.
- Two runs racing to post the same day's card is harmless (latest wins). The shared `_shared/0/{date}` slot is writable by anyone holding the artifacts API key, so a rate card is trusted input only as far as that key is: it affects dollar estimates, nothing else, and those are always labeled list price with the card's `as_of` date. `model_prices` in user config overrides it per model.
- The group split is an estimate; `cost-report.py` says so and lists its rules. Fix commits made in response to review or QA findings count as Quality gates, not core.

## README links

Every README status row links to the stage artifact(s) it summarizes, so a reader can click straight from the table to the step. The per-stage page URL is `{artifacts_base_url}/{repo}/{pr}/{stage}` (the bare `{artifacts_base_url}/{repo}/{pr}` page lists all stages).

- Link the first column's label: `| [00 — Dispatch]({artifacts_base_url}/{repo}/{pr}/00-dispatch) | — | ✅ |`.
- A row backed by several stages links each one in the first column, e.g. `[03 — Plan](…/03-dev-plan) · [review 1](…/03-plan-review-1) · [approved](…/03-plan-approved)`.
- Per-round rows link their own round: `[08 — Code Review 2](…/08-review-round-2)`, `[07 — QA Round 1](…/07-qa-round-1)`.
- Build links only for stages that exist (check `list_stages`); N/A and pending rows stay unlinked.
- **Pending rows.** The README always lists every step, so a reader sees what hasn't happened yet. Steps not yet reached show `| NN — Name | — | ⏳ pending |` (unlinked). When a step completes, replace its pending row with the real row instead of appending a second one. The `08 — Code Review` pending row is the one exception: delete it right before invoking `/pr-prepare` (Step 8), which appends its own `08` rows. Rows `pr-qa` writes for `07` replace the `07` pending row, or the row becomes `N/A (...)` when QA doesn't apply.
- Whenever this skill rewrites the README (any "update README" step), re-link every row it touches, including `08` rows that `/pr-prepare` appended unlinked. Never change a row's status text while doing so.

## Configuration

Config is layered so the skill works on any repo:

1. **User config** — `$SKILL_DIR/pr-lifecycle.yml` (`$SKILL_DIR` is wherever this skill is installed, e.g. `~/.claude/skills/pr-lifecycle`, `~/.cursor/skills/pr-lifecycle` or `.agents/skills/pr-lifecycle`; resolved below), copied from `pr-lifecycle.example.yml`. Holds settings that follow *you* across repos: artifacts service, Jira and Slack access, default caps.
2. **Repo config** (optional) — `.claude/pr-lifecycle.yml` at the target repo's root, committed so teammates share it. Copy from `pr-lifecycle.repo.example.yml`. Holds settings that belong to *the repo*: QA runner/paths/services, merge-gate checks, plan-review depth. (`.claude/` is just the conventional folder name; it is read by the skill itself, so it works in any tool.)

Repo config overrides user config key-by-key (shallow merge). **User-only keys** — `artifacts_*`, `jira_*`, `slack_*`, `cursor_*`, `model_prices` — are ignored if they appear in a repo file (warn once): a committed file must not redirect your credentials or notifications.

**A repo config must not be able to execute anything.** The repo file is read from the checked-out working tree, i.e. the PR head, so a PR branch controls its contents. No honored key is run as a shell command: repo-scoped keys are integers, globs, check names, or the fixed value `qa_runner: pr-qa`. The earlier `qa_deploy_cmd` / `qa_smoke_tests` keys (verbatim shell from committed config) are removed for this reason and are ignored with a warning if present.

```bash
# Resolve this skill's install dir: project dirs first, then user dirs (-d follows symlinks).
SKILL_DIR=; for b in .claude/skills .cursor/skills .agents/skills "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.agents/skills"; do [ -d "$b/pr-lifecycle" ] && { SKILL_DIR="$b/pr-lifecycle"; break; }; done; true
cp -n "$SKILL_DIR/pr-lifecycle.example.yml" "$SKILL_DIR/pr-lifecycle.yml"   # first run only

REPO_CFG="$(git rev-parse --show-toplevel)/.claude/pr-lifecycle.yml"
CONFIG_JSON=$(python3 "$SKILL_DIR/load-config.py" "$SKILL_DIR/pr-lifecycle.yml" "$REPO_CFG") \
  || { echo "config load failed (see message above): stop"; exit 1; }
# Read values with jq, e.g.: jq -r '.plan_review_rounds // 0' <<<"$CONFIG_JSON"
```

`load-config.py` does the merge described above (its rules are at the top of the file; `tests/pr-lifecycle/test_load_config.py` covers them). If it exits non-zero (missing PyYAML, a missing user file, malformed YAML), it prints nothing on stdout; stop and show the user its message.

**Shell state does not carry over between Bash calls** in most agent tools, so `$SKILL_DIR` and `$CONFIG_JSON` can be empty in a later step. Re-run the lookup loop and loader lines in the same call as any command that reads them. The Finalization ready step does this itself.

If the user config is missing, stop and tell the user to create it from the example — there are no silent defaults for Jira/Slack access. A missing repo config is normal: every repo-scoped key falls back to its default (which means no deployed QA — Step 7 is skipped).

**User-scoped keys** (user config only):
- `agent_models` (optional map, role -> model name; omitted or empty = your tool's default model) — which model runs each sub-agent role: `planner`, `plan_reviewer`, `adversarial_verifier`, `implementer`. Names are whatever your tool accepts (e.g. `planner: opus`, `plan_reviewer: sonnet` in Claude Code; a model id in Cursor). The roles are chosen so that author and critic differ when two models are available (different models avoid shared blind spots); with a single model they still run as separate fresh contexts.
- `artifacts_base_url` — base URL of the ai-sdlc-artifacts service
- `artifacts_api_key_source` — path to file containing `API_KEY=...` (expand `~` to `$HOME`)
- `jira_base`, `jira_token_env` — same Jira access pattern as the `jira-ticket` skill, for step 01.
- `model_prices` (optional) — USD per million tokens, keyed by model id, each with `input`, `output`, `cache_read`, `cache_write`; overrides the daily rate card per model (e.g. negotiated rates). See the example config.
- `cursor_api_key_source` (optional) — path to a file containing a line `CURSOR_API_KEY=<key>` (expand `~` to `$HOME`). Enables the Cursor usage source (cost tracking when there is no Claude Code transcript). Cloud Agent usage needs a user or service-account API key; local-session events come from the Admin API (`/teams/filtered-usage-events`), which needs a team admin key. User config only: ignored with a warning in a repo file, so a committed file can't redirect or exfiltrate the key.
- `cursor_agent_id` (optional) — Cursor Cloud Agent id (`bc-...`) to fetch usage for; the `CURSOR_AGENT_ID` environment variable overrides it.
- `cursor_user_email` (optional) — your Cursor account email, for local (non-cloud) Cursor sessions: usage events for this user from the PR's start time until now. Window-attributed, approximate (hourly aggregation, may lag, can include unrelated Cursor work in the window).
- `price_tier` (optional, default `standard`; or `global`) and `price_region` (default `us-east-1`) — which public Bedrock rate set the daily rate card uses.
- `slack_notifications`, `slack_channel`, `slack_token_env`, `slack_token_source` — same shape as `pr-prepare`'s config; if enabled, this skill posts its own dispatch/ticket/plan/implement/CI updates as separate top-level messages and never injects into `/pr-prepare`'s own review-cycle thread (see Step 8).

**Repo-scoped keys** (normally in repo config; a value in user config acts as your personal default for repos that don't set it — keep QA keys *out* of user config, since QA paths and services are never portable across repos):
- `plan_review_rounds` (default: `0`, max: `10`) — how many plan-critique rounds to run in step 02 before implementation starts. `0` skips plan review entirely (fine for most PRs). Setting to `10` is the recommended max — early stop fires automatically when a round produces no MED+ findings.
- `max_ci_fix_attempts` (default: `2`) — hard cap on genuine fix-and-recheck cycles in Step 6 when CI fails on this PR's own changes. Once exhausted, stop trying and record the failure honestly in `06-ci` rather than looping — see Step 6.
- `merge_gate_checks` (optional list of check names, default: `[]`) — CI checks that only gate the final merge (e.g. `gha-security`'s `security +1` requirement, `Semgrep OSS` code scanning). Their failures are recorded in `06-ci` but don't block the lifecycle or consume `max_ci_fix_attempts` — see Step 6.
- `max_merge_conflict_attempts` (default: `2`) — hard cap on genuine merge-and-resolve cycles in Step 0 when the PR has a real merge conflict against `{default_branch}`. Once exhausted (or a conflict is too ambiguous to resolve mechanically), stop and report which files need a human rather than guessing — see Step 0, item 6.
- `qa_runner` (optional, only value: `pr-qa`) — delegate Step 7 to the `pr-qa` skill. What QA does is the repo's `qa_driver` in `.claude/pr-qa.yml` (default `bender-http`: Bender deploy, SHA verification, regression + PR-specific HTTP checks; `script`: a repo-owned QA script, for repos with no deployable service). Unset means no deployed QA: Steps 7 and 8.5 are skipped.
- `qa_services` (optional list) — overrides `pr-qa`'s deploy targets; passed as `service=`. Usually unnecessary: pr-qa reads the same repo's `.claude/pr-qa.yml`.
- `qa_paths` (optional list of fnmatch globs) — Step 7 runs only if the PR changes a matching file; empty/missing = every PR (when `qa_runner` is set).
- `qa_exempt_paths` (optional list of globs, default `["**/*.md", "docs/**"]`) — commits touching only these don't make an approved QA round stale.
- `max_qa_attempts` (default: `2`) — hard cap on fix-and-recheck cycles after a failed QA round, in Step 7 and again in Step 8.5. Once exhausted, stop and report; see Step 7.
- `auto_ready` (default: `true`) — whether Finalization runs `gh pr ready` itself. `false` runs every other Finalization step and leaves the PR as a draft, so a human (or an orchestrating skill with its own approval gate) decides when reviewers get pinged; see Finalization. Unlike the other keys, it **fails closed**: `false` in **either** layer wins, so a repo file can't undraft PRs for an engineer whose user config says `false` and a repo can require a human undraft for everyone. Any value that isn't a YAML boolean (`"false"`, `0`, an empty `auto_ready:`) also counts as `false`, with a warning. Only the key being absent from both files means the default `true`. The loader notes when the layers disagree.

Record the config sources in `00-dispatch` (`**Config:** user + repo` or `user only`) so a reader knows which settings applied.

After loading config, initialize service access and define helpers (used throughout all steps):

```bash
BASE_URL="$artifacts_base_url"
V="$artifacts_api_key_source"
case "$V" in "~") V="$HOME";; "~/"*) V="$HOME/${V#??}";; esac
API_KEY_FILE="$V"; API_KEY=$(grep '^API_KEY=' "$API_KEY_FILE" | head -1 | cut -d= -f2-)
REPO=$(gh repo view --json name -q '.name')

# Returns non-zero (and prints the reason on stderr) if the POST fails or the service says not ok.
post_artifact() {
  local stage="$1" content="$2" resp
  resp=$(jq -n --arg repo "$REPO" --arg pr "$PR_NUMBER" --arg stage "$stage" --arg content "$content" \
      '{repo:$repo,pr:$pr,stage:$stage,content:$content,contentType:"text/markdown"}' \
    | curl -fsS -X POST "$BASE_URL/artifacts" \
        -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" --data-binary @-) \
    || { echo "error: POST $stage failed" >&2; return 1; }
  jq -e '.ok == true' >/dev/null <<<"$resp" \
    || { echo "error: POST $stage: $(jq -r '.error // "unknown"' <<<"$resp")" >&2; return 1; }
  echo ok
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

```

**Cost refresh is one command, not a shell function** (shell functions do not persist between Bash calls, which is how refreshes got skipped before). Spell the literal values out every time:

```bash
python3 "$SKILL_DIR/refresh-cost.py" --refresh --repo {repo} --pr {pr} --ticket "{TICKET}" [--overrides "$COST_OVERRIDES"] [--final]
```

It does everything in one process: picks the usage source (Claude transcript, else Cursor if configured, else `unknown` with a specific reason), loads or fetches the daily rate card (validated, with the 7-day look-back), runs `cost-report.py` (and `fetch-cursor-usage.py` for Cursor), POSTs `09-cost`, then fetches the README, rewrites the `Total:` line and the `Tokens` / `Est. cost` cells of every row written so far, and POSTs it back. It reads the artifacts URL and key file, `model_prices` and the Cursor settings from the **user** config beside the script (never a repo config), keeps keys out of argv and output, is idempotent, and **never fails a step**: on any error it exits 0 after printing `Cost: unknown ({reason})`. Its last output line is always `Cost: ...`. `--final` drops `interim` and adds the `**Result:**` / `**Cost:**` footer paragraphs (Finalization only). `--overrides` is the stages file described under "Overrides" (default `$COST_OVERRIDES`); `--ticket` is the Jira key or PR title; `--session` and `--since` override the transcript and the Cursor local window start (defaults: the newest Claude Code transcript that mentions this PR, as `{repo}/pull/{pr}`, `{repo}/{pr}` or the refresh call's own `--repo {repo} --pr {pr}`, looking first in the cwd's project dirs up to the git toplevel and then in any project modified in the last 14 days; and the committer time of the branch's first commit). A transcript that never mentions the PR is never priced, so running the refresh from a different checkout cannot pick up an unrelated session; pass `--session` when you know the transcript path. Nothing is stored between runs except the posted `09-cost`.

**Pre-ready gate:** `python3 "$SKILL_DIR/refresh-cost.py" --check-fresh --repo {repo} --pr {pr}` exits non-zero with a clear message if the newest `09-cost` is older than the newest stage artifact (other than the README and `09-cost`), or if the README `Total:` is missing or still `interim`, or if freshness cannot be verified. Finalization runs it before `/pr-description-sync` and `gh pr ready`.

**Slack posting pattern** (used by every step below when `slack_notifications` is enabled): load the token with `source {slack_token_source}`, then post a top-level message (never a reply into `/pr-prepare`'s own thread) using the same shape `/pr-prepare` uses for its own start announcement:
```bash
curl -s -X POST https://slack.com/api/chat.postMessage \
  -H "Authorization: Bearer ${!slack_token_env}" \
  -H "Content-Type: application/json" \
  -d "{\"channel\": \"{slack_channel}\", \"text\": \"{step-specific one-line summary}\"}"
```
If the post fails, continue without Slack — note it at the end but don't abort the step.

---

## Waiting (CI and mergeability)

Pending CI and an unresolved `mergeable` never end the turn, never go to the user as a question, and never become "re-invoke me later". Every wait is one foreground Bash call that ends below the tool's time limit, followed by a re-read of the state, repeated in the same turn. The sites are Step 0.6, Step 6 and the Sync procedure's CI wait (reached from Steps 7.9, 8.4 and Finalization). Steps 7 and 8.5 call `/pr-qa`, which keeps its own waits.

1. Before the first call, capture the head SHA with `gh pr view {N} --json headRefOid -q .headRefOid` and write it to a scratch file `wait-{N}.state` in your tool's temp or scratchpad directory (a `sha=` line). Shell variables do not survive between Bash calls or a context compaction, so never rely on one for the SHA or the wait start.
2. Resolve `$SKILL_DIR` first (Configuration), even at Step 0 on a first run. One call per slice: `python3 "$SKILL_DIR/wait-gh.py" {mode} {N} [--since EPOCH]` with an explicit Bash `timeout` of `540000` ms (the script's own slice is 450 s; pass `--slice-seconds` lower if your tool's limit is lower). Modes: `checks` (pending checks; wraps `gh pr checks --watch --interval 30`), `nochecks` ("no checks reported" yet), `mergeable` (`mergeable` is `UNKNOWN`). Omit `--since` on the first slice of a wait site, then record the `since=` value it prints on a line `{site}.since=` in `wait-{N}.state` (`{site}` is `ci` or `mergeable`; replace that site's line when a new wait starts, never reuse another site's) and pass it on every later slice. The script paces itself with `sleep`; never replace that pacing with back-to-back unpaced calls. Where your tool can background a command and resume on its exit, that is fine too.
3. After every call, re-read with `gh pr checks {N} --json state,bucket` (or `gh pr view {N} --json mergeable`) plus `gh pr view {N} --json headRefOid -q .headRefOid`, and decide from that output; the script's exit code and `end=` never say whether the checks passed. Terminal means no check has `bucket` `pending`; `cancel` and `fail` are terminal and handled as failures by Step 6. A call killed by the timeout is non-terminal: launch the next slice in the same turn. A slice that prints `end=gh-error`, prints no `slice=` line, or returns after far less than its slice length without `end=done` did not wait: treat it as the `gh` error of item 4, not as a pending check.
4. A `gh` or network error on the re-read: retry once, then stop and report (the Step 0.6 rule). It does not count toward the bound.
5. If the re-read `headRefOid` no longer equals the `sha=` in `wait-{N}.state` and this run did not push, someone else pushed: re-capture it, update the file and keep waiting on the new head without resetting `since`, and note the drift (old and new SHA) in the `06-ci` artifact, because Steps 4-5 ran on the old head. A push by this run (a CI fix, a sync merge) starts a fresh wait (new `sha=`, no `--since`).
6. **Bound.** Measured in elapsed time by the script, so a slice that returns early cannot burn it. The script prints `bound=hit` once `waited` passes 5400 s for CI (90 min) or 1500 s for `mergeable` (25 min); when a re-read that shows no terminal result follows a `bound=hit` slice, stop. If your environment provides a `/report` command, run `/report blocked` with a one-line note; otherwise (or if it says `WORKER_KEY` is not set) skip it and say so in the final message. Finish with a final message naming the pending checks (or `mergeable`), the head SHA and the step you were in. Write no stage artifact and change no README row; the step's cost refresh still runs when a README exists (at Step 0 on a first run none does, so the stop is the optional `/report blocked` plus the message only).
7. On re-invoke after a bound stop, Step 0.6 and Step 6 resume with a fresh wait (no `--since`). At the Sync site the human re-invokes once CI is green (known limit: it has no resumable state of its own).

Not covered here: `/pr-prepare`, `/pr-qa` and the monitor/resolve-CI skills keep their own waits; merge-gate exclusion and rate-limit backoff are unchanged. No-CI repos are not detected: a PR that never gets checks waits the full 90-min CI bound on each invocation, then stops as in item 6. A pending merge-gate check still counts as pending.

---

## Step 0 — identify the PR and determine current step

1. `git branch --show-current` → branch name
2. `read -r OWNER REPO DEFAULT_BRANCH <<< "$(gh repo view --json owner,name,defaultBranchRef -q '[.owner.login, .name, .defaultBranchRef.name] | join(" ")')"` → owner, repo, and `{default_branch}` (used later for merge-base-scoped diffs) in one call, split into three separate variables — robust regardless of the remote URL's scheme (SSH vs HTTPS parse differently, and `{default_branch}` isn't derivable from the remote URL at all).
3. `gh pr list --head <branch> --state all --json number,title,url,state,isDraft` → PR number, title, URL, state, draft status. `--state all` (not `--state open`, unlike `/pr-prepare`'s equivalent step) is deliberate — it's what lets item 4 below detect and stop on a MERGED/CLOSED PR — but it means a branch with an old closed/merged PR and a newer open one returns multiple results: if so, prefer the `OPEN` one; if none are open, take the most recently updated.
4. If no PR exists at all (draft or otherwise), stop and tell the user to open one first — even a draft PR is fine, since `00-dispatch` records the PR number and URL. If a PR exists but its `state` is `MERGED` or `CLOSED`, also stop — this skill only operates on an open PR; a merged/closed branch has nothing left to audit and pushing new commits to it or calling `gh pr ready` on it would be meaningless at best.

Set `PR_NUMBER` to the PR number (string, used in all service calls).

5. **Draft enforcement:** if the `00-dispatch` stage doesn't exist yet (the audit trail hasn't started) and the PR is not already a draft, convert it to draft now: `gh pr ready {N} --undo` — **unless** any `08-review-round-*` stages (or legacy `05-review-round-*`) already exist in the service (i.e. `/pr-prepare` already ran against this PR before `pr-lifecycle` did, as happens when bootstrapping steps 00–07 retroactively onto an already-reviewed PR). In that case the PR has already gone through real review; converting it back to draft now would be actively wrong, not safe — leave draft status untouched and let Finalization's `gh pr ready` (a no-op if it's already not a draft) be the only thing that touches it. If the audit trail already exists in full (resuming mid-cycle), also don't touch draft status here either way. Converting to draft isn't supported on every plan/repo configuration — if the command errors, note it and proceed anyway rather than blocking the whole lifecycle on it.
6. **Merge-conflict check:** `gh pr view {N} --json mergeable,mergeStateStatus`. Only `mergeable` gates this logic — `mergeStateStatus` is fetched for context only (e.g. it can read `BLOCKED` for reasons unrelated to conflicts, like a missing required review; don't treat that as a conflict signal).
   - If the command itself fails (network/API error), retry once; if it still fails, stop and report rather than guessing at the merge state — silently proceeding here risks the exact stuck-CI-wait scenario this check exists to prevent.
   - If `mergeable` is `UNKNOWN` (GitHub computes it asynchronously and often hasn't finished right after a push), treat it the same as Step 6's "no checks reported yet" case — it's still pending, not "no conflict." Wait per "Waiting" (the `wait-gh.py mergeable` slice and its 1500 s bound) until `mergeable` is no longer `UNKNOWN`, then continue in the same run. Don't guess by proceeding as if there's no conflict.
   - If `mergeable` is `CONFLICTING`, resolve it now, before doing anything else — a conflicting PR's CI checks are frequently stale, delayed, or entirely absent until the conflict is resolved, so proceeding to any other step (especially Step 6's CI wait) risks getting stuck waiting on a signal that may never arrive or never meant anything. This is a direct continuation of implementation work, the same way a CI failure gets fixed, not a separate concern. The same procedure (the bullets below, from "Capture the pre-merge commit") is used when the "Sync with `{default_branch}`" procedure hits conflicts.
     - Cap this at `max_merge_conflict_attempts` in config (default: `2`), counted **per episode** (one continuous run of resolution attempts against one conflict; a later, separate conflict starts a fresh count). All conflict-resolution merges — from this item and from the sync procedure — use one subject format, `merge: resolve conflicts with {default_branch} (attempt {K}) for PR #{N}`, and a failed attempt is recorded as an empty commit whose subject ends `— tests failed, reverted` (below). The count derives from git alone, no marker stage: walk those subjects newest-first and count the `tests failed, reverted` ones until the first one without that suffix (an earlier resolved episode) or the end of history:
       ```bash
       FAILED=$(git log --format=%s HEAD | grep -E "^merge: resolve conflicts with .* \(attempt [0-9]+\) for PR #${PR_NUMBER}( |$)" | awk '/tests failed, reverted/{n++; next} {exit} END{print n+0}')
       K=$((FAILED+1))   # if K > max_merge_conflict_attempts, stop per the last bullet
       ```
       Rebases and force-pushes keep subjects, so the count survives them; routine clean syncs use a different subject and are never counted.
     - Capture the pre-merge commit first — `PRE_MERGE_SHA=$(git rev-parse HEAD)` — so a failed attempt can be cleanly undone below.
     - `git fetch origin {default_branch} && git merge origin/{default_branch} -m "merge: resolve conflicts with {default_branch} (attempt {K}) for PR #{N}"`. Passing `-m` up front matters: if the merge succeeds without conflicts, git auto-commits immediately using that message; if it stops on conflicts instead, git preserves the same message in `MERGE_MSG` for the follow-up `git commit` below. Without this, a clean auto-merge would commit with git's own default message before there's any later step left to tag it, silently dropping the attempt tag entirely.
     - If there are conflicts, resolve each conflicted file by understanding what *both* sides actually intended — read the surrounding code and, if it's not obvious from context alone, the commit that introduced the other side's change. Never blindly keep "ours" or "theirs" wholesale, and never resolve a conflict by discarding the other side's work without understanding why it's there.
     - Run the project's local test command (e.g. `make test`, or whatever the target repo's own convention is) before committing. A syntactically-resolved conflict can still be semantically wrong — e.g. two unrelated changes touching the same function, where a naive resolution silently drops one side's actual behavior even though the merge itself has no conflict markers left.
     - **If tests fail:** this attempt failed — do not commit or push the merge. Back out to a clean state: `git merge --abort` if still mid-conflict, or `git reset --hard {PRE_MERGE_SHA}` if it had already auto-committed cleanly. The failed attempt still needs to be visible to the next attempt's `{K}` derivation even though nothing meaningful was pushed, so record it with an empty commit (mirroring Step 6's `--allow-empty` pattern for attempts that don't naturally touch a tracked file): `git commit --allow-empty -m "merge: resolve conflicts with {default_branch} (attempt {K}) for PR #{N} — tests failed, reverted"` and push. Then retry from the top of this bullet (re-fetching `{default_branch}`, which may have moved) if attempts remain, or stop per the cap below if exhausted.
     - **If tests pass:** commit now (`git commit`, no `-m` needed — it reuses the message already set on `git merge` above) if conflicts required manual resolution; if the merge succeeded automatically with no conflicts, it's already committed. Push.
     - Nothing else needs recording: the next episode's count starts at zero because a successful attempt's subject (no `tests failed` suffix) ends the walk above.
     - If conflicts remain after that many genuine attempts, or a conflict is genuinely ambiguous (both sides plausibly correct — this needs a product/design call, not a mechanical merge), stop and clearly report which files/hunks need a human. Don't guess at a resolution you're not confident in just to keep the pipeline moving.
7. Extract the Jira key from the PR title (`PROJ-NNN:` prefix) or branch name, if present.
8. Check which stages exist in the service via `list_stages`, and inspect the repo/PR state described in each step below to determine the next incomplete step. Run that step, then immediately re-check whether the *following* step's prerequisites are now satisfied — keep advancing through steps in the same invocation until one genuinely can't proceed (a real blocker needing human input: the plan hasn't been discussed, the code hasn't been written, QA needs a real human/browser pass), then stop and report what was done and what's blocking the next step. CI still pending is not a blocker at all — wait it out per "Waiting" and keep going.

---

## Step 1 (stage: `00-dispatch`) — bootstrap

Runs if the `00-dispatch` stage doesn't exist yet in the service.

POST the dispatch artifact:

```markdown
# Dispatch — {JIRA-KEY or PR title}

**Repository:** {repo}
**Workflow:** manual (pr-lifecycle, local agent session — {tool name, e.g. Claude Code / Cursor})
**PR:** #{N} ({url})
**Branch:** {branch}
**Timestamp:** {ISO-8601 UTC now}
**Config:** {user + repo (`.claude/pr-lifecycle.yml`) / user only}
```

Also POST the initial `README` stage:

```markdown
# AI-SDLC Audit Trail — {JIRA-KEY or PR title}

This is the decision log for this PR's lifecycle, maintained by the
pr-lifecycle skill. Each numbered stage represents one step; 08-review-round-N
stages are written by /pr-prepare.

| Step | Skill | Status | Tokens | Est. cost |
|------|-------|--------|--------|-----------|
| [00 — Dispatch]({artifacts_base_url}/{repo}/{pr}/00-dispatch) | — | ✅ | — | — |
| 01 — Ticket | — | ⏳ pending | — | — |
| 03 — Plan | — | ⏳ pending | — | — |
| 04 — Implement | — | ⏳ pending | — | — |
| 05 — Simplify | simplify | ⏳ pending | — | — |
| 06 — CI | — | ⏳ pending | — | — |
| 07 — QA | — | ⏳ pending | — | — |
| 08 — Code Review | /pr-prepare | ⏳ pending | — | — |
```

The README also carries a `Total: ~${Y} (est., PR total = core + quality gates + audit recording; audit overhead ~${A}, {P}%; skill development excluded) — [09 — Cost]({artifacts_base_url}/{repo}/{pr}/09-cost)` line below the table (tokens only when some model has no price in `model_prices` or the daily rate card; `Total: unknown ({reason})` whenever `09-cost` is the `unknown` stage, e.g. `unknown (no Claude Code transcript and Cursor not configured)`; with the `cursor` source it is `Total: {total_line}` from `cost-report.py --usage-source cursor --json` instead, e.g. `Total: cloud agent 7,500 tokens; local 18,652 tokens, $0.21 Cursor-reported (window-attributed, approximate)` with no summed or estimated dollar figure and no audit-overhead split; never omitted), written the first time a step after bootstrap updates the README and refreshed by `refresh-cost.py --refresh` at every later step (marked `interim` until Finalization).

The table has two trailing per-row columns, `Tokens` and `Est. cost`, filled by `refresh-cost.py` as each row is written, from `cost-report.py --json` `stages` (one README row = its stage agents plus orchestrator turns in its window; a row that did model work always shows its windowed tokens and cost, built from `stages` overrides, or `unknown`; never a pointer like "see 09-cost". Exactly: `—` for rows of steps that run no model, which are `00 — Dispatch`, `01 — Ticket` and `06 — CI` (mechanical API calls and polling; their cells are `—` even if orchestrator turns fall in their window, and those turns are counted only in `09-cost`); `unknown` for every other row (`03 — Plan`, `04 — Implement`, `05 — Simplify`, `07 — QA`, `08 — Code Review N`, which did model work) when no usage is available: `09-cost` is the `unknown` stage, no transcript turns fall in its window and no sub-agent matches it, or the usage line is `unknown`; `n/a` in `Est. cost` only when tokens are known but no price is available.) Per-row values must match `09-cost`; they need not sum to the `Total:` line (turns outside any row window, such as audit recording, are only in `09-cost`). The first three columns stay as below (rows link per "README links" above) so `/pr-prepare`'s own `| 08 — Code Review {N} | {SKILL_NAME} | {verdict} |` rows (Step 8) fit directly — no reformatting needed when it appends its own rows (GFM renders the missing trailing cells blank; the next refresh fills them for the `08` rows from `08-review-round-N` usage lines).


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

Update README stage (fetch current content, replace the `01 — Ticket` pending row with `| [01 — Ticket](…/01-ticket) | — | ✅ |`, POST back).

**Last action (Step 2):** `python3 "$SKILL_DIR/refresh-cost.py" --refresh --repo {repo} --pr {pr} --ticket "{TICKET}"` (append `--overrides "$COST_OVERRIDES"` once the file exists). Do not report the step done until it has run.

---

## Step 3 (stages: `03-clarification-needed` optional, `03-dev-plan`, optionally `03-plan-review-N`) — clarification gate + plan

Runs if `01-ticket` exists but `03-dev-plan` doesn't. Also runs if `03-dev-plan` exists, `plan_review_rounds` is `0`, and `03-plan-approved` doesn't (a trail from before auto-approval existed): write only the auto-approval record.

**pr-plan check (first, before this step writes anything):** whenever this step will draft or revise a plan, run the pr-plan check block below. It sets `PR_PLAN_DIR` and exits 3 when that is empty or `$PR_PLAN_DIR/scripts/scope_facts.py` is missing. On exit 3, stop before the clarification gate and before any POST, and tell the user: "pr-lifecycle 2.21+ drafts plans with the `pr-plan` skill, which isn't installed. Install it next to pr-lifecycle with `pnpx skills install https://github.com/Workiva/agent-skills/tree/master/skills/devex/local-development/pr-plan` (or install the whole `skills/devex/local-development` folder), then re-run." There is no fallback to an inline template; never write `03-dev-plan` yourself.

```bash
PR_PLAN_DIR=; for b in .claude/skills .cursor/skills .agents/skills "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.agents/skills"; do [ -d "$b/pr-plan" ] && { PR_PLAN_DIR="$b/pr-plan"; break; }; done; true
[ -f "$PR_PLAN_DIR/scripts/scope_facts.py" ] || { echo "error: pr-plan not installed" >&2; (exit 3); }
```

### Clarification gate

Before writing any plan, assess whether the ticket contains enough *external* information for a correct implementation. External information means facts that cannot be discovered by reading the codebase: table schemas and column mappings for data migrations, API contracts or request/response shapes for external service integrations, field-level details about a data source being replaced, or behavioral specs that are genuinely ambiguous. Do **not** flag:
- Anything the engineer can discover by reading the code (existing patterns, file structure, test conventions)
- Standard decisions the engineer makes using judgment (error handling, logging strategy, test approach)
- Minor implementation details with a reasonable default

If information is missing, POST `03-clarification-needed`:

```markdown
# Clarification Needed — {JIRA-KEY}

## Missing information
1. {specific question whose answer is required before a correct plan can be written}
2. {…}

## How to resume
Update the Jira ticket ({JIRA-KEY}) with the above, then re-run `/pr-lifecycle`.
```

Tell the user exactly what's needed and stop — do not proceed to plan writing.

**Resume after ticket update:** if `03-clarification-needed` already exists (a prior run flagged it), re-fetch the current ticket from Jira and re-assess. If the gate now passes, proceed to plan writing (leave `03-clarification-needed` in place as a record — it documents what was clarified). If still insufficient, overwrite the stage with remaining questions and stop again.

### Plan (delegated to `pr-plan`)

The `pr-plan` skill owns the value gate, drafting, the plan format, the scope facts and the format lint. This step keeps the clarification gate, design review, review rounds and approval, and is the only writer of the `03-dev-plan` stage: pr-plan writes a local file and never POSTs.

Draft: invoke `pr-plan` through your tool's skill mechanism (`/pr-plan` in Claude Code) as `pr-plan draft base={default_branch}`, adding `planner_model={agent_models.planner}` when that key is set. pr-plan runs the value gate (if the capability already exists it stops and says so: stop too), then either documents a plan already worked out in this conversation or runs the planner role (a fresh sub-agent with no session history). It ends with `Plan file: <path>`. Before POSTing, confirm the scope-facts table is the script's own output, by running this check block in one Bash call, with `<path>` and `{default_branch}` filled in (the check runs only when the guard passed):

```bash
PR_PLAN_DIR=; for b in .claude/skills .cursor/skills .agents/skills "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.agents/skills"; do [ -d "$b/pr-plan" ] && { PR_PLAN_DIR="$b/pr-plan"; break; }; done; true
[ -f "$PR_PLAN_DIR/scripts/scope_facts.py" ] || { echo "error: pr-plan not installed" >&2; (exit 3); } && python3 "$PR_PLAN_DIR/scripts/scope_facts.py" --plan "<path>" --base {default_branch} --check
```

Exit 3 (pr-plan not installed): POST nothing, relay the install message above, stop, and do not retry. Exit 0: POST that file's content, unchanged, as `03-dev-plan`. Exit 1 (the table was hand-written or edited): POST nothing, re-run pr-plan's Step 3 and Step 4 on the file once, and check again; a second mismatch: POST nothing, relay the message and stop. Exit 2: treat as a pr-plan error (below).

If pr-plan stops with an error (lint violations it couldn't fix, a bad scope-facts input), POST nothing, relay its message to the user and stop.

**Revising the plan** (review items 5 and 6 below, and any later human-requested change): never edit the stored plan from memory or from an old temp file. Fetch it first: `PLAN_TMP=$(mktemp -d) && get_artifact 03-dev-plan > "$PLAN_TMP/03-dev-plan.md"` (if that is empty or not a plan, e.g. an error body, stop and tell the user), then invoke `pr-plan revise "$PLAN_TMP/03-dev-plan.md" base={default_branch}` with the findings to address, run the same check block (the one under Draft, in one Bash call) on the file it prints, and POST it as `03-dev-plan` only when that exits 0. Exit 1: re-run pr-plan once on the file and check again. Exit 3: stop and relay the install message. pr-plan keeps D-numbers stable and regenerates the scope facts. If it stops with errors, POST nothing and relay them. A legacy plan (no `## Review these first`) is converted to the new format by the revise.

**If `plan_review_rounds` in config is `0` (default):** there is no design or approval gate to wait for. POST `03-plan-approved` as an auto-approval record (see the template below, `**Mode:** auto`), add the README rows for plan and approval, run **Last action (Step 3, auto-approval):** `python3 "$SKILL_DIR/refresh-cost.py" --refresh --repo {repo} --pr {pr} --ticket "{TICKET}"`, and fall through to Step 4 in this same invocation (the "advance through every satisfiable step" rule).

**If `plan_review_rounds` > 0 and `03-design-review` doesn't exist yet:** POST a stub, add its README row, then stop. **Last action (design gate), before stopping:** `python3 "$SKILL_DIR/refresh-cost.py" --refresh --repo {repo} --pr {pr} --ticket "{TICKET}"` (so the reviewer sees cost to date). The stub block:

```markdown
# Design Review — Pending

Plan draft written. Review the plan via the service browser UI, then re-run `/pr-lifecycle` —
you'll be asked for any design input before agentic review rounds begin.
```

Tell the user to review `03-dev-plan` and re-run when ready.

**On re-run when `03-design-review` stub exists:** present a one-paragraph summary of the plan's approach and list its `## Review these first` items (D-number, call, default). Ask the user (use your tool's question prompt if it has one, otherwise a plain message): "Any design changes before agentic review begins?" with options:
- `Looks good — start review rounds`: overwrite `03-design-review` with a confirmation record and immediately proceed to the agentic review rounds below.
- `I want to revise the plan first`: stop and tell the user to re-run after revising. On next invocation the stub still exists, so the design review gate fires again — they can keep iterating until they're satisfied, then select "Looks good."

```markdown
# Design Review

**Reviewed by:** {user from git config}
**Timestamp:** {ISO-8601 UTC}
**Changes requested:** {none / one-line summary of the revisions the human asked for}
```

**If `plan_review_rounds` > 0 and `03-design-review` shows confirmation:** proceed to agentic review rounds below. Each round uses two different roles, ideally on two different models (set via `agent_models`), to eliminate shared blind spots — the same model reviewing its own output is the worst case for confirmation bias. With one model available, the independence rule still applies: separate fresh contexts, no shared reasoning.

1. Determine the current round number `{R}` by counting existing `03-plan-review-*` stages + 1. First read the latest review stage's `## Resolution`: if it holds `Drift stop: pending`, do not start a round; re-ask the drift-stop question (item 6) and stop. If it holds `Drift stop: simplify` or `continue` and no later review stage exists, round `{R}` runs even when `{R}` exceeds `plan_review_rounds` (a drift stop grants one extra round, so a simplified plan is always reviewed). Otherwise, if `{R}` exceeds `plan_review_rounds` **and** the `03-plan-more-reviews-requested` marker is not active, all rounds are done — proceed to README update and the approval gate. The marker is active only if the stage exists **and** its content says `**Status:** requested` (`get_artifact 03-plan-more-reviews-requested | grep -q '^\*\*Status:\*\* requested'`); a marker saying `deleted` is ignored, since the service cannot delete stages and `list_stages` keeps returning it. While it is active the cap does not apply.

2. **Run the plan reviewer role** (a fresh sub-agent; model from `agent_models.plan_reviewer`) with the full content of `03-dev-plan` and instruct it to critique the plan across five angles. Prefer a different model from the planner's, so the critic doesn't share the author's blind spots. It must be started fresh (not a fork of this session) — no access to this session's conversation history avoids anchoring bias from the plan's authoring context. (No sub-agent facility: do it yourself in a fresh pass re-reading only `03-dev-plan`.) Collect the agent's structured findings (severity + area + one-line description each):
   - **Missing edge cases:** inputs or states the plan doesn't account for (e.g. empty collections, concurrent callers, failure mid-migration)
   - **Underspecified interfaces:** places where "write a function to do X" leaves the contract (args, errors, return values, ownership) ambiguous enough that two engineers would implement it differently
   - **Risky assumptions:** things the plan treats as settled that could reasonably be wrong or change (external service behavior, schema guarantee, policy assumption)
   - **Test coverage gaps:** behavior the plan introduces that has no corresponding test plan entry
   - **Buried decisions:** a call that needs a human (a contract or interface change, user-visible behavior, a deviation from the ticket, something hard to undo) that is missing from `## Review these first`, e.g. settled inside a `[REFERENCE]` section. MED when the buried call changes a contract or user-visible behavior, otherwise LOW. Same one-line findings format.

   **Drift guard (the don't-re-raise rule applies to all five angles; the severity filter does not apply to Buried decisions):** give the critic the one-line `## Resolution` entries of earlier rounds and tell it not to re-raise resolved points, while still checking that each revision did not break something else. Flag as HIGH/MED/LOW only what an implementer would get wrong: failures, misbehavior, ambiguous contracts, untested new behavior. Optional hardening or nice-to-haves go under a separate `## Hardening` heading as `[HARDEN] {D-number, file or rule}: {finding}`. They never count as MED+ and are exempt from the LOW resolution rule. Also give the critic the `## Hardening` lists of earlier rounds and tell it not to re-list them; the approval gate shows each item once, however many rounds raised it. Run one verifier over the whole Hardening list with the question "would an implementer get any of these wrong, causing a failure, misbehavior, ambiguous contract or untested new behavior?"; promote each one it names to MED and send it through step 3 like any other MED, so it gets its own adversarial check. Hardening items are shown to the human at the approval gate.

3. **Adversarially verify each HIGH and MED finding** by running the **adversarial verifier** role (a fresh sub-agent per finding; model from `agent_models.adversarial_verifier`, preferably different from the plan reviewer's). Alternating models between critic and verifier eliminates shared blind spots at each stage. Pass each verifier: the specific finding, the relevant plan section, and the question "Is this a real gap or a false positive? What evidence in the plan supports or refutes it?" Only findings that survive verification go into the review stage as confirmed. LOW findings skip verification and pass through directly (not worth the cost).

4. POST `03-plan-review-{R}` with confirmed findings only:

   ```markdown
   # Plan Review Round {R}

   **Model:** {critic model}
   **Verifiers:** {verifier model} ×{count, including the Hardening batch verifier} | none — LOWs only
   **Reviewer role:** {two sentences: what this critic focuses on and ignores}
   **Plan lines:** {`wc -l` of the plan this round reviewed}

   ## Findings
   - [{SEVERITY}] {D-number, file or rule}: {one-line finding}
   - …

   ## Hardening
   - [HARDEN] {D-number, file or rule}: {finding} (omit the section if none; promoted items move to Findings)

   ## Verification
   - [{SEVERITY}] {area}: {verifier result — confirmed / false positive, one line}

   ## Verdict
   {Approved / Needs revision (MED+ findings)}
   ```

   The `## Verification` section lists every HIGH and MED finding with its verifier's result, plus a `Hardening check:` line (`none promoted` or the promoted items; omit when there is no Hardening section). The orchestrator checking findings itself does not count as verification; if a verifier was not run, say so in the section and treat the round as unverified (it may not be used to reach `Approved`).

   Keep findings tight — one line each, no prose paragraphs. Severity is `HIGH`, `MED`, or `LOW` (plus the separate `[HARDEN]` list). `Approved` means no MED+ findings (there may still be LOW findings). `Needs revision` means one or more MED or HIGH findings. If there's nothing to flag, say "No findings — plan is implementation-ready."

5. **If verdict is `Approved` (no MED+ findings):** resolve every LOW finding before the gate: update `03-dev-plan` through "Revising the plan" above (fetch, `pr-plan revise`, POST) and list each change in a `## Resolution` section on the review stage. A LOW may be skipped only with a one-line reason in `## Resolution` (e.g. out of scope, already covered); silently ignoring one is not allowed. Fixing LOWs does not trigger another round (they are low-risk). If the `03-plan-more-reviews-requested` marker is active (item 1), consume it by POSTing the same stage with `# More Review Rounds Requested` / `**Status:** deleted` / timestamp. Then stop the review cycle — an `Approved` round always ends it, including a human-requested extra round — and go to the README update and the human approval gate.

6. **If verdict is `Needs revision` (MED+ findings present):** revise `03-dev-plan` through "Revising the plan" above (fetch, `pr-plan revise`, POST overwrite) to address every MED+ finding **and every LOW finding from the same round** (a LOW may be skipped only with a one-line reason in `## Resolution`), then update `03-plan-review-{R}` with a `## Resolution` section before finaling it:

   ```markdown
   ## Resolution
   - [{FINDING}] {one-line description of what changed in the plan}
   - …

   **Verdict after revision: Revised — round {R+1} required**
   ```

   A `## Resolution` section never turns the round's verdict into `Approved`. Only a later round that returns no MED+ findings can.

   **Drift check (after each revision, from round 3; starting at round 3 is a choice: a trend needs at least two revisions, and the check is cheap enough to skip earlier):** take `wc -l` of the freshly revised plan and the `**Plan lines:**` of the previous round's review stage (two revisions apart). Note whether this round's MED+ findings and the previous round's name the same D-number, file or rule (a plan section is too coarse a key: the test plan and approach sections collect MEDs by design). Skip any comparison where a stage has no `**Plan lines:**`. A round whose `## Resolution` holds a `Drift stop:` line is the new baseline: skip the check for the revision right after it, and compare only rounds after the stop, so a re-stop needs two further MED+ rounds, or growth over two further revisions, after it (a `continue` never re-stops on the data that caused the stop). If the plan grew by more than 25% over those two rounds (an initial threshold; revisit it with data from real trails), or two consecutive rounds found MED+ on the same key, stop the loop even though MED+ findings are open: this is the one exception to the gate precondition below. Run the check before the round's `## Resolution` POST and put `Drift stop: pending (plan lines {N})` (the revised plan's `wc -l`) in that same POST, so no crash window separates the Resolution from the stop. Then show the human the per-round summary and ask `simplify` or `continue`. On `simplify`, invoke `pr-plan revise` with the word `simplify` and the earlier `## Resolution` entries in the revise instructions (not as an argument); pr-plan prints `Removed:` lines. POST the stage with those lines as `Simplify removed:` (still `pending`) before POSTing the simplified plan; after the plan POST, replace `pending` with `Drift stop: simplify`, so a stored `simplify` always means the revision is done and the next critic is told the list so it does not re-raise the cuts as regressions. On `continue`, replace the line with `Drift stop: continue`. A stage still holding `pending` after a crash is re-asked (item 1), never treated as answered; if it also holds a `Simplify removed:` list, first compare the stored plan's `wc -l` with the `plan lines {N}` on the `pending` line: smaller means the simplified plan was already POSTed, so just set `Drift stop: simplify`; otherwise run the simplify again. Then run the next round either way. Never stop silently or skip rounds on your own; the human decides.

   Then (unless the drift check stopped the loop and the human has not answered yet) go back to step 1 with R+1 — the next round critiques the *revised* plan, not the original. A round that resolves a MED+ finding always triggers another round, because the revision itself could introduce new issues. This continues until either a round produces no MED+ findings (early stop, item 5) or `plan_review_rounds` is exhausted (hard cap, unless the more-reviews marker is active, item 1).

After all `plan_review_rounds` are exhausted (or a round is `Approved` with no MED+ findings — early stop): update the README stage (add a linked row for each `03-plan-review-*` stage). **Last action (plan review):** `python3 "$SKILL_DIR/refresh-cost.py" --refresh --repo {repo} --pr {pr} --ticket "{TICKET}"`.

**Gate precondition (hard rule):** do not run the human approval gate unless the latest `03-plan-review-N` has verdict `Approved` (no MED+ findings, all verified) or `plan_review_rounds` is exhausted. Exhausted rounds never open the gate while that stage's `## Resolution` holds `Drift stop: pending`, or `simplify`/`continue` with no later review stage: the drift stop's extra round runs first (item 1). If the latest round has MED+ findings, or its Resolution says another round is required, run the next round, except when the drift check above has stopped the loop for the human. The agent may not judge remaining findings "implementation-level" or "good enough" to skip rounds; only the human can, via the gate's `Approve` choice after the precondition holds.

**Human approval gate:** if `plan_review_rounds` > 0 and `03-plan-approved` does not yet exist, POST a stub, add its README row, then stop. **Last action (approval gate), before stopping:** `python3 "$SKILL_DIR/refresh-cost.py" --refresh --repo {repo} --pr {pr} --ticket "{TICKET}"`. The stub block:

```markdown
# Plan Approval — Pending

Plan review complete. Review `03-dev-plan` and all `03-plan-review-*` artifacts
via the service browser UI, then re-run `/pr-lifecycle` to approve or reject.
```

Tell the user exactly which stages to review. Do not proceed to Step 4.

**On re-run when stub exists:** this is the human review moment. Present a one-paragraph summary of the plan's approach, its `## Review these first` items (D-number, call, default), and how many review rounds have completed, and any `## Hardening` items from the review stages. Ask the user (use your tool's question prompt if it has one, otherwise a plain message): "Approve this plan for implementation?" with three options:

- **`Approve`** — overwrite `03-plan-approved` with the approval record and proceed to Step 4.
- **`Run more review rounds`** — POST `03-plan-more-reviews-requested`:
  ```markdown
  # More Review Rounds Requested
  **Status:** requested
  **Timestamp:** {ISO-8601 UTC}
  ```
  Then immediately re-enter the round loop in the same invocation at R = existing count + 1. While the marker says `requested` the config cap does not apply (item 1), so the requested round runs, and if it finds MED+ issues the revise-and-recheck loop (item 6) continues past the cap until a round returns `Approved`, which marks the marker `deleted` (item 5) and returns to this approval gate. The human can select this option again to start another batch.
- **`Revise plan first`** — stop and tell the user to re-run after revising the plan (which they'd discuss in conversation and then trigger a re-run). The skill will re-run the review round cycle against the revised plan on next invocation.

If approved (by the human at this gate, or automatically when `plan_review_rounds` is `0`), overwrite `03-plan-approved`:

```markdown
# Plan Approval

**Approved by:** {user from git config, or "auto" when plan_review_rounds is 0}
**Mode:** {human / auto (plan_review_rounds=0)}
**Timestamp:** {ISO-8601 UTC}
**SHA:** {HEAD commit SHA at time of approval}
```

---

## Step 4 (stage: `04-implement`) — implementation

Runs if `03-dev-plan` exists, all configured plan-review rounds are complete, `03-plan-approved` exists and shows approval (not the pending stub; with `plan_review_rounds` `0` Step 3 has just written the auto-approval), but `04-implement` doesn't.

**Stale approval check:** before proceeding, fetch `03-plan-approved` and read the `**Mode:**` and `**SHA:**` fields. Skip this check for `**Mode:** auto` (no human sign-off to go stale). Otherwise compare the SHA to the current `HEAD`; if they differ, new commits landed after the plan was approved — ask the user (question prompt if your tool has one) "New commits exist since plan approval — proceed to implementation?" with options `Proceed (plan still valid)` / `Re-review plan first`. If the user chooses to re-review, stop here. This prevents silently implementing a plan that was approved on a different version of the branch.

Check whether implementation commits already exist: `MERGE_BASE=$(git merge-base origin/{default_branch} HEAD)`, then `git diff --stat $MERGE_BASE HEAD` (non-empty means they do).

**If implementation commits already exist** (diff is non-empty): skip the implementer below and proceed directly to writing `04-implement`.

**If no implementation commits exist yet:** run the **implementer** role (a fresh sub-agent; model from `agent_models.implementer`) with the following context. A cheaper model is usually enough here: the plan was drafted and verified by stronger roles, and the `/pr-prepare` code review checks the result. (No sub-agent facility: implement it yourself, working from the plan.)
- Full contents of `03-dev-plan` (fetched from service)
- The PR title, Jira key, and branch name
- The repo's agent instructions (`CLAUDE.md`, `AGENTS.md`, `.cursor/rules`, or equivalent) so the agent understands conventions, test commands, and constraints
- Instruction to: read the plan carefully, explore the relevant code before writing anything, implement every file listed under the `Files to change` heading (`## Files to change`, with or without a tag such as `## [CHECK] Files to change`; legacy plans have no tag), follow the project's existing patterns (check adjacent files), run `make check` and `make test` (or the repo's own equivalent) and fix any failures, then commit with a conventional message referencing the Jira key (e.g. `feat: PROJ-123 add service auth primitives`)

The implementer must **not** short-circuit: it reads the actual code before writing, runs tests before committing, and only commits when tests pass. It commits its own work — do not re-commit it from this skill. If it reports it could not implement cleanly (tests failing, ambiguous plan section, missing information), stop and surface the agent's specific blocker to the user rather than proceeding.

Once the implementer commits (or implementation commits already existed), check the diff again to confirm non-empty.

**Scope facts from the real diff.** Fetch the stored plan (never a temp file left from Step 3) and run pr-plan's script against it, in one Bash call. Shell state does not carry between calls, so that call must first set `BASE_URL`, `API_KEY`, `REPO`, `PR_NUMBER` and define `get_artifact` (the Setup helpers above):

```bash
PR_PLAN_DIR=; for b in .claude/skills .cursor/skills .agents/skills "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.agents/skills"; do [ -d "$b/pr-plan" ] && { PR_PLAN_DIR="$b/pr-plan"; break; }; done; true
PLAN_TMP=$(mktemp -d) && get_artifact 03-dev-plan > "$PLAN_TMP/03-dev-plan.md" \
  && { grep -q 'Files to change' "$PLAN_TMP/03-dev-plan.md" || { echo "error: fetching 03-dev-plan returned no plan" >&2; false; }; } \
  && { [ -f "$PR_PLAN_DIR/scripts/scope_facts.py" ] || { echo "error: pr-plan not installed" >&2; (exit 3); }; } \
  && python3 "$PR_PLAN_DIR/scripts/scope_facts.py" --base {default_branch} --compare "$PLAN_TMP/03-dev-plan.md"
```

Put its table, verbatim, under `## Scope facts` in `04-implement`. Its last row, `Changed since plan`, names the rows that differ from the plan's own table (`none` when they match; `n/a` for a legacy plan with no scope facts). **Fallback:** if the fetch fails, pr-plan isn't installed, or the script exits non-zero, write `## Scope facts` with one line, `scope facts unavailable: {the error line}`, and carry on. This never blocks Step 4.

POST `04-implement`:

```markdown
# Implementation — {JIRA-KEY or PR title}

## Changes
{one bullet per file changed, from `git diff --stat {MERGE_BASE} HEAD`, with a one-line description of what changed and why}

## Scope facts
{scope_facts.py table, or `scope facts unavailable: {error line}`}

## Verification
{what was run locally to confirm correctness — make check/test output, manual testing notes}
```

Update README stage. Push (code changes only — no audit files in git).

**Last action (Step 4):** `python3 "$SKILL_DIR/refresh-cost.py" --refresh --repo {repo} --pr {pr} --ticket "{TICKET}"` (with `--overrides`). Do not start Step 5 until it has run.

---

## Step 5 (stage: `05-simplify`) — comment and complexity cleanup

Runs if `04-implement` exists and `05-simplify` doesn't. It runs before CI because it may push a fix commit, and CI should be recorded against the final code.

Run the simplify skill on the PR diff (`git diff origin/{default_branch}...HEAD`) if one is installed (`/simplify` in Claude Code; via your tool's skill mechanism elsewhere); in Claude Code it runs four parallel cleanup agents (reuse, simplification, efficiency, altitude) and applies the fixes it finds. If no simplify skill is installed, do a manual reuse / simplification / efficiency pass over the same diff and apply the fixes yourself.

After the simplify pass completes, POST `05-simplify`:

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

Keep both sections to short bullets. If nothing was found, say "No findings — code is already clean." Update README stage (replace the `05 — Simplify` pending row with `| [05 — Simplify](…/05-simplify) | simplify | ✅ |`). Push (code only).

**Last action (Step 5):** `python3 "$SKILL_DIR/refresh-cost.py" --refresh --repo {repo} --pr {pr} --ticket "{TICKET}"` (with `--overrides`). Do not start Step 6 until it has run.

---

## Step 6 (stage: `06-ci`) — CI result

Runs if `05-simplify` exists but `06-ci` doesn't.

**Simplify after CI (legacy order):** if `06-ci` shows `passed` but `05-simplify` records a real `**Fix commit:**` that isn't an ancestor of the `06-ci` `**SHA:**` (older trails ran simplify after CI), the recorded CI doesn't cover the final code: re-check CI on `HEAD` and overwrite `06-ci`.

**Resume after a failed-and-exhausted outcome:** if `06-ci` already exists showing `**Outcome:** failed`, fetch it from the service and check the `**SHA:**` field. If a human has since pushed a real fix since that SHA (`git diff --stat {CI_SHA} HEAD`), re-run this step and overwrite `06-ci` — don't treat the old failed outcome as permanent.

```bash
gh pr checks {N} --json state,bucket 2>&1
```

This can transiently report "no checks reported" (not JSON) in the seconds right after a push, before GitHub has registered any check runs yet — treat that the same as "still pending" (the "no checks reported" slice in "Waiting"), not as a parse failure or a hard blocker.

If any check is still pending, no human action is needed: wait per "Waiting", then continue this step and the rest of the lifecycle in the same run once every check is terminal. Never stop to ask the user or tell them to re-invoke while CI is pending; only the "Waiting" bound ends the wait early.

Once all checks report a terminal state and at least one failed:

**Merge-gate checks first:** split failures into merge-gate checks (names listed in `merge_gate_checks`) and everything else. Merge-gate failures never block this step and never consume a fix attempt — they're resolved by humans at merge time (e.g. a security reviewer's `+1`). Record each one in `06-ci`'s `## Merge-gate checks (deferred)` section with a one-line reason (from the check's annotations/summary). If a code-scanning merge-gate check shows alerts introduced by this cycle's own changes, you may still fix them opportunistically when a clean code fix exists (e.g. `psycopg.sql.Identifier` for a dynamic-identifier SQL finding) — but that's optional polish, not a gate. If *only* merge-gate checks failed, the outcome is `passed` — continue to Step 7. The rules below apply to the remaining (non-merge-gate) failures.

- If the failure is clearly caused by this PR's own recent changes (not flaky infra, not a pre-existing failure unrelated to this branch), it's reasonable to fix it and push, then re-check CI on the new commit — this is a direct continuation of Step 4's implementation work, not separate from it.
- Cap this at `max_ci_fix_attempts` in config (default: `2`) **per failure episode**. Each attempt: diagnose the actual failure (read the check's annotations/logs, don't guess), apply a fix, push, wait for the new commit's CI. Commit each attempt with the number in the subject, e.g. `fix: CI attempt {K} for PR #{N} — {short description}`. This skill is stateless across invocations, so derive `{K}` from git: the anchor is the `**SHA:**` in `06-ci` if that stage exists and the SHA is an ancestor of `HEAD` (`git merge-base --is-ancestor`), else `git merge-base origin/{default_branch} HEAD`. `{K}` = `git log --oneline {ANCHOR}..HEAD | grep -c 'fix: CI attempt'` plus one. Anchoring at the latest `06-ci` means a fresh failure after an earlier resolved one starts its own count.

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

- If a check is still failing after `max_ci_fix_attempts` genuine attempts (code fixes and/or precedent-backed dismissals), **stop trying** and POST `06-ci` with `**Outcome:** failed`, a `## Failures` section naming what's still failing and what was already tried, and move on — do not keep attempting fixes indefinitely. A stubborn or environment-specific CI failure blocking the entire audit trail forever is worse than an honestly-documented failure a human can look at directly.

Once outcome is determined (passed, or failed-and-exhausted), POST `06-ci`:

```markdown
# CI Result

**Outcome:** {passed / failed}
**PR:** #{N}
**SHA:** {`headRefOid` from the final re-read}
**Timestamp:** {ISO-8601 UTC now}
```

If failed, add the `## Failures` section described above. If any merge-gate checks failed, add `## Merge-gate checks (deferred)` — one bullet per check: name, what it needs, and that it's deferred to merge. Update README stage. Push (code only — no audit files in git).

**Last action (Step 6):** `python3 "$SKILL_DIR/refresh-cost.py" --refresh --repo {repo} --pr {pr} --ticket "{TICKET}"` (with `--overrides`). Do not start Step 7 until it has run.

If outcome is `failed`, do not proceed to Step 7 — tell the user CI needs human attention before code review can start.

---

## Step 7 (stages: `07-qa-plan`, `07-qa-round-N`) — deployed QA gate

Delegates to the `pr-qa` skill, and only if `qa_runner: pr-qa` is set and `pr-qa` is installed. Otherwise (the normal case for a repo with no `.claude/pr-lifecycle.yml`) Step 7 and Step 8.5 are skipped: add `| 07 — QA | — | N/A (no QA runner configured for this repo) |` to README, run the Step 7 **Last action** below, and proceed to Step 8.

**Does this PR need QA:** if `qa_paths` is set and none of the PR's changed files (`gh pr diff --name-only`) match any glob, write no QA stages, add `| 07 — QA | — | N/A (no qa_paths changes) |` to README, run the Step 7 **Last action** below, and proceed to Step 8. An empty or missing `qa_paths` means every PR gets QA.

**QA baseline and staleness (used by Steps 7 and 8.5).** Read each `07-qa-round-N` for `**Approved:**`, `**Exploratory:**` and `**Kind:**`. Rounds marked `**Exploratory:** true` (run out of lifecycle order, e.g. before simplify) never count, whatever their result; they still take a round number and their findings are input to fixes. The **baseline** is the latest approved non-exploratory round of any kind (gating or `**Kind:** final`). A round is **stale** when its recorded SHA (the `@ <sha>` in its `**Deploy:**` line, possibly abbreviated — prefix-match) isn't the current PR head *and* some commit since then changes a file outside `qa_exempt_paths` (default `**/*.md`, `docs/**` — not `qa/**`: a changed check suite has to actually run). If every commit since only touches exempt paths, the round still stands: record `… — later commits QA-exempt: {short SHAs}` in README and proceed. Always judge staleness against the baseline, never against "the latest gating round", so an approved final round counts.

pr-qa writes its own README rows as `| 07 — QA Round {N} | pr-qa | … |` for every round, **including `**Kind:** final`**. Identify a final round by its `**Kind:** final` line, never by row label, and do not rename pr-qa's rows.

**Runs if** `06-ci` exists, CI passed, `05-simplify` exists, **Step 8 has not started** (no `08-review-round-*` stage and no `**Cycle result:**` in README; after that, only Step 8.5 re-verifies), and either no baseline exists or the baseline is stale or the latest non-exploratory round isn't approved.

Invoke the `pr-qa` skill for this PR and let it run to completion. It owns `07-qa-plan`, `07-qa-round-N`, its own README row, deploy confirmation, the Bender reservation, and the regression suite. Do not duplicate any of that here. Pass `service=` through only if `qa_services` is set in the merged config; otherwise pr-qa resolves targets from the repo's own `.claude/pr-qa.yml`.

pr-qa asks the user before deploying, so this is a legitimate stop point. It is not a failure: report that QA is waiting on deploy confirmation.

After it returns, read the latest non-exploratory `07-qa-round-N`:
- `**Approved:** true` → proceed to Step 7.9 / Step 8. List its "Not run" human/cluster checks in the final summary so a person can do them before merge.
- `false` → the findings need code fixes. Count the consecutive non-exploratory rounds with `**Approved:** false` since the baseline (or since the first round if none): if that count has reached `max_qa_attempts`, stop and report the remaining findings honestly. Otherwise apply the fixes, commit, push, wait for CI (Step 6 logic), then invoke pr-qa again, which writes round N+1. Do not proceed to Step 8 until a round is approved or the cap stops the run.
- `inconclusive` (someone redeployed mid-run, no target service was free, or the `script` driver timed out, exited 2 (script or plan error) or left checks unexecuted) → stop and report; a QA script problem is not a code finding, so it uses no `max_qa_attempts` cycle. Don't retry in a loop.

**Last action (Step 7):** after every Step 7 outcome (QA approved, N/A, skipped, waiting on deploy confirmation, failed, inconclusive), run `python3 "$SKILL_DIR/refresh-cost.py" --refresh --repo {repo} --pr {pr} --ticket "{TICKET}"` (with `--overrides`). pr-qa also refreshes at the end of its own run; a second refresh is idempotent and cheap. Do not start Step 7.9 until it has run.

---

## Sync with `{default_branch}` (procedure used by Steps 7.9 and 8.4 and by Finalization)

A branch can be green on its own and still break once merged with `{default_branch}` (BAYMAX-239: #318 passed CI on a branch that predated #319, then master went red when both landed). This procedure makes sure the commit that gets reviewed and marked ready is the merged result, not a stale branch.

1. `git fetch origin {default_branch}`. If `git merge-base --is-ancestor origin/{default_branch} HEAD` succeeds, the branch is already up to date: nothing to do, record "already up to date" and return.
2. `git merge origin/{default_branch} -m "merge: sync with {default_branch} before {GATE} for PR #{N}"` where `{GATE}` is the caller's label (`code review`, `final QA`, `ready`). A clean sync is never counted against `max_merge_conflict_attempts`: its subject deliberately differs from the `merge: resolve conflicts with ...` format that Step 0 item 6 counts.
3. Conflicts: `git merge --abort`, then run Step 0 item 6's resolution procedure (tagged `merge: resolve conflicts with ...` subject, understand both sides, never blanket ours/theirs, tests, stop and report files that need a human if ambiguous). `max_merge_conflict_attempts` applies, and because the count is derived from those subjects, a conflict met during a sync counts exactly like one found in Step 0.
4. Run the project's local test command (`make test`, or the repo's convention) on the merged tree before pushing. If tests fail, do not push: `git merge --abort`, or `git reset --hard {PRE_MERGE_SHA}` if it already auto-committed. Then decide where the failure lives: if the PR's own code or tests are wrong against the new `{default_branch}`, fix it, commit, and re-run; if `{default_branch}` itself is red (verify by running the same tests on a clean checkout of `origin/{default_branch}`), stop and report that to the user instead of fixing someone else's breakage inside this PR.
5. Push, then wait for CI on the merge commit per "Waiting" and Step 6 logic (a push by this run, so a fresh wait; merge-gate checks stay deferred). A CI failure caused by the merge counts against `max_ci_fix_attempts` like any other.
6. If the merge brought in files outside `qa_exempt_paths`, the QA baseline is now stale by Step 7's rule. That is expected: Step 8.5's final QA re-verifies the merged head, so do not re-run Step 7 here (Step 7 only runs before Step 8 starts).

---

## Step 7.9 — sync before code review

Runs after Step 7 is done (approved, skipped, or N/A) and before Step 8 starts. Run the "Sync with `{default_branch}`" procedure with `{GATE}` = `code review`. Step 8 delegates to `/pr-prepare`, whose last round is the deep pass on the strongest configured model, so syncing here means every round, including the deep one, reviews the merged result. If `{default_branch}` moves while the cycle runs, `/pr-prepare`'s `sync_before: true` on the deep round (set in `rounds.yml`) re-syncs right before the deep pass, and Step 8.4 catches any later move.

---

## Step 8 (delegates entirely to `/pr-prepare`) — AI code review

> **Hard stop.** If you have no way to invoke the `pr-prepare` skill (no skill tool, no slash command), your entire output for this step is: tell the user `pr-prepare` can't be invoked from here and ask them to run `/pr-prepare` themselves, then stop. Do not read its SKILL.md and carry out its rounds, do not POST any `08-review-round-*` stage, do not write the `**Cycle result:**` line, and do not continue to Finalization.

Runs if `06-ci` exists, CI passed, `05-simplify` exists, Step 7 is either skipped/N/A or shows an approved, non-stale QA baseline, Step 7.9 has run, and either the `README` stage in the service doesn't yet show `**Cycle result:**` (pr-prepare's own completion marker), or it shows `Residual findings` and new commits exist since the last round's fix commit (see "Resume after Residual findings" below).

**You must invoke the `pr-prepare` skill for this step. Never run the review yourself and never POST a `08-review-round-*` stage from this skill:** a review done inline has no `**Cycle result:**` marker, no gate logic and no per-round attribution, so the trail would claim a review cycle that didn't follow `pr-prepare`'s rules. Delete the `08 — Code Review` pending row from the README first (see README links), then invoke it and let it run to completion (it has its own resume/round logic — do not duplicate any of it here). Invoke it through your tool's skill mechanism (`/pr-prepare` in Claude Code). If it can't be invoked (not installed, or your tool has no way to invoke a skill), stop and tell the user. Never run review rounds yourself or write any `08-review-round-*` stage as a fallback, not even a partial one. It writes its own `08-review-round-*` stages and appends its own rows directly to the shared `README` stage's status table. Its row format (`| 08 — Code Review {N} | {SKILL_NAME} | {verdict} |`, placed after the 07 rows) is structurally compatible with this skill's own 3-column bootstrap table (Step 1) — no reformatting or interception needed. `/pr-prepare`'s first delegation always finds `00-dispatch` and `README` stages already created (by this skill's Step 1) with zero `08-review-round-*` stages yet — treat that identically to `/pr-prepare`'s own "no stages exist" case (start fresh at round 1), since none of its other resume cases describe pre-existing-but-review-empty stages.

If `slack_notifications` is enabled in this skill's config, do not open a second Slack thread — `/pr-prepare` already manages its own thread for step 08 specifically. This skill's own dispatch/ticket/plan/implement/CI notifications (if any) should go as separate top-level messages, not injected into pr-prepare's thread.

Once `/pr-prepare` completes, fetch the `README` stage and check its `**Cycle result:**` line. If it reads `Residual findings — see round {N}` (its `max_rounds` cap was hit without a clean gate pass), stop here — do not proceed to Finalization. Tell the user the review cycle needs human attention.

**Resume after Residual findings:** if `Residual findings` is present and new commits exist since the last round's fix commit, invoke `/pr-prepare extra` to give it another pass rather than stopping again with the same stale message.

**Last action (Step 8):** as soon as `/pr-prepare` returns, whatever its result (including `Residual findings`), run `python3 "$SKILL_DIR/refresh-cost.py" --refresh --repo {repo} --pr {pr} --ticket "{TICKET}"` (with `--overrides`; `/pr-prepare` also refreshes at the end of its own run, a second refresh is idempotent). Add `--overrides` rows for the `08 — Code Review N` rows pr-prepare wrote.

---

## Step 8.4 — sync after code review

Runs after Step 8 completes clean, before Step 8.5, whether or not QA applies to this PR. Run the "Sync with `{default_branch}`" procedure with `{GATE}` = `final QA` (or `ready` if Step 7 was skipped/N/A). Doing it before final QA means the commit QA verifies is the same one that gets marked ready. If the merge pulls in changes that look non-trivial relative to the PR's own files (the same files touched, or tests failing in a way that needed a code fix), stop and ask the user whether to run another `/pr-prepare extra` pass rather than undrafting code the reviewers never saw.

---

## Step 8.5 (stage: `07-qa-round-N`, `**Kind:** final`) — final QA after code review

Runs after Step 8.4, if Step 7 applied to this PR (a QA runner is configured and `qa_paths` matched; not skipped/N/A). Review fixes land *after* the QA gate, so the commit that gets marked ready must be re-verified.

- Compare against the **QA baseline** defined in Step 7 (latest approved non-exploratory round, gating or final). If it isn't **stale**, there's nothing to do — this is also what makes re-invocation idempotent once an approved `Kind: final` round exists. Add `| 07 — Final QA | — | ✅ not needed (no code changes since round {N}) |` to README unless a pr-qa row for that round already exists, and proceed.
- Otherwise invoke the `pr-qa` skill with `final`. What it does is the repo's `qa_driver`, always asking the user first: `bender-http` redeploys the current head and re-runs the committed regression suite plus the automated checks from the latest `07-qa-plan` (no new plan); `script` deploys nothing and asks before `QA_MODE=run` against the current head. It writes the next `07-qa-round-N` with `**Kind:** final` (its README row reads `07 — QA Round {N}`, see Step 7).
  - Human/cluster checks from the gating round carry over as "not run — carried from round {M}". Exception: re-list one as needing a human if any commit since changed a file its check covers.
- `**Approved:** true` → Finalization. `false` → the review fixes broke something: if the consecutive failed non-exploratory rounds since the baseline have reached `max_qa_attempts`, stop and report. Otherwise fix, push, wait for CI (Step 6 logic), then invoke `pr-qa final` again. **Do not re-run Step 8** unless the fix is non-trivial. If it is, stop and ask the user whether to run another `/pr-prepare extra` pass.
- `inconclusive` (same causes as Step 7, including a `script` exit 2) → stop and report.

**Last action (Step 8.5):** after every Step 8.5 outcome (approved, not needed, failed, inconclusive), run `python3 "$SKILL_DIR/refresh-cost.py" --refresh --repo {repo} --pr {pr} --ticket "{TICKET}"` (with `--overrides`) before moving on or stopping.

---

## Finalization

Once Step 8 completes with a clean result and Step 8.5 shows final QA approved or not needed, fetch the `README` stage, rewrite its status table to show every step complete, in order (00 through 08 including the final QA row, with 08's row(s) pulled from what `/pr-prepare` already wrote — do not overwrite its rows' status text, just don't leave a gap in the numbering; likewise keep pr-qa's own `07 — QA Round {N}` row names, including for the final round), link every row to its stage(s) per "README links" (this is where `/pr-prepare`'s unlinked `08` rows get linked to `08-review-round-N`), drop the `interim` label from the `Total:` line, and POST it back. End the README with the footer as separate paragraphs (blank line between): a `**Result:**` paragraph (e.g. `✅ Ready for external review`, or the `--draft` result when `auto_ready` is false, see step 1 below; 🔧 in a row means findings were fixed, not a failure) then a `**Cost:**` paragraph (the `Total:` line, with audit overhead as Audit recording only; `unknown ({reason})` when cost couldn't be computed). The `--final` refresh below writes the `Total:` line and both footer paragraphs for you; do the README status-table rewrite first, then the final refresh. The README lives only in the service.

If this step is re-invoked after the lifecycle is already fully complete, `post_artifact` overwrites idempotently — that's expected and harmless; there's nothing left to do.

**Last action (Finalization), final cost refresh and gate, in this order, before `/pr-description-sync` and `gh pr ready`:**

1. The `--final` refresh. Run this as one Bash call, as written (it defines its own helper), so the README Result matches what the ready step will do. `refresh-cost.py` owns the Result texts: no flag means ready (and replaces a not-ready Result from an earlier run), `--draft` means `auto_ready` is false, `--config-failed` means the config couldn't be loaded:

   ```bash
   SKILL_DIR=; for b in .claude/skills .cursor/skills .agents/skills "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.agents/skills"; do [ -d "$b/pr-lifecycle" ] && { SKILL_DIR="$b/pr-lifecycle"; break; }; done; true
   if AUTO_READY=$(python3 "$SKILL_DIR/load-config.py" --auto-ready "$SKILL_DIR/pr-lifecycle.yml" "$(git rev-parse --show-toplevel)/.claude/pr-lifecycle.yml"); then
     if [ "$AUTO_READY" = true ]; then NOT_READY=; else NOT_READY=--draft; fi
   else
     NOT_READY=--config-failed
   fi
   python3 "$SKILL_DIR/refresh-cost.py" --refresh --final $NOT_READY --repo {repo} --pr {pr} --ticket "{TICKET}"   # with --overrides
   ```
2. `python3 "$SKILL_DIR/refresh-cost.py" --check-fresh --repo {repo} --pr {pr}`.

If the check exits non-zero, re-run step 1 once and check again. If it still fails, **stop: do not run `/pr-description-sync` or `gh pr ready`**, and report the check's message to the user. Never skip the gate because the README "looks" final.

**Cost checklist (every one of these must have ended with the refresh; the gate catches a miss):** Step 2 (01-ticket), Step 3 (plan, plan-review, both human gates, auto-approval), Step 4 (04-implement), Step 5 (05-simplify), Step 6 (06-ci), Step 7 (QA, including N/A), Step 7.9/8.4 syncs add no stage so need none, Step 8 (code review), Step 8.5 (final QA), Finalization (`--final`). If you notice one was missed, the `--final` refresh recomputes everything from the full usage source, so it is never lost, but row cells for earlier rows still need their `--overrides` windows.

**Report cost in the final message:** state the README `Total:` line (final figure, or `Cost: unknown ({reason})`) and that `--check-fresh` passed. Never omit either.

If `06-ci` lists any `## Merge-gate checks (deferred)`, repeat them in the final report to the user — they still need human action before merge.

**Sync the PR description:** run `/pr-description-sync {N}` after the README and `09-cost` are posted and before undrafting, so the body is re-derived from the final diff (not the plan-time draft) and ends with the Agentic Audit Trail link. If it fails, report that in the final message and continue; a stale description must not block readiness, but say so.

**Last sync before ready:** immediately before `gh pr ready`, run the "Sync with `{default_branch}`" procedure with `{GATE}` = `ready`. Normally it is a no-op (Step 8.4 just ran). If `{default_branch}` moved during final QA, finalization or the description sync, it merges, **runs the project's tests on the merged tree** (procedure step 4) and waits for CI again. If it merged anything, re-run `/pr-description-sync {N}` so the body matches the merged head and let it finish. Only run `gh pr ready` once the merged head's tests and CI are green and the description sync has completed (or its failure is noted for the final report). If that merge touched non-exempt files after final QA, say so in the final report (the merged head was tested and CI-verified but not redeployed).

**Mark the PR ready for review.** This step fails closed. Run this as one Bash call, as written: it resolves `auto_ready` again (never from a `$CONFIG_JSON` left over from Step 0) and undrafts only when the loader succeeded and printed exactly `true`:

```bash
SKILL_DIR=; for b in .claude/skills .cursor/skills .agents/skills "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.agents/skills"; do [ -d "$b/pr-lifecycle" ] && { SKILL_DIR="$b/pr-lifecycle"; break; }; done; true
AUTO_READY=$(python3 "$SKILL_DIR/load-config.py" --auto-ready "$SKILL_DIR/pr-lifecycle.yml" "$(git rev-parse --show-toplevel)/.claude/pr-lifecycle.yml") || AUTO_READY=load-failed
IS_DRAFT=$(gh pr view {N} --json isDraft --jq .isDraft)
if [ "$AUTO_READY" = true ]; then gh pr ready {N}; else echo "auto_ready=$AUTO_READY isDraft=$IS_DRAFT: not undrafting"; fi
```

When it doesn't undraft, everything above has still run, including the last sync and the description sync, so the PR is in exactly the state it would be undrafted in. End the final report with the line that matches what happened, using the real `isDraft`:

- `auto_ready` is `false` and the PR is a draft: `Left as draft (auto_ready: false). Undraft when ready: gh pr ready {N}`.
- `auto_ready` is `false` and the PR is already ready for review (never a draft, or a human undrafted it): `Not undrafted by pr-lifecycle (auto_ready: false); PR #{N} was already ready for review.` Leave it alone.
- The loader failed (`AUTO_READY=load-failed`): `Not undrafted: the pr-lifecycle config could not be loaded ({loader message}). Fix it and re-run, or undraft by hand: gh pr ready {N}`.

A later re-invocation on the completed trail follows the same rule, so it never undrafts a PR when `auto_ready` is false. When `auto_ready` is `true`, `gh pr ready {N}` runs. This is the only point in the whole lifecycle that undrafts the PR — every automated step (implementation, simplify, CI, QA, AI code review) runs while it's still a draft, so nothing reaches a human reviewer until the pre-review pipeline has passed clean. Human code review, QA, and merge happen on GitHub after this point. With `auto_ready: true`, if the PR was never a draft to begin with (e.g. it predates this convention, or `pr-lifecycle` was first run mid-cycle on an already-open PR), `gh pr ready` on an already-ready PR is a harmless no-op — don't special-case it. (With `auto_ready` false, the report lines above do distinguish an already-ready PR.)

---

## Notes

- **Advance through every satisfiable step in one invocation.** Only stop at a genuine blocker needing human input (work not yet done, QA needing a real human/browser pass) — pending CI is never a reason to hand control back to the user: wait it out per "Waiting" and keep advancing. Each step still uses a discrete service POST for crash-safety and a self-documenting trail — but that's a reason to POST separately per step, not a reason to stop and wait for re-invocation between them.
- **Never invent a plan, implementation, or QA pass that didn't actually happen.** Every step's job is to accurately record work that either already happened (in conversation) or is directly checkable (git log, gh pr checks) — not to backfill an artifact that looks complete without the underlying work.
- **`/pr-prepare` owns step 08 completely.** Do not POST `08-review-round-*` stages from this skill, do not duplicate its Slack thread, and do not re-implement its round/gate logic here.
- **Resuming after an interrupted step:** if a stage exists but is incomplete (e.g. a stub without full content), resume filling it in rather than starting over. The same stub-then-overwrite pattern as `/pr-prepare` applies here.
- **Browser UI:** artifacts are browsable at `{artifacts_base_url}/{repo}/{pr}` (the older `/ui/{repo}/{pr}` form 302-redirects to this) — share this link with reviewers.
- **No git audit files.** All audit content lives in the service only. Git commits made by this skill are exclusively for real code changes (implementation, CI fixes, merge/sync commits).
