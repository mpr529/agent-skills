---
name: ai-sdlc-artifacts
description: Get access to, write to, and read from the ai-sdlc-artifacts audit-trail service (per-PR plans, review rounds, QA results, cost). Use when a skill or script needs to persist or fetch an AI-SDLC audit artifact, when an artifacts call returns 401 or no token exists, or when the user asks to log in to, check, or list a PR's audit trail. Intended as the base layer for pr-lifecycle, pr-prepare, pr-qa and pr-add-review.
allowed-tools: Bash(curl:*), Bash(jq:*), Bash(grep:*), Bash(cut:*), Bash(head:*), Bash(base64:*), Bash(tr:*), Bash(sort:*), Bash(python3:*), Read
metadata:
  owner: jeffrudnick-wk
  version: "1.0.0"
---

# Skill: ai-sdlc-artifacts

**Portability:** works in Claude Code, Cursor and other Agent-Skills tools. `allowed-tools` is Claude Code syntax; other tools may ignore it.

ai-sdlc-artifacts is an HTTP service that stores the work AI agents do (plans, review findings, QA results, screenshots, cost) keyed by **repo**, **pr** and **stage**, so a person can see what happened before they approve it. Writes are append-only: posting a stage again adds a new version, nothing is edited or deleted, and reads return the newest version.

This skill covers access and the raw API. For the full PR workflow use `pr-lifecycle`; for non-PR workflows see the service's integration guide (`docs/integration-guide.md` in `Workiva/ai-sdlc-artifacts`).

## 1. Resolve the service URL and token

```bash
# Service URL: a BASE_URL already set from pr-lifecycle.yml, then $AI_SDLC_ARTIFACTS_URL, then the wk-dev default.
BASE_URL="${BASE_URL:-${AI_SDLC_ARTIFACTS_URL:-https://h.wk-dev.wdesk.org/s/ai-sdlc-artifacts}}"
KEY_FILE="${KEY_FILE:-$HOME/.env.ai-sdlc-artifacts}"
API_KEY=$(grep '^API_KEY=' "$KEY_FILE" 2>/dev/null | head -1 | cut -d= -f2- | tr -d '\r"')
# Strict check: https, a plain *.wdesk.org host, then only path characters (no ?, #, @, : or spaces).
if ! [[ "$BASE_URL" =~ ^https://[A-Za-z0-9.-]+\.wdesk\.org(/[A-Za-z0-9._~/-]*)?$ ]]; then
  echo "refusing BASE_URL $BASE_URL: must be https on *.wdesk.org" >&2; unset BASE_URL API_KEY
fi
```

Each Bash call starts a fresh shell, so run this snippet at the top of every call that touches the service. Stop if the URL check fails (`BASE_URL` is then unset; do not continue to any call). Section 2 runs a script fetched from `$BASE_URL` and every call sends the token there, so never use a URL outside `*.wdesk.org`.

