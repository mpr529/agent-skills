# Source: Confluence

Gather **content I contributed to** in the agreed **date window**, using **Atlassian Confluence MCP**. **Read each tool’s schema/descriptor before calling.**

## Inputs (from orchestrator)

- `timezone` — default **`America/New_York`** (Eastern).
- `window_start` / `window_end` — **Eastern calendar dates** (half-open); filter **`lastModified`** to the **same** Eastern window as GitHub/Jira. If the user omitted a date, the orchestrator uses the root SKILL default (**last work day**, Mon–Fri, Eastern).
- `confluence_mode`: **`pages`** (default) or **`all`** (broader types; comments/attachments may count as activity—flag in output).

## Eastern day bounds in CQL

Use **Eastern calendar dates** in `lastModified` predicates (half-open, same as Jira):

```text
lastModified >= "YYYY-MM-DD" AND lastModified < "YYYY-MM-DD"
```

Upper bound = **next Eastern calendar day**.

## Critical: CQL and identity

- **Do not** use `contributor = "username"` or bare email for **Confluence Cloud** unless the value is a **real Atlassian account ID**.
- **Do** use **`contributor = currentUser()`** and optionally **`creator = currentUser()`** so the query resolves to the **authenticated** user.
- If `confluence_mode` is `pages`, add **`type = page`** when your CQL/API supports it.

## Procedure

1. Build CQL with **`lastModified`** (or server-appropriate field) bounded to the window **and** contributor/creator predicates above.
2. Execute search via the Confluence MCP tool your schema defines; **paginate** if needed.
3. Return titles, space keys, **canonical page URLs**, and last-modified times from API responses. The report **Confluence column** must use **`[title](url)`** markdown for each item.

## Return to orchestrator (structured)

- **Items**: list of `{ title, url, lastModified, type hint }` (or **none**).
- **Mode used**: `pages` or `all` (echo for the final report).

## Stop on failure

Return **partial data + error**; do not invent pages.

## Honest limitation (one line if relevant)

Pages that **only mention** my name (e.g. rosters) are **not** proof of work—do not treat every hit as standup-worthy; prefer **edits I contributed to** (`contributor` / meaningful `lastModified` in window).

## Troubleshooting

| Symptom       | Checks                                                                                    |
| ------------- | ----------------------------------------------------------------------------------------- |
| No results    | Replaced **`currentUser()`** with bare username; wrong **Eastern** `lastModified` bounds; permissions |
| Wrong content | `pages` vs `all`; unrelated mentions of name vs actual contribution                       |
