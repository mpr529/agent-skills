# Source: GitHub

Gather **my** commits and PR activity for the agreed **date window**, plus **PRs indexed by Jira issue key** when the orchestrator supplies assignee keys (see [Jira key supplement](#jira-key-supplement-after-jira-results)). Prefer **GitHub MCP**; if MCP fails, fall back to **`gh` CLI**. **Read each tool’s schema/descriptor before calling**.

## Inputs (from orchestrator)

- `github_owner`, `github_repo` — optional when doing org-wide / global PR search; a single default repo is **not** sufficient if fixes ship in other repos (e.g. Jira component `ai-client` but PR in `global_search_ui`).
- `timezone` — default **`America/New_York`** (Eastern). Calendar window is defined in this zone.
- `window_start` / `window_end` — **Eastern calendar dates** (half-open: `start` inclusive, `end` = next day). If the user omitted a date, the orchestrator uses the root SKILL default (**last work day**, Mon–Fri, Eastern).
- `window_start_utc` / `window_end_utc` — UTC ISO-8601 instants for Eastern midnight bounds (orchestrator computes from [Eastern day → UTC bounds](../SKILL.md#eastern-day--utc-bounds-for-github)).
- Optional: default branch name for limitations text (e.g. `master`)
- **`assigneeIssueKeys`** (optional, for the **Jira key supplement** pass): array of Jira keys from `issuesAssigned` (e.g. `["AIEI-1205"]`). When present, run [Jira key supplement](#jira-key-supplement-after-jira-results) in the **same** GitHub subagent turn (or a dedicated follow-up GitHub Task immediately after Jira returns—see root SKILL orchestration).

## Procedure

1. **`get_me`** (or `gh api user`) — use **`login`** for **`author`** / `author:` filters everywhere.
2. **Commits**: When **`github_owner` / `github_repo`** are set, **`list_commits`** on that repo with **`author`** = login, **`since`** = `window_start_utc`, **`until`** = `window_end_utc`; **paginate**. Optionally repeat for **extra repos** discovered from PR search results in the window. If **no** default repo, **skip** `list_commits` or only run it for repos inferred from PR URLs—do not invent repos. Filter by **commit author date** within the Eastern window (compare UTC timestamps from API against `window_start_utc` / `window_end_utc`).
3. **PRs**: Search PRs with `author:<login>`. **GitHub’s `updated:YYYY-MM-DD` qualifier uses UTC calendar dates**, so it can miss or include edge cases near Eastern midnight. Prefer:
   - Query a **slightly wider** UTC date range if needed, then **post-filter** each PR’s `updatedAt` (and `mergedAt` when relevant) to fall within **`[window_start_utc, window_end_utc)`**.
   - Or use MCP/`gh api` with full ISO timestamps when available.
   If a default repo is set, you may add `repo:OWNER/REPO` to scope; otherwise search **without** `repo:` so cross-repo PRs appear. **Paginate**.
4. **Open PRs, no ticket in title (do not skip):** After the window-scoped PR search, run a **second** query so standup does not miss work that never gets a Jira row: **`search_pull_requests`** with `repo:OWNER/REPO is:pr state:open author:<login>` when `owner`/`repo` are set; if **no** default repo, use **`is:pr state:open author:<login>`** (org-wide / global), **paginate** until all open PRs by the author are collected. For each PR, test the **title** with a Jira-style key pattern: **`/\b[A-Z][A-Z0-9]+-\d+\b/`** (e.g. `AIEI-1041`, `DT-29031`). If the title has **no** match, add the PR to **`prsOpenAuthoredNoTicketInTitle`**. **Do not** infer keys from the PR body for this list—the point is to surface PRs that **won’t** correlate to assignee JQL by key. (Body may still mention a ticket; the merge step can note that in a short **Note** if needed.)
5. **Merged vs closed**: **closed ≠ merged.** Use **`pull_request_read`** (or response fields) so each PR is reported with **`merged` true/false** explicitly.
6. **Links**: include **PR URLs** and **commit SHAs** (or permalinks) from API responses. The report **GitHub column** must use these URLs in markdown (`[#123](url)`, `[a1b2c3d](commit-url)`).

### Jira key supplement (after Jira results)

**Why:** Jira may show a Development / linked PR in the UI, but MCP issue payloads often **omit** that panel. A merged fix may live in **another repository** than `github_owner/github_repo` (e.g. ticket on an AI project, PR in `Workiva/global_search_ui`). Window-scoped `author:<login> updated:…` queries then return **no** PR for that key even though work shipped—wrongly forcing **🏁** in the merge step.

**When:** The orchestrator passes **`assigneeIssueKeys`** (every `key` from Jira `issuesAssigned` for the window).

**Procedure:**

1. For **each** key in `assigneeIssueKeys`, run **`search_pull_requests`** with query **`KEY is:pr author:<login>`** (literal `KEY`, e.g. `AIEI-1205 is:pr author:spencerkeene-wk`). **Paginate** until exhausted.
2. If **zero** results for a key, retry with **`KEY is:pr`** (no author filter). For each hit, set **`authorMatchesLogin`** true/false from the PR’s `user.login` vs `get_me` login. Prefer hits where the author matches; if multiple PRs, prefer **merged** and **most recent `merged_at`** when disambiguating.
3. For each candidate PR, use **`pull_request_read`** `method: get` when **`merged`** is unclear from search results.
4. Return under **`prsByJiraKey`**: map **`KEY` → array** of `{ number, title, url, repoFullName, merged, draft, mergedAt, updatedAt, authorMatchesLogin }` (empty array if none).

**Merge rule (root SKILL):** Treat a PR in **`prsByJiraKey[KEY]`** with **`merged: true`** the same as a merged PR in the window-scoped **`prs`** list when choosing **✅** vs **🏁** for that Jira row. If the only hits have **`authorMatchesLogin: false`**, still list the PR in the GitHub column with a **short Note** that authorship does not match (do not imply you merged someone else’s work without that caveat).

### Query patterns (adapt names to your MCP / gh CLI)

- Commits: `since=window_start_utc`, `until=window_end_utc` (full ISO timestamps).
- PR search: `author:LOGIN is:pr` + date qualifiers; **always post-filter** `updatedAt` against Eastern UTC bounds.
- `gh search prs --updated START..END` uses **UTC dates** — widen if needed, then filter by timestamp.
- Open-by-author (supplement): `repo:OWNER/REPO is:pr state:open author:LOGIN` when scoped; otherwise **`is:pr state:open author:LOGIN`** — paginate; filter titles with the Jira key regex in step 4.
- Merged check: `merged` / `merged_at` vs `closed_at`.

## Return to orchestrator (structured)

Provide a concise bundle the parent can merge:

- **Commits**: list of `{ sha, message first line, url, author date }` in window (or **none**).
- **PRs**: list of `{ number, title, url, repoFullName?, state, merged: boolean, draft: boolean, updated/merged times as available }` (include **`draft`** when the API exposes it). The merge step maps PR state when Jira has no row for that PR’s ticket: **merged** → ✅, **draft** → 🔄, **open** (not draft) → 👀, **closed** not merged → 🚫.
- **`prsByJiraKey`**: object mapping **issue key → PR objects** from [Jira key supplement](#jira-key-supplement-after-jira-results). Omit or `{}` if `assigneeIssueKeys` was not provided. **Required** whenever the orchestrator passes keys—prevents **🏁** when a merged PR exists under that key in another repo.
- **`prsOpenAuthoredNoTicketInTitle`**: list of `{ number, title, url, draft, updatedAt }` for **open** PRs by **`author:<login>`** whose **title** does not match **`/\b[A-Z][A-Z0-9]+-\d+\b/`** (see step 4). Use **`none`** or **`[]`** if empty. The orchestrator **must** merge these into the default table as GitHub-only rows (dedupe by PR number against PRs already tied to a Jira key).
- **Caveat** (if true): no commits on **default branch** in the window but PRs/commits exist elsewhere—activity may be **only on feature branches**; say so in one line.

## Stop on failure

Return **partial data + error message** from the API/tool; do not invent commits or PRs.

## Troubleshooting

| Symptom           | Checks                                                                              |
| ----------------- | ----------------------------------------------------------------------------------- |
| No commits        | Wrong `author` (confirm login via `get_me`); date window; commits only on branches |
| No PRs            | Author vs contributor; `updated` vs `merged`; repo filter; **UTC vs Eastern** — post-filter timestamps |
| Standup misses open PR without ticket in title | Must run step 4 and return **`prsOpenAuthoredNoTicketInTitle`**; title regex only (not body) |
| Jira closed **Done** but table shows **🏁** and empty GitHub | Run [Jira key supplement](#jira-key-supplement-after-jira-results); PR may be **`author:`** you but **`merged`/`updated`** outside the window or in **another repo** than the default `owner`/`repo` |
