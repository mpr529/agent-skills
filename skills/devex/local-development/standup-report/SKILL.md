---
name: standup-report
description: Produces a short factual standup report for a date window by gathering GitHub commits/PRs (including a Jira-key PR supplement so cross-repo merges are not missed), Jira issues, and Confluence edits via MCP. Windows default to **America/New_York** (Eastern). If the user does not specify a date, defaults to the last Mon–Fri work day. Use when the user asks for a standup, daily summary, what I worked on yesterday, last business day, or Friday recap; or when syncing Jira/GitHub/Confluence activity for a period.
metadata:
  owner: spencerkeene-wk
  version: "1.0.0"
---

# Standup Report (GitHub + Jira + Confluence)

## You Are a Pure Orchestrator

Coordinate subagents via the **Task** tool. The primary agent **does not** flatten the workflow into one long inline sequence of every MCP call. Use **one subagent per source**—**GitHub**, **Jira**, and **Confluence**—and launch those three **in parallel** (separate Task invocations in the same orchestration turn when the runtime allows). When Jira returns **`issuesAssigned`**, launch a **follow-up GitHub-only `Task`** for the **[Jira key supplement](sources/01-github.md#jira-key-supplement-after-jira-results)** so merged PRs in **other repos** (or outside the date-scoped `author:` query) are not missed. After all gather steps return structured results, run a **single merge step** to produce the markdown report. If parallel Task launches are not possible, still use **separate** source subagents and run them **one after another** before merge—never collapse into one multi-source gather. **Orchestrator-first remains default**.

**Coordinator vs executor:** The **parent** is only a **coordinator**. It launches **Task** subagents, tracks progress, and **merges** their structured outputs into the final markdown. It **must not** run GitHub, Jira, or Confluence MCP calls for fetching data in its own turn—those belong in **source subagents** so the parent stays a merger, not an inline script. This workflow is **read-only** (gather + synthesize): **no** codebase edits, **no** `git` commands, **no** Shell/StrReplace for “fixing” anything as part of standup.

### What the orchestrator may use directly

- **Task** — launch subagents (primary mechanism)
- **Read / Write** — only for lightweight progress or scratch artifacts in `{output_dir}` (default: `.sop/agents/standup/`)
- **Glob / Grep** — only if needed to locate those artifacts
- **TodoWrite** — track steps (e.g. launch GitHub + Jira + Confluence in parallel → merge)

### What to delegate

- **GitHub / Jira / Confluence MCP calls** for fetching data → subagent turns where possible so the parent stays coordinator.
- **Synthesis** → one explicit merge step: ticket/PR table + caveats.

### Source subagent references

**Before launching each source subagent**, read the linked file for that source—full procedure, query patterns, return shape, and source-specific troubleshooting. Orchestrator reads the reference, then delegates via **Task**.

| Source     | Role                                                            | Reference                                            |
| ---------- | --------------------------------------------------------------- | ---------------------------------------------------- |
| GitHub     | Commits + PRs (default repo and/or org-wide); **Jira key supplement** (`prsByJiraKey`) | [sources/01-github.md](sources/01-github.md)         |
| Jira       | **Assignee** issues (+ optional reporter list for context only) | [sources/02-jira.md](sources/02-jira.md)             |
| Confluence | Pages/content in window (`contributor` / `lastModified`)        | [sources/03-confluence.md](sources/03-confluence.md) |

---

## When to use

- Daily standup, “what did I do yesterday,” “last business day,” “Friday,” or a custom date range.
- Any request to summarize **my** engineering activity across GitHub + Jira + Confluence for a period.

---

## Parameters (ask or infer once)

| Parameter                      | Default                                                | Notes                                                                                                                                  |
| ------------------------------ | ------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------- |
| `github_owner` / `github_repo` | e.g. `Workiva` / `ai_client`                           | Resolve from context or ask; **optional**. A single repo is **not** enough to infer all shipped work—[Jira key supplement](sources/01-github.md#jira-key-supplement-after-jira-results) must still run from assignee keys.                                                                                                           |
| `date_mode`                    | **`last_work_day`** if user gives **no** date or range | Mon–Fri only; see [Default: last work day](#default-last-work-day-monfri). Overrides: explicit dates, “yesterday,” “last Friday,” etc. |
| `timezone`                     | **`America/New_York`** (Eastern)                     | All calendar dates and “today” / last work day use **Eastern**. Override only if the user names another zone.                          |
| `window_start` / `window_end`  | Derived from `date_mode` in **Eastern**              | **Half-open Eastern calendar days** (`start` inclusive, `end` = next day). Subagents convert to UTC ISO timestamps for GitHub APIs.    |
| `jira_project`                 | optional                                               | Narrow JQL if needed.                                                                                                                  |
| `confluence_mode`              | `pages` (default) or `all`                             | `all` may include comments, attachments as activity.                                                                                   |
| `output_dir`                   | `.sop/agents/standup/`                                 | Progress/scratch only.                                                                                                                 |

---

## MCP usage (all sources)

1. **Read each tool’s schema/descriptor before calling** (required parameters, pagination).
2. **Per-source** tools, identity handling, queries, and return shapes live **only** in [sources/01-github.md](sources/01-github.md), [sources/02-jira.md](sources/02-jira.md), and [sources/03-confluence.md](sources/03-confluence.md)—the root skill does not repeat them.
3. **Stop on failure**: return partial results + error; **do not guess** or fabricate activity.

---

## Dates & Friday & Eastern Time

- **Default timezone:** **`America/New_York`** (Eastern — ET/EDT). All **calendar “today”**, **last work day**, and **single-day window bounds** use Eastern unless the user overrides `timezone`.
- **API timestamps:** GitHub stores commit/PR times in **UTC**. Subagents must **convert Eastern day bounds to UTC** for GitHub `since`/`until` and must **post-filter** PR `updatedAt`/`mergedAt` when search qualifiers only accept UTC calendar dates. Jira/Confluence date filters use **Eastern calendar dates** in JQL/CQL — see source refs.
- **Report title:** Always state the window as an **Eastern calendar date** **and weekday** (e.g. `Friday 2026-08-21 (Eastern day window)`). **Never** label a date “Friday” without verifying its weekday.
- **“Last Friday”** / **last business day:** use the **[weekday table](#algorithm-use-this-table--do-not-guess-offsets)** — e.g. Eastern Monday → **`today − 3`** (Friday), **not** `today − 2` (Saturday).

### Eastern day → UTC bounds (for GitHub)

For a single Eastern calendar day `D`:

1. `window_start` = `D` at **00:00:00** `America/New_York`
2. `window_end` = **`D + 1 day`** at **00:00:00** `America/New_York` (half-open; exclusive upper bound)
3. Convert both instants to **UTC ISO-8601** (`…Z`) and pass as `window_start_utc` / `window_end_utc` to the GitHub subagent.

Example: Eastern **`2026-08-21` (Friday**, EDT UTC−4) → UTC **`2026-08-21T04:00:00Z`** .. **`2026-08-22T04:00:00Z`**.

### Default: last work day (Mon–Fri)

If the user **does not** specify a date, range, “yesterday,” or “last Friday,” set the report window to the **last work day**: the most recent **Monday–Friday** **Eastern** calendar day **before Eastern “today”.**

#### Algorithm (use this table — do not guess offsets)

Let **`today`** = Eastern calendar date of “now” (from user context, e.g. `Mon Aug 24, 2026 (UTC-4)`, or compute in `America/New_York`). Look up **`last_work_day`**:

| Eastern `today` (weekday) | `last_work_day` |
| ------------------------- | --------------- |
| **Monday**                | `today − 3 days` (previous **Friday**) |
| **Tuesday**               | `today − 1 day` (previous Monday) |
| **Wednesday**             | `today − 1 day` (previous Tuesday) |
| **Thursday**              | `today − 1 day` (previous Wednesday) |
| **Friday**                | `today − 1 day` (previous Thursday) |
| **Saturday**              | `today − 1 day` (previous **Friday**) |
| **Sunday**                | `today − 2 days` (previous **Friday**) |

Equivalent stepwise form (must yield the **same date** as the table):

1. Let `d` = Eastern calendar day **immediately before** `today`.
2. If `d` is **Saturday**, replace `d` with **`d − 1 day`** (Friday).
3. If `d` is **Sunday**, replace `d` with **`d − 2 days`** (Friday).
4. Set `last_work_day = d`.

**Worked example (common failure mode):** Eastern `today` = **Monday 2026-08-24** → step 1 gives Sunday **2026-08-23** → step 3 → **`2026-08-21` (Friday)**. **Not** 2026-08-22 (that date is **Saturday**).

#### Mandatory verification (before any gather)

**Do not launch subagents** until all checks pass:

1. **Weekday check:** Compute the weekday name of `window_start` / `last_work_day` in Eastern (shell `date`, Python `datetime`, or a calendar — **required**). It **must** be Monday–Friday. If it is Saturday or Sunday, **stop and recompute** — you have an off-by-one error.
2. **Sanity check:** If `today` is Monday, `last_work_day` must be **exactly 3 calendar days earlier**, not 2 (Saturday) or 4.
3. **progress.md:** Record **`today` (date + weekday)**, **`last_work_day` (date + weekday)**, and **`days_back`** so mistakes are auditable. Example: `today=Mon 2026-08-24 → last_work_day=Fri 2026-08-21 (days_back=3)`.

Use a **single-day** half-open window for `last_work_day`: `window_start` = that date, `window_end` = **next Eastern calendar day**. JQL/CQL patterns: [sources/02-jira.md](sources/02-jira.md), [sources/03-confluence.md](sources/03-confluence.md).

---

## Unified “same work” view

Prefer a **single short table** that rolls up Jira, GitHub, and Confluence for the window. Example columns:

| Ticket | Jira | GitHub | Confluence | Note |
| ------ | ---- | ------ | ---------- | ---- |
| …      | …    | …      | …          | …    |

**Per-source links:** The **Jira**, **GitHub**, and **Confluence** columns must each contain **markdown links** to work from that system (not plain text alone). Use **`—`** only when that source has nothing for the row.

- **Jira column:** **`[status name](browse-url)`** only — link text is the **status** (e.g. `[Closed](https://…/browse/AIEI-555)`, `[In Progress](https://…/browse/AIEI-951)`). **Do not** put the issue key in the Jira column or use patterns like `AIEI-555 — Closed`; the **Ticket** column already carries **KEY — short label**. Use the **issue browse URL** as the link target (see [sources/02-jira.md](sources/02-jira.md)); do not guess hostnames. Use **`—`** when there is no Jira row for that line.
- **GitHub column:** **`[PR refs](pr-url)`** with merged/open/closed-not-merged as verified; include **commit** links (`[short-sha](commit-url)`) when commits matter for the row—keep cells **short**.
- **Confluence column:** **`[page title](page-url)`**, or **`—`**.

**Note column (short + linked keys):** Keep **every** Note **short**—prefer **one line** and **≤ ~120 characters** unless the user asks for detail. **Never** paste long comment threads.

- **Referenced Jira issue keys** in a Note (any row: 🏁, ✅ stale, etc.) must be **markdown links** `[KEY](browse-url)` to that issue on the **same Jira site** as the row’s ticket (derive `…/browse/KEY` from the parent issue’s `browseUrl` host—see [sources/02-jira.md](sources/02-jira.md)). **Do not** leave peer tickets as plain text like `DT-29031` when the instance base URL is known.
- **Incorporation / duplicate closure (🏁 and similar):** When the ticket closed because work was **absorbed into**, **duplicated by**, or **incorporated by** another issue (issue links, resolution, description, or comments say so), the **Note must use** **`Incorporated by [KEY](browse-url).`** (sentence case, ending period). **Do not** paraphrase that relationship as “Linked [KEY]”, “See [KEY]”, “Tracked in [KEY]”, or “Related to [KEY]” when **incorporation** is what happened—those verbs misstate the closure. If the subagent returned `noteMarkdown` with weaker wording, **rewrite the merge Note** to match this rule when the underlying reason is incorporation.
- **GitHub** references in Notes (issue numbers, PRs) should use **markdown links** when URLs exist in the gathered data.

**Ticket column:** include **key** and a **short display label** (the “ticket name” shown in the table). **Do not** paste the **full verbatim Jira summary** when it is long—**abbreviate** it in the merge step so the row stays scannable.

- **Shorten by default:** After `KEY — `, use a **brief phrase** (typical target **≤ ~60–80 characters** for that phrase, **one line** in the table). Drop filler words, shorten quoted UI strings when the gist is clear, use noun phrases over full sentences.
- **Stay faithful:** Keep the **same meaning** as the Jira summary—**do not** invent scope, AC, or ownership. If unsure, err on **slightly longer** rather than wrong.
- **Sources:** Prefer shortening the **Jira `summary`** when present; if the issue was not returned and the key comes from a **PR only**, shorten the **PR title** fragment—**do not** invent a Jira title.
- **Optional:** link the key to the same Jira browse URL as in the Jira column: `✅ [AIEI-951](url) — Short label` (avoid noisy duplicate links).

Example: full Jira summary _“RHP Companion chat body background color should be background-secondary”_ → table label _“RHP chat background-secondary”_ or similar.

Do **not** list a bare key alone when a summary or PR title fragment is available. Use **`—`** for work **without** a ticket key in the data. Where a key appears in a **PR title or body**, align that row’s Jira and GitHub cells. **If** Jira did not return that issue in the window, use **`KEY — (short text from PR title)`** or **`KEY`** plus a **Note** that the summary was not loaded.

**Status emoji (before the ticket key):** Put **one emoji immediately before** the Jira key (`emoji KEY — short label`). **If a merged PR** exists for that ticket in the GitHub bundle—**either** the window-scoped **`prs`** list **or** **`prsByJiraKey[KEY]`** from [sources/01-github.md](sources/01-github.md#jira-key-supplement-after-jira-results)—use **✅** (even if Jira lags—optionally **Note**: short “Jira stale” line). **If** Jira is **done/closed/resolved** but there is **no merged PR** for that key in **either** place, use **🏁** (done without code merge). For **🏁**, the **Note** must be a **short** rationale built from **everything useful on the ticket** (resolution, description, **comments**, **issue links** / duplicate-of / relates-to / parent, remote links if present)—not resolution alone. When another issue explains the closure by **incorporating** this work, the Note **must** follow **[Incorporation / duplicate closure](#unified-same-work-view)** (`Incorporated by [KEY](url).` — never “Linked [KEY]” for that case). Otherwise choose from **Jira status** first; if there is **no** Jira row for that key, infer from **GitHub PR state** (merged / open / closed-not-merged, **draft** vs ready). Map instance-specific status names to the closest row below.

**No ticket key (GitHub-only row):** Put **one emoji immediately before** **`—`** in the Ticket column (same column as keyed rows). **Draft PR** → **🔄** (in progress). **Open PR** (not draft) → **👀** (in review). **Merged** → **✅**; **closed without merge** → **🚫**. Do **not** put status emojis in the GitHub cell.

### Open PRs: no Jira-style key in the title

The GitHub subagent returns **`prsOpenAuthoredNoTicketInTitle`** per [sources/01-github.md](sources/01-github.md): **open** PRs by `author:<login>` whose **title** does not match **`/\b[A-Z][A-Z0-9]+-\d+\b/`** (e.g. `AIEI-1041`). In the **merge** step, **add one table row per** such PR **unless** that PR number is **already** represented (same PR linked from a Jira-key row). **Ticket column:** **`emoji — short label`** — abbreviate from the **PR title** (same shortening spirit as Jira summaries). **Jira column:** **`—`**. **GitHub column:** **`[#N open](url)`** or **`[#N draft](url)`** as appropriate. **Note:** optional **`No ticket in title`** or, if the body references a key, a **short** pointer—**do not** treat body-only keys as replacing this row; the row exists because the title did not carry the key for correlation. **Do not** drop these rows just because **`updated`** fell outside the report window—open work without a key in the title is easy to omit from window-only PR searches.

| Emoji | Use                                                                                                                                                                          |
| ----- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 🔄    | **In progress** — Doing, In Progress, Development, **draft PR** (with or without ticket)                                                                                     |
| 👀    | **In review** — Code review, In Review, QA, **open non-draft PR** when there is **no** ticket                                                                                |
| ✅    | **Merged PR** for this ticket (code landed), or Jira done **with** merged PR in GitHub results                                                                               |
| 🏁    | **Jira done/closed** but **no merged PR** for this ticket in GitHub results — **Note** is **short**, from **full ticket** context; **linked** keys for any referenced issues |
| 🚫    | **Closed without merge / dropped** — PR closed not merged, Won’t do, Duplicate, Cancelled (as appropriate)                                                                   |
| ⏸️    | **Blocked / on hold** — Blocked, On hold                                                                                                                                     |

After the table, add one line: `Legend: 🔄 in progress · 👀 review · ✅ merged · 🏁 done (no PR merge) · 🚫 closed/cancelled · ⏸️ blocked` (adjust if you used a subset).

### Whose work counts for the default table

For the **default** standup table, **only include issues from the assignee** (`assignee = currentUser()`) JQL result. **Do not** add rows for issues that appear **only** as **reporter** (e.g. filed by you but **assigned to someone else**) unless the user explicitly asks for “reporter” / “created” coverage. **GitHub** remains **your** commits/PRs by author; do not imply you shipped code because a ticket you reported closed when **you were not assignee** and **no PR for that key was authored by you** (e.g. someone else merged the fix). **Exception:** also include **GitHub-only** rows from **`prsOpenAuthoredNoTicketInTitle`** (see [Open PRs: no Jira-style key in the title](#open-prs-no-jira-style-key-in-the-title)) so open PRs you authored **without** a Jira key in the **title** are not skipped.

**Rules:** Only link or correlate when the **key or URL is explicit** in the data—**do not invent** connections.

---

## Honest limitations (state briefly)

- Confluence pages that **only mention** the user’s name (e.g. rosters) are **not** proof of work.
- **Meetings, reviews, unpushed local work** may not appear in any system.
- If a source returns **zero** results, say **none found**—**do not fabricate** activity.

---

## Output template (short markdown)

Use a **brief, factual** tone—no filler, no engagement bait. **Default:** one **title line** + **one table** + optional **limitations** line(s). Skip separate GitHub/Jira/Confluence sections unless the user asks for detail.

```markdown
## Standup — [window description] (Eastern day window)

| Ticket | Jira | GitHub | Confluence | Note |
| ------ | ---- | ------ | ---------- | ---- |
| …      | …    | …      | …          | …    |

**Limitations:** …
```

- **Ticket column:** `emoji KEY — short label`, or **`emoji —`** when there is no ticket (see [Unified “same work” view](#unified-same-work-view)); never key-only when a label exists. Optional: link **`KEY`** to Jira browse URL.
- **Jira / GitHub / Confluence columns:** each must include **links** to that source’s items when present (see [Unified “same work” view](#unified-same-work-view)).
- **Note column:** **Short**; **Jira keys** in the text as `[KEY](browse-url)` when the same site is known (see [Unified “same work” view](#unified-same-work-view)).

### Example output

Illustrative only—replace with **actual** API results.

```markdown
## Standup — 2025-03-20 (Eastern day window)

Legend: 🔄 in progress · 👀 review · ✅ merged · 🏁 done (no PR merge) · 🚫 closed/cancelled · ⏸️ blocked

| Ticket                         | Jira                                                    | GitHub                                                       | Confluence                                         | Note                                                                  |
| ------------------------------ | ------------------------------------------------------- | ------------------------------------------------------------ | -------------------------------------------------- | --------------------------------------------------------------------- |
| ✅ AIEI-951 — Companion panel  | [In Progress](https://jira.example.com/browse/AIEI-951) | [#412 merged](https://github.com/Workiva/ai_client/pull/412) | —                                                  | Jira status behind merge                                              |
| 🏁 AIEI-945 — Welcome copy fix | [Closed](https://jira.example.com/browse/AIEI-945)      | —                                                            | —                                                  | Incorporated by [DT-29031](https://jira.example.com/browse/DT-29031). |
| 👀 AIEI-948 — Standup skill    | [In Review](https://jira.example.com/browse/AIEI-948)   | —                                                            | —                                                  | —                                                                     |
| 👀 —                           | —                                                       | [#415 open](https://github.com/Workiva/ai_client/pull/415)   | —                                                  | No key in PR title                                                    |
| —                              | —                                                       | —                                                            | [Standup skill](https://wiki.example.com/x/abc123) | Page edit                                                             |

**Limitations:** No commits on `master` that Eastern day; meetings / unpushed work not shown.
```

---

## Orchestration checklist

1. Resolve parameters and **Eastern** window (`timezone` default `America/New_York`). Compute `last_work_day` via the **[weekday table](#algorithm-use-this-table--do-not-guess-offsets)** (not mental math). Run **[mandatory verification](#mandatory-verification-before-any-gather)** — **weekday of `window_start` must be Mon–Fri** before continuing. Compute `window_start_utc` / `window_end_utc` for GitHub. Write **`progress.md`** with `today`, `last_work_day`, and verified weekdays. If the user gave **no** date or range, use **[last work day](#default-last-work-day-monfri)**.
2. **Read** [sources/01-github.md](sources/01-github.md), [sources/02-jira.md](sources/02-jira.md), and [sources/03-confluence.md](sources/03-confluence.md) so each subagent prompt matches the file (same pattern as step reference files in multi-step skills).
3. **TodoWrite**: parallel source tasks → **Jira key GitHub pass** → merge.
4. **Task** (in parallel, one subagent per source): **GitHub** (initial gather per [sources/01-github.md](sources/01-github.md)—pass `timezone`, Eastern `window_start`/`window_end`, and `window_start_utc`/`window_end_utc`; **without** `assigneeIssueKeys` if not yet available), **Jira**, **Confluence**—same Eastern date window and parameters.
5. **Jira key supplement (mandatory when Jira returned assignee issues):** Collect every **`key`** from Jira’s **`issuesAssigned`**. Launch a **follow-up GitHub `Task`** that follows [Jira key supplement](sources/01-github.md#jira-key-supplement-after-jira-results) with `assigneeIssueKeys` = that list (and `get_me` login). Merge its **`prsByJiraKey`** into the GitHub bundle used for the table. **Skip** this step only if **`issuesAssigned`** is empty (still run if GitHub initial task failed but Jira succeeded—partial **`prsByJiraKey`** is valuable). If Jira failed entirely, omit and state the limitation.
6. **Merge** (after **initial three** and **any** key supplement complete): apply template, build ticket/PR table **only from explicit keys**, **Jira rows from assignee issues only** (see [Whose work counts](#whose-work-counts-for-the-default-table)), **shorten Ticket column labels** from Jira summaries (see **Ticket column** in [Unified “same work” view](#unified-same-work-view)), ensure **Jira / GitHub / Confluence** cells use **markdown links** from subagent payloads, choose **✅** vs **🏁** using **merged PRs** from **both** window-scoped **`prs`** and **`prsByJiraKey`** (see [Status emoji](#unified-same-work-view)), populate the **GitHub** column from **`prsByJiraKey[KEY]`** when the window-scoped list has no PR for that key, apply **short** **Note** values with **linked** issue keys (**🏁** uses **`noteMarkdown`** from Jira when present—**normalize** incorporation closures to **`Incorporated by [KEY](url).`** per [Unified “same work” view](#unified-same-work-view)), **append GitHub-only rows** from **`prsOpenAuthoredNoTicketInTitle`** (dedupe by PR number; see [Open PRs: no Jira-style key in the title](#open-prs-no-jira-style-key-in-the-title)), add **status emojis** + one-line **legend**, add limitations.
7. On **any** tool failure: output **partial report + error**; no guessing.

---

## Troubleshooting (empty or wrong results)

| Symptom             | Checks                                                                                 |
| ------------------- | -------------------------------------------------------------------------------------- |
| No GitHub commits   | Wrong `author` (use `get_me` login); date window; activity only on feature branches    |
| No PRs              | Author vs contributor; date field (`updated` vs `merged`); repo filter                 |
| No Jira             | JQL uses **Eastern** calendar dates; verify vs UTC GitHub window; `assignee = currentUser()`; project filter too narrow |
| Missed GitHub PRs near midnight | GitHub search `updated:` uses UTC dates — subagent must post-filter `updatedAt` against **Eastern** UTC bounds |
| Jira column no link | Missing **`browseUrl`** in MCP payload; instance hostname unknown—do not invent URLs   |
| No Confluence       | Used bare username instead of **`currentUser()`**; `lastModified` window; permissions  |
| Everything empty    | MCP auth/session; **wrong weekday on `window_start`** (re-run [verification](#mandatory-verification-before-any-gather)); date window off by one; API rate limits — report error, don’t invent |
| `window_start` is Sat/Sun | Off-by-one on [last work day table](#algorithm-use-this-table--do-not-guess-offsets) — Monday requires **−3 days**, not −2 |
| Missed open PRs (no Jira row) | GitHub subagent must return **`prsOpenAuthoredNoTicketInTitle`**; merge must add those rows—**title**-key regex **`/\b[A-Z][A-Z0-9]+-\d+\b/`**, not body-only keys |
| **🏁** for closed Jira but merged code exists | Run **[Jira key supplement](sources/01-github.md#jira-key-supplement-after-jira-results)** after Jira returns; PR may be in **another repo** or **`merged`/`updated` outside** the window-scoped `author:` query |
