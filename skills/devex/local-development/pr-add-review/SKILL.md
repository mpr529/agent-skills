---
name: pr-add-review
description: Record an extra code review (another Claude session, a human, or pasted feedback) as the next 08-review-round-NN entry in the PR's ai-sdlc-artifacts audit trail. Use when a review happened outside /pr-prepare and you want it in the audit trail.
allowed-tools: Bash(git:*), Bash(gh:*), Bash(curl:*), Bash(jq:*), Bash(grep:*), Bash(cut:*), Bash(head:*), Bash(python3:*), Bash(cat:~/.*), Read
metadata:
  owner: jeffrudnick-wk
  version: "1.1.2"
---

# Skill: pr-add-review

**Portability:** works in Claude Code, Cursor and other Agent-Skills tools. `allowed-tools` in the frontmatter is Claude Code syntax; other tools may ignore it. Skills are located with a lookup loop (below), which checks project then user `.claude/`, `.cursor/` and `.agents/` skill dirs. Config lives in the `pr-lifecycle` skill dir (`pr-lifecycle.yml`); it may define optional `agent_models:` (role -> model name) for sub-agent roles. This skill itself uses no sub-agents. Usage/cost data is optional and Claude Code-specific; without it the artifact says `**Usage:** unknown`.

Appends one review round to a PR's audit trail without running a review itself. For reviews that already happened elsewhere. To *run* more automated rounds use `/pr-prepare extra`.

**Dependency:** requires the `pr-lifecycle` skill, installed in any supported skills dir. It supplies the config file and the README format and "README links" convention referenced below. Its built-in cost tracking (`cost-report.py` at the skill root, the "Daily rate card", README Tokens/Est. cost columns, `09-cost`) is used by step 5 when `cost-report.py` exists; older `pr-lifecycle` installs without `cost-report.py` get `Usage: unknown`. The `post_artifact` / `get_artifact` / `list_stages` helpers are defined inline in step 1, so this skill does not depend on `/pr-prepare`'s helpers.

## Invocation

Invoke via your tool's skill mechanism (`/pr-add-review` in Claude Code, `@pr-add-review` or the skill picker in Cursor, etc.): `pr-add-review [PR]` plus the review content (pasted text, a file path, or "the review above"). PR defaults to the current branch's open PR. Optional: `reviewer=<who/what>` and `model=<model id>`.

## Procedure

1. **Config and helpers.** Resolve skill dirs with the loop below, then read `artifacts_base_url` and `artifacts_api_key_source` from `$LIFECYCLE_DIR/pr-lifecycle.yml` (needs pr-lifecycle installed; stop and tell the user if `LIFECYCLE_DIR` comes out empty). `artifacts_api_key_source` is a path to a file containing a line `API_KEY=<key>`; a leading `~` means `$HOME`. If the file or line is missing, stop and tell the user. Define:

   ```bash
   LIFECYCLE_DIR=; for b in .claude/skills .cursor/skills .agents/skills "$HOME/.claude/skills" "$HOME/.cursor/skills" "$HOME/.agents/skills"; do [ -d "$b/pr-lifecycle" ] && { LIFECYCLE_DIR="$b/pr-lifecycle"; break; }; done; true
   SKILL_DIR="$LIFECYCLE_DIR"   # pr-lifecycle's "Daily rate card" snippet (used in step 5) expects $SKILL_DIR
   BASE_URL="$artifacts_base_url"
   V="$artifacts_api_key_source"
   case "$V" in "~") V="$HOME";; "~/"*) V="$HOME/${V#??}";; esac
   API_KEY_FILE="$V"
   API_KEY=$(grep '^API_KEY=' "$API_KEY_FILE" | head -1 | cut -d= -f2-)
   REPO=$(gh repo view --json name -q .name)
   PR_NUMBER=<numeric PR number>

   post_artifact() {  # post_artifact <stage> <content-file>; non-zero on HTTP or API error
     local stage="$1" file="$2"
     jq -n --arg repo "$REPO" --arg pr "$PR_NUMBER" --arg stage "$stage" --rawfile content "$file" \
       '{repo:$repo,pr:$pr,stage:$stage,content:$content,contentType:"text/markdown"}' |
     curl -fsS -X POST "$BASE_URL/artifacts" -H "Authorization: Bearer $API_KEY" \
       -H "Content-Type: application/json" -d @- | jq -e '.ok' >/dev/null
   }
   get_artifact() {  # get_artifact <stage>
     curl -fsS "$BASE_URL/artifacts/$REPO/$PR_NUMBER/$1" -H "Authorization: Bearer $API_KEY"
   }
   list_stages() {
     curl -fsS "$BASE_URL/artifacts/$REPO/$PR_NUMBER" -H "Authorization: Bearer $API_KEY" |
       jq -r '.artifacts[].stage'
   }
   ```

   Write content to a temp file first (never inline `$(cat)` into JSON). If a call fails, report it and stop; do not assume the stage is absent.
2. **Ensure a trail exists, before writing any review round.** The round and its README row hang off the dispatch and README stages, so create those first and only then continue to step 3. `list_stages`:
   - No stages: POST a minimal `00-dispatch` (repo, PR, branch, timestamp, `**Config:** created by pr-add-review`; field layout per `/pr-lifecycle` `00-dispatch`) and a `README` with the table in the `pr-lifecycle` README format (`| Step | Skill | Status |`, plus `| Tokens | Est. cost |` only when `pr-lifecycle` cost tracking is installed, see step 5). Add `01`–`04` rows only if those stages exist; never invent them.
   - README missing but stages exist: rebuild it from the existing stages, linking each row to its stage.
