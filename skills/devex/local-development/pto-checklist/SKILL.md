---
name: pto-checklist
description: Generate a developer-focused FTO checklist scaled to the length of planned time off, with optional Planned Outage Document for 6+ day absences.
allowed-tools: Bash, Read, Write, Edit, mcp__github__search_pull_requests, mcp__atlassian__jira_search_issues
metadata:
  owner: edwardweymouth-wk
  version: "1.1.0"
---

# PTO / FTO Planning Checklist

Generate a developer-focused FTO checklist and optionally a Planned Outage Document, scaled to the length of planned time off.

## Input

Parse the user's message for:
- **Duration**: number of work days, number of weeks, or a date range (e.g., "5 days", "2 weeks", "July 28 - August 8")
- **Start date** (optional): if provided, use it; otherwise use the next Monday after today

If date range is given, calculate work days excluding weekends. Workiva typically has quarterly wellness days — note that those don't count against FTO.

If no duration is given at all, ask for it before proceeding.

## Step 1: Calculate and Surface the Basics

From the duration, output:
1. **Work days off:** N
2. **Minimum notice required:** 2× N work days (per Workiva FTO guidance)
3. **Notice deadline:** `start date − (2× N work days)` — surface this date explicitly and flag if it has already passed
4. **Tier:** Short (1–3) / Medium (4–6) / Long (7–10) / Extended (10+)
5. **Outage doc required:** yes if 6+ consecutive work days

## Step 2: Pull Live Context

Before printing the checklist, gather live data to pre-populate it. Run in parallel:

- **GitHub**: Search for open PRs authored by `edwardweymouth-wk` in the `Workiva` org — list repo, PR number, title, state
- **GitHub**: Search for PRs where review is requested from `edwardweymouth-wk` that are still open
- **Jira**: Search for tickets assigned to `edward.weymouth@workiva.com` that are In Progress or Code Review (FRESH project + any others)

Use these results to fill in the checklist items below with actual PR numbers, ticket IDs, and names rather than leaving them blank.

## Step 3: Print the Scaled Checklist

Print a markdown checklist scaled to the tier. All tiers get the core checklist; longer tiers add more items.

---

### Core Checklist (all tiers)

**Admin**
- [ ] Submit time off in Workday
- [ ] Block calendar for all days — mark as OOO
- [ ] Set Slack status with return date (use the alarm clock + date emoji pattern)
- [ ] Set Gmail OOO auto-reply with return date and backup contact name

**Sprint / Jira**
- [ ] Check if any of your tickets are on the critical path this sprint
- [ ] Update all in-progress Jira tickets with current status and blockers
- [ ] Leave clear next-step comments on anything that could block a teammate
- [ ] Flag to PM/TPM any tickets that won't close before you leave

**GitHub / PRs**
- [ ] Merge or hand off all open PRs — leave state + next step in the PR description
- [ ] Clear your review queue, or DM authors with your ETA
- [ ] Check for Renovate/Dependabot PRs piling up in repos you own
- [ ] Confirm no batch changes or org-wide migrations are mid-flight and need shepherding

**CI / Infra**
- [ ] Check for flaky tests in your repos that need human monitoring while you're out
- [ ] No pending deploys waiting on your sign-off
- [ ] Confirm Lighthouse CI and Datadog SLO alerts go to someone who will act

**Support Rotation**
- [ ] Check the support rotation — are you on support during your dates?
- [ ] If yes: arrange a swap and confirm in the support channel

**Communication**
- [ ] Notify manager with enough lead time (minimum: 2× your days off — see notice deadline above)
- [ ] Post in team channel (fef-squad-fresh or equivalent) with your exact dates
- [ ] DM any collaborators with open async asks or pending decisions

---

### Medium tier additions (4–6 days)

- [ ] Review open items in your current sprint — flag anything that will spill into the next sprint
- [ ] Check if your absence spans a sprint boundary — if so, mention it at the next sprint planning or refinement
- [ ] Consider a brief Slack thread in the team channel summarizing where things stand

---

### Long tier additions (7–10 days — outage doc required)

- [ ] Create a Planned Outage Document (generated in Step 4 if 6+ days)
- [ ] Share the outage doc in the team channel and with PM, TPM, and Engineering Lead(s)
- [ ] Confirm sprint coverage for all sprints you'll miss — not just the first one
- [ ] Leave a comment in each in-flight Jira epic with the handoff context

---

### Extended tier additions (10+ days)

- [ ] Notify benefits@workiva.com (required per Workiva policy for 8+ unplanned or 10+ planned days)
- [ ] Brief your manager on any architecture or design decisions that might come up while you're out
- [ ] For any org-wide campaigns (TS migrations, pnpm upgrades, etc.) you're driving: post a state-of-play in the relevant Slack channel so others can continue
- [ ] Consider setting up a lightweight async check-in if a critical decision can't wait

---

## Step 4: Outage Document (6+ days only)

If the duration is 6+ consecutive work days, generate a Planned Outage Document and save it to the Obsidian vault.

### File location

Save to: `~/Documents/Workiva/processes/ooo-[start-date]-to-[end-date].md`

Example: `~/Documents/Workiva/processes/ooo-2026-07-28-to-2026-08-07.md`

### Template to fill in

Use live context from Step 2 (GitHub PRs, Jira tickets) to pre-populate where possible. For fields you can't fill in, leave the placeholder text.

```markdown
---
title: OOO Outage Document — [start] to [end]
created: [today]
return: [first day back]
share-with: Manager, PM, TPM, Engineering Lead(s)
---

# OOO Outage — [start] to [end]

**Out:** [start date]
**Return:** [return date]
**Coverage contact:** [ask user — primary person to ping]

---

## In-Flight PRs (authored by me)

| PR | Repo | Status | What's Needed to Land | Who to Ping |
|----|------|--------|----------------------|-------------|
| | | | | |

## PRs Awaiting My Review

| PR | Author | Priority | Notes |
|----|--------|----------|-------|
| | | | |

## In-Progress Jira Tickets

| Ticket | Summary | Status | Blockers / Notes |
|--------|---------|--------|-----------------|
| | | | |

## Support Rotation

- [ ] I am NOT on support rotation during this period
- [ ] I AM on support — swapping with: ________________

## CI / Monitoring Ownership

| Item | What It Does | Who Monitors While I'm Out |
|------|-------------|---------------------------|
| Lighthouse CI (wdesk_ts) | Per-route perf regression alerts | |
| Datadog SLO — configui-service | Availability + latency | |
| Datadog SLO — zendesk-service | Availability + latency | |

## Active Campaigns / Batch Changes

| Campaign | Repos | Current State | Next Step | Who Can Continue |
|----------|-------|--------------|-----------|-----------------|
| | | | | |

## System Access Others May Need

[List any tooling, consoles, or environments where teammates might need access — e.g. Bender services, rmconsole, specific Datadog dashboards, Sourcegraph batch changes]

## Risks / FYIs

[Anything that could become a fire while you're out — pending decisions, fragile deploys, known flaky tests, etc.]
```

---

## Step 5: Update the Daily Note

Append a one-line entry to today's Obsidian daily note:

`- Created FTO checklist for [start] – [end] ([N] work days) — outage doc saved to processes/ooo-[dates].md`

---

## Reference

- FTO guide (vault): `~/Documents/Workiva/processes/fto-dev-guide.md`
- Workiva FTO Supplemental: https://wiki.atl.workiva.net/spaces/UX/pages/488278555/Flexible+Time+Off+FTO+-+Supplemental+Information
- Notice rule: 2× work days off = minimum notice, counted back from your start date
- Outage doc: required for 6+ consecutive Workiva work days
