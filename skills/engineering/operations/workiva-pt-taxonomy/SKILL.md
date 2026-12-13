---
name: workiva-pt-taxonomy
description: Look up Workiva Product & Technology team ownership in the P&T Taxonomy sheet, which syncs hourly from the Taxonomy Editor. Use when someone asks who owns a service catalog component, Jira project, or area; who to talk to about something; what team a person is on; whether someone is a contractor or intern; who is on a team; who someone reports to; who leads a pillar or tier; or which team a short code or abbreviation like FeDX refers to. Also covers team Slack channels, wikis, on-call, and Workday departments.
metadata:
  owner: thianpengter-wf
  domain: operations
  version: "1.4.0"
---

# Workiva P&T Taxonomy

The source of truth is the **P&T Taxonomy** Google Sheet:
https://docs.google.com/spreadsheets/d/14gK69JvqFMRR5rNJ6h3JivORRaaqIMVe1GynoAkOnT8/edit

The sheet is read-only and refreshes hourly from the Taxonomy Editor. It shows the current state only, with no history.

This skill contains no data. Read the sheet every time. Do not answer from memory or from an earlier conversation, and do not save a copy of the sheet for later, because teams and people change.

## Getting the data

Use the first option that works:

1. **Google Drive.** Open the sheet by ID `14gK69JvqFMRR5rNJ6h3JivORRaaqIMVe1GynoAkOnT8` and read the `Teams`, `People`, `Jira Projects`, and `Components` tabs.
2. **No Drive access.** Ask the user to open the sheet, select the tab they need (`Teams`, `People`, `Jira Projects`, or `Components`), choose File > Download > Comma-separated values, and attach the file. Do not guess.

If the sheet will not open, the user needs view access and can request it from Engineering Operations.

## Tabs

**Teams**: one row per team.
- `tier`, `pillar`, `team`: where the team sits (tier > pillar > team).
- `abbreviation`: the team's short code, like `FeDX`. Unique, ignoring capitals. Blank when the team has not set one.
- `team_description`: what the team does.
- `engineering_managers`, `product_managers`, `program_managers`: `Name <email>`, comma-separated.
- `pillar_leads`: the pillar's PM, Eng, UX, and TPMO leads.
- `headcount`, `roster_by_role`: everyone on the team, grouped by role, like `Engineer: A, B | QA: C`.
- `slack_channels`, `wiki_url`, `oncall_team`, `oncall_url`.
- `jira_projects`: like `ABC (Project name)`.
- `components`: catalog systems the team owns.
- `team_id`, `pillar_id`, `tier_id`: stable IDs. Names can change; IDs do not.

**People**: one row per person per assignment. Someone on two teams has two rows.
- `name`, `email`, `title` (Workday title), `taxonomy_role` (role on the team), `is_interim`.
- `level`: `team`, `pillar`, or `tier`. Pillar and tier rows are leadership seats, so `team` is blank.
- `tier`, `pillar`, `team`, `location`, `github_login`.
- `worker_type`: `Employee`, `Contractor`, or `Intern`.
- `department`: the Workday department, like `Engineering Products`. It is an HR grouping and often differs from the taxonomy pillar.
- `photo_url`: the person's Slack profile photo, a public image link. Blank when they have not uploaded a photo.
- `manager`, `manager_email`: the person's manager in Workday (reporting line). A manager may have no row of their own on the People tab. Blank when the manager is not in the P&T Workday data, mostly at the executive level.

**Jira Projects**: one row per Jira project tracked in the Taxonomy Editor.
- `project_key`, `project_name`, `jira_url`.
- `owner`: the owning node as `tier > pillar > team` (or just `tier > pillar` for a pillar-level owner). Several owners are separated by `;`.
- `status`: `Mapped` (has an owner), `Unassigned` (a portfolio project with no owner yet), `Not mapped` (tracked, but no owner and not a portfolio project), or `Archived in Jira`.
- `is_portfolio_allocation`: whether the project counts toward portfolio allocation.
- `jira_lead`, `jira_lead_email`: the project lead set in Jira. This is not necessarily the owning team.
- `owner_team_id`: the owning team's ID, blank for pillar- or tier-level owners.

**Components**: one row per service catalog component.
- `component` (catalog system name), `title`.
- `owner`: the owning team as `tier > pillar > team`. Several owners are separated by `;`. Blank when the catalog team matches no taxonomy team.
- `catalog_team`: the owner as written in the service catalog.
- `criticality`: `0` to `3`, where `1` is the most critical. Blank when the catalog does not say.
- `type`, `audience`, `opsgenie_team`, `repo_name`, `github_url`, `cluster`, `tags`.
- `owner_team_id`: the owning team's ID.

## Answering

- **Who owns component X?** Search the Components tab's `component` and `title`. Use `owner`, then look the team up on the Teams tab for contacts. If `owner` is blank, report `catalog_team` and say it does not match a taxonomy team.
- **Who owns Jira project X?** Search the Jira Projects tab by `project_key` or `project_name`, then look up `owner` on the Teams tab. If `status` is not `Mapped`, say so. Do not treat `jira_lead` as the owner.
- **Which team is `fedx`?** Match the Teams tab's `abbreviation`, ignoring capitals. If none matches, check `jira_projects` on the Teams tab, then search `team`, both ignoring capitals. If still nothing, say no team uses that code.
- **Who owns an area or topic?** Search the Teams tab's `team` and `team_description`. Match case-insensitively and allow partial matches. If several teams match, list each one and say which column matched.
- **Who do I talk to about X?** Find the owning team. Give its engineering and product managers with emails, then its Slack channels. For an incident, give the on-call team and link first. If the team lists no managers, give the pillar leads.
- **What team is this person on?** Search the People tab by name or email. Report every row.
- **Is this person a contractor or intern?** Use `worker_type`. To count contractors or interns on a team or pillar, filter People rows by `team` or `pillar` and count each `email` once.
- **Which department is this person in?** Use `department`. For questions about the team someone works on, use `team` and `pillar` instead.
- **Show this person's photo.** Use `photo_url`. If it is blank, say they have not uploaded a Slack photo.
- **Who is this person's manager?** Use `manager` and `manager_email`. If they are blank, say the manager is not in the P&T data and to check Workday. Do not require the manager to have their own People row. To list someone's direct reports, filter People rows by `manager_email` and count each `email` once.
- **Who is on this team?** Use `roster_by_role`.
- **Who leads this pillar or tier?** Use `pillar_leads`, or People rows where `level` is `pillar` or `tier`.

Always state the team as `tier > pillar > team`. Link to the team in the Taxonomy Editor:
`https://wiki.atl.workiva.net/spaces/ENG/pages/508331192/Product+and+Technology+Taxonomy#team=<team_id>&view=roster`

## Reading the data correctly

- `(interim)` after a name marks an interim lead seat.
- `taxonomy_role` is the person's role on the team, not their HR reporting line. For reporting lines, use `manager`. A manager is often not the team's engineering manager.
- A blank description, Slack channel, wiki, or on-call field means the team has not filled it in yet. It does not mean the team has none.
- Data is current as of the last hourly refresh. Edits in the Taxonomy Editor show up in the sheet within about an hour.

## Wrong or missing data

Do not suggest editing the sheet; the next refresh overwrites it. Point the user to the Taxonomy Editor (link above). Team members and their managers can change the description, Slack channels, wiki, and on-call with Edit Details. Roster changes are made by the person's manager or a taxonomy admin. Hierarchy changes go through the taxonomy admins.
