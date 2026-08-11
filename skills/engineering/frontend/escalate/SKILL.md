---
name: escalate
description: >
  Escalate a stale PR by walking the org hierarchy one level and posting a PR comment to the
  next contact. Reads escalation state from owner.json, checks for recent PR activity first,
  and stops at DM level. Agnostic — works for any PR, not just golden-path fix PRs.
  Use when a PR has had no review activity for 48 hours.
user_invocable: true
allowed-tools: Bash, Read, Write, mcp__github__pull_request_read, mcp__github__issue_write
metadata:
  owner: edward.weymouth@workiva.com
  version: "0.1.0"
---

# Escalate

Walk the org hierarchy one level and post a PR comment to the next contact.
Stateless per-run — all state is in `owner.json`. Never escalates above DM level.

**Arguments:** `$ARGUMENTS` = `<path-to-owner.json> <pr-url> [<pr-url> ...]`

---

## Step 1 — Parse arguments

```bash
OWNER_JSON="$(echo $ARGUMENTS | awk '{print $1}')"
PR_URLS="$(echo $ARGUMENTS | cut -d' ' -f2-)"
```

Read `$OWNER_JSON`. Extract `escalation_chain`, `escalation_log`, and `owner.github`.

---

## Step 2 — Check escalation ceiling

Read `escalation_log`. If the most recent entry has `level: "dm"`:
```
Escalation ceiling reached (DM level). No further automatic escalation. Handle manually.
```
Exit.

Check `escalation_log` to determine the current level. If empty: next level is `escalation_chain[0]` (owner). Otherwise: next level is the entry after the last logged level in `escalation_chain`.

---

## Step 3 — Check PR activity

For each PR URL, use `mcp__github__pull_request_read` to retrieve:
- Reviews submitted in the last 48 hours
- Review request responses in the last 48 hours
- Comments from team members (not bots) in the last 48 hours

If any PR shows activity: exit with:
```
PR has recent activity — no escalation needed.
```

For each activity item returned, compare its `created_at` or `submitted_at` field to now minus 48 hours; only items newer than that threshold count as activity.

---

## Step 4 — Resolve the next contact

The next level is a role label (`owner`, `tpm`, `pm`, `dm`). Resolve to a real GitHub handle:

- `owner` → `owner.github` from `owner.json`
- `tpm` → `owner.tpm` from `owner.json`; if blank, look up in `~/Documents/Workiva/coding/fan-repo-ownership.csv` by team name
- `pm` / `dm` → look up in fans.csv by team name; if not found, post a note saying the level cannot be resolved and exit without escalating

If the resolved handle is already in `escalation_log` (contacted in a previous run): skip and advance to the next level. Advance at most one level per run — if the next uncontacted level is two or more steps ahead, stop and report which levels were skipped and why, without posting a comment.

---

## Step 5 — Post PR comment

For each PR URL, post a comment:

```
@<handle> — flagging this for your attention.

This PR is part of a golden path remediation for **<repo-name>** and has had no review
activity for 48 hours.

**What it fixes:** <summary from PR title or owner.json context>
**Originally requested from:** <previous contact> on <date>
**Findings doc:** `.agents/golden-path-findings.md` in the repo

Could you take a look or delegate to someone who can? Thanks.
```

---

## Step 6 — Record in owner.json

Append to `escalation_log`:
```json
{
  "contacted": "<github-handle>",
  "level": "<owner|tpm|pm|dm>",
  "at": "<YYYY-MM-DD>",
  "prs": ["<pr-url>", "..."]
}
```

Print:
```
Escalated to @<handle> (<level> level).
Run /escalate again in 48 hours if still no activity.
```