If `pr-lifecycle` is installed, its user config (`pr-lifecycle.yml`, in that skill's install directory) wins: set `BASE_URL` to its `artifacts_base_url` and `KEY_FILE` to its `artifacts_api_key_source` (expand `~`) before running the snippet above, so the URL check still applies. Never read these from a repo's committed config.

Tokens are personal 30-day agent tokens (`aat1.…`); writes are attributed to the token's owner. There is no shared team key.

## 2. Log in when there is no valid token

Run this when `$KEY_FILE` is missing, has no `API_KEY=` line, or a call returns `401`:

```bash
( set -o pipefail; curl -fsS "$BASE_URL/login.py" | python3 - --base "$BASE_URL" --out "$KEY_FILE" )
```

`pipefail` makes a failed download exit non-zero so you notice it; it does not stop python from running whatever arrived, which is why the URL must pass the check above. It opens the user's browser; they sign in with the Slack code if asked and click **Authorize**. The token is saved to `$KEY_FILE` (default `~/.env.ai-sdlc-artifacts`, mode 600), the same file the snippet in section 1 reads, so a `pr-lifecycle.yml` key path is honored. Then re-read `API_KEY` and retry once.

- Tell the user before running it: it opens a browser and needs their action.
- The browser must be on the same machine as the agent. On a remote or headless host, ask the user to sign in to the service UI, click **Agent token**, and save the `API_KEY=aat1…` line themselves.
- Do not ask for the token in chat, print it, or put it in a repo, PR description or config file.
- A service token (`SERVICE_TOKENS`, attributed `service:<name>`) is only for unattended systems that are not acting as one person. Do not create one; point the user to the service owner.

## 3. Check access (read-only)

```bash
curl -s "$BASE_URL/health"                                                      # {"status":"ok"}
curl -sS --max-time 20 -w '\nHTTP %{http_code}\n' "$BASE_URL/artifacts/getting-started/0" -H "Authorization: Bearer $API_KEY"
```

`HTTP 200` means the token works (an empty `{"artifacts":[]}` body is the expected result for an unused repo/PR, not an error); `HTTP 401` means log in again. Listing never returns `404`: an unknown repo or PR returns `200` with an empty list. Do not test with a write, because there is no delete and test records stay permanently.

## 4. API

Names (`repo`, `pr`, `stage`) may contain only letters, digits, `.`, `_` and `-`. Use `my-repo`, not `Workiva/my-repo`. For PR work `pr` is the PR number.

**Write** (use `--fail-with-body`: plain `curl -s` exits 0 on a `400`/`401`/`429`/`500`, so a failed write looks like success):

```bash
# $CONTENT_FILE holds the markdown; --rawfile avoids the argv size limit that --arg hits on large content
jq -n --arg repo "$REPO" --arg pr "$PR" --arg stage "$STAGE" --rawfile c "$CONTENT_FILE" \
  '{repo:$repo, pr:$pr, stage:$stage, content:$c, contentType:"text/markdown"}' \
| curl -sS --fail-with-body -X POST "$BASE_URL/artifacts" \
    -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" --data-binary @-
# 201 {"ok":true,...}
```

For binary files, send `content` as base64 without line wraps plus `"encoding":"base64"` and the right `contentType`:

```bash
base64 < shot.png | tr -d '\n' \
| jq -Rs --arg repo "$REPO" --arg pr "$PR" --arg stage "$STAGE" \
    '{repo:$repo, pr:$pr, stage:$stage, content:., encoding:"base64", contentType:"image/png"}' \
| curl -sS --fail-with-body -X POST "$BASE_URL/artifacts" \
    -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" --data-binary @-
```

**List** every stage for a PR (one entry per version): `set -o pipefail; curl -fsS "$BASE_URL/artifacts/$REPO/$PR" -H "Authorization: Bearer $API_KEY" | jq -r '.artifacts[].stage' | sort -u` (`pipefail` keeps a failed call from looking like an empty trail)

**Read** the newest version of a stage (raw content, not JSON): `curl -fsS "$BASE_URL/artifacts/$REPO/$PR/$STAGE" -H "Authorization: Bearer $API_KEY"`. Use `-f` so a `401`/`404` is a failure and not content.

**Browse** (needs a UI login): `$BASE_URL/$REPO/$PR` lists the stages; `$BASE_URL/$REPO/$PR/$STAGE` shows one.

## 5. Stage names

Use the standard numbered stages so every trail looks the same and the PR skills can read it. Keep the names exactly as written; do not invent or renumber stages.

`README`, `00-dispatch`, `01-ticket`, `03-dev-plan`, `03-design-review`, `03-plan-review-N`, `03-plan-approved`, `04-implement`, `05-simplify`, `06-ci`, `07-qa-plan`, `07-qa-round-N`, `08-review-round-NN`, `09-cost`.

The service's integration guide (section 7) is the authority for this list and for what each stage holds. Older skill docs used different numbers (`05-review-round-NN`, `06-qa-round-N`); legacy trails may still contain them, so read both when appending. Legacy and current review rounds share one number sequence: the next round is the highest `NN` across both prefixes plus one, written as `08-review-round-NN`.

## 6. Rules

- **Retries:** retry a failed write at most 3 times with backoff, and only for `429`, `5xx` or a network error; a `400`, `401` or `413` will not succeed on retry, so fix the cause instead. A retry can leave a duplicate version, which is acceptable. A `5xx` can leave a listed stage whose content was never stored; a later successful write adds a good version that supersedes it.
- **Rate limit:** 120 requests per minute per IP; rejected requests count too. On `429` wait for the `Retry-After` header (add `-i` to the call to see it; default to 60 seconds). Never retry a `401` in a loop; log in instead.
- **Size:** bodies over 50 MB get `413` (about 37 MB of binary after base64). Store a summary and a link for anything larger.
- **Read-modify-write:** when you rewrite a stage from a read (a README row, a `Fix commit` hash), post only if the read succeeded and returned non-empty content, or you overwrite a good artifact with an error body. Writers to the same stage are last-writer-wins, so re-read just before writing.
- **Failure must not block the work:** the trail is a record, not a gate. If a write still fails after retries, say so and continue.
- **Content:** keep records short and scannable. Never include secrets, tokens or customer data.
