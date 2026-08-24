# Source: Jira

Gather issues (and optionally worklogs) **for the current user** in the agreed **date window**, using **Atlassian Jira MCP**. **Read each tool’s schema/descriptor before calling.**

## Inputs (from orchestrator)

- `timezone` — default **`America/New_York`** (Eastern).
- `window_start` / `window_end` — **Eastern calendar dates** (half-open); match [Dates in SKILL.md](../SKILL.md#dates--friday--eastern-time). If the user omitted a date, the orchestrator uses the root SKILL default (**last work day**, Mon–Fri, Eastern)—use the window passed in.
- Optional: `jira_project` to narrow `project = KEY`.

## Jira day windows (Eastern)

Use **half-open** ranges in JQL with **Eastern calendar dates**:

```text
updated >= "YYYY-MM-DD" AND updated < "YYYY-MM-DD"
```

Set the upper bound to the **next Eastern calendar day** for an inclusive single-day window.

**Note:** Jira may interpret bare dates in the instance/user timezone. The standup window is **defined in Eastern**; if results disagree with GitHub activity at Eastern day boundaries, retry with datetime + offset when the MCP supports it, or note the mismatch in **`error`**.

## Procedure

1. **`jira_search_issues`** (or equivalent) with JQL:

```text
assignee = currentUser() AND updated >= "YYYY-MM-DD" AND updated < "YYYY-MM-DD"
```

- Prepend `project = KEY AND ...` if `jira_project` was provided.
- Optionally run a **second** query for **reported by me** (for diagnostics or if the user asked for “created / reporter” coverage):

```text
reporter = currentUser() AND updated >= "..." AND updated < "..."
```

**Default standup merge:** the orchestrator builds table rows from **assignee** results only. **Do not** promote **reporter-only** issues (you reported it, someone else is assignee) into the main table unless the user explicitly wants reporter coverage—otherwise tickets like “I filed it, it closed Friday, but I didn’t own it / didn’t merge the PR” **misrepresent** standup. Label assignee vs reporter in the structured return; see **Return to orchestrator**.

2. **Worklogs** (optional): only include if the query returns non-empty worklogs, e.g.:

```text
worklogAuthor = currentUser() AND worklogDate >= "YYYY-MM-DD" AND worklogDate <= "YYYY-MM-DD"
```

Field names can vary by instance—match the **Jira MCP** schema.

3. Request fields including **`key`**, **`summary`**, **`status`**, **`updated`**, **`resolution`** (name), plus any fields needed for **links**.

   **Development / GitHub links:** If the MCP returns remote links, PR URLs, or a dev-status field, pass them through when useful. Often **issue payloads omit** the Jira “Development” panel; the orchestrator still receives **`key`** and relies on the GitHub subagent’s **[Jira key supplement](01-github.md#jira-key-supplement-after-jira-results)** (`KEY is:pr` search) so merged PRs in **other repos** are not missed.

4. **Closure rationale for 🏁 (full ticket):** The merge step uses **🏁** when Jira is **terminal** but **no merged PR** exists for that key in **either** the GitHub window bundle **or** **`prsByJiraKey[KEY]`** (see [sources/01-github.md](01-github.md#jira-key-supplement-after-jira-results)). For those issues, **read the whole ticket** to learn *why* it closed: **`resolution`**, **description**, **all relevant comments** (not only the last), **issue links** (duplicate, relates, blocks, parent/subtask, epic), and **remote links** if the MCP exposes them. Synthesize **one short** **`noteMarkdown`** line (see below)—**do not** dump long threads into the payload.

5. **`noteMarkdown` format:** Optional per issue; required when you can state *why* closure happened without a merge. **Keep it short** (aim **≤ ~120 characters**, one sentence). **Any referenced Jira key** (`[A-Z][A-Z0-9]+-\d+` style, e.g. `DT-29031`, `AIEI-945`) that points to an issue on the **same site** as this ticket must be a markdown link **`[KEY](url)`**, not bare text.

   **Incorporation / duplicate:** When closure is because this issue was **duplicated by**, **absorbed into**, or **incorporated by** another ticket (duplicate link, “incorporated by” in comments/description, or equivalent), **`noteMarkdown` must** use **`Incorporated by [KEY](url).`** — not “Linked [KEY]”, “See [KEY]”, or other vague verbs that hide the real relationship.

   Example (good): `Incorporated by [DT-29031](https://jira.example.com/browse/DT-29031).`

   Example (bad for an incorporation closure): `Linked [DT-29031](https://jira.example.com/browse/DT-29031).`

   Build `url` as **`{origin}/browse/{KEY}`** where **`origin`** is the scheme + host of this issue’s **`browseUrl`** (e.g. `https://acme.atlassian.net/browse/AIEI-945` → `https://acme.atlassian.net/browse/DT-29031`). **Do not** invent hostnames. If a referenced key is **off-instance** or the URL cannot be formed, leave the key **plain** once.

## Issue browse URLs

The report **Jira column** must be **`[status name](browseUrl)`** — link text is the **status** only (e.g. `Closed`, `In Progress`), **not** the issue key. The **href** is still the issue browse URL so the link opens the ticket. For every issue, provide a **`browseUrl`** the orchestrator can use:

- Use a **`browse` / `web` / UI** URL from the Jira MCP or API when exposed.
- If the MCP only returns a REST **`self`** URL, map it to a browse URL **only** when your tool documents how (Cloud is often `…/rest/api/…` vs `…/browse/KEY`).
- **Compose** `https://<instance>/browse/<KEY>` **only** when `<instance>` is known from the authenticated Atlassian session/MCP (e.g. accessible resources)—**do not** guess hostnames.

## Return to orchestrator (structured)

- **Issues (assignee)** — **`issuesAssigned`**: list of `{ key, summary, status name, updated, browseUrl, resolution?, commentExcerpt?, noteMarkdown? }` (or **none**). This list **drives** the default standup table’s Jira-backed rows.
- **Issues (reporter only)** — **`issuesReported`**: optional; same shape, **only** keys that match the reporter JQL **and are not** in **`issuesAssigned`**. The merge step **omits** these from the default table unless the user asked for reporter/created coverage—useful so the orchestrator does not conflate “I reported it” with “I did the work.”
- **`resolution`**: human-readable resolution name when set. **`commentExcerpt`**: optional legacy. **`noteMarkdown`**: optional **short** markdown for **🏁** **Note**—must include **`[KEY](same-site/browse/KEY)`** for same-site issue references. Merge renders **Jira** column as **`[status name](browseUrl)`**. Return **summary**, **status**, **resolution** for emoji selection.
- **Worklogs** (if queried): brief list or **skipped** if empty.

## Stop on failure

Return **partial data + error**; do not invent tickets.

## Troubleshooting

| Symptom   | Checks                                                                               |
| --------- | ------------------------------------------------------------------------------------ |
| No issues | JQL uses **Eastern** dates; compare with GitHub Eastern UTC bounds; `assignee = currentUser()`; project too narrow |
