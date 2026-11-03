# Evidence recipe for epic-impact

Read-only. Every command here is a GET or a `gh` read. Caps are per run of one epic unless noted. Shell variables may not persist between Bash calls: re-export `JIRA_BASE_URL`, `JIRA_TOKEN` and `DRAFT_DIR` in each call.

## Jira

Use the curl form from "Calling Jira" in SKILL.md. Independent GETs (for example the per-child remote links) may share one Bash call.

| Need | Call |
|---|---|
| Linked PRs, per child | `GET /rest/api/2/issue/CHILD/remotelink` |
| Follow-on work linked from the epic | `issuelinks` and `resolutiondate` from the Step 2 epic response (no second GET) |
| Post-close mentions | `GET /rest/api/2/search?jql=<encoded>&maxResults=50&fields=summary,project,reporter,created` |

Remote links: `object.url` is accepted only when it matches `https://github.com/Workiva/<repo>/pull/<n>`. Anything else (another host, another org, a non-PR URL) is listed in chat as "unverified link, skipped" and is never passed to `gh -R` or fetched.

A 401 or 403 on any call stops the whole run (SKILL.md). A 404 on a child's remote links means no links.

### Post-close search

Only when the epic has a `resolutiondate`. If it is unresolved, skip and say "post-close mentions not computed".

JQL: `text ~ "\"KEY\"" AND created >= <resolution date, YYYY-MM-DD>`, at most 50 results. The escaped inner quotes make it a phrase search: a bare `text ~ "QAF-123"` is tokenized and also matches `QAF` and `123` separately. Then drop:
- the epic's own children (compare keys from Step 4),
- reporters that are bots or service accounts (names such as `svc-*`, display names containing "bot", "automation" or "service account").

Report the remainder as "N tickets in other projects mention KEY after close" with the JQL and date. Never write "adopted", "used by" or "rolled out to". If 50 came back, say the count is a floor.

## GitHub

Allowed forms, exactly (flags besides these are not served and not allowed):

```
gh auth status
gh search prs "KEY" --owner Workiva --json number,title,url,repository,state --limit 30
gh pr view N -R Workiva/REPO --json state,mergedAt,additions,deletions,files
gh release list -R Workiva/REPO --json tagName,publishedAt --limit 20
gh search code "NAME" --owner Workiva --json repository,path --limit 30
```

Order and caps:
1. One `gh search prs` for the epic key.
2. Then one `gh search prs` per child key, in child order, until 20 PR searches in total (the epic search counts).
3. `gh pr view` for each distinct PR from remote links and search results, until 30 views. Prefer PRs linked from delivered children. Use `-R Workiva/REPO` only with a repo taken from an accepted remote link or a search result's `repository.nameWithOwner`.
4. `gh release list` for each repo that has a merged PR you will cite, until 5 repos.
5. `gh search code "NAME" --owner Workiva` for at most 3 names, only for components the epic or children say were removed, replaced or retired (for example to count remaining mentions).

Rules:
- `state` is `MERGED`, `OPEN` or `CLOSED`. Only `MERGED` lines count as shipped. `gh pr view` gives no per-file change type, so write "removed lines" (sum of `deletions`), not "deleted files".
- Versions come from `gh release list` (`tagName`, `publishedAt`), never from a PR title. A merged PR with no release is "merged, release not found".
- Code search is approximate and covers default branches only: say "N mentions across M repos (GitHub code search, DATE)".
- A rate limit message or an HTTP 403 (including SAML/SSO) on any `gh` call: make no more `gh` calls this run, write "evidence partial" in chat, and turn GitHub-dependent claims into TODOs.
- A "not found" for one PR is not a stop: note it and continue.
- Search misses PRs that do not carry the key. Missing evidence is a TODO, not a guess.

## Evidence list format

One block per fact in `$DRAFT_DIR/KEY.evidence.txt` (chat only, never posted):

```
claim:   <sentence as it will appear>
figure:  <number or version, or "none">
source:  <URL, JQL, or gh command line>
fetched: <YYYY-MM-DD from date>
```

A derived figure lists each input as its own block and the arithmetic, for example `1450 + 340 = 1790 removed lines (PR 212, PR 88; merged PRs only)`.

Conflicting figures from two sources get two blocks and a line `conflict: <A> vs <B>`; the draft carries a TODO instead of picking one.

## Citation format in the comment

- PR: `[repo#123|https://github.com/Workiva/repo/pull/123]`
- Issue: the key, for example `QAF-123`
- Release: `[repo v1.2.3|https://github.com/Workiva/repo/releases/tag/v1.2.3]`
- Search-based counts: `(GitHub code search, 2026-11-02)` or `(Jira search, 2026-11-02)`
- Owner figure: `1,200 runs a week (per Pat, 2026-11-02, unverified)`