3. **Next round number.** `N` = highest existing `08-review-round-NN` (or legacy `05-review-round-NN`, same numbering sequence) + 1, zero-padded. Write the new stage as `08-review-round-NN`; never rename legacy stages. Never overwrite an existing round.
4. **Triage the review against the current diff.** Verify each finding (`git fetch`, `gh pr diff`, read the code) before recording it. Drop findings that are wrong or already fixed and say so in Summary. Do not apply fixes unless the user asked; if fixes are applied, commit/push first and record the hash.
5. **Usage (optional).** Never fail or block this step for lack of usage data; the fallback is `**Usage:** unknown` and no cost columns.
   - **Cost gate:** run the cost steps below only if `pr-lifecycle` was found (`$LIFECYCLE_DIR` non-empty) and `$LIFECYCLE_DIR/cost-report.py` exists (older `pr-lifecycle` installs lack it) AND the tool is Claude Code with session transcripts available under `~/.claude/projects`. Otherwise write `**Usage:** unknown` and omit the Tokens/Est. cost cells in step 7.
   - **Review ran in this session** (e.g. `/skeptic-review` earlier in the conversation) and the gate passes: read it from the session transcript `~/.claude/projects/<project>/<session-id>.jsonl`; `<project>` = cwd with `/`, `.`, `_`, and spaces replaced by `-` (e.g. `/Users/jeff.rudnick/code/x` becomes `-Users-jeff-rudnick-code-x`). Use the current session id if you know it. Otherwise fall back to the newest `*.jsonl` in that directory, which can be the wrong file when several sessions share the project; say so in the artifact's Usage line if you had to guess, or use `unknown`. The window runs from the review prompt's timestamp to the next real user prompt; include follow-up questions about the review's findings, but not this skill's own turns. Load the daily rate card as described in `pr-lifecycle`'s "Daily rate card" section, then run `python3 "$LIFECYCLE_DIR/cost-report.py" --session <jsonl> --rates <card> --overrides <file> --json` with one `stages` entry per window (`{"row": "08 — Code Review {N}", "from": ts, "to": ts}`). Count tool calls and duration from the assistant lines in that window.
   - **A sub-agent** (if your tool reports completion stats such as tokens, tool calls, duration): use them; cost `—` (one combined total can't be priced). If no stats are reported: `unknown`.
   - **Another session, a human, or pasted text:** `unknown`. Never estimate.
6. **POST `08-review-round-NN`** in the `/pr-prepare` round format (Artifact format section, as in `pr-prepare`), with `**Skill:**` set to the external-review line and `**Usage:**` from step 5. Keep every line to ~20 words:

   ```markdown
   # Review Round {N}

   **Skill:** external review — "{one line: who/what reviewed and how}"
   **Model:** {model id, or "human" / "unknown"}
   **Reviewer role:** {two sentences: what the reviewer focused on}
   **Usage:** {from step 5, e.g. "245k tokens (4.7k output, 206k cache read, 34k cache write), 5 tool calls, 45s; $0.25 (transcript slice; list price, {tier}, rates as of {as_of})", else "unknown"; cost part only when the cost gate passes}
   **Approved:** {true / false}
   **Fix commit:** {hash, or "n/a — no fixes applied", or "TBD" while fixes are pending}

   ### Fixed
   - [{SEVERITY}] {file}:{line} {defect} → {fix}

   ### Deferred
   - [{SEVERITY}] {finding} — {why not now}

   ### Summary
   {1–2 sentences: net result, anything needing a human.}
   ```

   `Approved: true` only when no CRITICAL/MAJOR finding remains unresolved.
7. **README row.** Fetch README and add a row linked to the stage per the `pr-lifecycle` "README links" convention. Match the README's existing header columns: with Tokens/Est. cost columns (cost tracking) use `| 08 — Code Review {N} | external review | {status} | {tokens or —} | {cost or —} |` (tokens/cost from step 5, e.g. `245k` / `$0.25`; `—` when usage is unknown); without them use `| 08 — Code Review {N} | external review | {status} |`. Never add cost columns to a README that lacks them.
   - Status: `Approved: true` with no fixed or deferred findings: `✅ Approved`. `Approved: true` otherwise: `✅ Approved (fixed N, deferred M)`. `Approved: false`: `🔧 Fixed N, deferred M` (use `⚠️ Residual findings` if a CRITICAL/MAJOR remains). Nothing recorded (all findings dropped as wrong/already fixed): `✅ Approved — no findings`. Rejected review (reviewer rejected the PR): `❌ Rejected`.
   - Placement: after the last `08 —` (or legacy `05 —`) row; else after the last `07` row; else at the end of the table.
   - Links: link the new row to its stage. If the existing rows are unlinked (a README written by `/pr-prepare` or an older run), leave their text alone and link only the row you add; don't rewrite rows you didn't touch.
   - If the row already exists, replace it.
   - Keep footer paragraphs below the table. If the README's `**Result:**` says ready but this round is unresolved, change it to `Residual findings — see round {N}`.
8. **Cost.** Only relevant when the cost gate passes. If a `09-cost` (or legacy `07-cost`) stage exists, do not edit it; tell the user it doesn't include this round and `/pr-lifecycle` Finalization will refresh it.
9. **Description link.** If the PR body lacks the `## Agentic Audit Trail` section, suggest `/pr-description-sync`.
10. **Report:** round number, stage URL `{artifacts_base_url}/{repo}/{pr}/08-review-round-NN`, counts fixed/deferred, and what (if anything) you created.

## Telling another Claude session

Give it: `pr-add-review {PR} reviewer="{name}" model="{model}"` followed by the review text. The session needs `pr-lifecycle` installed (core) with the same `pr-lifecycle.yml` (in its `pr-lifecycle` skill dir) and API key file. Replace `/pr-add-review` with your tool's invocation form if it differs.
